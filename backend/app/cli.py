"""`python -m app.cli <command>`.

To add a command, write a function taking (settings, args) and register it in COMMANDS.
"""
import argparse
import sys

import pymysql

from .config import ConfigError, load_settings
from .db import DatabaseUnavailable
from .migrate import MigrationError, migrate


def cmd_migrate(settings, args):
    applied = migrate(settings)
    print("Applied: " + ", ".join(applied) if applied else "No pending migrations.")


# name: (function, help, function adding the command's options or None)
COMMANDS = {
    "migrate": (cmd_migrate, "apply pending database migrations", None),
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
    except (ConfigError, DatabaseUnavailable, MigrationError, pymysql.MySQLError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
