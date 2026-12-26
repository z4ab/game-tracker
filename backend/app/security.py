"""Password hashing, sessions, current-user dependencies, the origin check and rate limits."""
import hashlib
import ipaddress
import math
import secrets
import threading
import time
from collections import OrderedDict

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request

from . import db, errors

# Passwords

PASSWORD_MIN, PASSWORD_MAX = 8, 128
# OWASP's smallest recommended argon2id setting: 19 MiB per hash, fit for a small server.
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# Each worker process hashes at most this many at once, so a burst of logins cannot exhaust
# memory: 2 workers x 2 x 19 MiB fits the API container's 384 MB limit.
hash_slots = threading.BoundedSemaphore(2)
HASH_WAIT = 10
# Checked when there is no real hash, so that a missing account takes as long as a wrong password.
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))


def _with_slot(function, *args):
    if not hash_slots.acquire(timeout=HASH_WAIT):
        raise HTTPException(503, "The server is busy. Please try again shortly.", {"Retry-After": "5"})
    try:
        return function(*args)
    finally:
        hash_slots.release()


def hash_password(password):
    return _with_slot(hasher.hash, password)


def verify_password(stored_hash, password):
    """stored_hash is None when nobody can log in with a password."""
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        return False
    try:
        _with_slot(hasher.verify, stored_hash or DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored_hash is not None


# Rate limits

# kind: (per username and address, per address, window in seconds)
LIMITS = {
    # Every login and password check, successes included: each costs an argon2 hash, and a
    # login adds a session. High enough for an office behind one address.
    "check": (None, 60, 15 * 60),
    "login": (5, 30, 15 * 60),        # failures only
    "password": (5, 30, 15 * 60),     # failures only
    "register": (None, 10, 60 * 60),
    "demo": (None, 30, 60 * 60),
}


def client_ip(request):
    host = request.client.host if request.client else "unknown"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host[:45]
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # One subscriber usually holds a whole /64 and could use a new address every time.
        return str(ipaddress.ip_network((int(address) >> 64 << 64, 64)))
    return str(address)


def count_attempt(request, kind, username=None):
    """Records an attempt, or raises 429 if the limit is used up. Returns the record's id.

    The record is committed before counting, so of any number of simultaneous requests,
    in any worker, no more than the limit can pass. Refused attempts are removed again,
    so that retrying does not extend the wait.
    """
    per_name, per_ip, window = LIMITS[kind]
    ip = client_ip(request)
    checks = [(per_ip, "ip = %s", [ip])]
    if per_name is not None and username is not None:
        checks.append((per_name, "username = %s AND ip = %s", [username, ip]))
    with db.cursor() as cur:
        cur.execute("INSERT INTO auth_attempt (kind, username, ip) VALUES (%s, %s, %s)", (kind, username, ip))
        attempt_id = cur.lastrowid
        for limit, condition, params in checks:
            cur.execute(f"""
                SELECT COUNT(*) AS attempts,
                       TIMESTAMPDIFF(SECOND, NOW(), MIN(attempted_at) + INTERVAL %s SECOND) AS wait
                FROM auth_attempt
                WHERE {condition} AND kind = %s AND attempted_at > NOW() - INTERVAL %s SECOND""",
                [window, *params, kind, window])
            row = cur.fetchone()
            if row["attempts"] > limit:
                cur.execute("DELETE FROM auth_attempt WHERE attempt_id = %s", (attempt_id,))
                wait = max(1, row["wait"] + 1)
                raise HTTPException(429, f"Too many attempts. Try again in {(wait + 59) // 60} minutes.",
                                    {"Retry-After": str(wait)})
    return attempt_id


def forget_attempt(attempt_id):
    with db.cursor() as cur:
        cur.execute("DELETE FROM auth_attempt WHERE attempt_id = %s", (attempt_id,))


def wrong_password(field):
    """For a signed-in user. Not 401, which tells the frontend that the session has ended."""
    return errors.error_response(422, "Wrong password", fields={field: "Wrong password"})


def check_password(request, kind, username, stored_hash, password):
    """verify_password under two rate limits: a high one that every check counts towards,
    and a low one that only failures do."""
    count_attempt(request, "check")
    attempt_id = count_attempt(request, kind, username)
    try:
        correct = verify_password(stored_hash, password)
    except HTTPException:  # too busy to check: not a failure
        forget_attempt(attempt_id)
        raise
    if correct:
        forget_attempt(attempt_id)
    return correct


# Request throttle for the public catalog

class Throttle:
    """A token bucket per address: `limit` requests at once, refilled over `window` seconds.

    Kept in memory, so each worker counts by itself. At most `max_keys` addresses are
    remembered; the one unseen for longest is forgotten first.
    """

    def __init__(self, limit=120, window=60, max_keys=10_000, clock=time.monotonic):
        self.limit = limit
        self.rate = limit / window
        self.max_keys = max_keys
        self.clock = clock
        self.buckets = OrderedDict()  # key: (tokens, when they were counted)
        self.lock = threading.Lock()

    def wait(self, key):
        """0 if a request may go ahead now, else the seconds until one may."""
        with self.lock:
            now = self.clock()
            tokens, then = self.buckets.pop(key, (self.limit, now))
            tokens = min(self.limit, tokens + (now - then) * self.rate)
            wait = 0 if tokens >= 1 else math.ceil((1 - tokens) / self.rate)
            self.buckets[key] = (tokens if wait else tokens - 1, now)
            if len(self.buckets) > self.max_keys:
                self.buckets.popitem(last=False)
        return wait

    def clear(self):
        with self.lock:
            self.buckets.clear()


public_throttle = Throttle()


# async, so that it costs no trip to the thread pool.
async def throttle_public(request: Request):
    wait = public_throttle.wait(client_ip(request))
    if wait:
        raise HTTPException(429, f"Too many requests. Try again in {wait} second{'s' if wait > 1 else ''}.",
                            {"Retry-After": str(wait)})


# Sessions

MAX_SESSIONS = 20
# Visitors come and go, so the demo's sessions are not kept for long.
DEMO_SESSION_DAYS = 1


def cookie_options(settings):
    return {"path": "/", "httponly": True, "samesite": "lax", "secure": settings.cookie_secure}


def cookie_name(settings):
    # Browsers only accept a __Host- cookie from this exact host, over HTTPS.
    return "__Host-session" if settings.cookie_secure else "session"


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session_token_hash(request):
    """The hash of the session cookie, or None without one."""
    token = request.cookies.get(cookie_name(request.app.state.settings))
    return token_hash(token) if token else None


def end_session(cur, request):
    old = session_token_hash(request)
    if old:
        cur.execute("DELETE FROM user_session WHERE token_hash = %s", (old,))


def start_session(cur, request, response, user_id, demo=False):
    """Replaces any session the browser had with a new one for user_id.

    cur's transaction must hold the user's row lock (or have just written that row), before
    any plain SELECT, so that simultaneous logins see each other's sessions.
    """
    settings = request.app.state.settings
    end_session(cur, request)
    token = secrets.token_urlsafe(32)  # 32 random bytes
    days = DEMO_SESSION_DAYS if demo else settings.session_days
    address = client_ip(request)
    cur.execute("""
        INSERT INTO user_session (token_hash, user_id, ip, expires_at)
        VALUES (%s, %s, %s, NOW() + INTERVAL %s DAY)""", (token_hash(token), user_id, address, days))
    end_oldest_sessions(cur, user_id, address if demo else None)
    response.set_cookie(cookie_name(settings), token, max_age=days * 86400, **cookie_options(settings))


def end_oldest_sessions(cur, user_id, address):
    """Keeps the newest MAX_SESSIONS. The demo's sessions belong to different people, so with
    an address only that address's are counted and ended: no visitor can push out another's."""
    condition, params = "user_id = %s", [user_id]
    if address is not None:
        condition += " AND ip = %s"
        params.append(address)
    cur.execute(f"SELECT token_hash FROM user_session WHERE {condition} ORDER BY seq DESC LIMIT 1000 OFFSET %s",
                [*params, MAX_SESSIONS])
    old = [row["token_hash"] for row in cur.fetchall()]
    if old:
        cur.execute(f"DELETE FROM user_session WHERE token_hash IN ({', '.join(['%s'] * len(old))})", old)


def clear_cookie(request, response):
    settings = request.app.state.settings
    response.delete_cookie(cookie_name(settings), **cookie_options(settings))


def user_json(row):
    return {"user_id": row["user_id"], "username": row["username"], "is_demo": bool(row["is_demo"])}


def current_user(request: Request):
    """The logged-in user as a User object, or None."""
    hashed = session_token_hash(request)
    if not hashed:
        return None
    row = db.fetch_one("""
        SELECT u.user_id, u.username, u.is_demo
        FROM user_session s JOIN app_user u ON u.user_id = s.user_id
        WHERE s.token_hash = %s AND s.expires_at > NOW()""", (hashed,))
    if row is None or (row["is_demo"] and not request.app.state.settings.demo_enabled):
        return None
    return user_json(row)


def require_user(user=Depends(current_user)):
    if user is None:
        raise HTTPException(401, "Log in to continue.")
    return user


def refuse_demo(user, action):
    if user["is_demo"]:
        raise HTTPException(403, f"The demo account is shared, so it cannot {action}. "
                                 "Create your own account to do that.")


# Cross-site request forgery

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _refusal(request, public_origin):
    origin = request.headers.get("origin")
    if origin is None:
        # Not from a browser page, which is harmless unless it carries someone's cookie.
        if "cookie" in request.headers:
            return 403, "This request did not say which site it came from."
    else:
        expected = public_origin or f"{request.url.scheme}://{request.headers.get('host', '')}"
        if origin.lower() != expected.lower():
            return 403, "This request came from a different site."
    headers = request.headers
    if headers.get("content-length", "0") != "0" or "transfer-encoding" in headers:
        # HTML forms cannot send JSON, so another site's form is refused here as well.
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return 415, "Requests must be JSON."
    return None


class OriginCheck:
    """Checks every unsafe request before it reaches a route."""

    def __init__(self, app, public_origin=""):
        self.app = app
        self.public_origin = public_origin

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            refusal = _refusal(Request(scope), self.public_origin)
            if refusal:
                return await errors.error_response(*refusal)(scope, receive, send)
        await self.app(scope, receive, send)
