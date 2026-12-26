from datetime import date

from app.routers.catalog import MAX_PAGE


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


def test_search_ranks_exact_then_prefix_then_contains(client, make):
    pc = make.platform("PC")
    for title in ["A Night in Doom", "Doom II", "Doom", "Doom 64", "Zed Doom", "Other"]:
        make.game(title, {pc: None})
    assert titles(client.get("/api/search", params={"q": " doom "})) == [
        "Doom", "Doom 64", "Doom II", "A Night in Doom", "Zed Doom"]


def test_picker_ranks_by_match_then_popularity(client, make):
    pc = make.platform("PC")
    make.game("Portal Stories", {pc: date(2015, 1, 1)})
    make.game("Portal Knights", {pc: date(2017, 1, 1)}, steam_owners_low=500, steam_owners_high=600)
    make.game("Portal", {pc: date(2007, 10, 9)})
    make.game("Mind Portal", steam_owners_low=900, steam_owners_high=999)
    games = client.get("/api/games", params={"q": "portal"}).json()
    assert [g["title"] for g in games] == ["Portal", "Portal Knights", "Portal Stories", "Mind Portal"]
    assert [g["year"] for g in games] == [2007, 2017, 2015, None]
    assert len(client.get("/api/games", params={"q": "portal", "limit": 2}).json()) == 2
    assert client.get("/api/games", params={"q": "  "}).json() == []
    assert client.get("/api/games").status_code == 422
    assert client.get("/api/games", params={"q": "a", "limit": 51}).status_code == 422


def test_search_pages_have_no_gaps_or_duplicates(client, make):
    pc, mac, switch = make.platform("PC"), make.platform("Mac"), make.platform("Switch")
    expected = set()
    # Many identical titles and a varying number of releases, so pages split games.
    for i in range(70):
        platforms = dict(list({pc: date(2000, 1, 1), mac: None, switch: date(2000, 1, 1)}.items())[:1 + i % 3])
        game_id = make.game(["Same", "Same Again", "The Same"][i % 3 if i > 40 else 0], platforms)
        expected |= {(game_id, p) for p in platforms}
    make.game("Same without any release")

    for params in ({}, {"q": "same"}):
        rows = all_pages(client, "/api/search", **params)
        keys = [(r["game_id"], r["platform_id"]) for r in rows]
        assert len(keys) == len(set(keys)) == len(expected) > 100
        assert set(keys) == expected
        assert client.get("/api/search", params={**params, "page": 2}).json()["results"] == rows[50:100]
    rank = {"Same": 0, "Same Again": 1, "The Same": 2}
    assert [rank[r["title"]] for r in rows] == sorted(rank[r["title"]] for r in rows)

    only_mac = all_pages(client, "/api/search", platform=mac)
    assert {(r["game_id"], r["platform_id"]) for r in only_mac} == {k for k in expected if k[1] == mac}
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


def test_search_filters(client, catalog):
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
