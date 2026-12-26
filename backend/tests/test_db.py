from dataclasses import replace

import pytest

from app import db


@pytest.fixture(autouse=True)
def pool(settings):
    db.configure(replace(settings, db_pool_size=1), timeout=0.2)
    yield
    db.close()


def connection_id():
    return db.fetch_one("SELECT CONNECTION_ID() AS id")["id"]


def test_connections_are_reused():
    assert connection_id() == connection_id()


def test_a_killed_connection_is_replaced(db_admin):
    old = connection_id()
    with db_admin.cursor() as cur:
        cur.execute(f"KILL {old}")
    assert connection_id() != old


@pytest.fixture
def db_admin(settings):
    conn = db.connect(settings)
    yield conn
    conn.close()


def test_transaction_commits_or_rolls_back(db_admin):
    def count():
        return db.fetch_one("SELECT COUNT(*) AS n FROM genre")["n"]

    with db.transaction() as cur:
        cur.execute("INSERT INTO genre VALUES (1, 'kept')")
    with pytest.raises(RuntimeError):
        with db.transaction() as cur:
            cur.execute("INSERT INTO genre VALUES (2, 'dropped')")
            raise RuntimeError
    assert count() == 1
    with db_admin.cursor() as cur:  # visible to others, so really committed
        cur.execute("SELECT name FROM genre")
        assert cur.fetchall() == [{"name": "kept"}]


def test_returned_connections_have_no_open_transaction():
    with db.connection() as conn:
        conn.begin()
        conn.cursor().execute("INSERT INTO genre VALUES (1, 'left open')")
    with db.connection() as conn:
        conn.autocommit(False)
        conn.cursor().execute("INSERT INTO genre VALUES (2, 'no autocommit')")
    with db.connection() as conn:
        assert conn.get_autocommit()
    assert db.fetch_all("SELECT * FROM genre") == []


def test_errors_do_not_leak_slots():
    for _ in range(3):
        with pytest.raises(Exception):
            db.fetch_all("SELECT * FROM no_such_table")
    assert db.fetch_one("SELECT 1 AS one") == {"one": 1}


def test_session_settings():
    row = db.fetch_one("SELECT @@session.time_zone AS zone, @@character_set_connection AS charset")
    assert row == {"zone": "+00:00", "charset": "utf8mb4"}
    db.fetch_all("SELECT %s", ("\U0001F3AE",))
