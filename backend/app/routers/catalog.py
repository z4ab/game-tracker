"""The public, read-only game catalog."""
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from .. import db

router = APIRouter()

PAGE_SIZE = 50
REVIEW_PAGE_SIZE = 20
# OFFSET reads everything it skips, so very deep pages are refused.
MAX_PAGE = 200

RELEASE_COLUMNS = "g.game_id, g.title, gp.platform_id, p.name AS platform, gp.release_date"


def like_escape(text):
    """Makes %, _ and \\ in user input match themselves in a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def page_of(rows, page, size=PAGE_SIZE):
    """rows holds up to size + 1 rows; the extra one only says that a next page exists."""
    return {"results": rows[:size], "has_next": len(rows) > size and page < MAX_PAGE}


def title_tiers(q):
    """(condition, parameters) pairs that split the titles containing q into
    exact matches, then titles starting with q, then the rest. No title is in two."""
    escaped = like_escape(q)
    prefix, contains = escaped + "%", "%" + escaped + "%"
    return [("g.title = %s AND g.title LIKE %s", [q, prefix]),
            ("g.title LIKE %s AND g.title <> %s", [prefix, q]),
            ("g.title LIKE %s AND g.title NOT LIKE %s", [contains, prefix])]


@router.get("/platforms")
def list_platforms():
    return db.fetch_all("SELECT platform_id, name FROM platform ORDER BY name")


@router.get("/genres")
def list_genres():
    return db.fetch_all("SELECT genre_id, name FROM genre ORDER BY name")


# Game picker: exact title, then prefix, then contains. Within each, better known games
# (more Steam owners) come first. year is the earliest release on any platform, to tell
# apart games with the same title.
@router.get("/games")
def pick_games(q: str = Query(min_length=1, max_length=255), limit: int = Query(10, ge=1, le=50)):
    q = q.strip()
    if not q:
        return []
    escaped = like_escape(q)
    return db.fetch_all("""
        SELECT m.game_id, m.title,
               (SELECT YEAR(MIN(gp.release_date)) FROM game_platform gp
                WHERE gp.game_id = m.game_id) AS year
        FROM (SELECT g.game_id, g.title, g.steam_owners_low,
                     CASE WHEN g.title = %s THEN 0 WHEN g.title LIKE %s THEN 1 ELSE 2 END AS match_rank
              FROM game g
              WHERE g.title LIKE %s
              ORDER BY match_rank, g.steam_owners_low DESC, g.title, g.game_id
              LIMIT %s) AS m
        ORDER BY m.match_rank, m.steam_owners_low DESC, m.title, m.game_id""",
        (q, escaped + "%", "%" + escaped + "%", limit))


def matching_games(cur, q, platform, genre, limit):
    """The first `limit` matching games in result order, each with its number of releases."""
    on_platform = "" if platform is None else "AND gp.platform_id = %s"
    platform_params = [] if platform is None else [platform]
    genre_condition = "" if genre is None else """
        AND EXISTS (SELECT 1 FROM game_genre gg WHERE gg.game_id = g.game_id AND gg.genre_id = %s)"""
    genre_params = [] if genre is None else [genre]
    games = []
    for condition, params in title_tiers(q) if q else [("TRUE", [])]:
        # Each tier reads the title index in order and stops as soon as it has enough.
        cur.execute(f"""
            SELECT g.game_id,
                   (SELECT COUNT(*) FROM game_platform gp
                    WHERE gp.game_id = g.game_id {on_platform}) AS releases
            FROM game g
            WHERE {condition}
              AND EXISTS (SELECT 1 FROM game_platform gp WHERE gp.game_id = g.game_id {on_platform})
              {genre_condition}
            ORDER BY g.title, g.game_id
            LIMIT %s""",
            platform_params + params + platform_params + genre_params + [limit - len(games)])
        games += cur.fetchall()
        if len(games) >= limit:
            break
    return games


# One row per game and platform. Sorting that whole join by title takes seconds, so this
# first lists matching games in order, then reads rows only for the games on this page.
@router.get("/search")
def search(q: str = Query("", max_length=255), platform: int | None = None, genre: int | None = None,
           page: int = Query(1, ge=1, le=MAX_PAGE)):
    offset = (page - 1) * PAGE_SIZE
    end = offset + PAGE_SIZE + 1
    with db.cursor() as cur:
        # Every game gives at least one row, so `end` games always cover the first `end` rows.
        games = matching_games(cur, q.strip(), platform, genre, end)
        position, skip, rows_before = {}, 0, 0
        for game in games:
            if rows_before >= end:
                break
            if rows_before + game["releases"] <= offset:
                skip += game["releases"]
            else:
                position[game["game_id"]] = len(position)
            rows_before += game["releases"]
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


@router.get("/upcoming")
def upcoming(page: int = Query(1, ge=1, le=MAX_PAGE)):
    return upcoming_releases(page)


@router.get("/genres/{genre_id}/top")
def top_of_genre(genre_id: int, min_ratings: int = Query(3, ge=1)):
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
