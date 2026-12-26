"""The logged-in user's own data. No path or body names a user: it always comes from the session."""
from decimal import Decimal
from typing import Annotated, Literal

import pymysql
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator

from .. import db, security
from . import catalog
from .auth import check_text

router = APIRouter(prefix="/me")
User = Annotated[dict, Depends(security.require_user)]

REVIEW_BODY_MAX = 2000  # review.body is VARCHAR(2000)
NOT_IN_LIBRARY = "Game is not in this library"
# GET /library returns everything at once, so an unlimited one could exhaust the API's memory.
# The demo's is smaller because anyone at all can fill it.
MAX_LIBRARY = 5000
MAX_DEMO_LIBRARY = 200
MAX_REVIEWS = 5000

Status = Literal["backlog", "playing", "completed"]
# Decimal, not float, so that expected_hours_played compares exactly with the DECIMAL column.
Hours = Annotated[Decimal, Field(ge=0, le=Decimal("999999.9"), decimal_places=1, allow_inf_nan=False)]


def require_game(game_id):
    if db.fetch_one("SELECT 1 FROM game WHERE game_id = %s", (game_id,)) is None:
        raise HTTPException(404, "Game not found")


def lock_user(cur, user_id):
    """Holds the user's row until the transaction ends. Writes that must count first take it,
    so that simultaneous ones, in any worker, cannot both take the last place."""
    cur.execute("SELECT 1 FROM app_user WHERE user_id = %s FOR UPDATE", (user_id,))


def count_rows(cur, table, user_id):
    cur.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE user_id = %s", (user_id,))
    return cur.fetchone()["n"]


class AccountDeletion(BaseModel):
    password: str

    _text = field_validator("password")(check_text)


@router.delete("", status_code=204)
def delete_account(body: AccountDeletion, request: Request, response: Response, user: User):
    security.refuse_demo(user, "be deleted")
    row = db.fetch_one("SELECT password_hash FROM app_user WHERE user_id = %s", (user["user_id"],))
    stored = row and row["password_hash"]
    if not security.check_password(request, "password", user["username"].lower(), stored, body.password):
        return security.wrong_password("password")
    with db.cursor() as cur:
        # Library, reviews, platforms and sessions go with it (ON DELETE CASCADE).
        cur.execute("DELETE FROM app_user WHERE user_id = %s AND password_hash = %s",
                    (user["user_id"], stored))
        if cur.rowcount == 0:
            raise HTTPException(409, "The password was just changed elsewhere. Log in again.")
    security.clear_cookie(request, response)


# Platforms

class Platforms(BaseModel):
    platform_ids: list[Annotated[int, Field(ge=1, le=2**31 - 1)]] = Field(max_length=1000)


@router.get("/platforms")
def get_platforms(user: User):
    rows = db.fetch_all("SELECT platform_id FROM user_platform WHERE user_id = %s ORDER BY platform_id",
                        (user["user_id"],))
    return {"platform_ids": [row["platform_id"] for row in rows]}


@router.put("/platforms")
def set_platforms(body: Platforms, user: User):
    ids = sorted(set(body.platform_ids))
    with db.transaction() as cur:
        # One replacement at a time per user, or two could mix or deadlock.
        lock_user(cur, user["user_id"])
        if ids:
            cur.execute(f"SELECT platform_id FROM platform WHERE platform_id IN ({', '.join(['%s'] * len(ids))})",
                        ids)
            unknown = set(ids) - {row["platform_id"] for row in cur.fetchall()}
            if unknown:
                raise HTTPException(422, "Unknown platform id: " + ", ".join(map(str, sorted(unknown))))
        cur.execute("DELETE FROM user_platform WHERE user_id = %s", (user["user_id"],))
        if ids:
            cur.executemany("INSERT INTO user_platform (user_id, platform_id) VALUES (%s, %s)",
                            [(user["user_id"], platform_id) for platform_id in ids])
    return {"platform_ids": ids}


# Releases on the user's platforms, leaving out games already in their library.
@router.get("/upcoming")
def upcoming(user: User, page: int = Query(1, ge=1, le=catalog.MAX_PAGE)):
    return catalog.upcoming_releases(page, """
        gp.release_date > CURDATE()
        AND gp.platform_id IN (SELECT platform_id FROM user_platform WHERE user_id = %s)
        AND NOT EXISTS (SELECT 1 FROM library_entry le WHERE le.user_id = %s AND le.game_id = gp.game_id)""",
        (user["user_id"], user["user_id"]))


# Library

class NewEntry(BaseModel):
    game_id: int
    status: Status
    hours_played: Hours = Decimal(0)


class EntryUpdate(BaseModel):
    status: Status
    hours_played: Hours
    # The values the page loaded. The save only applies if the row still has them.
    expected_status: Status
    expected_hours_played: Hours


def entry_json(row):
    return {**row, "added_at": db.iso_utc(row["added_at"])}


@router.get("/library")
def get_library(user: User):
    rows = db.fetch_all("""
        SELECT g.game_id, g.title, le.status, le.hours_played, le.added_at
        FROM library_entry le
          JOIN game g ON g.game_id = le.game_id
        WHERE le.user_id = %s
        ORDER BY le.added_at DESC, g.title, g.game_id""", (user["user_id"],))
    return [entry_json(row) for row in rows]


@router.post("/library", status_code=201)
def add_to_library(body: NewEntry, user: User):
    try:
        with db.transaction() as cur:
            lock_user(cur, user["user_id"])
            cur.execute("""
                INSERT INTO library_entry (user_id, game_id, status, hours_played)
                VALUES (%s, %s, %s, %s)""", (user["user_id"], body.game_id, body.status, body.hours_played))
            # Counted after the insert, so that a game already there is reported as that.
            # Raising rolls the insert back.
            limit = MAX_DEMO_LIBRARY if user["is_demo"] else MAX_LIBRARY
            if count_rows(cur, "library_entry", user["user_id"]) > limit:
                raise HTTPException(409, f"The shared demo library is full ({limit:,} games). Remove one to add "
                                         "another, or create your own account." if user["is_demo"] else
                                         f"Your library is full ({limit:,} games). Remove one to add another.")
    except (pymysql.IntegrityError, pymysql.DataError) as err:
        # 1062: already there. 1452: no such game. 1264: an id too large for INT, so also unknown.
        if err.args[0] == 1062:
            raise HTTPException(409, "Game is already in this library")
        if err.args[0] in (1452, 1264):
            raise HTTPException(404, "Game not found")
        raise
    return Response(status_code=201)


# Optimistic check (docs/concurrency/fix.md): the save only applies if the row still has the
# values the page loaded, so a save from a stale page cannot overwrite a change made elsewhere.
# The check and the write are one UPDATE, which runs under the row's exclusive lock.
@router.put("/library/{game_id}", status_code=204)
def update_entry(game_id: int, body: EntryUpdate, user: User):
    with db.cursor() as cur:
        cur.execute("""
            UPDATE library_entry
            SET status = %s, hours_played = %s
            WHERE user_id = %s AND game_id = %s
              AND status = %s AND hours_played = %s""",
            (body.status, body.hours_played, user["user_id"], game_id,
             body.expected_status, body.expected_hours_played))
        if cur.rowcount == 0:
            # Nothing matched: either the game is not in the library, or the row changed.
            cur.execute("SELECT 1 FROM library_entry WHERE user_id = %s AND game_id = %s",
                        (user["user_id"], game_id))
            if cur.fetchone() is None:
                raise HTTPException(404, NOT_IN_LIBRARY)
            raise HTTPException(409, "This entry was changed on another device. "
                                     "Reload to see the latest values.")


@router.delete("/library/{game_id}", status_code=204)
def remove_from_library(game_id: int, user: User):
    with db.cursor() as cur:
        cur.execute("DELETE FROM library_entry WHERE user_id = %s AND game_id = %s",
                    (user["user_id"], game_id))
        if cur.rowcount == 0:
            raise HTTPException(404, NOT_IN_LIBRARY)


# The user's own entry and review for one game

@router.get("/games/{game_id}")
def my_game(game_id: int, user: User):
    require_game(game_id)
    key = (user["user_id"], game_id)
    entry = db.fetch_one("""
        SELECT status, hours_played, added_at FROM library_entry
        WHERE user_id = %s AND game_id = %s""", key)
    review = db.fetch_one("""
        SELECT score, body, created_at FROM review
        WHERE user_id = %s AND game_id = %s""", key)
    if review:
        review["created_at"] = db.iso_utc(review["created_at"])
    return {"entry": entry and entry_json(entry), "review": review}


class Review(BaseModel):
    score: int | None = Field(None, ge=1, le=10)
    body: str | None = None

    @field_validator("body")
    @classmethod
    def tidy_body(cls, value):
        value = check_text(value).strip() if value else None
        if value and len(value) > REVIEW_BODY_MAX:
            raise ValueError(f"Review text must be at most {REVIEW_BODY_MAX} characters")
        return value or None


# A user has at most one review per game, so this writes it or replaces it.
@router.put("/reviews/{game_id}", status_code=204)
def save_review(game_id: int, body: Review, user: User):
    security.refuse_demo(user, "write reviews")
    if body.score is None and body.body is None:
        raise HTTPException(422, "A review needs a score, text, or both")
    require_game(game_id)
    with db.transaction() as cur:
        lock_user(cur, user["user_id"])
        # Replacing a review adds nothing, so it stays possible at the limit.
        cur.execute("SELECT 1 FROM review WHERE user_id = %s AND game_id = %s", (user["user_id"], game_id))
        if cur.fetchone() is None and count_rows(cur, "review", user["user_id"]) >= MAX_REVIEWS:
            raise HTTPException(409, f"You have reached the limit of {MAX_REVIEWS:,} reviews. "
                                     "Delete one to write another.")
        cur.execute("""
            INSERT INTO review (user_id, game_id, score, body, created_at)
            VALUES (%s, %s, %s, %s, NOW()) AS new
            ON DUPLICATE KEY UPDATE score = new.score, body = new.body,
                                    created_at = new.created_at""",
            (user["user_id"], game_id, body.score, body.body))


@router.delete("/reviews/{game_id}", status_code=204)
def delete_review(game_id: int, user: User):
    security.refuse_demo(user, "delete reviews")
    with db.cursor() as cur:
        cur.execute("DELETE FROM review WHERE user_id = %s AND game_id = %s", (user["user_id"], game_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "You have not reviewed this game")
