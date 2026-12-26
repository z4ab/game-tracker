"""`python -m app.cli <command>`.

To add a command, write a function taking (settings, args) and register it in COMMANDS.
"""
import argparse
import getpass
import logging
import signal
import sys
import threading

import pymysql

from . import data, db, security
from .config import ConfigError, load_settings
from .db import DatabaseUnavailable
from .migrate import MigrationError, migrate
from .routers.auth import USERNAME, check_new_password


def cmd_migrate(settings, args):
    applied = migrate(settings)
    print("Applied: " + ", ".join(applied) if applied else "No pending migrations.")


def progress(message):
    print(message, flush=True)  # a container's output is otherwise buffered


def cmd_load_data(settings, args):
    data.load_data(settings, games_only=args.games_only, report=progress)


def add_load_data_options(parser):
    parser.add_argument("--games-only", action="store_true", help="skip the sample users")


def cmd_ensure_demo(settings, args):
    name, created = data.ensure_demo(settings)
    progress(f"Created the demo account {name!r}." if created else f"The demo account {name!r} already exists.")
    if name != data.DEMO_NAMES[0]:
        progress(f"Note: the name {data.DEMO_NAMES[0]!r} belongs to another account, which was left alone.")


def cmd_reset_demo(settings, args):
    progress(f"Reset the demo account {data.reset_demo(settings)!r}.")


def cmd_remove_sample_users(settings, args):
    count = data.count_sample_users(settings)
    if not count:
        progress("There are no sample users.")
        return
    if not args.yes:
        try:
            answer = input(f"Delete {count:,} sample users with their libraries and reviews? "
                           "This cannot be undone. Type yes to continue: ")
        except EOFError:
            answer = ""
        if answer.strip().lower() != "yes":
            raise data.DataError("nothing was deleted (use --yes to skip the question)")
    progress(f"Done: removed {data.remove_sample_users(settings, report=progress):,} sample users.")


def add_remove_sample_users_options(parser):
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")


def find_account(cur, username):
    # As at login: a name that could not have been registered is not looked up, because
    # the collation would match it to an account whose name differs by accents.
    row = None
    if USERNAME.fullmatch(username):
        cur.execute("SELECT user_id, username, is_sample, is_demo FROM app_user WHERE username = %s", (username,))
        row = cur.fetchone()
    if row is None:
        raise data.DataError(f"there is no account named {username!r}")
    if row["is_demo"]:
        raise data.DataError("the demo account is shared and has no password")
    if row["is_sample"]:
        raise data.DataError(f"{row['username']!r} is a made-up sample user, which nobody can log in to")
    return row


def read_new_password():
    """Asked for twice without echo, or one line from standard input when that is not a terminal."""
    try:
        if sys.stdin.isatty():
            password = getpass.getpass("New password: ")
            if getpass.getpass("Repeat the new password: ") != password:
                raise data.DataError("the passwords do not match; nothing was changed")
        else:
            password = sys.stdin.readline().removesuffix("\n").removesuffix("\r")
    except (EOFError, UnicodeError):
        raise data.DataError("could not read a password; nothing was changed") from None
    try:
        return check_new_password(password)
    except ValueError as err:  # the message never contains the password
        raise data.DataError(f"{err}; nothing was changed") from None


def cmd_set_password(settings, args):
    with db.connect(settings) as conn, conn.cursor() as cur:
        user = find_account(cur, args.username)
        password_hash = security.hash_password(read_new_password())
        conn.begin()
        # The row lock makes a login in progress wait, so its session is ended too.
        cur.execute("UPDATE app_user SET password_hash = %s WHERE user_id = %s", (password_hash, user["user_id"]))
        if not cur.rowcount:
            raise data.DataError("the account was just deleted; nothing was changed")
        cur.execute("DELETE FROM user_session WHERE user_id = %s", (user["user_id"],))
        conn.commit()
    progress(f"Changed the password of {user['username']!r} and ended its sessions.")


def add_set_password_options(parser):
    parser.add_argument("username")


def cmd_setup(settings, args):
    cmd_migrate(settings, args)
    data.load_data(settings, report=progress)
    cmd_ensure_demo(settings, args)


def cmd_maintenance(settings, args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    if not args.loop:
        data.maintain(settings)
        return
    stop = threading.Event()
    # As a container's first process, SIGTERM is ignored unless there is a handler.
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    data.maintenance_loop(settings, stop)


def add_maintenance_options(parser):
    parser.add_argument("--loop", action="store_true", help="keep running, once an hour, until stopped")


# name: (function, help, function adding the command's options or None)
COMMANDS = {
    "migrate": (cmd_migrate, "apply pending database migrations", None),
    "load-data": (cmd_load_data, "load the CSVs if there are no games yet", add_load_data_options),
    "ensure-demo": (cmd_ensure_demo, "create the demo account if missing", None),
    "reset-demo": (cmd_reset_demo, "restore the demo account's library and platforms", None),
    "remove-sample-users": (cmd_remove_sample_users, "delete the sample users and their data",
                            add_remove_sample_users_options),
    "set-password": (cmd_set_password, "set a new password for a user who has lost theirs",
                     add_set_password_options),
    "setup": (cmd_setup, "migrate, load the data and create the demo account", None),
    "maintenance": (cmd_maintenance, "delete expired rows and reset the demo daily", add_maintenance_options),
}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, (function, help_text, add_options) in COMMANDS.items():
        sub = subparsers.add_parser(name, help=help_text)
        sub.set_defaults(function=function)
        if add_options:
            add_options(sub)
    args = parser.parse_args(argv)
    try:
        args.function(load_settings(), args)
    except (ConfigError, DatabaseUnavailable, MigrationError, data.DataError, pymysql.MySQLError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
