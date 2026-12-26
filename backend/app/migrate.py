"""Applies backend/migrations/*.sql in filename order, once each.

MySQL DDL commits immediately and cannot be rolled back. A migration that fails
half-way leaves its earlier statements in place and is not recorded, so write
migrations that can run again (IF NOT EXISTS) or keep them to one statement.
"""
import hashlib
import re
from pathlib import Path

import pymysql

from . import db

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
LOCK_TIMEOUT = 600

# Quoted text and comments are matched whole, so a ";" inside them does not split.
TOKEN = re.compile(
    r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`[^`]*`|(?:--(?=\s)|\#)[^\n]*|/\*.*?\*/|;|.""",
    re.DOTALL)


class MigrationError(Exception):
    pass


def split_statements(sql):
    statements, current = [], []
    for token in TOKEN.findall(sql):
        if token == ";":
            statements.append("".join(current))
            current = []
        elif not token.startswith(("--", "#", "/*")):
            current.append(token)
    statements.append("".join(current))
    return [s.strip() for s in statements if s.strip()]


def pending(conn, directory=MIGRATIONS_DIR):
    """Migration files not yet recorded in this database. Changes nothing."""
    files = sorted(Path(directory).glob("*.sql"))
    with conn.cursor() as cur:
        try:
            cur.execute("SELECT version FROM schema_migrations")
        except pymysql.err.ProgrammingError as err:
            if err.args[0] != 1146:  # table does not exist yet
                raise
            return files
        applied = {row["version"] for row in cur.fetchall()}
    return [f for f in files if f.name not in applied]


def migrate(settings, directory=MIGRATIONS_DIR):
    """Applies pending migrations and returns their names. Safe to run concurrently."""
    # Lock names are server-wide and limited to 64 characters.
    lock = "migrate:" + hashlib.sha256(settings.db_name.encode()).hexdigest()[:32]
    conn = db.connect(settings)  # no read timeout: building an index can take minutes
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT GET_LOCK(%s, %s) AS locked", (lock, LOCK_TIMEOUT))
            if cur.fetchone()["locked"] != 1:
                raise MigrationError("another migration is still running; gave up waiting for it")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                  version    VARCHAR(255) NOT NULL PRIMARY KEY,
                  applied_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                )""")
            done = []
            for path in pending(conn, directory):
                statements = split_statements(path.read_text(encoding="utf-8"))
                for number, statement in enumerate(statements, 1):
                    try:
                        cur.execute(statement)
                    except pymysql.MySQLError as err:
                        raise MigrationError(
                            f"{path.name} failed at statement {number} of {len(statements)}: {err}. "
                            "It is not recorded as applied, but MySQL cannot roll back schema changes, "
                            "so statements before this one are still in effect.") from err
                cur.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
                done.append(path.name)
            return done
    finally:
        conn.close()  # also releases the lock
