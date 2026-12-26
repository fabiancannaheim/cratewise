"""Playlists the user makes (M22, D-052): create, rename, add tracks, order, remove.

An entry names one file of the library. When that file is removed as a duplicate, the entry
moves to the kept copy, and back when the removal is undone. Music files are never touched.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from cratewise.core.playlists import PlaylistError
from cratewise.db import transaction, utc_now

OWN = "own"
MAX_NAME = 200
MAX_TRACKS = 20_000


class PlaylistChanged(PlaylistError):
    """The page showed an older state of the playlist."""


def _name(name: str) -> str:
    text = " ".join(name.split())
    if not text:
        raise PlaylistError("A playlist needs a name.")
    if len(text) > MAX_NAME:
        raise PlaylistError(f"That name is too long ({MAX_NAME} characters at most).")
    return text


def _check_own(conn: sqlite3.Connection, playlist_id: int) -> None:
    row = conn.execute("SELECT source FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
    if row is None:
        raise PlaylistError("This playlist doesn't exist any more.")
    if row[0] != OWN:
        raise PlaylistError("Imported playlists can't be changed. Make your own copy first.")


def create(conn: sqlite3.Connection, name: str, track_ids: Sequence[int] = ()) -> int:
    name = _name(name)
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO playlists (source, name, track_count, imported_at) VALUES (?, ?, 0, ?)",
            (OWN, name, utc_now()),
        )
        playlist_id = int(cur.lastrowid or 0)
        _append(conn, playlist_id, track_ids)
    return playlist_id


def rename(conn: sqlite3.Connection, playlist_id: int, name: str) -> None:
    name = _name(name)
    with transaction(conn):
        _check_own(conn, playlist_id)
        conn.execute("UPDATE playlists SET name = ? WHERE id = ?", (name, playlist_id))


def add(conn: sqlite3.Connection, playlist_id: int, track_ids: Sequence[int]) -> dict[str, int]:
    """Append tracks in this order. One that is in the playlist already isn't added again."""
    with transaction(conn):
        _check_own(conn, playlist_id)
        return _append(conn, playlist_id, track_ids)


def _append(conn: sqlite3.Connection, playlist_id: int, ids: Sequence[int]) -> dict[str, int]:
    have = {
        r[0]
        for r in conn.execute(
            "SELECT track_id FROM playlist_items WHERE playlist_id = ?", (playlist_id,)
        )
    }
    (at,) = conn.execute(
        "SELECT COALESCE(MAX(position) + 1, 0) FROM playlist_items WHERE playlist_id = ?",
        (playlist_id,),
    ).fetchone()
    wanted = list(dict.fromkeys(ids))
    new = [i for i in wanted if i not in have]
    if at + len(new) > MAX_TRACKS:
        raise PlaylistError(f"A playlist can hold {MAX_TRACKS:,} tracks at most.")
    now, added = utc_now(), 0
    for tid in new:
        t = conn.execute(
            "SELECT artist, title, mix, album, isrc, duration_s, filename FROM tracks"
            " WHERE id = ? AND status = 'present'",
            (tid,),
        ).fetchone()
        if t is None:
            continue
        artists = json.dumps([t["artist"]] if t["artist"] else [], ensure_ascii=False)
        conn.execute(
            "INSERT INTO playlist_items (playlist_id, position, artist, artists, title, mix,"
            " album, isrc, duration_s, added_at, track_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (playlist_id, at + added, t["artist"], artists, t["title"] or t["filename"], t["mix"],
             t["album"], t["isrc"], t["duration_s"], now, tid),
        )  # fmt: skip
        added += 1
    _count(conn, playlist_id)
    return {"added": added, "already": len(wanted) - len(new)}


def arrange(
    conn: sqlite3.Connection, playlist_id: int, positions: Sequence[int], expected: int
) -> None:
    """Keep the entries at these positions, in this order; the others leave the playlist.
    `expected`: how many entries the page showed, so an old page can't throw out new ones."""
    with transaction(conn):
        _check_own(conn, playlist_id)
        rows = {
            r["position"]: tuple(r)
            for r in conn.execute(
                "SELECT position, external_id, artist, artists, title, mix, album, isrc,"
                " duration_s, url, added_at, track_id, swapped_from FROM playlist_items"
                " WHERE playlist_id = ?",
                (playlist_id,),
            )
        }
        if (
            len(rows) != expected
            or len(set(positions)) != len(positions)
            or not set(positions) <= set(rows)
        ):
            raise PlaylistChanged("The playlist changed in the meantime. Here is the new state.")
        conn.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (playlist_id,))
        conn.executemany(
            "INSERT INTO playlist_items (playlist_id, position, external_id, artist, artists,"
            " title, mix, album, isrc, duration_s, url, added_at, track_id, swapped_from)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(playlist_id, n, *rows[p][1:]) for n, p in enumerate(positions)],
        )
        _count(conn, playlist_id)


def _count(conn: sqlite3.Connection, playlist_id: int) -> None:
    conn.execute(
        "UPDATE playlists SET track_count ="
        " (SELECT COUNT(*) FROM playlist_items WHERE playlist_id = ?) WHERE id = ?",
        (playlist_id, playlist_id),
    )


def owned_tracks(items: Sequence[dict[str, Any]]) -> list[int]:
    """The user's files for the songs of a matched playlist, in its order."""
    return [
        int(it["match"]["track"]["id"])
        for it in items
        if it["match"]["status"] in ("owned", "owned_edit") and it["match"]["track"]
    ]


# ---------------------------------------------------------------------- duplicates


def swap_to_keeper(conn: sqlite3.Connection, group_id: int) -> int:
    """A duplicate group was resolved: entries of the removed copies name the kept one."""
    cur = conn.execute(
        """UPDATE playlist_items SET swapped_from = track_id, track_id =
             (SELECT keeper_track_id FROM duplicate_groups WHERE id = :g)
           WHERE (SELECT keeper_track_id FROM duplicate_groups WHERE id = :g) IS NOT NULL
             AND track_id IN (
               SELECT m.track_id FROM duplicate_members m
               JOIN duplicate_groups g ON g.id = m.group_id
               JOIN tracks t ON t.id = m.track_id
               WHERE m.group_id = :g AND m.track_id != g.keeper_track_id
                 AND t.status = 'quarantined')""",
        {"g": group_id},
    )
    return cur.rowcount


def swap_back(conn: sqlite3.Connection, restored_track_id: int) -> int:
    """A removed copy came back (undo): its entries name it again."""
    cur = conn.execute(
        "UPDATE playlist_items SET track_id = swapped_from, swapped_from = NULL"
        " WHERE swapped_from = ?",
        (restored_track_id,),
    )
    return cur.rowcount
