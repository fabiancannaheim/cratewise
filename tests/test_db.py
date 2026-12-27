import sqlite3
from pathlib import Path

import pytest

from cratewise.db import (
    DatabaseTooNewError,
    MigrationError,
    connect,
    current_version,
    migrate,
    open_database,
    transaction,
    utc_now,
)
from cratewise.db.migrate import Migration, builtin_migrations

V1_TABLES = {
    "library_roots",
    "tracks",
    "tracks_fts",
    "analysis_runs",
    "jobs",
    "job_errors",
    "duplicate_groups",
    "duplicate_members",
    "issues",
    "action_log",
    "settings",
    "schema_migrations",
}


def tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_pragmas(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite3")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30000


def test_fresh_database_gets_all_v1_tables(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "db.sqlite3")
    assert tables(conn) >= V1_TABLES
    assert current_version(conn) == len(builtin_migrations())
    # No backup for a brand-new database.
    assert not list(tmp_path.glob("*.bak-*"))


def test_rerunning_migrations_is_a_no_op(tmp_path: Path) -> None:
    db = tmp_path / "db.sqlite3"
    open_database(db).close()
    conn = open_database(db)
    assert migrate(conn) == []
    assert not list(tmp_path.glob("*.bak-*"))


def test_database_from_newer_version_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "db.sqlite3"
    conn = open_database(db)
    conn.execute("INSERT INTO schema_migrations VALUES (999, ?)", (utc_now(),))
    conn.close()
    with pytest.raises(DatabaseTooNewError, match="999"):
        open_database(db)


def test_backup_before_migrating_existing_database(tmp_path: Path) -> None:
    db = tmp_path / "db.sqlite3"
    conn = connect(db)
    v1 = Migration(1, "one", "CREATE TABLE a (x INTEGER);")
    migrate(conn, [v1])
    conn.execute("INSERT INTO a VALUES (42)")
    v2 = Migration(2, "two", "ALTER TABLE a ADD COLUMN y TEXT;")
    assert migrate(conn, [v1, v2]) == [2]
    backup = tmp_path / "db.sqlite3.bak-1"
    assert backup.is_file()
    old = sqlite3.connect(backup)
    assert old.execute("SELECT x FROM a").fetchall() == [(42,)]
    assert [r[1] for r in old.execute("PRAGMA table_info(a)")] == ["x"]
    old.close()


def test_failed_migration_rolls_back(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite3")
    v1 = Migration(1, "one", "CREATE TABLE a (x INTEGER);")
    bad = Migration(2, "bad", "CREATE TABLE b (x INTEGER); INSERT INTO nope VALUES (1);")
    migrate(conn, [v1])
    with pytest.raises(MigrationError, match="0002_bad"):
        migrate(conn, [v1, bad])
    assert current_version(conn) == 1
    assert "b" not in tables(conn)
    assert not conn.in_transaction


def test_builtin_migrations_are_numbered_without_gaps() -> None:
    versions = [m.version for m in builtin_migrations()]
    assert versions == list(range(1, len(versions) + 1))


def _insert_track(conn: sqlite3.Connection, root_id: int, path: str, **cols: object) -> int:
    names = ["root_id", "path", "path_key", *cols]
    values = [root_id, path, path.lower(), *cols.values()]
    sql = f"INSERT INTO tracks ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
    cur = conn.execute(sql, values)
    return int(cur.lastrowid or 0)


@pytest.fixture
def db(tmp_path: Path) -> sqlite3.Connection:
    conn = open_database(tmp_path / "db.sqlite3")
    conn.execute(
        "INSERT INTO library_roots (id, path, path_key, added_at) VALUES (1, 'M', 'm', ?)",
        (utc_now(),),
    )
    return conn


def fts(conn: sqlite3.Connection, query: str) -> list[int]:
    rows = conn.execute("SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH ?", (query,))
    return [r[0] for r in rows]


def test_full_text_search_follows_inserts_updates_deletes(db: sqlite3.Connection) -> None:
    tid = _insert_track(
        db, 1, "M/bjork.flac", artist="Björk", title="Jóga", mix="Ø Remix", filename="bjork.flac"
    )
    assert fts(db, "bjork") == [tid]  # accents ignored
    assert fts(db, "joga") == [tid]
    db.execute("UPDATE tracks SET title = 'Hyperballad' WHERE id = ?", (tid,))
    assert fts(db, "joga") == []
    assert fts(db, "hyperballad") == [tid]
    db.execute("UPDATE tracks SET bpm = 125 WHERE id = ?", (tid,))  # non-text update
    assert fts(db, "hyperballad") == [tid]
    db.execute("DELETE FROM tracks WHERE id = ?", (tid,))
    assert fts(db, "hyperballad") == []


def test_deleting_a_root_cascades_but_keeps_action_history(db: sqlite3.Connection) -> None:
    tid = _insert_track(db, 1, "M/a.mp3")
    now = utc_now()
    db.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status) VALUES (?, 'x', 1, 'ok')",
        (tid,),
    )
    db.execute(
        "INSERT INTO issues (track_id, kind, severity, created_at) VALUES (?, 'k', 'info', ?)",
        (tid, now),
    )
    db.execute(
        "INSERT INTO action_log (batch_id, action, track_id, src_path, created_at) "
        "VALUES ('b', 'quarantine', ?, 'M/a.mp3', ?)",
        (tid, now),
    )
    db.execute("DELETE FROM library_roots WHERE id = 1")
    assert db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM issues").fetchone()[0] == 0
    row = db.execute("SELECT track_id, src_path FROM action_log").fetchone()
    assert tuple(row) == (None, "M/a.mp3")


def test_unicode_paths_are_stored_exactly(db: sqlite3.Connection) -> None:
    path = "M/坂本龍一 - 戦場のメリークリスマス 🔥.mp3"
    tid = _insert_track(db, 1, path)
    assert db.execute("SELECT path FROM tracks WHERE id = ?", (tid,)).fetchone()[0] == path


def test_transaction_rolls_back_on_error(db: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError), transaction(db):
        _insert_track(db, 1, "M/a.mp3")
        raise RuntimeError("boom")
    assert db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0
