"""Writes down every change to the genre tree, so that core/genre_history.py can take it back
(D-116). A step is what the user did, however many rows that touched: the rows of the tree, of the
map from outside names and of the user's own answers, before and after. A step made of several (a
game's proposal) is stored as one."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from cratewise.db import transaction, utc_now

Row = dict[str, Any]
Change = tuple[Row | None, Row | None]  # before, after
Flag = tuple[int, str | None, str | None]  # step, its undone_at before and after

# table -> (key, which rows, columns that are derived)
STRICT = {
    "genres": (("id",), "1", ()),
    "genre_parents": (("child_id", "parent_id"), "1", ()),
    "genre_aliases": (("id",), "1", ()),
    "genre_map": (("id",), "1", ()),
    "genre_links": (("from_id", "to_id", "kind"), "1", ()),
    "genre_addresses": (("genre_id",), "1", ()),
}
ANSWERS = {
    "track_genres": (
        ("track_id", "genre_id", "source"),
        "source IN ('user', 'library')",
        ("shown",),
    ),
    "kept_answers": (("id",), "genre_id IS NOT NULL", ()),
    "yardstick": (("id",), "genre_id IS NOT NULL OR second_id IS NOT NULL", ()),
}
TABLES = STRICT | ANSWERS


def rows(conn: sqlite3.Connection, table: str) -> dict[tuple[Any, ...], Row]:
    key, where, derived = TABLES[table]
    out = {}
    for r in conn.execute(f"SELECT * FROM {table} WHERE {where}"):
        row = {k: r[k] for k in r.keys() if k not in derived}  # noqa: SIM118 (sqlite3.Row)
        out[tuple(row[k] for k in key)] = row
    return out


@contextmanager
def step(conn: sqlite3.Connection, what: str, flags: Sequence[Flag] = ()) -> Iterator[None]:
    """Everything done inside is one step. Steps inside a step become part of it."""
    with transaction(conn):
        last = conn.execute("SELECT IFNULL(MAX(id), 0) FROM genre_steps").fetchone()[0]
        before = {t: rows(conn, t) for t in TABLES}
        yield
        changes: dict[str, list[Change]] = {}
        for t, old in before.items():
            new = rows(conn, t)
            found = [
                (old.get(k), new.get(k))
                for k in old.keys() | new.keys()
                if old.get(k) != new.get(k)
            ]
            if found:
                changes[t] = found
        conn.execute("DELETE FROM genre_steps WHERE id > ?", (last,))
        if changes or flags:
            conn.execute(
                "INSERT INTO genre_steps (what, changes, flags, created_at) VALUES (?, ?, ?, ?)",
                (what, json.dumps(changes, ensure_ascii=False), json.dumps(list(flags)),
                 utc_now()),
            )  # fmt: skip
