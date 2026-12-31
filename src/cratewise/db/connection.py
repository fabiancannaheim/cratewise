"""SQLite connection with the project's pragmas (docs/DATA_MODEL.md)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

PRAGMAS = (
    "PRAGMA journal_mode = WAL",
    "PRAGMA foreign_keys = ON",
    "PRAGMA synchronous = NORMAL",
    "PRAGMA busy_timeout = 30000",  # another job may be writing a lot at once
)


def utc_now() -> str:
    """Timestamp in the DB convention: ISO 8601 UTC, e.g. 2026-12-19T15:04:00Z."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(db_file: Path, *, any_thread: bool = False) -> sqlite3.Connection:
    """Open (creating if needed) the database. Transactions are explicit: see `transaction`.

    `any_thread`: the connection may be used from another thread than the one that opened
    it (never from two at once). The API needs this: FastAPI opens a request's connection
    in one worker thread and may run the endpoint in another.
    """
    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_file, isolation_level=None, check_same_thread=not any_thread)
    conn.row_factory = sqlite3.Row
    try:
        for pragma in PRAGMAS:
            conn.execute(pragma)
    except sqlite3.Error:
        conn.close()  # else a damaged file stays open and can't be put aside
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block in one write transaction; roll back on any exception. Inside another
    transaction it becomes part of that one (a failure takes back only the inner block)."""
    if conn.in_transaction:
        conn.execute("SAVEPOINT inner_block")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK TO inner_block")
            conn.execute("RELEASE inner_block")
            raise
        conn.execute("RELEASE inner_block")
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
