"""The /me endpoints: library, reviews, platforms, upcoming releases and account deletion."""
import re

import pytest

from app.main import create_app
from app.routers import me
from conftest import browser
from test_auth import PASSWORD, demo_user, login, query, race, register, whoami

ENTRY = {"status": "playing", "hours_played": 14.4}
TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


@pytest.fixture
def app(settings, catalog):
    return create_app(settings)


@pytest.fixture
def visit(app):
    clients = []

    def new(address="203.0.113.1"):
        clients.append(browser(app, address))
        return clients[-1]

    yield new
    for client in clients:
        client.close()


@pytest.fixture
def alice(visit):
    client = visit()
    assert register(client).status_code == 201
    return client


@pytest.fixture
def bob(visit):
    client = visit()
    assert register(client, "bob").status_code == 201
    return client


@pytest.fixture
def demo(visit, make):
    demo_user(make)
    client = visit()
    assert client.post("/api/auth/demo").status_code == 200
    return client


def add(client, game_id=1, **values):
    return client.post("/api/me/library", json={"game_id": game_id, **ENTRY, **values})


def update(client, game_id=1, expected=ENTRY, **values):
    return client.put(f"/api/me/library/{game_id}", json={
        **ENTRY, **values,
        "expected_status": expected["status"], "expected_hours_played": expected["hours_played"]})


def library(client):
    return client.get("/api/me/library").json()


def review(client, game_id=1, **values):
    return client.put(f"/api/me/reviews/{game_id}", json=values)


PROTECTED = [
    ("DELETE", "/api/me", {"password": PASSWORD}),
    ("GET", "/api/me/platforms", None),
    ("PUT", "/api/me/platforms", {"platform_ids": [1]}),
    ("GET", "/api/me/upcoming", None),
    ("GET", "/api/me/library", None),
    ("POST", "/api/me/library", {"game_id": 1, **ENTRY}),
    ("PUT", "/api/me/library/1", {**ENTRY, "expected_status": "playing", "expected_hours_played": 1}),
    ("DELETE", "/api/me/library/1", None),
    ("GET", "/api/me/games/1", None),
    ("PUT", "/api/me/reviews/1", {"score": 5}),
    ("DELETE", "/api/me/reviews/1", None),
    ("POST", "/api/auth/password", {"current_password": PASSWORD, "new_password": PASSWORD}),
]


@pytest.mark.parametrize("method, path, body", PROTECTED)
def test_needs_a_session(visit, db, method, path, body):
    response = visit().request(method, path, json=body)
    assert (response.status_code, response.json()) == (401, {"detail": "Log in to continue."})


@pytest.mark.parametrize("method, path, body", [p for p in PROTECTED if p[0] != "GET"])
def test_refuses_other_sites(alice, db, method, path, body):
    add(alice)
    review(alice, score=5)
    for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"}):
        assert alice.request(method, path, json=body, headers=headers).status_code == 403
    assert len(library(alice)) == 1 and whoami(alice)


def test_every_me_route_is_in_the_list_above(app):
    routes = {(method, path) for path, methods in app.openapi()["paths"].items() if path.startswith("/api/me")
              for method in (m.upper() for m in methods)}
    listed = {(m, p.removesuffix("/1") + "/{game_id}" if p.endswith("/1") else p) for m, p, _ in PROTECTED}
    assert routes and routes <= listed


def test_accounts_only_see_and_change_their_own_data(alice, bob):
    add(alice)
    review(alice, score=9, body="mine")
    alice.put("/api/me/platforms", json={"platform_ids": [1]})
    assert library(bob) == []
    assert bob.get("/api/me/platforms").json() == {"platform_ids": []}
    assert bob.get("/api/me/games/1").json() == {"entry": None, "review": None}
    assert update(bob).status_code == 404
    assert bob.delete("/api/me/library/1").status_code == 404
    assert bob.delete("/api/me/reviews/1").status_code == 404
    # A user_id in the body is ignored.
    alice_id = whoami(alice)["user_id"]
    assert add(bob, 2, user_id=alice_id).status_code == 201
    review(bob, score=1, user_id=alice_id)
    assert [e["game_id"] for e in library(alice)] == [1]
    assert alice.get("/api/me/games/1").json()["review"]["body"] == "mine"


# Library

def test_add_list_update_remove(alice):
    assert library(alice) == []
    assert add(alice).status_code == 201
    assert alice.post("/api/me/library", json={"game_id": 2, "status": "backlog"}).status_code == 201
    entries = {e["game_id"]: e for e in library(alice)}
    assert TIMESTAMP.fullmatch(entries[1].pop("added_at"))
    assert entries[1] == {"game_id": 1, "title": "Alpha Quest", **ENTRY}
    assert entries[2]["hours_played"] == 0
    assert update(alice, status="completed", hours_played=16.4).status_code == 204
    mine = alice.get("/api/me/games/1").json()["entry"]
    assert (mine["status"], mine["hours_played"]) == ("completed", 16.4)
    assert alice.delete("/api/me/library/1").status_code == 204
    assert [e["game_id"] for e in library(alice)] == [2]
    assert alice.delete("/api/me/library/1").status_code == 404


def test_newest_first(alice, db):
    add(alice, 1)
    add(alice, 2)
    query(db, "UPDATE library_entry SET added_at = '2020-01-01 10:00:00' WHERE game_id = 2")
    assert [e["game_id"] for e in library(alice)] == [1, 2]
    assert library(alice)[1]["added_at"] == "2020-01-01T10:00:00Z"


@pytest.mark.parametrize("game_id", [999, 99999999999, -1])
def test_unknown_game(alice, game_id):
    assert add(alice, game_id).status_code == 404
    assert update(alice, game_id).status_code == 404
    assert alice.delete(f"/api/me/library/{game_id}").status_code == 404
    assert alice.get(f"/api/me/games/{game_id}").status_code == 404
    assert review(alice, game_id, score=5).status_code == 404
    assert alice.delete(f"/api/me/reviews/{game_id}").status_code == 404


def test_already_in_library(alice):
    add(alice)
    response = add(alice)
    assert (response.status_code, response.json()) == (409, {"detail": "Game is already in this library"})


@pytest.mark.parametrize("hours", [-0.1, 1000000, 14.45, 0.01, "NaN", "Infinity", "-inf", None, "lots"])
def test_bad_hours(alice, hours):
    assert add(alice, hours_played=hours).status_code == 422
    add(alice, 2)
    assert update(alice, 2, hours_played=hours).status_code == 422
    assert update(alice, 2, expected={**ENTRY, "hours_played": hours}).status_code == 422


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_non_numbers_in_raw_json(alice, literal):
    body = f'{{"game_id": 1, "status": "playing", "hours_played": {literal}}}'.encode()
    response = alice.post("/api/me/library", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and list(response.json()["fields"]) == ["hours_played"]


def test_bad_status(alice):
    assert add(alice, status="abandoned").status_code == 422


@pytest.mark.parametrize("hours", [0, 0.1, 0.3, 14.4, 1234.7, 99999.9, 999999.9])
def test_expected_hours_compare_exactly(alice, hours):
    assert add(alice, hours_played=hours).status_code == 201
    assert library(alice)[0]["hours_played"] == hours
    loaded = {**ENTRY, "hours_played": hours}
    # Saving the same values again is a success, not a missing row.
    assert update(alice, expected=loaded, hours_played=hours).status_code == 204
    assert update(alice, expected=loaded, hours_played=1).status_code == 204


def test_stale_save_is_refused(alice, visit):
    add(alice)
    phone = visit()
    login(phone)
    assert update(alice, hours_played=16.4).status_code == 204
    stale = update(phone, hours_played=17.4)
    assert stale.status_code == 409 and "changed on another device" in stale.json()["detail"]
    assert update(phone, status="completed", expected={"status": "backlog", "hours_played": 16.4}).status_code == 409
    assert library(alice)[0]["hours_played"] == 16.4


def test_two_updates_race_for_one_entry(alice, visit):
    add(alice)
    phone = visit()
    login(phone)
    hours = 14.4
    for number in range(5):
        loaded = {**ENTRY, "hours_played": hours}
        results = race(lambda: update(alice, expected=loaded, hours_played=number + 100),
                       lambda: update(phone, expected=loaded, hours_played=number + 200))
        assert sorted(r.status_code for r in results) == [204, 409]
        winner = number + (100 if results[0].status_code == 204 else 200)
        hours = library(alice)[0]["hours_played"]
        assert hours == winner


def test_two_adds_race(alice, visit):
    phone = visit()
    login(phone)
    results = race(lambda: add(alice), lambda: add(phone))
    assert sorted(r.status_code for r in results) == [201, 409]


# Reviews

def test_write_edit_and_delete_a_review(alice, db):
    assert review(alice, score=8, body="  Great.  ").status_code == 204
    mine = alice.get("/api/me/games/1").json()["review"]
    assert TIMESTAMP.fullmatch(mine.pop("created_at"))
    assert mine == {"score": 8, "body": "Great."}
    assert review(alice, body="Only words").status_code == 204
    assert alice.get("/api/me/games/1").json()["review"]["score"] is None
    assert review(alice, score=3, body="   ").status_code == 204
    assert alice.get("/api/me/games/1").json()["review"]["body"] is None
    public = alice.get("/api/games/1/reviews").json()["results"]
    assert [(r["username"], r["score"], r["is_sample"]) for r in public] == [("alice", 3, False)]
    assert alice.delete("/api/me/reviews/1").status_code == 204
    assert alice.get("/api/me/games/1").json()["review"] is None
    assert alice.delete("/api/me/reviews/1").status_code == 404


@pytest.mark.parametrize("values", [
    {}, {"body": "  "}, {"score": 0}, {"score": 11}, {"score": 7.5}, {"body": "x" * 2001},
])
def test_bad_reviews(alice, values):
    response = review(alice, **values)
    assert response.status_code == 422 and response.json()["detail"]
    assert alice.get("/api/me/games/1").json()["review"] is None


def test_longest_review(alice):
    assert review(alice, body="é" * 2000).status_code == 204


# Platforms and upcoming releases

def test_set_platforms(alice):
    put = lambda ids: alice.put("/api/me/platforms", json={"platform_ids": ids})
    assert put([2, 1, 2]).json() == {"platform_ids": [1, 2]}
    assert alice.get("/api/me/platforms").json() == {"platform_ids": [1, 2]}
    refused = put([1, 7, 9])
    assert (refused.status_code, refused.json()) == (422, {"detail": "Unknown platform id: 7, 9"})
    assert alice.get("/api/me/platforms").json() == {"platform_ids": [1, 2]}  # unchanged
    assert put([99999999999]).status_code == 422
    assert put([]).json() == {"platform_ids": []}
    assert alice.get("/api/me/platforms").json() == {"platform_ids": []}


def test_platform_replacements_race(alice, visit, catalog):
    phone = visit()
    login(phone)
    for _ in range(5):
        results = race(lambda: alice.put("/api/me/platforms", json={"platform_ids": [1]}),
                       lambda: phone.put("/api/me/platforms", json={"platform_ids": [1, 2]}))
        assert [r.status_code for r in results] == [200, 200]
        assert alice.get("/api/me/platforms").json()["platform_ids"] in ([1], [1, 2])


def test_my_upcoming(alice):
    upcoming = lambda: [(r["game_id"], r["platform_id"])
                        for r in alice.get("/api/me/upcoming").json()["results"]]
    assert upcoming() == []  # no platforms yet
    alice.put("/api/me/platforms", json={"platform_ids": [2]})
    assert upcoming() == [(2, 2)]
    alice.put("/api/me/platforms", json={"platform_ids": [1, 2]})
    assert upcoming() == [(4, 1), (2, 2)]  # by date; released and undated games are left out
    add(alice, 4)
    assert upcoming() == [(2, 2)]
    assert alice.get("/api/me/upcoming", params={"page": 2}).json() == {"results": [], "has_next": False}
    assert alice.get("/api/me/upcoming", params={"page": 201}).status_code == 422


# The demo account

def test_demo_can_edit_library_and_platforms(demo):
    assert add(demo).status_code == 201
    assert update(demo, hours_played=15).status_code == 204
    assert demo.delete("/api/me/library/1").status_code == 204
    assert demo.put("/api/me/platforms", json={"platform_ids": [1]}).status_code == 200


@pytest.mark.parametrize("method, path, body", [
    ("PUT", "/api/me/reviews/1", {"score": 5}),
    ("DELETE", "/api/me/reviews/1", None),
    ("POST", "/api/auth/password", {"current_password": PASSWORD, "new_password": PASSWORD}),
    ("DELETE", "/api/me", {"password": PASSWORD}),
])
def test_demo_cannot(demo, db, method, path, body):
    response = demo.request(method, path, json=body)
    assert response.status_code == 403 and "demo account" in response.json()["detail"]
    assert whoami(demo)["username"] == "demo"


# Deleting the account

def test_delete_account(alice, bob, visit, db):
    add(alice)
    review(alice, score=8)
    alice.put("/api/me/platforms", json={"platform_ids": [1]})
    add(bob)
    phone = visit()
    login(phone)
    wrong = alice.request("DELETE", "/api/me", json={"password": "not the password"})
    assert (wrong.status_code, wrong.json()) == (
        422, {"detail": "Wrong password", "fields": {"password": "Wrong password"}})
    assert whoami(alice)
    response = alice.request("DELETE", "/api/me", json={"password": PASSWORD})
    assert response.status_code == 204 and "set-cookie" in response.headers
    assert whoami(alice) is None and whoami(phone) is None and login(visit()).status_code == 401
    for table in ("app_user", "library_entry", "user_session"):
        assert len(query(db, f"SELECT * FROM {table}")) == 1  # bob's
    assert query(db, "SELECT * FROM review") == () and query(db, "SELECT * FROM user_platform") == ()


def test_account_deletion_password_checks_are_limited(alice):
    statuses = [alice.request("DELETE", "/api/me", json={"password": "not the password"}).status_code
                for _ in range(6)]
    assert statuses == [422] * 5 + [429]
    assert alice.request("DELETE", "/api/me", json={"password": PASSWORD}).status_code == 429


# Limits on how much one account can hold

def many_games(db, count):
    """Adds games 100, 101, ... and returns their ids."""
    ids = list(range(100, 100 + count))
    with db.cursor() as cur:
        cur.executemany("INSERT INTO game (game_id, title) VALUES (%s, %s)", [(i, f"Game {i}") for i in ids])
    return ids


def fill(db, table, user_id, game_ids):
    column, value = ("status", "backlog") if table == "library_entry" else ("score", 5)
    extra, now = (", created_at", ", NOW()") if table == "review" else ("", "")
    with db.cursor() as cur:
        cur.executemany(f"INSERT INTO {table} (user_id, game_id, {column}{extra}) VALUES (%s, %s, %s{now})",
                        [(user_id, game_id, value) for game_id in game_ids])


def rows_of(db, table):
    return query(db, f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]


def test_the_library_holds_5000_games(alice, db):
    games = many_games(db, 5001)
    fill(db, "library_entry", whoami(alice)["user_id"], games[:4999])
    assert add(alice, games[4999]).status_code == 201
    full = add(alice, games[5000])
    assert (full.status_code, full.json()) == (
        409, {"detail": "Your library is full (5,000 games). Remove one to add another."})
    assert rows_of(db, "library_entry") == 5000
    # Full does not hide the other answers, or stop changes to what is there.
    assert add(alice, games[0]).json()["detail"] == "Game is already in this library"
    assert add(alice, 999999).status_code == 404
    assert update(alice, games[4999], status="completed").status_code == 204
    assert alice.delete(f"/api/me/library/{games[0]}").status_code == 204
    assert add(alice, games[5000]).status_code == 201


def test_the_demo_library_holds_200_games(demo, db):
    games = many_games(db, 201)
    fill(db, "library_entry", whoami(demo)["user_id"], games[:199])
    assert add(demo, games[199]).status_code == 201
    full = add(demo, games[200])
    assert full.status_code == 409 and "demo library is full (200 games)" in full.json()["detail"]
    assert rows_of(db, "library_entry") == 200


@pytest.mark.parametrize("account", ["alice", "demo"])
def test_simultaneous_adds_cannot_pass_the_limit(request, account, db, monkeypatch):
    client = request.getfixturevalue(account)
    monkeypatch.setattr(me, "MAX_LIBRARY", 4)
    monkeypatch.setattr(me, "MAX_DEMO_LIBRARY", 4)
    for round_number in range(3):
        query(db, "DELETE FROM library_entry")
        games = many_games(db, 12) if round_number == 0 else games
        results = race(*[lambda g=g: add(client, g) for g in games])
        assert sorted(r.status_code for r in results) == [201] * 4 + [409] * 8
        assert rows_of(db, "library_entry") == 4


def test_an_account_holds_5000_reviews(alice, db):
    games = many_games(db, 5001)
    fill(db, "review", whoami(alice)["user_id"], games[:4999])
    assert review(alice, games[4999], score=5).status_code == 204
    full = review(alice, games[5000], score=5)
    assert (full.status_code, full.json()) == (
        409, {"detail": "You have reached the limit of 5,000 reviews. Delete one to write another."})
    assert rows_of(db, "review") == 5000
    # Replacing one is not another one.
    assert review(alice, games[0], score=9, body="changed").status_code == 204
    assert alice.delete(f"/api/me/reviews/{games[0]}").status_code == 204
    assert review(alice, games[5000], score=5).status_code == 204


def test_simultaneous_reviews_cannot_pass_the_limit(alice, db, monkeypatch):
    monkeypatch.setattr(me, "MAX_REVIEWS", 4)
    games = many_games(db, 12)
    for _ in range(3):
        query(db, "DELETE FROM review")
        results = race(*[lambda g=g: review(alice, g, score=5) for g in games])
        assert sorted(r.status_code for r in results) == [204] * 4 + [409] * 8
        assert rows_of(db, "review") == 4
