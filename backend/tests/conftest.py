"""Tests run against a real MySQL server, in a database made for the run and dropped after it.

The server comes from TEST_DB_HOST / TEST_DB_PORT / TEST_DB_USER / TEST_DB_PASSWORD; the user
must be allowed to create databases. TEST_DB_PREFIX names the throwaway databases.

Fixtures: `settings`, `client`, `db` (a connection for arranging and checking data), `make`
(row factories), `catalog` (a small seeded dataset) and `new_database` (empty databases).
Every test starts with empty tables.
"""
import os
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import db as app_db
from app import security
from app.config import Settings
from app.main import create_app
from app.migrate import migrate
from app.routers import catalog as catalog_routes

# Children first, so plain DELETEs satisfy the foreign keys.
TABLES = ["maintenance_run", "auth_attempt", "user_session", "review", "library_entry", "user_platform", "app_user",
          "game_company", "game_genre", "game_platform", "company", "genre", "platform", "game"]


def server_settings(**overrides):
    values = dict(
        db_host=os.environ.get("TEST_DB_HOST", "127.0.0.1"),
        db_port=int(os.environ.get("TEST_DB_PORT", "3307")),
        db_user=os.environ.get("TEST_DB_USER", "root"),
        db_password=os.environ.get("TEST_DB_PASSWORD", "local-test-only"),
        db_name="",
        db_pool_size=5,
    )
    values.update(overrides)
    return Settings(**values)


@contextmanager
def temporary_database():
    name = f"{os.environ.get('TEST_DB_PREFIX', 'gt_test')}_{uuid.uuid4().hex[:10]}"
    server = app_db.connect(server_settings(), database=None)
    try:
        with server.cursor() as cur:
            cur.execute(f"CREATE DATABASE `{name}`")
        try:
            yield server_settings(db_name=name)
        finally:
            with server.cursor() as cur:
                cur.execute(f"DROP DATABASE `{name}`")
    finally:
        server.close()


@pytest.fixture(scope="session")
def database():
    with temporary_database() as settings:
        migrate(settings)
        yield settings


@pytest.fixture
def new_database():
    """Call it for the Settings of another empty, unmigrated database."""
    open_databases = []

    def create():
        context = temporary_database()
        settings = context.__enter__()
        open_databases.append(context)
        return settings

    yield create
    for context in open_databases:
        context.__exit__(None, None, None)


@pytest.fixture
def db(database):
    conn = app_db.connect(database)
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def empty_memory():
    """What a worker process remembers between requests."""
    security.public_throttle.clear()
    catalog_routes.top_cache.clear()


@pytest.fixture(autouse=True)
def empty_tables(database):
    conn = app_db.connect(database)
    try:
        with conn.cursor() as cur:
            for table in TABLES:
                cur.execute(f"DELETE FROM {table}")
    finally:
        conn.close()


@pytest.fixture
def settings(database):
    """Override fields with dataclasses.replace(settings, demo_enabled=False)."""
    return replace(database)


def browser(app, address="203.0.113.1"):
    """A client that behaves like a browser on the site: https, so that Secure cookies
    are sent back, and with an Origin header."""
    return TestClient(app, base_url="https://testserver", client=(address, 50000),
                      headers={"Origin": "https://testserver"})


@pytest.fixture
def client(settings):
    with browser(create_app(settings)) as test_client:
        yield test_client


class Factory:
    def __init__(self, conn):
        self.conn = conn
        self.last_id = 1000

    def insert(self, table, **values):
        with self.conn.cursor() as cur:
            cur.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))})",
                        list(values.values()))
            return cur.lastrowid

    def next_id(self):
        self.last_id += 1
        return self.last_id

    def platform(self, name, platform_id=None):
        platform_id = platform_id or self.next_id()
        self.insert("platform", platform_id=platform_id, name=name)
        return platform_id

    def genre(self, name, genre_id=None):
        genre_id = genre_id or self.next_id()
        self.insert("genre", genre_id=genre_id, name=name)
        return genre_id

    def game(self, title, platforms=(), genres=(), game_id=None, **columns):
        """platforms is {platform_id: release_date or None}."""
        game_id = game_id or self.next_id()
        self.insert("game", game_id=game_id, title=title, **columns)
        for platform_id, released in dict(platforms).items():
            self.insert("game_platform", game_id=game_id, platform_id=platform_id, release_date=released)
        for genre_id in genres:
            self.insert("game_genre", game_id=game_id, genre_id=genre_id)
        return game_id

    def company(self, game_id, name, developer=False, publisher=False):
        company_id = self.next_id()
        self.insert("company", company_id=company_id, name=name)
        self.insert("game_company", game_id=game_id, company_id=company_id,
                    is_developer=developer, is_publisher=publisher)
        return company_id

    def user(self, username=None, **columns):
        return self.insert("app_user", username=username or f"user{self.next_id()}", **columns)

    def review(self, user_id, game_id, score=None, body=None, created_at="2025-01-01 12:00:00"):
        self.insert("review", user_id=user_id, game_id=game_id, score=score, body=body,
                    created_at=created_at)


@pytest.fixture
def make(db):
    return Factory(db)


@pytest.fixture
def catalog(make):
    """Two platforms (1 PC, 2 Switch), two genres (1 RPG, 2 Puzzle) and four games."""
    make.platform("PC", 1)
    make.platform("Switch", 2)
    make.genre("RPG", 1)
    make.genre("Puzzle", 2)
    make.game("Alpha Quest", {1: date(2001, 5, 1), 2: date(2018, 3, 2)}, [1], game_id=1,
              steam_app_id=10, steam_owners_low=1000, steam_owners_high=2000)
    make.game("Beta Blocks", {2: date(2999, 1, 1)}, [2], game_id=2)
    make.game("Gamma Saga", {1: None}, [1, 2], game_id=3)
    make.game("Delta", {1: date(2998, 6, 1)}, game_id=4)
