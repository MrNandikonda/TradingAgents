"""The SQLite layer: schema, meta, transactions, threads and migrations."""

from __future__ import annotations

import os
import sqlite3
import stat
import threading
from pathlib import Path
from typing import List

import pytest

from counterthesis import db as db_module
from counterthesis.db import SCHEMA_VERSION, Database, DatabaseError

TABLES = {
    "meta", "settings", "secrets", "runs", "run_sections", "run_agents", "run_events",
    "price_cache", "price_cache_meta", "license", "watchlists", "schedules", "batches",
    "api_tokens", "webhooks",
}


@pytest.fixture
def database(tmp_path: Path) -> Database:
    database = Database(tmp_path / "data" / "counterthesis.db")
    database.initialize()
    return database


def _tables(database: Database) -> set:
    return {row["name"] for row in database.query("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_initialize_creates_the_schema_and_install_identity(database: Database) -> None:
    assert TABLES <= _tables(database)
    assert database.get_meta("schema_version") == str(SCHEMA_VERSION)
    assert len(database.get_meta("install_id") or "") == 32
    assert (database.get_meta("first_launch_at") or "").endswith("Z")
    assert database.scalar("PRAGMA journal_mode") == "wal"
    assert database.scalar("PRAGMA foreign_keys") == 1
    assert database.scalar("PRAGMA busy_timeout") == 10_000


def test_initialize_is_idempotent_and_keeps_data(database: Database) -> None:
    install_id = database.get_meta("install_id")
    first_launch = database.get_meta("first_launch_at")
    database.execute("INSERT INTO settings (key, value, updated_at) VALUES ('budget', '{}', 'now')")
    database.initialize()
    reopened = Database(database.path)
    reopened.initialize()
    assert reopened.get_meta("install_id") == install_id
    assert reopened.get_meta("first_launch_at") == first_launch
    assert reopened.scalar("SELECT COUNT(*) FROM settings") == 1
    assert _tables(reopened) == _tables(database)


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX notion")
def test_the_database_file_is_private(database: Database) -> None:
    assert stat.S_IMODE(database.path.stat().st_mode) == 0o600


def test_a_transaction_commits_as_a_whole_or_not_at_all(database: Database) -> None:
    with database.transaction():
        database.set_meta("a", "1")
        database.set_meta("b", "2")
    with pytest.raises(RuntimeError):
        with database.transaction():
            database.set_meta("a", "changed")
            raise RuntimeError("stop")
    assert (database.get_meta("a"), database.get_meta("b")) == ("1", "2")


def test_a_nested_transaction_joins_the_outer_one(database: Database) -> None:
    with pytest.raises(RuntimeError):
        with database.transaction():
            with database.transaction():
                database.set_meta("inner", "1")
            raise RuntimeError("the outer block fails after the inner one ended")
    assert database.get_meta("inner") is None


def test_foreign_keys_cascade(database: Database) -> None:
    database.execute(
        "INSERT INTO runs (id, ticker, trade_date, status, source, params_json, created_at) "
        "VALUES ('run_1', 'NVDA', '2026-12-17', 'queued', 'manual', '{}', '2026-12-18T00:00:00Z')"
    )
    database.execute("INSERT INTO run_events (run_id, seq, ts, type, data) VALUES ('run_1', 1, 't', 'message', '{}')")
    with pytest.raises(sqlite3.IntegrityError):
        database.execute("INSERT INTO run_events (run_id, seq, ts, type, data) VALUES ('nope', 1, 't', 'message', '{}')")
    database.execute("DELETE FROM runs WHERE id = 'run_1'")
    assert database.scalar("SELECT COUNT(*) FROM run_events") == 0


def test_each_thread_gets_its_own_connection_and_writers_queue(database: Database) -> None:
    connections: List[sqlite3.Connection] = []
    errors: List[BaseException] = []

    def work(index: int) -> None:
        try:
            connections.append(database.connection())
            for step in range(25):
                with database.transaction():
                    current = int(database.get_meta("counter") or 0)
                    database.set_meta("counter", str(current + 1))
        except BaseException as exc:  # surfaced through the assertion below
            errors.append(exc)
        finally:
            database.close_thread()

    threads = [threading.Thread(target=work, args=(index,)) for index in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert errors == []
    assert len({id(connection) for connection in connections}) == 6
    assert database.get_meta("counter") == "150"


def test_close_then_use_reopens(database: Database) -> None:
    database.set_meta("kept", "yes")
    database.close()
    assert database.get_meta("kept") == "yes"


def test_a_database_from_a_newer_version_is_refused(database: Database) -> None:
    database.set_meta("schema_version", str(SCHEMA_VERSION + 1))
    database.close()
    with pytest.raises(DatabaseError) as refusal:
        Database(database.path).initialize()
    assert "newer version" in str(refusal.value) and "CT_DATA_DIR" in str(refusal.value)


def test_an_older_database_is_migrated_step_by_step(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    def add_column(connection: sqlite3.Connection) -> None:
        connection.execute("ALTER TABLE runs ADD COLUMN migrated_marker TEXT")

    monkeypatch.setattr(db_module, "SCHEMA_VERSION", SCHEMA_VERSION + 1)
    monkeypatch.setitem(db_module.MIGRATIONS, SCHEMA_VERSION, add_column)
    database.close()
    upgraded = Database(database.path)
    upgraded.initialize()
    assert upgraded.get_meta("schema_version") == str(SCHEMA_VERSION + 1)
    assert "migrated_marker" in {row["name"] for row in upgraded.query("PRAGMA table_info(runs)")}


def test_a_missing_migration_is_an_error_not_a_guess(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db_module, "SCHEMA_VERSION", SCHEMA_VERSION + 1)
    database.close()
    with pytest.raises(DatabaseError):
        Database(database.path).initialize()
