"""A small thread-safe connection pool and query helpers.

Routers use fetch_all / fetch_one for single reads, cursor() for single writes and
transaction() when several statements must succeed or fail together.
"""
import threading
from contextlib import contextmanager

import pymysql
from pymysql.constants import CLIENT, SERVER_STATUS

# How long a request waits for a free connection before it gets a 503.
ACQUIRE_TIMEOUT = 5


class DatabaseUnavailable(Exception):
    """No usable connection: the server is down or every connection stayed busy."""


def connect(settings, **overrides):
    """A new connection outside the pool, for migrations and data loading."""
    options = dict(
        host=settings.db_host, port=settings.db_port, user=settings.db_user,
        password=settings.db_password, database=settings.db_name,
        charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, autocommit=True,
        # Timestamps are stored and returned as UTC.
        init_command="SET time_zone = '+00:00'",
        # FOUND_ROWS makes an UPDATE report matched rows, so saving unchanged values is not a "not found".
        client_flag=CLIENT.FOUND_ROWS,
        connect_timeout=5,
    )
    options.update(overrides)
    return pymysql.connect(**options)


class Pool:
    def __init__(self, settings, timeout=ACQUIRE_TIMEOUT):
        self.settings = settings
        self.timeout = timeout
        self._slots = threading.BoundedSemaphore(settings.db_pool_size)
        self._idle = []  # list append and pop are thread-safe
        self._closed = False

    def _open(self):
        # The socket timeouts stop a stalled server from holding a request forever.
        try:
            return connect(self.settings, read_timeout=30, write_timeout=30)
        except pymysql.err.OperationalError as err:
            raise DatabaseUnavailable(f"cannot connect to the database: {err}") from err

    def _checkout(self):
        while self._idle:
            try:
                conn = self._idle.pop()
            except IndexError:
                break
            try:
                conn.ping(reconnect=False)
                return conn
            except Exception:
                # The server closed it (restart, idle timeout, KILL).
                _discard(conn)
        return self._open()

    @contextmanager
    def connection(self):
        if not self._slots.acquire(timeout=self.timeout):
            raise DatabaseUnavailable("no database connection became free in time")
        try:
            conn = self._checkout()
            reusable = False
            try:
                yield conn
                reusable = True
            except Exception:
                reusable = True
                raise
            finally:
                # Anything else (KeyboardInterrupt, thread shutdown) may leave a half-read
                # result on the socket, so that connection is dropped.
                if reusable and not self._closed and _reset(conn):
                    self._idle.append(conn)
                else:
                    _discard(conn)
        finally:
            self._slots.release()

    def close(self):
        self._closed = True
        while self._idle:
            _discard(self._idle.pop())


def _reset(conn):
    """Leaves the connection with no open transaction. False if it cannot be reused."""
    if not conn.open:
        return False
    try:
        # An error reply does not update server_status, so always roll back.
        conn.rollback()
        if not conn.server_status & SERVER_STATUS.SERVER_STATUS_AUTOCOMMIT:
            conn.autocommit(True)
        return True
    except Exception:
        return False


def _discard(conn):
    try:
        conn.close()
    except Exception:
        pass  # already closed or broken


_pool = None


def configure(settings, **options):
    """Sets the pool used by the helpers below. Opens no connection yet."""
    global _pool
    close()
    _pool = Pool(settings, **options)


def close():
    if _pool is not None:
        _pool.close()


def connection():
    if _pool is None:
        raise RuntimeError("db.configure() has not been called")
    return _pool.connection()


@contextmanager
def cursor():
    """One cursor in autocommit mode: each statement commits by itself."""
    with connection() as conn, conn.cursor() as cur:
        yield cur


@contextmanager
def transaction():
    """A cursor inside one transaction: commits on success, rolls back on any exception."""
    with connection() as conn:
        conn.begin()
        with conn.cursor() as cur:
            yield cur
        conn.commit()  # not reached on an exception; the pool then rolls back


def iso_utc(value):
    """A DATETIME column, which is always UTC, as "2026-01-31T12:00:00Z"."""
    return value.isoformat() + "Z"


def fetch_all(sql, params=()):
    with cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def fetch_one(sql, params=()):
    with cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()
