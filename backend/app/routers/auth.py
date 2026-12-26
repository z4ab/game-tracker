"""Registering, logging in and out, and changing the password."""
import re

import pymysql
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, field_validator

from .. import db, security

router = APIRouter(prefix="/auth")

USERNAME = re.compile(r"[A-Za-z0-9_]{3,30}")
WRONG_LOGIN = "Wrong username or password"


def check_text(value):
    """JSON can carry half of a surrogate pair, which cannot be encoded or stored."""
    try:
        value.encode()
    except UnicodeEncodeError:
        raise ValueError("Contains a character that is not valid text") from None
    return value


def check_new_password(value):
    if not security.PASSWORD_MIN <= len(value) <= security.PASSWORD_MAX:
        raise ValueError(f"Use {security.PASSWORD_MIN} to {security.PASSWORD_MAX} characters")
    return check_text(value)


class Login(BaseModel):
    username: str
    password: str

    _text = field_validator("username", "password")(check_text)


class Registration(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def valid_username(cls, value):
        if not USERNAME.fullmatch(value):
            raise ValueError("Use 3 to 30 letters, digits or underscores")
        return value

    _password = field_validator("password")(check_new_password)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str

    _current = field_validator("current_password")(check_text)
    _new = field_validator("new_password")(check_new_password)


@router.get("/me")
def me(user=Depends(security.current_user)):
    return {"user": user}


@router.post("/register", status_code=201)
def register(body: Registration, request: Request, response: Response):
    if not request.app.state.settings.registration_enabled:
        raise HTTPException(403, "Registration is turned off.")
    security.count_attempt(request, "register")
    password_hash = security.hash_password(body.password)
    try:
        with db.transaction() as cur:
            cur.execute("INSERT INTO app_user (username, password_hash) VALUES (%s, %s)",
                        (body.username, password_hash))
            user_id = cur.lastrowid
            security.start_session(cur, request, response, user_id)
    except pymysql.IntegrityError as err:
        if err.args[0] != 1062:  # the unique index on username, which ignores case
            raise
        raise HTTPException(409, "That username is taken.")
    return {"user": {"user_id": user_id, "username": body.username, "is_demo": False}}


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    # A name that could not have been registered is not looked up: the collation
    # would match it to an account whose name differs by accents.
    name = body.username if USERNAME.fullmatch(body.username) else None
    row = name and db.fetch_one(
        "SELECT user_id, username, password_hash, is_demo FROM app_user WHERE username = %s", (name,))
    if row and row["is_demo"] and not request.app.state.settings.demo_enabled:
        row = None
    stored = row["password_hash"] if row else None
    if not security.check_password(request, "login", name and name.lower(), stored, body.password):
        raise HTTPException(401, WRONG_LOGIN)
    new_hash = None
    if security.hasher.check_needs_rehash(stored):
        new_hash = security.hash_password(body.password)
    with db.transaction() as cur:
        # The lock holds off a password change until the session exists, so that the
        # change also ends it.
        cur.execute("SELECT password_hash FROM app_user WHERE user_id = %s FOR UPDATE", (row["user_id"],))
        current = cur.fetchone()
        if current is None:
            raise HTTPException(401, WRONG_LOGIN)
        if current["password_hash"] != stored:
            # Changed since we read it: by a password change, or by another login rehashing it.
            if not security.verify_password(current["password_hash"], body.password):
                raise HTTPException(401, WRONG_LOGIN)
        elif new_hash:
            cur.execute("UPDATE app_user SET password_hash = %s WHERE user_id = %s", (new_hash, row["user_id"]))
        security.start_session(cur, request, response, row["user_id"], demo=bool(row["is_demo"]))
    return {"user": security.user_json(row)}


@router.post("/demo")
def demo(request: Request, response: Response):
    unavailable = HTTPException(404, "The demo is not available.")
    if not request.app.state.settings.demo_enabled:
        raise unavailable
    security.count_attempt(request, "demo")
    row = db.fetch_one("SELECT user_id, username, is_demo FROM app_user WHERE is_demo ORDER BY user_id LIMIT 1")
    if row is None:
        raise unavailable
    with db.transaction() as cur:
        # By primary key: locking the search above would lock every row it reads.
        cur.execute("SELECT 1 FROM app_user WHERE user_id = %s FOR UPDATE", (row["user_id"],))
        if cur.fetchone() is None:
            raise unavailable
        security.start_session(cur, request, response, row["user_id"], demo=True)
    return {"user": security.user_json(row)}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    with db.cursor() as cur:
        security.end_session(cur, request)
    security.clear_cookie(request, response)


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, request: Request, response: Response,
                    user=Depends(security.require_user)):
    security.refuse_demo(user, "change its password")
    row = db.fetch_one("SELECT password_hash FROM app_user WHERE user_id = %s", (user["user_id"],))
    stored = row and row["password_hash"]
    if not security.check_password(request, "password", user["username"].lower(), stored,
                                   body.current_password):
        return security.wrong_password("current_password")
    new_hash = security.hash_password(body.new_password)
    with db.transaction() as cur:
        cur.execute("UPDATE app_user SET password_hash = %s WHERE user_id = %s AND password_hash = %s",
                    (new_hash, user["user_id"], stored))
        if cur.rowcount == 0:
            raise HTTPException(409, "The password was just changed elsewhere. Log in again.")
        # Every session ends; this browser gets a new one.
        cur.execute("DELETE FROM user_session WHERE user_id = %s", (user["user_id"],))
        security.start_session(cur, request, response, user["user_id"])
