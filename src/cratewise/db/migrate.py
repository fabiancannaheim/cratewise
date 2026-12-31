"""Numbered SQL migrations (docs/DATA_MODEL.md -> Migrations).

Files: src/cratewise/db/migrations/NNNN_description.sql, applied in order, each in its
own transaction. Released migrations are never edited; add a new file instead.
Statements that can't run inside a transaction (VACUUM, PRAGMA foreign_keys) don't
belong in migrations.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from cratewise.db.connection import connect, utc_now

_FILENAME_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class MigrationError(RuntimeError):
    pass


class DatabaseTooNewError(MigrationError):
    """The DB was created by a newer Cratewise than the one running."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def builtin_migrations() -> list[Migration]:
    found: list[Migration] = []
    for entry in files("cratewise.db.migrations").iterdir():
        m = _FILENAME_RE.match(entry.name)
        if m:
            found.append(Migration(int(m[1]), m[2], entry.read_text(encoding="utf-8")))
    found.sort(key=lambda mig: mig.version)
    expected = list(range(1, len(found) + 1))
    if [mig.version for mig in found] != expected:
        raise MigrationError(f"migration numbers must be 1..N without gaps: {found!r}")
    return found


def current_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if row is None:
        return 0
    (version,) = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    return int(version)


def _db_file(conn: sqlite3.Connection) -> Path | None:
    for row in conn.execute("PRAGMA database_list"):
        if row[1] == "main" and row[2]:
            return Path(row[2])
    return None


def backup_database(conn: sqlite3.Connection, version: int) -> Path | None:
    """Copy the DB to <file>.bak-<version> using SQLite's online backup."""
    db_file = _db_file(conn)
    if db_file is None:  # in-memory database
        return None
    target = db_file.with_name(f"{db_file.name}.bak-{version}")
    if target.exists():
        stamp = utc_now().replace(":", "").replace("-", "")
        target = db_file.with_name(f"{db_file.name}.bak-{version}-{stamp}")
    copy_database(conn, target)
    return target


def copy_database(conn: sqlite3.Connection, target: Path) -> None:
    """A complete copy, made next to the target first so an old copy is never half replaced."""
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    dst = sqlite3.connect(part)
    try:
        conn.backup(dst)
    finally:
        dst.close()
    part.replace(target)


def migrate(conn: sqlite3.Connection, migrations: list[Migration] | None = None) -> list[int]:
    """Apply pending migrations; return the versions applied (empty = already current)."""
    if migrations is None:
        migrations = builtin_migrations()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    current = current_version(conn)
    latest = max((m.version for m in migrations), default=0)
    if current > latest:
        raise DatabaseTooNewError(
            f"The database is at schema version {current}, but this Cratewise only knows "
            f"up to {latest}. Please update Cratewise."
        )
    pending = [m for m in migrations if m.version > current]
    if not pending:
        return []
    if current > 0:
        backup_database(conn, current)

    applied: list[int] = []
    for m in pending:
        script = (
            f"BEGIN;\n{m.sql}\n;\n"
            f"INSERT INTO schema_migrations (version, applied_at) "
            f"VALUES ({m.version}, '{utc_now()}');\nCOMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"migration {m.version:04d}_{m.name} failed: {e}") from e
        applied.append(m.version)
    return applied


def open_database(db_file: Path) -> sqlite3.Connection:
    """Connect and bring the schema up to date."""
    conn = connect(db_file)
    try:
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn
