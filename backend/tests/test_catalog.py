from datetime import date

import pytest

from app import security
from app.routers import catalog as catalog_router
from app.routers.catalog import MAX_PAGE
from conftest import browser
from test_auth import race


def titles(response):
    assert response.status_code == 200, response.text
    body = response.json()
    return [row["title"] for row in (body["results"] if isinstance(body, dict) else body)]


def all_pages(client, path, **params):
    rows, page = [], 1
    while True:
        body = client.get(path, params={**params, "page": page}).json()
        rows += body["results"]
        if not body["has_next"]:
            return rows
        page += 1


def test_platforms_and_genres(client, catalog):
    assert client.get("/api/platforms").json() == [
        {"platform_id": 1, "name": "PC"}, {"platform_id": 2, "name": "Switch"}]
    assert [g["name"] for g in client.get("/api/genres").json()] == ["Puzzle", "RPG"]


def test_search_release_shape(client, catalog):
    body = client.get("/api/search", params={"q": "alpha"}).json()
    assert body == {"has_next": False, "results": [
        {"game_id": 1, "title": "Alpha Quest", "platform_id": 1, "platform": "PC", "release_date": "2001-05-01"},
        {"game_id": 1, "title": "Alpha Quest", "platform_id": 2, "platform": "Switch", "release_date": "2018-03-02"}]}


def owned(count):
    return {} if count is None else {"steam_owners_low": count, "steam_owners_high": count}


def test_search_without_text_lists_the_most_owned_first(client, make):
    pc = make.platform("PC")
    # Ties go by title, then game_id. Games without an owner count come last, even behind 0.
    for game_id, title, owners in [(1, "_____", None), (2, "Alpha", None), (3, "Nobody", 0), (4, "Zulu", 500),
                                   (5, "Mike", 500), (6, "Hit", 9000), (8, "Twin", 500), (7, "Twin", 500)]:
        make.game(title, {pc: None}, game_id=game_id, **owned(owners))
    rows = client.get("/api/search").json()["results"]
    assert [r["game_id"] for r in rows] == [6, 5, 7, 8, 4, 3, 1, 2]


def test_search_ranks_exact_then_word_start_then_contains(client, make):
    pc = make.platform("PC")
    for title, owners in [("Doom", None), ("Doom II", None), ("Doom 64", 5), ("A Night in Doom", 50),
                          ("Zed (Doom)", None), ("Anti-Doom", 7), ("Vroomdoom", 9999), ("Superdoom", None),
                          ("Other", 10000)]:
        make.game(title, {pc: None}, **owned(owners))
    expected = ["Doom",
                "A Night in Doom", "Anti-Doom", "Doom 64", "Doom II", "Zed (Doom)",
                "Vroomdoom", "Superdoom"]
    assert titles(client.get("/api/search", params={"q": " doom "})) == expected
    assert titles(client.get("/api/games", params={"q": " doom "})) == expected
    assert titles(client.get("/api/games", params={"q": "doom", "limit": 3})) == expected[:3]


def test_search_ignores_accents_in_every_group(client, make):
    pc = make.platform("PC")
    for title in ["Pokémon", "Pokémon Red", "Hey You, Pokémon!", "Superpokémon"]:
        make.game(title, {pc: None})
    for path in ("/api/search", "/api/games"):
        assert titles(client.get(path, params={"q": "pokemon"})) == [
            "Pokémon", "Hey You, Pokémon!", "Pokémon Red", "Superpokémon"]


def test_picker_orders_like_search(client, make):
    pc = make.platform("PC")
    make.game("Portal Stories", {pc: date(2015, 1, 1)})
    make.game("Portal Knights", {pc: date(2017, 1, 1)}, **owned(500))
    make.game("Portal", {pc: date(2007, 10, 9)})
    make.game("Mind Portal", **owned(900))
    games = client.get("/api/games", params={"q": "portal"}).json()
    assert [g["title"] for g in games] == ["Portal", "Mind Portal", "Portal Knights", "Portal Stories"]
    assert [g["year"] for g in games] == [2007, None, 2017, 2015]
    assert len(client.get("/api/games", params={"q": "portal", "limit": 2}).json()) == 2
    assert client.get("/api/games", params={"q": "  "}).json() == []
    assert client.get("/api/games").status_code == 422
    assert client.get("/api/games", params={"q": "a", "limit": 51}).status_code == 422


# A search starts from the platform or genre when it matches few games, and otherwise reads
# games in result order. NARROW = 0 forces the second way on the small test data.
@pytest.fixture(params=[catalog_router.NARROW, 0], ids=["from-filter", "in-owner-order"])
def narrow(request, monkeypatch):
    monkeypatch.setattr(catalog_router, "NARROW", request.param)


def test_search_pages_have_no_gaps_or_duplicates(client, make, narrow):
    pc, mac, switch = make.platform("PC"), make.platform("Mac"), make.platform("Switch")
    genre = make.genre("Any")
    games = {}  # game_id: (group when searching "same", owners, title, releases)
    # Many identical titles and owner counts and a varying number of releases, so pages
    # split games and both kinds of tie cross page boundaries.
    for i in range(90):
        group = i % 3 if i > 20 else 0
        title = ["Same", "The Same", "Notsame"][group]
        owners = [None, 100, 100, 200, 300][i % 5]
        platforms = dict(list({pc: date(2000, 1, 1), mac: None, switch: date(2000, 1, 1)}.items())[:1 + i % 3])
        game_id = make.game(title, platforms, [genre], **owned(owners))
        games[game_id] = (group, owners, title, set(platforms))
    make.game("Same without any release", genres=[genre], **owned(999))

    def keys_of(rows):
        return [(r["game_id"], r["platform_id"]) for r in rows]

    def expected(wanted, by_group):
        order = sorted(games, key=lambda i: (games[i][0] if by_group else 0, games[i][1] is None,
                                             -(games[i][1] or 0), games[i][2], i))
        return [i for i in order if games[i][3] & wanted]

    for params, wanted in [({}, {pc, mac, switch}), ({"q": "same"}, {pc, mac, switch}),
                           ({"q": "same", "genre": genre}, {pc, mac, switch}),
                           ({"platform": mac}, {mac}), ({"q": "same", "platform": mac, "genre": genre}, {mac})]:
        rows = all_pages(client, "/api/search", **params)
        keys = keys_of(rows)
        assert len(keys) == len(set(keys))
        assert set(keys) == {(i, p) for i, game in games.items() for p in game[3] & wanted}
        assert list(dict.fromkeys(i for i, _ in keys)) == expected(wanted, "q" in params)
        if len(rows) > 50:
            assert client.get("/api/search", params={**params, "page": 2}).json()["results"] == rows[50:100]
    assert client.get("/api/search", params={"page": 9}).json() == {"results": [], "has_next": False}


def test_page_is_bounded(client):
    for path in ("/api/search", "/api/upcoming", "/api/games/1/reviews"):
        for page in (0, MAX_PAGE + 1, 10**30):
            assert client.get(path, params={"page": page}).status_code == 422


def test_like_wildcards_are_literal(client, make):
    pc = make.platform("PC")
    for title in ["100% Orange", "100 Oranges", "snake_case", "snakeXcase", "back\\slash", "backslash"]:
        make.game(title, {pc: None})
    for path in ("/api/search", "/api/games"):
        assert titles(client.get(path, params={"q": "0%"})) == ["100% Orange"]
        assert titles(client.get(path, params={"q": "e_c"})) == ["snake_case"]
        assert titles(client.get(path, params={"q": "k\\s"})) == ["back\\slash"]
        assert titles(client.get(path, params={"q": "%"})) == ["100% Orange"]
    assert titles(client.get("/api/search", params={"q": "' OR 1=1 --"})) == []


def test_search_filters(client, catalog, narrow):
    def found(**params):
        return [(r["title"], r["platform"]) for r in client.get("/api/search", params=params).json()["results"]]

    assert found(platform=2) == [("Alpha Quest", "Switch"), ("Beta Blocks", "Switch")]
    assert found(genre=2) == [("Beta Blocks", "Switch"), ("Gamma Saga", "PC")]
    assert found(genre=1, platform=1) == [("Alpha Quest", "PC"), ("Gamma Saga", "PC")]
    assert found(q="a", genre=2, platform=1) == [("Gamma Saga", "PC")]
    assert found(platform=99) == []


def test_upcoming_is_future_only_with_undated_last(client, catalog):
    rows = client.get("/api/upcoming").json()["results"]
    assert [(r["title"], r["release_date"]) for r in rows] == [
        ("Delta", "2998-06-01"), ("Beta Blocks", "2999-01-01"), ("Gamma Saga", None)]


def test_upcoming_pages(client, make):
    pc = make.platform("PC")
    for i in range(60):
        make.game("Twin", {pc: None if i % 2 else date(2999, 1, 1)})
    rows = all_pages(client, "/api/upcoming")
    assert len(rows) == len({r["game_id"] for r in rows}) == 60
    assert [r["release_date"] is None for r in rows] == [False] * 30 + [True] * 30


def test_top_of_genre_needs_enough_ratings(client, catalog, make):
    users = [make.user() for _ in range(4)]
    for user, score in zip(users[:3], (8, 8, 9)):
        make.review(user, 1, score)
    make.review(users[0], 3, 10)
    make.review(users[1], 3, 10)
    make.review(users[2], 3, body="no score, so not a rating")

    assert client.get("/api/genres/1/top").json() == [
        {"game_id": 1, "title": "Alpha Quest", "average_rating": 8.33, "rating_count": 3}]
    assert titles(client.get("/api/genres/1/top", params={"min_ratings": 2})) == ["Gamma Saga", "Alpha Quest"]
    assert client.get("/api/genres/2/top").json() == []
    assert client.get("/api/genres/99/top").json() == []
    assert client.get("/api/genres/1/top", params={"min_ratings": 0}).status_code == 422


def test_game_detail(client, catalog, make):
    make.company(1, "Studio", developer=True)
    make.company(1, "Both", developer=True, publisher=True)
    make.review(make.user(), 1, 7)
    make.review(make.user(), 1, body="Good")

    assert client.get("/api/games/1").json() == {
        "game_id": 1, "title": "Alpha Quest", "year": 2001, "steam_app_id": 10,
        "platforms": [{"platform_id": 1, "name": "PC", "release_date": "2001-05-01"},
                      {"platform_id": 2, "name": "Switch", "release_date": "2018-03-02"}],
        "genres": [{"genre_id": 1, "name": "RPG"}],
        "developers": ["Both", "Studio"], "publishers": ["Both"],
        "average_rating": 7.0, "rating_count": 1, "review_count": 2}

    empty = client.get("/api/games/3").json()
    assert (empty["year"], empty["average_rating"], empty["rating_count"], empty["developers"]) == (None, None, 0, [])


def test_reviews_newest_first_and_paged(client, catalog, make):
    make.review(make.user("sample", is_sample=True), 1, 5, created_at="2020-01-01 00:00:00")
    for i in range(21):
        make.review(make.user(f"u{i:02}"), 1, body="hi", created_at="2024-02-03 04:05:06")

    first = client.get("/api/games/1/reviews").json()
    second = client.get("/api/games/1/reviews", params={"page": 2}).json()
    assert (len(first["results"]), first["has_next"], len(second["results"]), second["has_next"]) == (20, True, 2, False)
    names = [r["username"] for r in first["results"] + second["results"]]
    assert names == [f"u{i:02}" for i in range(21)] + ["sample"]
    assert second["results"][-1] == {
        "user_id": second["results"][-1]["user_id"], "username": "sample", "is_sample": True,
        "score": 5, "body": None, "created_at": "2020-01-01T00:00:00Z"}
    assert first["results"][0]["is_sample"] is False


def test_unknown_game_is_404(client, catalog):
    for path in ("/api/games/999", "/api/games/999/reviews", f"/api/games/{10**20}"):
        response = client.get(path)
        assert (response.status_code, response.json()) == (404, {"detail": "Game not found"})


# Keeping top-rated results, and throttling the costly lists

@pytest.fixture
def ranked(monkeypatch):
    """The arguments of each ranking actually computed."""
    calls = []
    original = catalog_router.rank_genre
    monkeypatch.setattr(catalog_router, "rank_genre", lambda *args: calls.append(args) or original(*args))
    return calls


def test_top_rated_is_kept_for_a_minute(client, catalog, make, ranked, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(catalog_router.time, "monotonic", lambda: now[0])
    make.review(make.user(), 1, 8)
    top = lambda: client.get("/api/genres/1/top", params={"min_ratings": 1}).json()
    first = top()
    make.review(make.user(), 1, 2)
    now[0] += 59
    assert top() == first and ranked == [(1, 1)]
    now[0] += 2
    assert top()[0]["rating_count"] == 2 and len(ranked) == 2


def test_top_rated_cache_is_bounded(client, catalog, ranked, monkeypatch):
    monkeypatch.setattr(catalog_router, "TOP_CACHE_SIZE", 3)
    for min_ratings in (1, 2, 3, 4, 5):
        assert client.get("/api/genres/1/top", params={"min_ratings": min_ratings}).status_code == 200
    assert list(catalog_router.top_cache) == [(1, 3), (1, 4), (1, 5)]
    # Unknown genres are neither ranked nor remembered.
    for genre_id in (99, 10**30):
        assert client.get(f"/api/genres/{genre_id}/top").json() == []
    assert len(catalog_router.top_cache) == 3 and len(ranked) == 5


def test_simultaneous_requests_rank_a_genre_once(client, catalog, ranked):
    results = race(*[lambda: client.get("/api/genres/1/top") for _ in range(8)])
    assert [r.status_code for r in results] == [200] * 8
    assert len(ranked) == 1


COSTLY = ["/api/search", "/api/games?q=a", "/api/upcoming", "/api/genres/1/top"]


def test_costly_lists_are_throttled_per_address(client, catalog, monkeypatch):
    monkeypatch.setattr(security.public_throttle, "clock", lambda: 1000.0)  # no refill meanwhile
    statuses = [client.get(COSTLY[n % 4]).status_code for n in range(120)]
    assert statuses == [200] * 120
    for path in COSTLY:
        refused = client.get(path)
        assert refused.status_code == 429
        assert refused.headers["retry-after"] == "1"
        assert refused.json() == {"detail": "Too many requests. Try again in 1 second."}
    for path in ("/api/games/1", "/api/games/1/reviews", "/api/platforms", "/api/genres"):
        assert client.get(path).status_code == 200
    with browser(client.app, "198.51.100.8") as other:
        assert other.get("/api/search").status_code == 200
