"""Accounts, sessions and rate limits."""
import hashlib
import logging
import threading
from dataclasses import replace

import pytest
from argon2 import PasswordHasher

from app import security
from app.main import create_app
from conftest import browser

PASSWORD = "correct horse"
COOKIE = "__Host-session"


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def visit(app):
    """visit(address) gives another browser, with its own cookies."""
    clients = []

    def new(address="203.0.113.1", app=app):
        clients.append(browser(app, address))
        return clients[-1]

    yield new
    for client in clients:
        client.close()


def register(client, username="alice", password=PASSWORD):
    return client.post("/api/auth/register", json={"username": username, "password": password})


def login(client, username="alice", password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def whoami(client):
    return client.get("/api/auth/me").json()["user"]


def query(db, sql, params=()):
    with db.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def demo_user(make):
    return make.user("demo", is_demo=True)


def race(*calls):
    """Runs the calls at the same moment and returns their responses."""
    start = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def run(index, call):
        start.wait()
        results[index] = call()

    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


# Registering

def test_register_logs_in(visit, db):
    client = visit()
    response = register(client, "Alice_1")
    assert response.status_code == 201
    user = response.json()["user"]
    assert user == {"user_id": user["user_id"], "username": "Alice_1", "is_demo": False}
    assert whoami(client) == user
    row = query(db, "SELECT * FROM app_user")[0]
    assert row["password_hash"].startswith("$argon2id$") and PASSWORD not in row["password_hash"]
    assert not row["is_sample"] and not row["is_demo"]


def test_session_cookie_and_stored_hash(visit, db):
    client = visit()
    header = register(client).headers["set-cookie"]
    name, _, attributes = header.partition(";")
    cookie, token = name.split("=", 1)
    assert cookie == COOKIE
    attributes = attributes.lower()
    for attribute in ("httponly", "secure", "samesite=lax", "path=/", f"max-age={30 * 86400}"):
        assert attribute in attributes
    assert "domain" not in attributes
    assert len(token) == 43  # 32 bytes in base64
    row = query(db, "SELECT token_hash, TIMESTAMPDIFF(DAY, created_at, expires_at) AS days FROM user_session")[0]
    assert row == {"token_hash": hashlib.sha256(token.encode()).hexdigest(), "days": 30}


def test_insecure_cookie_has_no_host_prefix(visit, settings):
    client = visit(app=create_app(replace(settings, cookie_secure=False)))
    header = register(client).headers["set-cookie"]
    assert header.startswith("session=") and "secure" not in header.lower()
    assert whoami(client)["username"] == "alice"


@pytest.mark.parametrize("username, password, field", [
    ("ab", PASSWORD, "username"),
    ("a" * 31, PASSWORD, "username"),
    ("bad name", PASSWORD, "username"),
    ("alicé", PASSWORD, "username"),
    ("alice\n", PASSWORD, "username"),
    ("alice", "x" * 7, "password"),
    ("alice", "x" * 129, "password"),
])
def test_registration_rules(visit, db, username, password, field):
    response = register(visit(), username, password)
    assert response.status_code == 422
    assert list(response.json()["fields"]) == [field]
    assert query(db, "SELECT * FROM app_user") == ()


def test_shortest_and_longest(visit):
    assert register(visit(), "abc", "x" * 8).status_code == 201
    assert register(visit(), "a" * 30, "é" * 128).status_code == 201


def test_broken_unicode_is_refused(visit):
    client = visit()
    headers = {"Content-Type": "application/json"}
    body = b'{"username": "alice", "password": "abcdefgh\\ud800"}'
    for path in ("register", "login"):
        assert client.post(f"/api/auth/{path}", content=body, headers=headers).status_code == 422


def test_names_are_unique_ignoring_case_and_sample_names_are_taken(visit, make, db):
    make.user("pixelpanda", is_sample=True)
    assert register(visit(), "PixelPanda").status_code == 409
    assert register(visit(), "alice").status_code == 201
    response = register(visit(), "ALICE")
    assert (response.status_code, response.json()) == (409, {"detail": "That username is taken."})
    assert len(query(db, "SELECT * FROM app_user")) == 2


def test_two_registrations_race_for_one_name(visit, db):
    for round_number in range(3):
        name = f"racer{round_number}"
        first, second = visit(), visit()
        results = race(lambda: register(first, name), lambda: register(second, name.upper()))
        assert sorted(r.status_code for r in results) == [201, 409]
    assert len(query(db, "SELECT * FROM app_user")) == 3
    assert len(query(db, "SELECT * FROM user_session")) == 3


def test_registration_can_be_turned_off(visit, settings):
    client = visit(app=create_app(replace(settings, registration_enabled=False)))
    response = register(client)
    assert (response.status_code, response.json()) == (403, {"detail": "Registration is turned off."})
    assert client.get("/api/config").json()["registration_enabled"] is False


# Logging in and out

def test_login_and_logout(visit, db):
    register(visit())
    client = visit()
    assert whoami(client) is None
    response = login(client, "ALICE")
    assert response.status_code == 200
    assert response.json()["user"]["username"] == "alice" and whoami(client)["username"] == "alice"
    token = client.cookies[COOKIE]
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 204 and f'{COOKIE}=""' in logout.headers["set-cookie"]
    assert "Secure" in logout.headers["set-cookie"]  # or the browser keeps a __Host- cookie
    assert whoami(client) is None
    # The row is gone, so keeping the token does not help.
    client.cookies.set(COOKIE, token)
    assert whoami(client) is None
    assert len(query(db, "SELECT * FROM user_session")) == 1
    assert visit().post("/api/auth/logout").status_code == 204


def test_every_failure_looks_the_same(visit, make, monkeypatch):
    make.user("sample_sam", is_sample=True)
    demo_user(make)
    register(visit())
    verified = []
    original = security.hasher.verify
    monkeypatch.setattr(type(security.hasher), "verify",
                        lambda self, stored, password: verified.append(stored) or original(stored, password))
    client = visit()
    for username in ("alice", "nobody", "sample_sam", "demo", "álice", "x" * 500):
        response = login(client, username, "wrong password")
        if response.status_code == 429:
            client = visit("203.0.113.2")
            response = login(client, username, "wrong password")
        assert (response.status_code, response.json()) == (401, {"detail": "Wrong username or password"})
        assert "set-cookie" not in response.headers
    # Each did one argon2 verification, so each took about as long.
    assert len(verified) == 6


def test_accented_name_does_not_reach_the_account(visit):
    register(visit())
    assert login(visit(), "álice").status_code == 401


def test_a_new_token_at_every_login_replaces_the_old_session(visit, db):
    client = visit()
    register(client)
    tokens = [client.cookies[COOKIE]]
    login(client)
    tokens.append(client.cookies[COOKIE])
    register(client, "bob")
    tokens.append(client.cookies[COOKIE])
    assert len(set(tokens)) == 3 and whoami(client)["username"] == "bob"
    assert len(query(db, "SELECT * FROM user_session")) == 1


def test_sessions_expire_on_the_server(visit, db):
    client = visit()
    register(client)
    query(db, "UPDATE user_session SET expires_at = NOW() - INTERVAL 1 SECOND")
    assert whoami(client) is None
    assert client.post("/api/auth/password", json={"current_password": PASSWORD,
                                                   "new_password": PASSWORD}).status_code == 401


def test_made_up_cookie(visit):
    client = visit()
    client.cookies.set(COOKIE, "nonsense")
    assert whoami(client) is None


def test_login_rehashes_an_old_hash(visit, make, db):
    old = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD)
    make.user("alice", password_hash=old)
    assert login(visit()).status_code == 200
    stored = query(db, "SELECT password_hash FROM app_user")[0]["password_hash"]
    assert stored != old and not security.hasher.check_needs_rehash(stored)
    assert login(visit()).status_code == 200


def test_two_logins_race_to_rehash(visit, make):
    make.user("alice", password_hash=PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD))
    first, second = visit(), visit()
    assert [r.status_code for r in race(lambda: login(first), lambda: login(second))] == [200, 200]


def test_password_changed_during_login(visit, monkeypatch, db):
    """A login that checked the old password must not get a session after the change."""
    register(visit())
    changed = security.hash_password("something else")
    original = security.check_password

    def check_then_change(*args):
        result = original(*args)
        query(db, "UPDATE app_user SET password_hash = %s", (changed,))
        return result

    monkeypatch.setattr(security, "check_password", check_then_change)
    assert login(visit()).status_code == 401
    assert len(query(db, "SELECT * FROM user_session")) == 1  # only the registration's


def test_secrets_are_not_logged(visit, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    client = visit()
    register(client, password="very-secret-password")
    login(client, password="very-wrong-password")
    assert "secret-password" not in caplog.text and "wrong-password" not in caplog.text
    assert client.cookies[COOKIE] not in caplog.text


def test_unsafe_requests_from_another_site_change_nothing(visit, db):
    client = visit()
    register(client)
    refused = client.post("/api/auth/logout", headers={"Origin": "https://evil.example"})
    assert refused.status_code == 403
    assert whoami(client)["username"] == "alice"


# The demo account

def test_demo_login(visit, make):
    user_id = demo_user(make)
    client = visit()
    response = client.post("/api/auth/demo")
    assert response.json() == {"user": {"user_id": user_id, "username": "demo", "is_demo": True}}
    assert whoami(client)["is_demo"] is True
    change = client.post("/api/auth/password",
                         json={"current_password": PASSWORD, "new_password": "another password"})
    assert change.status_code == 403 and "demo account" in change.json()["detail"]


def test_demo_off_or_missing(visit, make, settings):
    assert visit().post("/api/auth/demo").status_code == 404
    demo_user(make)
    client = visit()
    assert client.post("/api/auth/demo").status_code == 200
    off = visit(app=create_app(replace(settings, demo_enabled=False)))
    assert off.post("/api/auth/demo").status_code == 404
    # Turning the demo off also ends the sessions visitors already had.
    off.cookies.set(COOKIE, client.cookies[COOKIE])
    assert whoami(off) is None


# Changing the password

def change(client, current=PASSWORD, new="a new password"):
    return client.post("/api/auth/password", json={"current_password": current, "new_password": new})


def test_change_password_ends_other_sessions(visit, db):
    here, there, other = visit(), visit(), visit()
    register(here)
    login(there)
    register(other, "bob")
    before = here.cookies[COOKIE]
    assert change(here).status_code == 204
    assert whoami(here)["username"] == "alice" and here.cookies[COOKIE] != before
    assert whoami(there) is None and whoami(other)["username"] == "bob"
    assert len(query(db, "SELECT * FROM user_session")) == 2
    assert login(visit()).status_code == 401
    assert login(visit(), password="a new password").status_code == 200


def test_change_password_checks(visit):
    client = visit()
    assert change(client).status_code == 401
    register(client)
    wrong = change(client, current="not the password")
    assert (wrong.status_code, wrong.json()) == (
        422, {"detail": "Wrong password", "fields": {"current_password": "Wrong password"}})
    short = change(client, new="short")
    assert short.status_code == 422 and list(short.json()["fields"]) == ["new_password"]
    assert login(visit()).status_code == 200


# Rate limits

def attempts(db):
    return query(db, "SELECT COUNT(*) AS n FROM auth_attempt")[0]["n"]


def age_attempts(db, minutes):
    query(db, "UPDATE auth_attempt SET attempted_at = attempted_at - INTERVAL %s MINUTE", (minutes,))


def test_failed_logins_are_limited_per_name_and_address(visit, db):
    register(visit())
    attacker = visit("198.51.100.7")
    for _ in range(5):
        assert login(attacker, password="wrong password").status_code == 401
    refused = login(attacker, "Alice", "wrong password")
    assert refused.status_code == 429
    assert 0 < int(refused.headers["retry-after"]) <= 15 * 60 + 1
    assert "Try again" in refused.json()["detail"]
    # The right password does not help the blocked address, and nobody else is locked out.
    assert login(attacker).status_code == 429
    assert login(visit("198.51.100.8")).status_code == 200
    assert login(attacker, "bob", "wrong password").status_code == 401
    assert attempts(db) == 7  # refused and successful attempts are not kept (1 is the registration)
    age_attempts(db, 16)
    assert login(attacker).status_code == 200


def test_successful_logins_are_not_limited(visit):
    register(visit())
    client = visit()
    assert [login(client).status_code for _ in range(8)] == [200] * 8


def test_failed_logins_are_limited_per_address(visit):
    register(visit())
    attacker = visit("198.51.100.7")
    statuses = [login(attacker, f"guess{n}", "wrong password").status_code for n in range(31)]
    assert statuses == [401] * 30 + [429]
    assert login(attacker).status_code == 429
    assert login(visit("198.51.100.8")).status_code == 200


def test_simultaneous_guesses_cannot_pass_the_limit(visit):
    register(visit())
    clients = [visit("198.51.100.7") for _ in range(12)]
    results = race(*[lambda c=c: login(c, password="wrong password") for c in clients])
    statuses = [r.status_code for r in results]
    assert set(statuses) <= {401, 429}
    assert statuses.count(401) <= 5


def test_one_ipv6_subscriber_is_one_address(visit):
    register(visit())
    for n in range(5):
        assert login(visit(f"2001:db8:0:1::{n + 1}"), password="wrong password").status_code == 401
    assert login(visit("2001:db8:0:1::99"), password="wrong password").status_code == 429
    assert login(visit("2001:db8:0:2::1")).status_code == 200


def test_registrations_are_limited_per_address(visit, db):
    spammer = visit("198.51.100.7")
    statuses = [register(spammer, f"spam{n}").status_code for n in range(11)]
    assert statuses == [201] * 10 + [429]
    assert register(visit("198.51.100.8"), "honest").status_code == 201
    age_attempts(db, 61)
    assert register(spammer, "later").status_code == 201


def test_demo_logins_are_limited_per_address(visit, make):
    demo_user(make)
    client = visit("198.51.100.7")
    statuses = [client.post("/api/auth/demo").status_code for _ in range(31)]
    assert statuses == [200] * 30 + [429]
    assert visit("198.51.100.8").post("/api/auth/demo").status_code == 200


def test_password_checks_are_limited(visit):
    client = visit()
    register(client)
    statuses = [change(client, current="not the password").status_code for _ in range(6)]
    assert statuses == [422] * 5 + [429]
    assert change(client).status_code == 429
    # Logging in is counted separately.
    assert login(visit()).status_code == 200


def test_limits_are_shared_between_apps(visit, settings):
    """Two worker processes: the count lives in the database."""
    register(visit())
    second = create_app(settings)
    for n in range(5):
        client = visit("198.51.100.7", app=second) if n % 2 else visit("198.51.100.7")
        assert login(client, password="wrong password").status_code == 401
    assert login(visit("198.51.100.7", app=second), password="wrong password").status_code == 429
