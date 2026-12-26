"""The public, read-only game catalog."""
import threading
import time
from collections import Counter, OrderedDict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import db, security

router = APIRouter()
# For the lists that cost the most to read, which a script could otherwise ask for endlessly.
THROTTLED = [Depends(security.throttle_public)]

PAGE_SIZE = 50
REVIEW_PAGE_SIZE = 20
# OFFSET reads everything it skips, so very deep pages are refused.
MAX_PAGE = 200
# A platform or genre with fewer games than this is where a search starts.
NARROW = 20_000

RELEASE_COLUMNS = "g.game_id, g.title, gp.platform_id, p.name AS platform, gp.release_date"


def like_escape(text):
    """Makes %, _ and \\ in user input match themselves in a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def page_of(rows, page, size=PAGE_SIZE):
    """rows holds up to size + 1 rows; the extra one only says that a next page exists."""
    return {"results": rows[:size], "has_next": len(rows) > size and page < MAX_PAGE}


# Most widely owned first. MySQL sorts NULL lowest, so games not on Steam come last.
BY_OWNERS = "g.steam_owners_low DESC, g.title, g.game_id"
# Reads games already in that order, so a LIMIT can stop early instead of sorting them all.
IN_OWNER_ORDER = "FORCE INDEX (idx_game_popularity)"
# What may stand before a word inside a title.
WORD_BREAKS = (" ", "-", "(", "[", "/", ":", '"')


def title_tiers(q):
    """(index hint, condition, parameters) for each group of results, best first:
    exact title, then a word starting with q, then q anywhere else. No title is in two.
    Without q there is one group, of every game."""
    if not q:
        return [(IN_OWNER_ORDER, "TRUE", [])]
    escaped = like_escape(q)
    prefix, contains = escaped + "%", "%" + escaped + "%"
    starts = [prefix] + ["%" + mark + prefix for mark in WORD_BREAKS]
    word_start = "(" + " OR ".join(["g.title LIKE %s"] * len(starts)) + ")"
    # The plain "contains" test comes first because it rejects most titles cheaply.
    # LIKE, unlike REGEXP, ignores accents: "pokemon" finds "Pokémon".
    return [("", "g.title = %s AND g.title LIKE %s", [q, prefix]),
            (IN_OWNER_ORDER, f"g.title LIKE %s AND {word_start} AND g.title <> %s", [contains, *starts, q]),
            (IN_OWNER_ORDER, f"g.title LIKE %s AND NOT {word_start}", [contains, *starts])]


@router.get("/platforms")
def list_platforms():
    return db.fetch_all("SELECT platform_id, name FROM platform ORDER BY name")


@router.get("/genres")
def list_genres():
    return db.fetch_all("SELECT genre_id, name FROM genre ORDER BY name")


# Game picker, in the same order as /search. year is the earliest release on any platform,
# to tell apart games with the same title.
@router.get("/games", dependencies=THROTTLED)
def pick_games(q: str = Query(min_length=1, max_length=255), limit: int = Query(10, ge=1, le=50)):
    q = q.strip()
    if not q:
        return []
    games = []
    with db.cursor() as cur:
        for index, condition, params in title_tiers(q):
            cur.execute(f"""
                SELECT g.game_id, g.title,
                       (SELECT YEAR(MIN(gp.release_date)) FROM game_platform gp
                        WHERE gp.game_id = g.game_id) AS year
                FROM game g {index}
                WHERE {condition}
                ORDER BY {BY_OWNERS}
                LIMIT %s""", [*params, limit - len(games)])
            games += cur.fetchall()
            if len(games) >= limit:
                break
    return games


def narrow_filter(cur, platform, genre):
    """"platform" or "genre" if that filter leaves few enough games to start from, else None.
    Reading games in result order is slow when almost all of them are filtered out."""
    sizes = {}
    for name, table, value in (("platform", "game_platform", platform), ("genre", "game_genre", genre)):
        if value is not None:
            cur.execute(f"""SELECT COUNT(*) AS n FROM
                (SELECT 1 FROM {table} WHERE {name}_id = %s LIMIT %s) AS some_games""", (value, NARROW))
            sizes[name] = cur.fetchone()["n"]
    name = min(sizes, key=sizes.get, default=None)
    return name if name and sizes[name] < NARROW else None


def matching_releases(cur, q, platform, genre, limit):
    """The game_id of each of the first `limit` matching releases, in result order."""
    conditions, filter_params = ["gp.game_id = g.game_id"], []
    if platform is not None:
        conditions.append("gp.platform_id = %s")
        filter_params.append(platform)
    if genre is not None:
        # At most one row per game, so the join repeats nothing.
        conditions.append("gg.game_id = g.game_id AND gg.genre_id = %s")
        filter_params.append(genre)
    start = narrow_filter(cur, platform, genre)
    game_ids = []
    for index, condition, params in title_tiers(q):
        # STRAIGHT_JOIN reads the tables in the order written. Starting from game in its
        # index order stops at the limit; starting from a narrow filter sorts its few games.
        # The index hint would make the join read all of game after a narrow filter.
        game = "game g" if start else f"game g {index}"
        releases, genres = "game_platform gp", "game_genre gg"
        tables = {"platform": [releases, game, genres], "genre": [genres, game, releases],
                  None: [game, genres, releases]}[start]
        if genre is None:
            tables.remove(genres)
        cur.execute(f"""
            SELECT STRAIGHT_JOIN g.game_id
            FROM {" JOIN ".join(tables)}
            WHERE {" AND ".join(conditions)} AND {condition}
            ORDER BY {BY_OWNERS}
            LIMIT %s""",
            [*filter_params, *params, limit - len(game_ids)])
        game_ids += [row["game_id"] for row in cur.fetchall()]
        if len(game_ids) >= limit:
            break
    return game_ids


# One row per game and platform. Sorting that whole join takes seconds, so this first
# lists matching games in order, then reads rows only for the games on this page.
@router.get("/search", dependencies=THROTTLED)
def search(q: str = Query("", max_length=255), platform: int | None = None, genre: int | None = None,
           page: int = Query(1, ge=1, le=MAX_PAGE)):
    offset = (page - 1) * PAGE_SIZE
    end = offset + PAGE_SIZE + 1
    with db.cursor() as cur:
        # How many releases each game has, in result order. The last count may be cut short
        # by the limit, which only happens to a game on or after this page.
        releases = Counter(matching_releases(cur, q.strip(), platform, genre, end))
        position, skip, rows_before = {}, 0, 0
        for game_id, count in releases.items():
            if rows_before + count <= offset:
                skip += count
            else:
                position[game_id] = len(position)
            rows_before += count
        if not position:
            return page_of([], page)

        on_platform = "" if platform is None else "AND gp.platform_id = %s"
        cur.execute(f"""
            SELECT {RELEASE_COLUMNS}
            FROM game g
              JOIN game_platform gp ON gp.game_id = g.game_id
              JOIN platform p ON p.platform_id = gp.platform_id
            WHERE g.game_id IN ({", ".join(["%s"] * len(position))}) {on_platform}""",
            [*position, *([] if platform is None else [platform])])
        rows = cur.fetchall()
    # Within a game: earliest release first, unknown dates before known ones.
    rows = sorted(rows, key=lambda r: (position[r["game_id"]], r["release_date"] is not None,
                                       r["release_date"] or date.min, r["platform_id"]))
    return page_of(rows[offset - skip:][:PAGE_SIZE + 1], page)


def upcoming_releases(page, condition="gp.release_date > CURDATE() OR gp.release_date IS NULL", params=()):
    """A Page<Release> by release date, undated last.

    condition is trusted SQL over gp (game_platform) and g (game); values go in params.
    A narrower list, such as one user's, passes its own condition.
    """
    rows = db.fetch_all(f"""
        SELECT {RELEASE_COLUMNS}
        FROM game_platform gp
          JOIN game g ON g.game_id = gp.game_id
          JOIN platform p ON p.platform_id = gp.platform_id
        WHERE {condition}
        ORDER BY gp.release_date IS NULL, gp.release_date, g.title, g.game_id, gp.platform_id
        LIMIT %s OFFSET %s""",
        [*params, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE])
    return page_of(rows, page)


@router.get("/upcoming", dependencies=THROTTLED)
def upcoming(page: int = Query(1, ge=1, le=MAX_PAGE)):
    return upcoming_releases(page)


# Ranking a genre averages every review, so results are kept for a while.
TOP_TTL = 60
TOP_CACHE_SIZE = 256  # the client chooses the key
TOP_WAIT = 10
top_cache = OrderedDict()  # (genre_id, min_ratings): (expires, rows), least recently used first
top_cache_lock = threading.Lock()
# One ranking at a time in each worker: simultaneous ones would take the CPU and the database
# connections that other requests need, often to compute the same thing.
top_compute_lock = threading.Lock()


def cached_top(key):
    with top_cache_lock:
        entry = top_cache.get(key)
        if entry is None or entry[0] <= time.monotonic():
            return None
        top_cache.move_to_end(key)
        return entry[1]


def cache_top(key, rows):
    with top_cache_lock:
        top_cache[key] = (time.monotonic() + TOP_TTL, rows)
        top_cache.move_to_end(key)
        if len(top_cache) > TOP_CACHE_SIZE:
            top_cache.popitem(last=False)


def rank_genre(genre_id, min_ratings):
    # Averaging every game first, straight from the index, is far faster than joining the
    # genre's games to their reviews and grouping by title.
    return db.fetch_all("""
        SELECT g.game_id, g.title, t.average_rating, t.rating_count
        FROM (SELECT game_id, ROUND(AVG(score), 2) AS average_rating, COUNT(score) AS rating_count
              FROM review
              GROUP BY game_id
              HAVING rating_count >= %s) AS t
          JOIN game_genre gg ON gg.game_id = t.game_id AND gg.genre_id = %s
          JOIN game g ON g.game_id = t.game_id
        ORDER BY t.average_rating DESC, t.rating_count DESC, g.title, g.game_id
        LIMIT 10""", (min_ratings, genre_id))


@router.get("/genres/{genre_id}/top", dependencies=THROTTLED)
def top_of_genre(genre_id: int, min_ratings: int = Query(3, ge=1)):
    key = (genre_id, min_ratings)
    rows = cached_top(key)
    if rows is not None:
        return rows
    if db.fetch_one("SELECT 1 FROM genre WHERE genre_id = %s", (genre_id,)) is None:
        return []  # not worth ranking or remembering
    if not top_compute_lock.acquire(timeout=TOP_WAIT):
        raise HTTPException(503, "The server is busy. Please try again shortly.", {"Retry-After": "5"})
    try:
        rows = cached_top(key)  # another request may have just computed it
        if rows is None:
            rows = rank_genre(genre_id, min_ratings)
            cache_top(key, rows)
    finally:
        top_compute_lock.release()
    return rows


@router.get("/games/{game_id}")
def game_detail(game_id: int):
    game = db.fetch_one("SELECT game_id, title, steam_app_id FROM game WHERE game_id = %s", (game_id,))
    if game is None:
        raise HTTPException(404, "Game not found")
    platforms = db.fetch_all("""
        SELECT p.platform_id, p.name, gp.release_date
        FROM game_platform gp JOIN platform p ON p.platform_id = gp.platform_id
        WHERE gp.game_id = %s
        ORDER BY gp.release_date IS NULL, gp.release_date, p.name""", (game_id,))
    genres = db.fetch_all("""
        SELECT ge.genre_id, ge.name
        FROM game_genre gg JOIN genre ge ON ge.genre_id = gg.genre_id
        WHERE gg.game_id = %s
        ORDER BY ge.name""", (game_id,))
    companies = db.fetch_all("""
        SELECT c.name, gc.is_developer, gc.is_publisher
        FROM game_company gc JOIN company c ON c.company_id = gc.company_id
        WHERE gc.game_id = %s
        ORDER BY c.name, c.company_id""", (game_id,))
    ratings = db.fetch_one("""
        SELECT ROUND(AVG(score), 2) AS average_rating, COUNT(score) AS rating_count,
               COUNT(*) AS review_count
        FROM review WHERE game_id = %s""", (game_id,))
    dates = [row["release_date"] for row in platforms if row["release_date"]]
    return {
        **game,
        "year": min(dates).year if dates else None,
        "platforms": platforms,
        "genres": genres,
        "developers": [c["name"] for c in companies if c["is_developer"]],
        "publishers": [c["name"] for c in companies if c["is_publisher"]],
        **ratings,
    }


@router.get("/games/{game_id}/reviews")
def game_reviews(game_id: int, page: int = Query(1, ge=1, le=MAX_PAGE)):
    if db.fetch_one("SELECT 1 FROM game WHERE game_id = %s", (game_id,)) is None:
        raise HTTPException(404, "Game not found")
    rows = db.fetch_all("""
        SELECT r.user_id, u.username, u.is_sample, r.score, r.body, r.created_at
        FROM review r JOIN app_user u ON u.user_id = r.user_id
        WHERE r.game_id = %s
        ORDER BY r.created_at DESC, r.user_id
        LIMIT %s OFFSET %s""",
        (game_id, REVIEW_PAGE_SIZE + 1, (page - 1) * REVIEW_PAGE_SIZE))
    for row in rows:
        row["is_sample"] = bool(row["is_sample"])
        row["created_at"] = db.iso_utc(row["created_at"])
    return page_of(rows, page, REVIEW_PAGE_SIZE)
