import io

import pytest

from app import cli, security
from app.main import create_app
from conftest import browser

OLD, NEW = "old-password-1", "brand-new-password-2"


class Terminal(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture(autouse=True)
def cli_settings(settings, monkeypatch):
    monkeypatch.setattr(cli, "load_settings", lambda: settings)


@pytest.fixture
def account(make):
    return make.user("Alice", password_hash=security.hash_password(OLD))


def add_session(make, user_id):
    make.insert("user_session", token_hash=security.token_hash(str(user_id)), user_id=user_id,
                expires_at="2999-01-01")


def stored(db, user_id):
    with db.cursor() as cur:
        cur.execute("SELECT password_hash FROM app_user WHERE user_id = %s", (user_id,))
        return cur.fetchone()["password_hash"]


def sessions(db, user_id):
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM user_session WHERE user_id = %s", (user_id,))
        return cur.fetchone()["n"]


def pipe(monkeypatch, text):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))


def type_at_terminal(monkeypatch, *answers):
    monkeypatch.setattr("sys.stdin", Terminal())
    replies = iter(answers)
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(replies))


def test_from_standard_input(monkeypatch, capsys, settings, make, db, account):
    other = make.user("bob")
    add_session(make, account)
    add_session(make, other)
    pipe(monkeypatch, NEW + "\r\n")
    assert cli.main(["set-password", "alice"]) == 0  # names ignore case, as at login
    assert security.verify_password(stored(db, account), NEW)
    assert sessions(db, account) == 0
    assert sessions(db, other) == 1
    output = capsys.readouterr()
    assert "'Alice'" in output.out
    assert NEW not in output.out + output.err
    with browser(create_app(settings)) as client:
        assert client.post("/api/auth/login", json={"username": "Alice", "password": OLD}).status_code == 401
        assert client.post("/api/auth/login", json={"username": "Alice", "password": NEW}).status_code == 200


def test_from_a_terminal(monkeypatch, capsys, db, account):
    type_at_terminal(monkeypatch, NEW, NEW)
    assert cli.main(["set-password", "Alice"]) == 0
    assert security.verify_password(stored(db, account), NEW)
    output = capsys.readouterr()
    assert NEW not in output.out + output.err


def refused(capsys, db, user_id, before, username="Alice"):
    assert cli.main(["set-password", username]) == 1
    assert stored(db, user_id) == before
    assert sessions(db, user_id) == 1
    return capsys.readouterr().err


def test_passwords_must_match(monkeypatch, capsys, make, db, account):
    add_session(make, account)
    before = stored(db, account)
    type_at_terminal(monkeypatch, NEW, NEW + "x")
    error = refused(capsys, db, account, before)
    assert "do not match" in error and NEW not in error


@pytest.mark.parametrize("text", ["", "\n", "short77\n", "x" * 129 + "\n", "half\udcff-a-character\n"])
def test_registration_rules(monkeypatch, capsys, make, db, account, text):
    add_session(make, account)
    before = stored(db, account)
    pipe(monkeypatch, text)
    error = refused(capsys, db, account, before)
    assert "nothing was changed" in error
    assert not text.strip() or text.strip() not in error


@pytest.mark.parametrize("columns, message", [({"is_sample": True}, "sample user"), ({"is_demo": True}, "demo")])
def test_sample_users_and_the_demo_are_refused(monkeypatch, capsys, make, db, columns, message):
    user_id = make.user("shared", **columns)
    add_session(make, user_id)
    pipe(monkeypatch, NEW + "\n")
    assert message in refused(capsys, db, user_id, None, "shared")


@pytest.mark.parametrize("username", ["nobody", "Álice"])
def test_no_such_account(monkeypatch, capsys, make, db, account, username):
    add_session(make, account)
    before = stored(db, account)
    pipe(monkeypatch, NEW + "\n")
    assert "no account" in refused(capsys, db, account, before, username)
