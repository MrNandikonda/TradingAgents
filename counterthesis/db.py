"""SQLite persistence: one connection per thread, WAL, explicit transactions.

Worker threads write while the event loop and the request thread pool read.
WAL lets readers proceed during a write, ``busy_timeout`` queues concurrent
writers, and :meth:`Database.transaction` takes the write lock up front
(``BEGIN IMMEDIATE``) so a read-then-write sequence can never deadlock.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from importlib import resources
from pathlib import Path
from typing import Any

from counterthesis.contracts import iso_now

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

# Version N -> statements that take a version N database to N + 1. Add an
# entry (and bump SCHEMA_VERSION) whenever schema.sql changes a table.
MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {}

Params = Sequence[Any] | dict[str, Any]


class DatabaseError(RuntimeError):
    """The database cannot be used by this version of the app."""


def load_schema() -> str:
    return resources.files("counterthesis").joinpath("schema.sql").read_text(encoding="utf-8")


class Database:
    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 10_000) -> None:
        self._path = Path(path)
        self._busy_timeout_ms = busy_timeout_ms
        self._local = threading.local()
        self._lock = threading.Lock()
        self._connections: dict[int, tuple[threading.Thread, sqlite3.Connection]] = {}

    @property
    def path(self) -> Path:
        return self._path

    # -- connections -------------------------------------------------------

    def connection(self) -> sqlite3.Connection:
        """This thread's connection, opened on first use."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._open()
            self._local.conn = conn
            with self._lock:
                self._close_dead_threads()
                self._connections[threading.get_ident()] = (threading.current_thread(), conn)
        return conn

    def _open(self) -> sqlite3.Connection:
        # check_same_thread is off only so close() can run from another thread;
        # each connection is still used by the one thread that opened it.
        conn = sqlite3.connect(
            str(self._path),
            timeout=self._busy_timeout_ms / 1000,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {int(self._busy_timeout_ms)}")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    def _close_dead_threads(self) -> None:
        for ident, (thread, conn) in list(self._connections.items()):
            if not thread.is_alive():
                self._connections.pop(ident, None)
                _close_quietly(conn)

    def close_thread(self) -> None:
        """Close the calling thread's connection (call when a worker ends)."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            return
        self._local.conn = None
        with self._lock:
            self._connections.pop(threading.get_ident(), None)
        _close_quietly(conn)

    def close(self) -> None:
        """Close every connection. A later call reopens lazily."""
        with self._lock:
            connections = list(self._connections.values())
            self._connections.clear()
        for _, conn in connections:
            _close_quietly(conn)
        self._local = threading.local()

    # -- statements --------------------------------------------------------

    def execute(self, sql: str, params: Params = ()) -> sqlite3.Cursor:
        return self.connection().execute(sql, params)

    def query(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        return self.connection().execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self.connection().execute(sql, params).fetchone()
        return row

    def scalar(self, sql: str, params: Params = ()) -> Any:
        row = self.connection().execute(sql, params).fetchone()
        return row[0] if row is not None else None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block atomically. Nested use joins the outer transaction."""
        conn = self.connection()
        if conn.in_transaction:
            yield conn
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")

    # -- schema and meta ---------------------------------------------------

    def initialize(self) -> None:
        """Create or upgrade the schema. Safe to call on every start."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        _create_private_file(self._path)
        conn = self.connection()
        conn.execute("PRAGMA journal_mode = WAL")
        # Existing databases are migrated first: schema.sql may index columns
        # that only a migration adds to an older table.
        self._migrate(conn)
        conn.executescript(load_schema())
        with self.transaction():
            self.set_meta("schema_version", str(SCHEMA_VERSION))
            if self.get_meta("install_id") is None:
                self.set_meta("install_id", uuid.uuid4().hex)
            if self.get_meta("first_launch_at") is None:
                self.set_meta("first_launch_at", iso_now())

    def _migrate(self, conn: sqlite3.Connection) -> None:
        has_meta = self.scalar("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'")
        stored = self.get_meta("schema_version") if has_meta else None
        if stored is None:
            return
        version = int(stored)
        if version > SCHEMA_VERSION:
            raise DatabaseError(
                f"The database at {self._path} was created by a newer version of Counterthesis "
                f"(schema {version}, this version understands {SCHEMA_VERSION}). "
                "Upgrade Counterthesis or point CT_DATA_DIR at a different directory."
            )
        while version < SCHEMA_VERSION:
            migrate = MIGRATIONS.get(version)
            if migrate is None:
                raise DatabaseError(f"No migration from database schema {version} is available.")
            with self.transaction():
                migrate(conn)
                version += 1
                self.set_meta("schema_version", str(version))
            logger.info("Upgraded the database to schema %d", version)

    def get_meta(self, key: str) -> str | None:
        value: str | None = self.scalar("SELECT value FROM meta WHERE key = ?", (key,))
        return value

    def set_meta(self, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def _create_private_file(path: Path) -> None:
    """Create the database file readable by its owner only (best effort)."""
    try:
        os.close(os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        return


def _close_quietly(conn: sqlite3.Connection) -> None:
    try:
        conn.close()
    except sqlite3.Error:
        logger.debug("Closing a database connection failed", exc_info=True)
