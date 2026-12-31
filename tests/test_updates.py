"""A library made with any earlier database version comes through the update whole (G13).

Every table gets a row in the old version; after the update it must still be there, with the same
values, and the app's start must work with it.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import genres, labels, traits
from cratewise.db import connect, current_version, migrate
from cratewise.db.migrate import builtin_migrations

LATEST = builtin_migrations()[-1].version
# What an update changes on purpose: (table, column) -> why.
CHANGED = {
    ("tracks", "true_peak_db"): "0003: the same value, now called peak_db",
    ("track_traits", "peak_time"): "0034: moved to a table for every scale",
}
# Columns with rules of their own.
VALUES: dict[str, Any] = {
    "end_ms": 2,
    "share": 0.5,
    "artists": '["ü"]',
    "extra": "{}",
    "data": "{}",
}
ONE_OF = "(genre_id IS NOT NULL) + (label_id IS NOT NULL)"  # an answer is about one thing


def _tables(conn: sqlite3.Connection) -> list[str]:
    sql = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    skip = ("tracks_fts", "schema_migrations")
    return [r[0] for r in conn.execute(sql + " ORDER BY rowid") if not r[0].startswith(skip)]


def _fill(conn: sqlite3.Connection) -> None:
    """Two rows in every table that has none yet; links go to the first or second of others."""
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in _tables(conn):
        if conn.execute(f"SELECT EXISTS (SELECT 1 FROM {table})").fetchone()[0]:
            continue
        (sql,) = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
        links = {r["from"]: r["table"] for r in conn.execute(f"PRAGMA foreign_key_list({table})")}
        for n in (1, 2):
            row: dict[str, Any] = {}
            used: dict[str, int] = {}
            for c in conn.execute(f"PRAGMA table_info({table})"):
                name, kind = c["name"], c["type"].upper()
                one_of = re.search(rf"\b{name}\s+IN\s*\(\s*'([^']+)'", sql)
                if name in links:  # two links to one table: to different rows of it
                    used[links[name]] = nth = used.get(links[name], n - 1) + 1
                    row[name] = (nth - 1) % 2 + 1
                elif name in VALUES:
                    row[name] = VALUES[name]
                elif one_of:
                    row[name] = one_of[1]
                elif kind == "BLOB":
                    row[name] = bytes([n, 2, 3, 4])
                elif kind == "INTEGER" and c["pk"]:
                    row[name] = n
                elif kind in ("INTEGER", "REAL"):
                    row[name] = n if name.endswith("_id") else 1
                elif name.endswith("_at") or name == "at":
                    row[name] = "2026-01-02T03:04:05Z"
                else:
                    row[name] = f"ü {name} {n}"
            if ONE_OF in sql:
                row |= {"label_id": None, "field": None}
            if "(second IS NULL)" in sql:
                row["second"] = None  # only a mix has two
            marks = ",".join("?" * len(row))
            conn.execute(
                f"INSERT INTO {table} ({','.join(row)}) VALUES ({marks})", (*row.values(),)
            )
    conn.execute("PRAGMA foreign_keys = ON")
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def _rows(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]


@pytest.mark.parametrize("version", range(1, LATEST))
def test_nothing_gets_lost(tmp_path: Path, version: int) -> None:
    file = tmp_path / "cratewise.sqlite3"
    with closing(connect(file)) as conn:
        migrate(conn, [m for m in builtin_migrations() if m.version <= version])
        _fill(conn)
        was = {t: _rows(conn, t) for t in _tables(conn)}
        migrate(conn)
        assert current_version(conn) == LATEST
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        there = set(_tables(conn))
        for table, rows in was.items():
            assert table in there, table
            now = _rows(conn, table)
            for r in rows:
                kept = {k: v for k, v in r.items() if (table, k) not in CHANGED}
                other = [{k: (v, n.get(k)) for k, v in kept.items() if n.get(k) != v} for n in now]
                assert {} in other, (table, min(other, key=len, default="gone"))
        genres.ensure_seeded(conn)
        labels.ensure_seeded(conn)
        genres.ensure_layers(conn)
        traits.ensure(conn)
    with closing(connect(tmp_path / f"cratewise.sqlite3.bak-{version}")) as old:
        assert current_version(old) == version  # the copy made before the update
        assert _rows(old, "tracks") == was["tracks"]
