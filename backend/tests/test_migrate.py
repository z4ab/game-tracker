import threading

import pytest

from app import cli, db
from app.migrate import MIGRATIONS_DIR, MigrationError, migrate, pending, split_statements

ALL = [path.name for path in sorted(MIGRATIONS_DIR.glob("*.sql"))]


def test_applies_once(new_database):
    settings = new_database()
    assert migrate(settings) == ALL
    assert migrate(settings) == []
    conn = db.connect(settings)
    try:
        assert pending(conn) == []
    finally:
        conn.close()


def test_concurrent_runs_apply_each_migration_once(new_database):
    settings = new_database()
    results, errors = [], []

    def run():
        try:
            results.append(migrate(settings))
        except Exception as err:
            errors.append(err)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(results, key=len) == [[], [], [], ALL]


def test_interrupted_initial_migration_can_run_again(new_database):
    settings = new_database()
    migrate(settings)
    conn = db.connect(settings)
    try:
        conn.cursor().execute("DELETE FROM schema_migrations")
    finally:
        conn.close()
    assert migrate(settings) == ALL


def test_failure_is_reported_and_not_recorded(new_database, tmp_path):
    settings = new_database()
    (tmp_path / "0001_ok.sql").write_text("CREATE TABLE a (x INT);")
    broken = tmp_path / "0002_bad.sql"
    broken.write_text("CREATE TABLE b (x INT);\nNOT SQL;")
    with pytest.raises(MigrationError, match=r"0002_bad.sql failed at statement 2 of 2"):
        migrate(settings, tmp_path)
    broken.write_text("CREATE TABLE IF NOT EXISTS b (x INT);")
    assert migrate(settings, tmp_path) == ["0002_bad.sql"]


def test_semicolons_in_quotes_and_comments_do_not_split():
    sql = "-- a; b\nSELECT ';', \"x;\", `y;` /* ; */; # ;\nSELECT 'it\\'s; ''fine'';';\n-- end"
    assert split_statements(sql) == ["SELECT ';', \"x;\", `y;`", "SELECT 'it\\'s; ''fine'';'"]


def test_cli_migrate(new_database, monkeypatch, capsys):
    settings = new_database()
    for name, value in [("DB_HOST", settings.db_host), ("DB_PORT", str(settings.db_port)),
                        ("DB_USER", settings.db_user), ("DB_PASSWORD", settings.db_password),
                        ("DB_NAME", settings.db_name)]:
        monkeypatch.setenv(name, value)
    assert cli.main(["migrate"]) == 0
    assert "0001_initial.sql" in capsys.readouterr().out
    monkeypatch.setenv("DB_PORT", "1")
    assert cli.main(["migrate"]) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_deleting_a_user_deletes_their_data(db, make, catalog):
    user = make.user()
    make.insert("user_platform", user_id=user, platform_id=1)
    make.insert("library_entry", user_id=user, game_id=1, status="playing")
    make.review(user, 1, 5)
    make.insert("user_session", token_hash="0" * 64, user_id=user, expires_at="2999-01-01")
    with db.cursor() as cur:
        cur.execute("DELETE FROM app_user WHERE user_id = %s", (user,))
        for table in ("user_platform", "library_entry", "review", "user_session"):
            cur.execute(f"SELECT COUNT(*) AS n FROM {table}")
            assert cur.fetchone()["n"] == 0
