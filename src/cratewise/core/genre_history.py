"""Takes changes to the genre tree back, exactly (D-116). core/genre_steps.py writes them down.

The tree is strict: a step can only be taken back while its rows are as it left them; otherwise a
later step builds on it and has to go first. Answers are not: a newer answer about a song stays.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from typing import Any

from cratewise.core import genres
from cratewise.core.genre_steps import STRICT, TABLES, Change, Row, rows, step
from cratewise.db import transaction, utc_now

_LATER = "Something you changed later builds on this. Undo that first."


class HistoryError(genres.GenreError):
    """This step can't be taken back now."""


def _insert(conn: sqlite3.Connection, table: str, row: Row) -> None:
    conn.execute(
        f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
        list(row.values()),
    )


def _delete(conn: sqlite3.Connection, table: str, row: Row) -> None:
    key = TABLES[table][0]
    conn.execute(
        f"DELETE FROM {table} WHERE {' AND '.join(k + ' = ?' for k in key)}",
        [row[k] for k in key],
    )


def _take_back(conn: sqlite3.Connection, changes: dict[str, list[Change]]) -> None:
    now = {t: rows(conn, t) for t in changes}

    def current(table: str, change: Change) -> Row | None:
        some = change[0] or change[1] or {}
        row = now[table].get(tuple(some[k] for k in TABLES[table][0]))
        # A step from before an update doesn't know columns that came with it.
        return {k: v for k, v in row.items() if k in some} if row else None

    for t in STRICT:
        if any(current(t, c) != c[1] for c in changes.get(t, [])):
            raise HistoryError(_LATER)
    # Away with what the step brought. Its own rows first: whatever still hangs on a new genre
    # after that came later.
    for t in ("genre_addresses", "genre_links", "genre_map", "genre_aliases", "genre_parents"):
        for _before, after in changes.get(t, []):
            if after:
                _delete(conn, t, after)
    renamed = []
    for before, after in changes.get("genres", []):
        if after and before is None:
            gid = after["id"]
            if conn.execute(
                "SELECT 1 FROM genre_parents WHERE child_id = :g OR parent_id = :g"
                " UNION ALL SELECT 1 FROM genre_aliases WHERE genre_id = :g"
                " UNION ALL SELECT 1 FROM genre_map WHERE target_id = :g"
                " UNION ALL SELECT 1 FROM genre_links WHERE from_id = :g OR to_id = :g"
                " UNION ALL SELECT 1 FROM genre_addresses WHERE genre_id = :g",
                {"g": gid},
            ).fetchone():
                raise HistoryError(_LATER)
        elif after and before:
            renamed.append(before)
            conn.execute(  # two genres may have swapped their names
                "UPDATE genres SET name_norm = ? WHERE id = ?", (f"\0{before['id']}", before["id"])
            )
    gone = [after for before, after in changes.get("genres", []) if after and before is None]
    lenient = {
        t: [c for c in changes.get(t, []) if current(t, c) == c[1]]
        for t in ("track_genres", "kept_answers")
    }
    for t, those in lenient.items():
        for _before, after in those:
            if after:
                _delete(conn, t, after)
    for after in gone:
        _delete(conn, "genres", after)
    # Back with what was there before.
    for before, after in changes.get("genres", []):
        if before and after is None:
            _insert(conn, "genres", before)
    for before in renamed:
        conn.execute(
            f"UPDATE genres SET {', '.join(k + ' = ?' for k in before)} WHERE id = ?",
            [*before.values(), before["id"]],
        )
    for t in ("genre_parents", "genre_aliases", "genre_map", "genre_links", "genre_addresses"):
        for before, _after in changes.get(t, []):
            if before:
                _insert(conn, t, before)
    there = {
        "track_genres": ("track_id", {r[0] for r in conn.execute("SELECT id FROM tracks")}),
        "kept_answers": ("song_id", {r[0] for r in conn.execute("SELECT id FROM kept_songs")}),
    }
    for t, those in lenient.items():
        column, songs = there[t]
        for before, _after in those:
            if before and before[column] in songs:
                _insert(conn, t, before)
    for before, after in changes.get("yardstick", []):
        if before and _same_answer(conn, before, after):
            conn.execute(
                "UPDATE yardstick SET genre_id = ?, second_id = ? WHERE id = ?",
                (before["genre_id"], before["second_id"], before["id"]),
            )


def _same_answer(conn: sqlite3.Connection, before: Row, after: Row | None) -> bool:
    """The question still has the answer the step found there: only its genre moved."""
    r = conn.execute("SELECT * FROM yardstick WHERE id = ?", (before["id"],)).fetchone()
    ids = (after["genre_id"], after["second_id"]) if after else (None, None)
    return bool(r and (r["genre_id"], r["second_id"]) == ids and r["said_at"] == before["said_at"])


def _undo(
    conn: sqlite3.Connection,
    steps: Sequence[sqlite3.Row],
    what: str,
    also: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Take `steps` (newest first) back, as one new step. `also`: done before the songs' genres
    are worked out again."""
    now = utc_now()
    was = {r[0]: r[1] for r in conn.execute("SELECT id, undone_at FROM genre_steps")}
    is_now = dict(was)
    for s in steps:
        for n, before, _after in json.loads(s["flags"]):  # undoing an undo brings its steps back
            is_now[n] = before
    for s in steps:
        is_now[s["id"]] = now
    flags = [(n, was[n], is_now[n]) for n in was if was[n] != is_now[n]]
    with step(conn, what, flags):
        for s in steps:
            try:
                _take_back(conn, json.loads(s["changes"]))
            except sqlite3.IntegrityError as e:  # its name belongs to something newer
                raise HistoryError(_LATER) from e
        genres.rebuild_closure(conn)
        taken = conn.execute(
            "SELECT 1 FROM genre_aliases a JOIN genres g ON g.name_norm = a.alias_norm"
            " AND g.id != a.genre_id"
        ).fetchone()
        if taken or genres.check_tree(conn):
            raise HistoryError(_LATER)
        conn.executemany(
            "UPDATE genre_steps SET undone_at = ? WHERE id = ?", [(a, n) for n, _b, a in flags]
        )
        if also:
            also()
        genres.recompute(conn)
    return {"step": latest(conn), "what": what}


def undo(conn: sqlite3.Connection, number: int) -> dict[str, Any]:
    """Take one step back. Undoing an undo brings the change again."""
    with transaction(conn):
        s = conn.execute("SELECT * FROM genre_steps WHERE id = ?", (number,)).fetchone()
        if s is None:
            raise LookupError(f"No step {number}.")
        if s["undone_at"]:
            raise HistoryError("This was already undone.")
        plain = s["what"].removeprefix("Undone: ").removeprefix("Again: ")
        again = s["what"].startswith("Undone: ")
        return _undo(conn, [s], f"{'Again' if again else 'Undone'}: {plain}")


def back_to(
    conn: sqlite3.Connection, number: int, also: Callable[[], None] | None = None
) -> dict[str, Any]:
    """The tree as it was right after step `number` (0: before the first one), as one step.
    Everything since is reversed one by one, what was undone meanwhile included."""
    with transaction(conn):
        if (
            number
            and not conn.execute("SELECT 1 FROM genre_steps WHERE id = ?", (number,)).fetchone()
        ):
            raise LookupError(f"No step {number}.")
        steps = conn.execute(
            "SELECT * FROM genre_steps WHERE id > ? ORDER BY id DESC", (number,)
        ).fetchall()
        if not steps:
            return {"step": latest(conn), "what": ""}
        return _undo(conn, steps, f"Undone: everything after step {number}", also)


def latest(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT IFNULL(MAX(id), 0) FROM genre_steps").fetchone()[0])


def history(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    """Newest first. `songs`: how many songs' answers the step touched."""
    out = []
    for r in conn.execute("SELECT * FROM genre_steps ORDER BY id DESC LIMIT ?", (limit,)):
        touched = {
            (b or a)["track_id"] for b, a in json.loads(r["changes"]).get("track_genres", [])
        }
        out.append(
            {"id": r["id"], "what": r["what"], "at": r["created_at"], "songs": len(touched),
             "undone": r["undone_at"] is not None, "is_undo": r["flags"] != "[]"}
        )  # fmt: skip
    return out
