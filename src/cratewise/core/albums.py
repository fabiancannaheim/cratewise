"""One album: every song of it in the library, in the album's order.

There is no table of albums. A song names its album in its tags, so an album is found from one of
its songs. The name alone isn't enough ("Greatest Hits", "Remixes"): two songs belong together if
the tags name the same album artist, or, where that is missing, if they share an artist or lie
in the same folder.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import PurePath
from typing import Any

from cratewise.core.matching import artist_names, fold
from cratewise.core.tracks import LIST_COLUMNS

VARIOUS = "Various artists"


def _together(a: sqlite3.Row, b: sqlite3.Row) -> bool:
    x, y = fold(a["album_artist"] or ""), fold(b["album_artist"] or "")
    if x and y:
        return x == y
    if PurePath(a["path"]).parent == PurePath(b["path"]).parent:
        return True
    return bool(artist_names(a["artist"] or "")[1] & artist_names(b["artist"] or "")[1])


def _number(extra: str | None) -> tuple[int, int | None]:
    """(disc, number) from what the tags analyzer noted."""
    d = json.loads(extra) if extra else {}
    return int(d.get("disc_no") or 1), d.get("track_no")


def _most(values: list[Any]) -> Any:
    """What most songs say; the first one on a tie."""
    known = Counter(v for v in values if v)
    return known.most_common(1)[0][0] if known else None


def of_track(conn: sqlite3.Connection, track_id: int) -> dict[str, Any] | None:
    """The album this track is on, or None if there is no such track or it names no album."""
    here = conn.execute(
        "SELECT album FROM tracks WHERE id = ? AND trim(coalesce(album, '')) != ''", (track_id,)
    ).fetchone()
    if here is None:
        return None
    rows = conn.execute(
        f"SELECT {', '.join('t.' + c for c in LIST_COLUMNS)}, t.album_artist, t.match_key,"
        " r.extra FROM tracks t"
        " LEFT JOIN analysis_runs r ON r.track_id = t.id AND r.analyzer = 'tags'"
        " WHERE trim(t.album) = trim(?) COLLATE NOCASE AND (t.status = 'present' OR t.id = ?)",
        (here["album"], track_id),
    ).fetchall()
    # From the song asked for, to those that belong with it, to those that belong with them.
    found = [r for r in rows if r["id"] == track_id]
    rest = [r for r in rows if r["id"] != track_id]
    said = {fold(r["album_artist"]) for r in found if r["album_artist"]}
    for r in found:
        joined = []
        for x in rest:
            who = fold(x["album_artist"] or "")
            # A song without an album artist must not tie two different ones together.
            if _together(r, x) and not (who and said and who not in said):
                joined.append(x)
                said |= {who} - {""}
        found += joined  # the loop goes on with them
        rest = [x for x in rest if x not in joined]

    # A song owned twice is one song of the album: the better file, and how many there are.
    songs: dict[Any, dict[str, Any]] = {}
    for r in sorted(
        found,
        key=lambda r: (r["status"] != "present", -(r["is_lossless"] or 0),
                       -(r["bitrate_kbps"] or 0), r["id"]),
    ):  # fmt: skip
        disc, no = _number(r["extra"])
        song = songs.get(r["match_key"] or r["id"])
        if song is not None:
            song["copies"] += 1
            song["track_no"] = song["track_no"] or no
            continue
        keep = {c: r[c] for c in LIST_COLUMNS}
        songs[r["match_key"] or r["id"]] = {**keep, "disc_no": disc, "track_no": no, "copies": 1}
    items = sorted(
        songs.values(),
        key=lambda s: (s["disc_no"], s["track_no"] is None, s["track_no"] or 0,
                       fold(s["title"] or s["filename"]), s["id"]),
    )  # fmt: skip
    artists = {fold(r["artist"] or "") for r in found}
    by = _most([r["album_artist"] for r in found])
    if by is None:
        by = _most([r["artist"] for r in found]) if len(artists) == 1 else None
        if by is None:
            shared = frozenset.intersection(*(artist_names(r["artist"] or "")[1] for r in found))
            by = next(
                (
                    r["artist"]
                    for r in found
                    if shared and artist_names(r["artist"] or "")[1] == shared
                ),
                VARIOUS,
            )
    return {
        "album": _most([(r["album"] or "").strip() for r in found]),
        "artist": by,
        "year": _most([r["year"] for r in found]),
        "label": _most([r["label"] for r in found]),
        "numbered": any(s["track_no"] for s in items),
        "songs": items,
    }
