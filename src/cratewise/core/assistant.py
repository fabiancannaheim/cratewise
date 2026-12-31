"""What an AI assistant may see and propose (G7, D-124). `assistant_server.py` offers it.

- Off until the user switches it on; asked before every single call.
- It sees what describes songs. Never a path, a file name, a comment or a key, and no playlist
  that came from elsewhere: Spotify forbids giving its content to such models.
- It changes nothing. Genres become questions on Review, playlists become drafts there. There is
  no way to delete, move or answer anything.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from cratewise.core import ear, genres, own_playlists, playlists, sound_map, tracks
from cratewise.core.genres import ASSISTANT
from cratewise.db import transaction, utc_now

SETTING = "assistants"
MOST = 100  # songs in one answer
MOST_AT_ONCE = 200  # songs in one proposal
MOST_OPEN = 1000  # genre questions of assistants that may wait
MOST_DRAFTS = 20  # playlist drafts that may wait
MOST_NOTE = 500

OFF = (
    "The user has switched assistants off in Cratewise. They can switch them on under"
    " Settings, AI assistants."
)


class AssistantError(ValueError):
    """Worded for the assistant and the user."""

    user_facing = True


def is_on(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
    return row is not None and row[0] == "on"


def switch(conn: sqlite3.Connection, on: bool) -> None:
    with transaction(conn):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (SETTING, "on" if on else "off"),
        )


# ------------------------------------------------------------------------ reading


def _song(r: dict[str, Any]) -> dict[str, Any]:
    """The only way a song leaves: every field is named here."""
    seconds = round(r["duration_s"] or 0)
    out = {
        "id": r["id"],
        "artist": r["artist"],
        "title": r["title"],
        "mix": r["mix"],
        "album": r["album"],
        "label": r["label"],
        "year": r["year"],
        "genres": r["genre_names"],
        "bpm": round(r["bpm"], 1) if r["bpm"] else None,
        "key": r["key_camelot"],
        "energy_0_to_100": round(100 * r["energy"]) if r["energy"] is not None else None,
        "length": f"{seconds // 60}:{seconds % 60:02}" if seconds else None,
    }
    return {k: v for k, v in out.items() if v is not None}


def _songs(conn: sqlite3.Connection, ids: Sequence[int]) -> list[dict[str, Any]]:
    """In this order; without songs that aren't there."""
    if not ids:
        return []
    found, _ = tracks.search_tracks(conn, tracks.TrackQuery(ids=list(ids), limit=len(ids)))
    by_id = {r["id"]: r for r in found}
    return [_song(by_id[i]) for i in ids if i in by_id]


def _genre_id(conn: sqlite3.Connection, name: str) -> int:
    tree = genres.load_tree(conn)
    g = tree.by_norm.get(genres.normalize(name))
    if g is None:
        raise AssistantError(f"The user has no genre called “{name}”. list_genres names them all.")
    return g


def _scale(conn: sqlite3.Connection, key: str) -> ear.Scale:
    for s in ear.scales(conn):
        if s.key == key:
            if not ear.in_use(conn, key):
                raise AssistantError(f"“{s.name}” hasn't been learned yet: it needs more answers.")
            return s
    raise AssistantError(f"There is no taste scale “{key}”. taste_scales names them all.")


def search(
    conn: sqlite3.Connection,
    text: str = "",
    genre: str | None = None,
    bpm_from: float | None = None,
    bpm_to: float | None = None,
    key: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    scale: str | None = None,
    scale_low_first: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> dict[str, Any]:
    query = tracks.TrackQuery(
        q=text,
        bpm_min=bpm_from,
        bpm_max=bpm_to,
        compatible_with=[key] if key else [],
        year_min=year_from,
        year_max=year_to,
        genres=[_genre_id(conn, genre)] if genre else [],
        limit=max(1, min(MOST, limit)),
        offset=max(0, offset),
    )
    if scale:
        dim = _scale(conn, scale).dim
        query.sort, query.desc = f"dim_{dim}", not scale_low_first
        query.dims = [(dim, None, None)]
    found, total = tracks.search_tracks(conn, query)
    return {"total": total, "songs": [_song(r) for r in found]}


def like(conn: sqlite3.Connection, song: int, limit: int = 20) -> dict[str, Any]:
    if not _songs(conn, [song]):
        raise AssistantError("There is no such song.")
    near = sound_map.similar(conn, song, max(1, min(MOST, limit)))
    return {"songs": _songs(conn, [i for i, _ in near])}


def genre_list(conn: sqlite3.Connection) -> dict[str, Any]:
    tree = genres.tree_payload(conn)
    name = {n["id"]: n["name"] for n in tree["nodes"]}
    return {
        "songs": tree["total"],
        "songs_without_genre": tree["no_genre"],
        "genres": [
            {
                "name": n["name"],
                "part_of": [name[p] for p in n["parents"]],
                "also_called": n["aliases"],
                "songs": n["tracks"],
            }
            for n in tree["nodes"]
        ],
    }


def scale_list(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        {
            "key": s["key"],
            "name": s["name"],
            "from": s["low"],
            "to": s["high"],
            "answers": s["answers"],
            "learned": s["used"],
        }
        for s in ear.overview(conn)
    ]


def playlist_list(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        {"id": r[0], "name": r[1], "songs": r[2]}
        for r in conn.execute(
            "SELECT id, name, track_count FROM playlists WHERE source = ? ORDER BY name",
            (own_playlists.OWN,),
        )
    ]


def playlist(conn: sqlite3.Connection, number: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT name FROM playlists WHERE id = ? AND source = ?", (number, own_playlists.OWN)
    ).fetchone()
    if row is None:
        raise AssistantError("The user has no own playlist with this number.")
    ids = [
        r[0]
        for r in conn.execute(
            "SELECT track_id FROM playlist_items WHERE playlist_id = ? AND track_id IS NOT NULL"
            " ORDER BY position LIMIT ?",
            (number, MOST_AT_ONCE),
        )
    ]
    return {"name": row[0], "songs": _songs(conn, ids)}


# ---------------------------------------------------------------------- proposing


def suggest_genre(conn: sqlite3.Connection, songs: Sequence[int], genre: str) -> dict[str, Any]:
    """Ask the user whether these songs are this genre. What they already said stays."""
    ids = sorted(set(songs))
    if not 1 <= len(ids) <= MOST_AT_ONCE:
        raise AssistantError(f"1 to {MOST_AT_ONCE} songs at once, please.")
    g = _genre_id(conn, genre)
    waiting = "SELECT COUNT(*) FROM track_genres WHERE source = ?"
    with transaction(conn):
        if conn.execute(waiting, (ASSISTANT,)).fetchone()[0] + len(ids) > MOST_OPEN:
            raise AssistantError("Too many suggestions are waiting. The user should answer first.")
        conn.executemany(
            "INSERT OR IGNORE INTO track_genres (track_id, genre_id, source, confidence, status,"
            " shown, created_at) SELECT id, ?, ?, ?, 'review', 0, ? FROM tracks"
            " WHERE id = ? AND status = 'present'",
            [(g, ASSISTANT, genres.CONFIDENCE[ASSISTANT], utc_now(), i) for i in ids],
        )
        genres.recompute(conn, ids)  # drops what the user has answered already
        marks = ",".join("?" * len(ids))
        (asked,) = conn.execute(
            f"{waiting} AND genre_id = ? AND track_id IN ({marks})", (ASSISTANT, g, *ids)
        ).fetchone()
    return {"waiting_on_review": asked, "left_out": len(ids) - asked}


def draft_playlist(
    conn: sqlite3.Connection, name: str, songs: Sequence[int], note: str = ""
) -> dict[str, Any]:
    """Propose a playlist. It waits on Review until the user takes it."""
    name = " ".join(name.split())[: own_playlists.MAX_NAME]
    if not name:
        raise AssistantError("A playlist needs a name.")
    wanted = list(dict.fromkeys(songs))
    if not 1 <= len(wanted) <= MOST_AT_ONCE:
        raise AssistantError(f"1 to {MOST_AT_ONCE} songs, please.")
    ids = [s["id"] for s in _songs(conn, wanted)]
    if not ids:
        raise AssistantError("None of these songs is in the library.")
    with transaction(conn):
        (open_,) = conn.execute(
            "SELECT COUNT(*) FROM playlist_drafts WHERE settled_at IS NULL"
        ).fetchone()
        if open_ >= MOST_DRAFTS:
            raise AssistantError("Too many drafts are waiting. The user should look at them first.")
        conn.execute(
            "INSERT INTO playlist_drafts (name, note, songs, created_at) VALUES (?, ?, ?, ?)",
            (name, " ".join(note.split())[:MOST_NOTE] or None, json.dumps(ids), utc_now()),
        )
    return {"waiting_on_review": True, "songs": len(ids), "not_found": len(wanted) - len(ids)}


# ---------------------------------------------------------------- the user decides


def drafts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """For the user's own screen, newest first."""
    out = []
    for r in conn.execute(
        "SELECT * FROM playlist_drafts WHERE settled_at IS NULL ORDER BY id DESC"
    ):
        ids = json.loads(r["songs"])
        found, _ = tracks.search_tracks(conn, tracks.TrackQuery(ids=ids, limit=len(ids)))
        by_id = {t["id"]: t for t in found}
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "note": r["note"],
                "created_at": r["created_at"],
                "songs": [by_id[i] for i in ids if i in by_id],
            }
        )
    return out


def _open_draft(conn: sqlite3.Connection, number: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM playlist_drafts WHERE id = ?", (number,)).fetchone()
    if r is None or r["settled_at"]:
        raise AssistantError("This draft was already answered.")
    return r  # type: ignore[no-any-return]


def settle(conn: sqlite3.Connection, number: int, take: bool) -> int | None:
    """Make it a playlist, or don't. Returns the playlist's number."""
    with transaction(conn):
        r = _open_draft(conn, number)
        made = own_playlists.create(conn, r["name"], json.loads(r["songs"])) if take else None
        conn.execute(
            "UPDATE playlist_drafts SET settled_at = ?, playlist_id = ? WHERE id = ?",
            (utc_now(), made, number),
        )
    return made


def ask_again(conn: sqlite3.Connection, number: int) -> None:
    """Undo: the draft waits again, and its playlist goes, unless the user has worked on it."""
    with transaction(conn):
        r = conn.execute("SELECT * FROM playlist_drafts WHERE id = ?", (number,)).fetchone()
        if r is None or not r["settled_at"]:
            raise AssistantError("This was already taken back.")
        if r["playlist_id"] is not None:
            now = conn.execute(
                "SELECT name FROM playlists WHERE id = ?", (r["playlist_id"],)
            ).fetchone()
            songs = [
                i[0]
                for i in conn.execute(
                    "SELECT track_id FROM playlist_items WHERE playlist_id = ? ORDER BY position",
                    (r["playlist_id"],),
                )
            ]
            before = [i for i in json.loads(r["songs"]) if i in set(songs)]
            if now[0] != r["name"] or songs != before:
                raise AssistantError("You have changed this playlist since. It stays.")
            playlists.delete_playlist(conn, r["playlist_id"])
        conn.execute(
            "UPDATE playlist_drafts SET settled_at = NULL, playlist_id = NULL WHERE id = ?",
            (number,),
        )
