"""The genres as they were at an earlier moment, to look at (D-146). Every change is stored exactly
(core/genre_steps.py), so the past is worked out from today by going back step by step.

That happens in memory: the tables that change are copied there, and everything else is read from
the database, which is attached read-only. An answer about a single song is no step of its own; it
has a date, and one given later is left out. Songs are today's: one that was added last week is
also in the picture of last month.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from cratewise.core import genre_history, genre_space, genres
from cratewise.core.genre_steps import TABLES

MOMENTS = 40  # more can't be told apart on a slider

_SONG = (
    "id, status, genre_tag, bpm, energy, key_camelot, artist, title, mix, duration_s, filename,"
    " has_artwork, sound_x, sound_y, genre_names, genre_own, genre_public"
)


def moments(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Oldest first: how it came, then what was changed and still counts, today at the end. Of very
    many, every so many-th."""
    found = [
        {"id": r["id"], "at": r["created_at"], "what": r["what"]}
        for r in conn.execute(
            "SELECT id, created_at, what FROM genre_steps"
            " WHERE undone_at IS NULL AND flags = '[]' ORDER BY id"
        )
    ]
    if not found:
        return []
    if len(found) > MOMENTS:
        last = len(found) - 1
        found = [found[round(i * last / (MOMENTS - 1))] for i in range(MOMENTS)]
    found[-1]["id"] = genre_history.latest(conn)  # today, also if something was undone since
    return [{"id": 0, "at": None, "what": ""}, *found]


@contextmanager
def _then(db_file: Path, number: int) -> Iterator[sqlite3.Connection]:
    """A database in memory with the genres as they were right after step `number`."""
    uri = db_file.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(":memory:", isolation_level=None, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("ATTACH DATABASE ? AS now", (uri,))
        conn.execute("BEGIN")  # one state, whatever is changed meanwhile
        for t in (*TABLES, "genre_closure", "genre_steps"):
            sql = conn.execute(
                "SELECT sql FROM now.sqlite_master WHERE type = 'table' AND name = ?", (t,)
            ).fetchone()[0]
            conn.execute(sql)
            conn.execute(f"INSERT INTO main.{t} SELECT * FROM now.{t}")
        conn.execute(f"CREATE TABLE main.tracks AS SELECT {_SONG} FROM now.tracks")
        conn.execute("CREATE UNIQUE INDEX main.ux_then ON tracks (id)")
        conn.execute("CREATE INDEX main.ix_then ON track_genres (genre_id)")
        latest = genre_history.latest(conn)
        genre_history.back_to(conn, number)
        if number != latest:
            row = conn.execute(
                "SELECT created_at FROM genre_steps WHERE id = ?", (number,)
            ).fetchone()
            later = conn.execute(
                "DELETE FROM track_genres WHERE source = 'user' AND created_at > ?",
                (row[0] if row else "",),
            )
            if later.rowcount:
                genres.recompute(conn)
        yield conn


def at(db_file: Path, number: int) -> dict[str, Any]:
    """The tree with its counts, and every song with its genres, as on the maps."""
    with _then(db_file, number) as conn:
        own = conn.execute(
            "SELECT COUNT(*) FROM tracks WHERE status = 'present' AND genre_own = 1"
        ).fetchone()[0]
        return {
            "id": number,
            "tree": genres.tree_payload(conn),
            "songs": genre_space.songs(conn)["songs"],
            "own": own,
        }
