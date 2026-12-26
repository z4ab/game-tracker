import csv
import io
import threading
from dataclasses import replace

import pymysql
import pytest

from app import cli, data
from app import db as app_db

NULL = r"\N"
# Ids 1942 and 113112 are games the demo library asks for.
ROWS = {
    "game": [[1942, "The Witcher 3: Wild Hunt", 10, 1000, 2000],
             [113112, 'Say "Hi", Friend', NULL, NULL, NULL],
             [3, "Pokémon ゼルダ 🎮", NULL, NULL, NULL],
             [4, r"Kuma\\War", NULL, NULL, NULL]],
    "platform": [[6, "PC"], [167, "PlayStation 5"], [9, "Other"]],
    "genre": [[1, "RPG"]],
    "company": [[1, "A, B & Co"]],
    "game_platform": [[1942, 6, "2015-05-19"], [113112, 6, NULL], [3, 167, "2999-01-01"]],
    "game_genre": [[1942, 1]],
    "game_company": [[1942, 1, 1, 0]],
    "app_user": [[1, "pixelpanda"], [2, "speedrunsam"], [3, "quietone"]],
    "user_platform": [[1, 6], [2, 167]],
    "library_entry": [[1, 1942, "completed", "10.6", "2024-07-26 15:21:19"],
                      [2, 3, "backlog", "0.0", "2024-07-26 15:21:19"]],
    "review": [[1, 1942, 6, NULL, "2024-07-30 15:21:19"],
               [2, 3, NULL, 'Great, "really".', "2024-07-30 15:21:19"]],
}
COLUMNS = dict(data.GAME_TABLES + data.USER_TABLES)


def write_csv(directory, table, rows, header=None):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header or COLUMNS[table])
    writer.writerows(rows)
    (directory / f"{table}.csv").write_text(out.getvalue(), encoding="utf-8", newline="")


@pytest.fixture
def csv_dir(tmp_path):
    for table, rows in ROWS.items():
        write_csv(tmp_path, table, rows)
    return tmp_path


@pytest.fixture
def loading(settings, csv_dir):
    return replace(settings, data_dir=str(csv_dir))


def quiet(message):
    pass


def query(db, sql, params=()):
    with db.cursor() as cur:
        cur.execute(sql, params)
        return [tuple(row.values()) for row in cur.fetchall()]


def count(db, table):
    return query(db, f"SELECT COUNT(*) FROM {table}")[0][0]


def test_load(loading, db):
    assert data.load_data(loading, report=quiet)
    for table, rows in ROWS.items():
        assert count(db, table) == len(rows), table
    assert query(db, "SELECT title, steam_app_id FROM game WHERE game_id IN (3, 4, 113112) ORDER BY game_id") == [
        ("Pokémon ゼルダ 🎮", None), ("Kuma\\War", None), ('Say "Hi", Friend', None)]
    assert query(db, "SELECT DISTINCT is_sample, is_demo, password_hash FROM app_user") == [(1, 0, None)]
    assert query(db, "SELECT score, body FROM review ORDER BY user_id") == [(6, None), (None, 'Great, "really".')]
    assert query(db, "SELECT release_date FROM game_platform WHERE game_id = 113112") == [(None,)]


def test_second_load_does_nothing_and_needs_no_files(loading, db):
    data.load_data(loading, report=quiet)
    assert not data.load_data(replace(loading, data_dir="/nowhere"), report=quiet)
    assert count(db, "game") == len(ROWS["game"])


@pytest.mark.parametrize("skip", ["flag", "setting"])
def test_games_only(loading, db, csv_dir, skip):
    for table, _ in data.USER_TABLES:
        (csv_dir / f"{table}.csv").unlink()
    if skip == "flag":
        data.load_data(loading, games_only=True, report=quiet)
    else:
        data.load_data(replace(loading, load_sample_users=False), report=quiet)
    assert count(db, "game") == len(ROWS["game"])
    assert count(db, "app_user") == 0


def test_missing_files_are_named(loading, db, csv_dir):
    (csv_dir / "genre.csv").unlink()
    (csv_dir / "review.csv").unlink()
    with pytest.raises(data.DataError, match="genre.csv, review.csv"):
        data.load_data(loading, report=quiet)
    assert count(db, "game") == 0


@pytest.mark.parametrize("header,rows,message", [
    (None, [[1, 1942, 6]], "line 2: expected 5 fields"),
    (["wrong"], [], "first line must be"),
])
def test_bad_file_leaves_nothing_behind(loading, db, csv_dir, header, rows, message):
    write_csv(csv_dir, "review", rows, header)
    with pytest.raises(data.DataError, match=message):
        data.load_data(loading, report=quiet)
    assert count(db, "game") == 0 and count(db, "app_user") == 0


def test_interrupted_load_is_redone_and_real_accounts_survive(loading, db, make):
    # A real account registered before the load, taking a sample user's id and another's name.
    real = make.user("SpeedRunSam", user_id=2, password_hash="hash")

    def kill_at_reviews(message):
        if message.startswith("library_entry:"):
            with db.cursor() as cur:
                cur.execute("SELECT ID FROM information_schema.PROCESSLIST "
                            "WHERE DB = %s AND ID <> CONNECTION_ID()", (loading.db_name,))
                for row in cur.fetchall():
                    cur.execute("KILL %s", (row["ID"],))

    with pytest.raises(pymysql.err.OperationalError):
        data.load_data(loading, report=kill_at_reviews)
    assert count(db, "game") == 0
    assert query(db, "SELECT user_id, username FROM app_user") == [(real, "SpeedRunSam")]

    assert data.load_data(loading, report=quiet)
    assert query(db, "SELECT user_id, username, password_hash, is_sample FROM app_user ORDER BY user_id") == [
        (2, "SpeedRunSam", "hash", 0), (3, "pixelpanda", None, 1), (5, "quietone", None, 1)]
    # The skipped sample user's data went with it, not onto the real account.
    for table in ("user_platform", "library_entry", "review"):
        assert query(db, f"SELECT user_id FROM {table}") == [(3,)], table


def test_concurrent_loads(loading, db):
    results, errors = [], []

    def run():
        try:
            results.append(data.load_data(loading, report=quiet))
        except Exception as err:
            errors.append(err)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(results) == [False, False, False, True]
    assert count(db, "game") == len(ROWS["game"])


def demo_state(db):
    return (query(db, "SELECT username, password_hash, is_demo, is_sample FROM app_user WHERE is_demo"),
            query(db, "SELECT platform_id FROM user_platform p JOIN app_user u USING (user_id) "
                      "WHERE is_demo ORDER BY 1"),
            query(db, "SELECT game_id, status, hours_played FROM library_entry e JOIN app_user u USING (user_id) "
                      "WHERE is_demo ORDER BY 1"))


def test_demo_is_created_once_and_reset(loading, db):
    data.load_data(loading, report=quiet)
    assert data.ensure_demo(loading) == ("demo", True)
    seeded = demo_state(db)
    assert seeded[0] == [("demo", None, 1, 0)]
    assert seeded[1] == [(6,), (167,)]
    assert [row[0] for row in seeded[2]] == [1942, 113112]

    with db.cursor() as cur:
        cur.execute("DELETE FROM library_entry")
        cur.execute("INSERT INTO user_platform SELECT user_id, 9 FROM app_user WHERE is_demo")
    assert data.ensure_demo(loading) == ("demo", False)
    assert demo_state(db)[2] == []  # ensure does not undo what visitors did
    others = count(db, "user_platform")
    assert data.reset_demo(loading) == "demo"
    assert demo_state(db) == seeded
    assert count(db, "user_platform") == others - 1  # only the demo's rows changed


def test_demo_does_not_take_over_a_real_account(loading, db, make):
    data.load_data(loading, report=quiet)
    real = make.user("Demo", password_hash="hash")
    assert data.ensure_demo(loading) == ("demo_account", True)
    data.reset_demo(loading)
    assert query(db, "SELECT is_demo, password_hash FROM app_user WHERE user_id = %s", (real,)) == [(0, "hash")]
    assert count(db, "app_user") == len(ROWS["app_user"]) + 2


def test_demo_needs_games(settings, db):
    with pytest.raises(data.DataError, match="load-data"):
        data.ensure_demo(settings)
    assert count(db, "app_user") == 0


def test_remove_sample_users(loading, db, make, monkeypatch):
    monkeypatch.setattr(data, "DELETE_BATCH", 2)
    data.load_data(loading, report=quiet)
    data.ensure_demo(loading)
    real = make.user("real_person", password_hash="hash")
    make.review(real, 1942, 9)
    demo_before = demo_state(db)
    assert data.count_sample_users(loading) == 3
    assert data.remove_sample_users(loading, report=quiet) == 3
    assert query(db, "SELECT username FROM app_user ORDER BY username") == [("demo",), ("real_person",)]
    assert query(db, "SELECT user_id FROM review") == [(real,)]
    assert demo_state(db) == demo_before


def test_maintenance_purges_and_resets_daily(loading, db, make):
    data.load_data(loading, report=quiet)
    data.ensure_demo(loading)
    user = make.user()
    for token, expires in (("a" * 64, "2000-01-01"), ("b" * 64, "2999-01-01")):
        make.insert("user_session", token_hash=token, user_id=user, expires_at=expires)
    make.insert("auth_attempt", kind="login", ip="1.2.3.4", attempted_at="2000-01-01")
    make.insert("auth_attempt", kind="login", ip="1.2.3.4")
    with db.cursor() as cur:
        cur.execute("DELETE FROM library_entry")

    data.maintain(loading)
    assert query(db, "SELECT token_hash FROM user_session") == [("b" * 64,)]
    assert count(db, "auth_attempt") == 1
    assert demo_state(db)[2] == []  # reset less than a day ago, when it was created

    with db.cursor() as cur:
        cur.execute("UPDATE maintenance_run SET ran_at = ran_at - INTERVAL 25 HOUR")
    data.maintain(replace(loading, demo_enabled=False))
    assert demo_state(db)[2] == []
    data.maintain(loading)
    assert len(demo_state(db)[2]) == 2


def test_maintenance_loop_survives_an_unreachable_database(settings, caplog):
    stop = threading.Event()
    thread = threading.Thread(target=data.maintenance_loop, args=(replace(settings, db_port=1), stop),
                              kwargs={"retry": 0.05})
    thread.start()
    stop.wait(1)
    assert thread.is_alive()
    stop.set()
    thread.join(10)
    assert not thread.is_alive()
    assert "maintenance failed" in caplog.text


def use_environment(monkeypatch, settings):
    for name, value in [("DB_HOST", settings.db_host), ("DB_PORT", str(settings.db_port)),
                        ("DB_USER", settings.db_user), ("DB_PASSWORD", settings.db_password),
                        ("DB_NAME", settings.db_name), ("DATA_DIR", settings.data_dir)]:
        monkeypatch.setenv(name, value)


def test_cli_setup_twice_and_confirmation(new_database, csv_dir, monkeypatch, capsys):
    settings = replace(new_database(), data_dir=str(csv_dir))
    use_environment(monkeypatch, settings)
    assert cli.main(["setup"]) == 0
    assert "Created the demo account 'demo'" in capsys.readouterr().out
    conn = app_db.connect(settings)
    try:
        before = demo_state(conn)
        assert cli.main(["setup"]) == 0
        assert "already loaded" in capsys.readouterr().out
        assert demo_state(conn) == before

        monkeypatch.setattr("builtins.input", lambda prompt: "n")
        assert cli.main(["remove-sample-users"]) == 1
        assert count(conn, "app_user") == 4
        assert cli.main(["remove-sample-users", "--yes"]) == 0
        assert count(conn, "app_user") == 1
        assert cli.main(["reset-demo"]) == 0
        assert cli.main(["maintenance"]) == 0
    finally:
        conn.close()
