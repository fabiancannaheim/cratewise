"""Imported playlists (Spotify, Liked Songs, CSV): storage and CSV parsing.

docs/PLAN_V2.md. Playlists only describe songs; they never point at or change files.
Matching them to the library is M9.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from collections import Counter
from collections.abc import Iterable
from typing import Any

from cratewise.core.spotify import LIKED_ID, ItemInfo, PlaylistInfo, split_spotify_title
from cratewise.db import transaction, utc_now

SOURCES = ("spotify", "spotify_liked", "csv")
MAX_CSV_ROWS = 20_000


class PlaylistError(ValueError):
    """Bad input (e.g. an unreadable CSV); the message is shown to the user."""

    user_facing = True


def save_playlist(
    conn: sqlite3.Connection, source: str, info: PlaylistInfo, items: Iterable[ItemInfo]
) -> int:
    """Insert or replace a playlist and all its tracks; returns the playlist id.

    Re-importing keeps the playlist's id, so later data linked to it (matches) stays.
    """
    if source not in SOURCES:
        raise ValueError(f"unknown playlist source {source!r}")
    rows = list(items)
    source_id = info.source_id or None
    with transaction(conn):
        existing = (
            conn.execute(
                "SELECT id FROM playlists WHERE source = ? AND source_id = ?", (source, source_id)
            ).fetchone()
            if source_id
            else None
        )
        values = (
            info.name, info.owner, info.description, info.url, info.image_url,
            info.snapshot_id, len(rows), utc_now(),
        )  # fmt: skip
        if existing:
            playlist_id = int(existing[0])
            conn.execute(
                "UPDATE playlists SET name=?, owner=?, description=?, url=?, image_url=?,"
                " snapshot_id=?, track_count=?, imported_at=? WHERE id=?",
                (*values, playlist_id),
            )
            conn.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (playlist_id,))
        else:
            cur = conn.execute(
                "INSERT INTO playlists (source, source_id, name, owner, description, url,"
                " image_url, snapshot_id, track_count, imported_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (source, source_id, *values),
            )
            playlist_id = int(cur.lastrowid or 0)
        conn.executemany(
            "INSERT INTO playlist_items (playlist_id, position, external_id, artist, artists,"
            " title, mix, album, isrc, duration_s, url, added_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [_item_row(playlist_id, pos, it) for pos, it in enumerate(rows)],
        )
    return playlist_id


def _item_row(playlist_id: int, pos: int, it: ItemInfo) -> tuple[Any, ...]:
    artists = json.dumps(it.artists, ensure_ascii=False)
    isrc = (it.isrc or "").strip().upper() or None
    return (
        playlist_id, pos, it.external_id, it.artist, artists, it.title, it.mix, it.album,
        isrc, it.duration_s, it.url, it.added_at,
    )  # fmt: skip


def list_playlists(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, source, source_id, name, owner, description, url, image_url, snapshot_id,"
        " track_count, imported_at FROM playlists"
        " ORDER BY source = 'own' DESC, source = 'spotify_liked' DESC, name COLLATE NOCASE"
    ).fetchall()
    return [dict(r) for r in rows]


def get_playlist(conn: sqlite3.Connection, playlist_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, source, source_id, name, owner, description, url, image_url, snapshot_id,"
        " track_count, imported_at FROM playlists WHERE id = ?",
        (playlist_id,),
    ).fetchone()
    if row is None:
        return None
    out = dict(row)
    items = conn.execute(
        "SELECT position, external_id, artist, artists, title, mix, album, isrc, duration_s,"
        " url, added_at FROM playlist_items WHERE playlist_id = ? ORDER BY position",
        (playlist_id,),
    ).fetchall()
    out["items"] = [{**dict(r), "artists": json.loads(r["artists"] or "[]")} for r in items]
    return out


def delete_playlist(conn: sqlite3.Connection, playlist_id: int) -> bool:
    """Delete a playlist (nothing changes on Spotify or on disk)."""
    with transaction(conn):
        conn.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (playlist_id,))
        cur = conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
    return cur.rowcount > 0


def imported_spotify_ids(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Spotify id ('liked' for Liked Songs) -> {id, snapshot_id, imported_at}."""
    rows = conn.execute(
        "SELECT id, source_id, snapshot_id, imported_at FROM playlists"
        " WHERE source IN ('spotify', 'spotify_liked')"
    ).fetchall()
    return {r["source_id"]: dict(r) for r in rows}


def liked_info(count: int, snapshot_id: str | None = None) -> PlaylistInfo:
    return PlaylistInfo(
        source_id=LIKED_ID, name="Liked Songs", owner=None, track_count=count,
        snapshot_id=snapshot_id,
    )  # fmt: skip


def liked_snapshot(total: int, newest_added_at: str | None) -> str:
    """Liked Songs have no snapshot id on Spotify: the count plus the newest "added at"
    changes whenever a song is liked or unliked (almost always; a refresh fixes the rest)."""
    return f"liked:{total}:{newest_added_at or ''}"


def song_keys(conn: sqlite3.Connection, playlist_id: int) -> Counter[str]:
    """The songs of a playlist as a multiset (to report what a refresh changed)."""
    rows = conn.execute(
        "SELECT external_id, artist, title, mix FROM playlist_items WHERE playlist_id = ?",
        (playlist_id,),
    )
    return Counter(
        r["external_id"] or f"{r['artist']}|{r['title']}|{r['mix'] or ''}".casefold() for r in rows
    )


# ---------------------------------------------------------------------- CSV


def _norm(header: str) -> str:
    return re.sub(r"[^a-z]", "", header.casefold())


# Accepted column names (normalized), e.g. Exportify: "Track Name", "Artist Name(s)",
# "Album Name", "Duration (ms)", "ISRC", "Track URI", "Added At".
_COLUMNS = {
    "title": ("trackname", "title", "name", "track", "song", "songname"),
    "artist": ("artistnames", "artistname", "artist", "artists"),
    "mix": ("mix", "mixname", "version", "remix"),
    "album": ("albumname", "album"),
    "isrc": ("isrc",),
    "duration_ms": ("durationms",),
    "duration": ("duration", "length", "time"),
    "uri": ("trackuri", "uri", "spotifyuri"),
    "added_at": ("addedat", "dateadded"),
}


def _duration(text: str) -> float | None:
    """'6:24', '384', '384.2' -> seconds."""
    t = text.strip()
    if not t:
        return None
    try:
        if ":" in t:
            parts = [float(p) for p in t.split(":")]
            secs = 0.0
            for p in parts:
                secs = secs * 60 + p
            return secs
        return float(t)
    except ValueError:
        return None


def parse_csv(text: str) -> list[ItemInfo]:
    """Tracks from a CSV export (Exportify or any file with artist and title columns)."""
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    try:
        header = next(reader)
    except StopIteration:
        raise PlaylistError("The CSV file is empty.") from None
    names = [_norm(h) for h in header]
    col: dict[str, int] = {}
    for key, options in _COLUMNS.items():
        for opt in options:
            if opt in names:
                col[key] = names.index(opt)
                break
    if "title" not in col or "artist" not in col:
        raise PlaylistError(
            "The CSV needs a title and an artist column (e.g. 'Track Name' and "
            f"'Artist Name(s)'). Found: {', '.join(h for h in header if h) or 'nothing'}."
        )

    def cell(row: list[str], key: str) -> str:
        i = col.get(key)
        return row[i].strip() if i is not None and i < len(row) else ""

    items: list[ItemInfo] = []
    for n, row in enumerate(reader):
        if n >= MAX_CSV_ROWS:
            raise PlaylistError(f"The CSV has more than {MAX_CSV_ROWS} tracks.")
        name = cell(row, "title")
        if not name:
            continue
        mix: str | None = cell(row, "mix") or None
        title = name
        if mix is None:
            title, mix = split_spotify_title(name)
        # Exportify joins several artists with ","; Spotify artist names rarely contain one.
        artists = [a.strip() for a in cell(row, "artist").split(",") if a.strip()]
        ms = cell(row, "duration_ms")
        if ms.replace(".", "", 1).isdigit():
            duration: float | None = float(ms) / 1000
        else:
            duration = _duration(cell(row, "duration"))
        uri = cell(row, "uri")
        track_id = uri.rsplit(":", 1)[-1] if uri.startswith("spotify:track:") else None
        items.append(
            ItemInfo(
                external_id=track_id,
                artists=artists,
                title=title,
                mix=mix,
                album=cell(row, "album") or None,
                isrc=cell(row, "isrc") or None,
                duration_s=round(duration, 2) if duration else None,
                url=f"https://open.spotify.com/track/{track_id}" if track_id else None,
                added_at=cell(row, "added_at") or None,
            )
        )
    if not items:
        raise PlaylistError("No tracks found in the CSV.")
    return items


def import_csv(conn: sqlite3.Connection, name: str, text: str) -> int:
    items = parse_csv(text)
    info = PlaylistInfo(source_id="", name=name.strip() or "CSV playlist", owner=None,
                        track_count=len(items))  # fmt: skip
    return save_playlist(conn, "csv", info, items)
