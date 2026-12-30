"""The shopping list: songs to get, from friends' libraries (M35 F6) and new releases (D-132)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from cratewise.core.matching import fold
from cratewise.core.playlist_export import (
    bandcamp_search,
    beatport_search,
    search_query,
    song_label,
)
from cratewise.core.playlist_match import (
    item_keys,
    library_index,
    load_decisions,
    match_item,
    want_of,
)
from cratewise.db import transaction, utc_now

UNDO_DAYS = 1


def keys_of(song: dict[str, Any]) -> list[str]:
    """Names of the song; the first one is stored."""
    plain = " | ".join(fold(song.get(k) or "") for k in ("artist", "title", "mix"))
    return item_keys(song) or [f"text:{plain}"]


def listed(conn: sqlite3.Connection) -> dict[str, int]:
    """The songs on the list: key -> number."""
    return {
        r[0]: r[1]
        for r in conn.execute("SELECT item_key, id FROM wishlist WHERE removed_at IS NULL")
    }


def add_from_friend(
    conn: sqlite3.Connection, friend_id: int, songs: Sequence[int]
) -> list[int] | None:
    """Put these songs of a friend on the list; those that weren't on it yet are returned.
    None: the friend or a song isn't there any more."""
    friend = conn.execute(
        "SELECT load_id, coalesce(own_name, name) AS name FROM friends WHERE id = ?", (friend_id,)
    ).fetchone()
    if friend is None:
        return None
    rows = []
    for i in dict.fromkeys(songs):
        r = conn.execute(
            "SELECT artist, title, mix, album, label, isrc, duration_s, bpm, key_camelot"
            " FROM friend_tracks WHERE id = ? AND load_id = ?",
            (i, friend["load_id"]),
        ).fetchone()
        if r is None:
            return None
        rows.append(dict(r))
    return add(conn, rows, friend["name"])


def add(
    conn: sqlite3.Connection, rows: Sequence[dict[str, Any]], from_name: str | None = None
) -> list[int]:
    """Songs with the columns artist to key_camelot, in that order. Those new on the list."""
    new = []
    with transaction(conn):
        _forget(conn)
        have = listed(conn)
        for r in rows:
            keys = keys_of(r)
            if any(k in have for k in keys):
                continue
            conn.execute("DELETE FROM wishlist WHERE item_key = ?", (keys[0],))  # taken off before
            cur = conn.execute(
                "INSERT INTO wishlist (item_key, artist, title, mix, album, label, isrc,"
                " duration_s, bpm, key_camelot, from_name, added_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (keys[0], *r.values(), from_name, utc_now()),
            )
            have[keys[0]] = int(cur.lastrowid or 0)
            new.append(have[keys[0]])
    return new


def _forget(conn: sqlite3.Connection) -> None:
    until = (datetime.now(UTC) - timedelta(days=UNDO_DAYS)).isoformat(timespec="seconds")
    conn.execute("DELETE FROM wishlist WHERE removed_at < ?", (until.replace("+00:00", "Z"),))


def remove(conn: sqlite3.Connection, ids: Iterable[int]) -> None:
    now = utc_now()
    with transaction(conn):
        conn.executemany("UPDATE wishlist SET removed_at = ? WHERE id = ?", [(now, i) for i in ids])


def restore(conn: sqlite3.Connection, ids: Iterable[int]) -> None:
    with transaction(conn):
        conn.executemany("UPDATE wishlist SET removed_at = NULL WHERE id = ?", [(i,) for i in ids])


def items(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """The newest first. `have`: what the library holds of it by now (owned, owned_edit,
    uncertain or missing), `note` names that file."""
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT id, artist, title, mix, album, label, isrc, duration_s, bpm,"
            " key_camelot AS key, from_name, added_at FROM wishlist WHERE removed_at IS NULL"
            " ORDER BY added_at DESC, id DESC"
        )
    ]
    if not rows:
        return []
    idx, decisions = library_index(conn), load_decisions(conn)
    for r in rows:
        v = match_item(want_of(r), idx, decisions)
        q = search_query([], r["artist"], r["title"], r["mix"])
        r |= {
            "have": v.status,
            "track_id": v.track.id if v.track else None,
            "note": song_label(v.track.artist, v.track.title, v.track.mix) if v.track else None,
            "text": song_label(r["artist"], r["title"], r["mix"]),
            "query": q, "beatport": beatport_search(q), "bandcamp": bandcamp_search(q),
        }  # fmt: skip
        r["duration"] = r.pop("duration_s")
    return rows
