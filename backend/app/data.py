"""Loads the production CSVs, keeps the demo account and removes the sample data.

The whole load is one transaction. If the loader is killed at any point the server
rolls it back, so "the game table is empty" always means "not loaded yet" and there
is never a half-loaded state to clean up, which could endanger real accounts.
"""
import csv
import hashlib
import itertools
import logging
import time
from contextlib import contextmanager
from pathlib import Path

import pymysql

from . import db

log = logging.getLogger(__name__)

# (table, columns), parents before the tables that reference them.
GAME_TABLES = [
    ("game", ("game_id", "title", "steam_app_id", "steam_owners_low", "steam_owners_high")),
    ("platform", ("platform_id", "name")),
    ("genre", ("genre_id", "name")),
    ("company", ("company_id", "name")),
    ("game_platform", ("game_id", "platform_id", "release_date")),
    ("game_genre", ("game_id", "genre_id")),
    ("game_company", ("game_id", "company_id", "is_developer", "is_publisher")),
]
# user_id is the first column of each.
USER_TABLES = [
    ("app_user", ("user_id", "username")),
    ("user_platform", ("user_id", "platform_id")),
    ("library_entry", ("user_id", "game_id", "status", "hours_played", "added_at")),
    ("review", ("user_id", "game_id", "score", "body", "created_at")),
]

LOCK_TIMEOUT = 600
BATCH = 5000  # rows held in memory at once
PROGRESS_EVERY = 50_000
DELETE_BATCH = 500

DEMO_NAMES = ["demo", "demo_account"] + [f"demo_{n}" for n in range(2, 100)]
DEMO_PLATFORMS = (6, 130, 167)  # PC, Switch, PlayStation 5
# (IGDB game id, status, hours played, days since added)
DEMO_LIBRARY = [
    (228525, "playing", 21.5, 3),     # Hades II
    (251833, "playing", 48.0, 9),     # Balatro
    (119133, "playing", 63.2, 24),    # Elden Ring
    (1942, "completed", 112.4, 40),   # The Witcher 3: Wild Hunt
    (113112, "completed", 54.7, 75),  # Hades
    (14593, "completed", 38.1, 120),  # Hollow Knight
    (72, "completed", 9.6, 200),      # Portal 2
    (26226, "completed", 14.3, 260),  # Celeste
    (17000, "backlog", 6.0, 15),      # Stardew Valley
    (11737, "backlog", 0.0, 31),      # Outer Wilds
    (26472, "backlog", 0.0, 58),      # Disco Elysium
    (1877, "backlog", 2.5, 90),       # Cyberpunk 2077
]

SESSION_PURGE = "DELETE FROM user_session WHERE expires_at <= UTC_TIMESTAMP() LIMIT 1000"
# Rate limits look back minutes or hours, so a day is comfortably old.
ATTEMPT_PURGE = "DELETE FROM auth_attempt WHERE attempted_at < UTC_TIMESTAMP() - INTERVAL 1 DAY LIMIT 1000"


class DataError(Exception):
    pass


@contextmanager
def _locked(settings, wait=LOCK_TIMEOUT):
    """A connection holding this database's data lock, so data commands never overlap."""
    lock = "data:" + hashlib.sha256(settings.db_name.encode()).hexdigest()[:32]
    conn = db.connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT GET_LOCK(%s, %s) AS locked", (lock, wait))
            if cur.fetchone()["locked"] != 1:
                raise DataError("another data command is still running; gave up waiting for it")
        yield conn
    finally:
        conn.close()  # also releases the lock, and rolls back anything uncommitted


# ---- Loading ----

def _read_csv(directory, table, columns):
    """Yields the data rows. The files are written for LOAD DATA: \\N is NULL, \\\\ is a backslash."""
    path = Path(directory) / f"{table}.csv"
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            if next(reader, None) != list(columns):
                raise DataError(f"{path}: the first line must be {','.join(columns)}")
            for row in reader:
                if len(row) != len(columns):
                    raise DataError(f"{path}, line {reader.line_num}: expected {len(columns)} fields, got {len(row)}")
                yield [None if v == r"\N" else v.replace("\\\\", "\\") if "\\" in v else v for v in row]
    except (OSError, UnicodeDecodeError, csv.Error) as err:
        raise DataError(f"cannot read {path}: {err}") from err


def _insert(cur, table, columns, rows, report):
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})"
    start, count = time.monotonic(), 0
    rows = iter(rows)
    while batch := list(itertools.islice(rows, BATCH)):
        cur.executemany(sql, batch)  # pymysql sends these as multi-row INSERTs
        before, count = count, count + len(batch)
        if count // PROGRESS_EVERY > before // PROGRESS_EVERY:
            report(f"  {table}: {count:,} rows so far")
    report(f"{table}: {count:,} rows ({time.monotonic() - start:.1f} s)")


def _insert_sample_users(cur, directory, report):
    # Accounts may already exist, for example registered after a failed first load.
    # Sample ids are moved above theirs, and a sample name that is taken is skipped.
    cur.execute("SELECT user_id, username FROM app_user")
    existing = cur.fetchall()
    offset = max((row["user_id"] for row in existing), default=0)
    taken = {row["username"].lower() for row in existing}
    skipped = set()

    def users():
        for user_id, username in _read_csv(directory, *USER_TABLES[0]):
            if username.lower() in taken:
                skipped.add(user_id)
                report(f"skipping sample user {username!r}: a real account has that name")
            else:
                yield int(user_id) + offset, username, True

    def owned_rows(table, columns):
        for row in _read_csv(directory, table, columns):
            if row[0] not in skipped:
                row[0] = int(row[0]) + offset
                yield row

    _insert(cur, "app_user", ("user_id", "username", "is_sample"), users(), report)
    for table, columns in USER_TABLES[1:]:
        _insert(cur, table, columns, owned_rows(table, columns), report)


def load_data(settings, games_only=False, report=print):
    """Loads the CSVs if there are no games yet. Returns True if it loaded them."""
    users = settings.load_sample_users and not games_only
    with _locked(settings) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM game LIMIT 1")
        if cur.fetchone():
            report("Games are already loaded; nothing to do.")
            return False

        tables = GAME_TABLES + (USER_TABLES if users else [])
        directory = Path(settings.data_dir)
        missing = [f"{table}.csv" for table, _ in tables if not (directory / f"{table}.csv").is_file()]
        if missing:
            raise DataError(f"missing from DATA_DIR ({directory}): {', '.join(missing)}")

        start = time.monotonic()
        report(f"Loading from {directory}. Nothing is visible until the whole load has finished.")
        conn.begin()
        for table, columns in GAME_TABLES:
            _insert(cur, table, columns, _read_csv(directory, table, columns), report)
        cur.execute("SELECT 1 FROM game LIMIT 1")
        if not cur.fetchone():
            raise DataError(f"{directory / 'game.csv'} has no games")
        if users:
            _insert_sample_users(cur, directory, report)
        report("Committing...")
        conn.commit()
        # Fresh statistics, so the first queries after a load get good plans.
        cur.execute("ANALYZE TABLE " + ", ".join(table for table, _ in tables))
        cur.fetchall()
        report(f"Loaded in {time.monotonic() - start:.1f} s.")
        return True


# ---- Demo account ----

def _demo_user(cur):
    cur.execute("SELECT user_id, username FROM app_user WHERE is_demo ORDER BY user_id LIMIT 1")
    return cur.fetchone()


def _seed_demo(cur, user_id):
    """Replaces the demo account's platforms and library. Call inside a transaction."""
    cur.execute("DELETE FROM library_entry WHERE user_id = %s", (user_id,))
    cur.execute("DELETE FROM user_platform WHERE user_id = %s", (user_id,))
    cur.execute("INSERT INTO user_platform (user_id, platform_id) "
                "SELECT %s, platform_id FROM platform WHERE platform_id IN %s", (user_id, DEMO_PLATFORMS))
    cur.execute("SELECT game_id FROM game WHERE game_id IN %s", (tuple(row[0] for row in DEMO_LIBRARY),))
    present = {row["game_id"] for row in cur.fetchall()}
    for game_id, status, hours, days in DEMO_LIBRARY:
        if game_id in present:
            cur.execute("INSERT INTO library_entry (user_id, game_id, status, hours_played, added_at) "
                        "VALUES (%s, %s, %s, %s, UTC_TIMESTAMP() - INTERVAL %s DAY)",
                        (user_id, game_id, status, hours, days))
    cur.execute("REPLACE INTO maintenance_run (job, ran_at) VALUES ('demo_reset', UTC_TIMESTAMP())")


def _create_demo(conn, cur):
    cur.execute("SELECT 1 FROM game LIMIT 1")
    if not cur.fetchone():
        raise DataError("no games are loaded, so the demo library cannot be filled; run load-data first")
    # A name somebody already has is left to them.
    for name in DEMO_NAMES:
        conn.begin()
        try:
            cur.execute("INSERT INTO app_user (username, is_demo) VALUES (%s, TRUE)", (name,))
        except pymysql.err.IntegrityError as err:
            conn.rollback()
            if err.args[0] != 1062:  # duplicate name
                raise
            continue
        _seed_demo(cur, cur.lastrowid)
        conn.commit()
        return name
    raise DataError("every demo username is taken")


def ensure_demo(settings):
    """Creates the demo account if there is none. Returns (username, created)."""
    with _locked(settings) as conn, conn.cursor() as cur:
        user = _demo_user(cur)
        if user:
            return user["username"], False
        return _create_demo(conn, cur), True


def reset_demo(settings):
    """Puts the demo account's library and platforms back, creating it if needed."""
    with _locked(settings) as conn, conn.cursor() as cur:
        user = _demo_user(cur)
        if not user:
            return _create_demo(conn, cur)
        conn.begin()
        _seed_demo(cur, user["user_id"])
        conn.commit()
        return user["username"]


# ---- Sample data removal ----

def count_sample_users(settings):
    conn = db.connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM app_user WHERE is_sample AND NOT is_demo")
            return cur.fetchone()["n"]
    finally:
        conn.close()


def remove_sample_users(settings, report=print):
    """Deletes sample users in batches; their data goes by cascade. Safe to interrupt and repeat."""
    removed = 0
    with _locked(settings) as conn, conn.cursor() as cur:
        while count := cur.execute("DELETE FROM app_user WHERE is_sample AND NOT is_demo LIMIT %s",
                                   (DELETE_BATCH,)):
            removed += count
            report(f"Removed {removed:,} sample users...")
    return removed


# ---- Maintenance ----

def _delete_all(cur, sql):
    total = 0
    while count := cur.execute(sql):
        total += count
    return total


def maintain(settings):
    """One round: purge what has expired, and reset the demo account if a day has passed."""
    conn = db.connect(settings, read_timeout=60, write_timeout=60)
    try:
        with conn.cursor() as cur:
            sessions = _delete_all(cur, SESSION_PURGE)
            attempts = _delete_all(cur, ATTEMPT_PURGE)
            log.info("deleted %d expired sessions and %d old rate-limit rows", sessions, attempts)
            if not settings.demo_enabled:
                return
            cur.execute("SELECT 1 FROM maintenance_run "
                        "WHERE job = 'demo_reset' AND ran_at > UTC_TIMESTAMP() - INTERVAL 1 DAY")
            due = cur.fetchone() is None
    finally:
        conn.close()
    if due:
        log.info("reset the demo account %r", reset_demo(settings))


def maintenance_loop(settings, stop, interval=3600, retry=30):
    """Runs maintain() until the `stop` event is set. A failed round is retried sooner."""
    log.info("maintenance started")
    while not stop.is_set():
        try:
            maintain(settings)
            delay = interval
        except (pymysql.MySQLError, OSError, DataError) as err:
            log.error("maintenance failed, retrying in %s s: %s", retry, err)
            delay = retry
        except Exception:
            log.exception("maintenance failed, retrying in %s s", retry)
            delay = retry
        stop.wait(delay)
    log.info("maintenance stopped")
