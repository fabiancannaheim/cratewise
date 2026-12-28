"""The file with the facts about my songs that friends can open (M35, docs/PLAN_SHARE.md).

Compressed text, one JSON object per line: a header, the songs, the playlists, and an end line
with a checksum. What may be in it is written down by hand in `clean_song`: a new column of the
database never gets in by itself. A friend's file is not trusted: everything is checked on reading.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import time
import unicodedata
import zlib
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

from cratewise.core.matching import fold
from cratewise.core.playlist_match import durations_agree, match_playlist
from cratewise.core.values import is_junk

FORMAT = "cratewise-share"
MAJOR, MINOR = 1, 0
SUFFIX = ".cratewise-share"

MAX_PACKED = 50 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
MAX_LINE = 4 * 1024 * 1024  # a playlist with every song in it
MAX_SONGS = 200_000
MAX_PLAYLISTS = 1_000
MAX_TEXT = 500
MAX_GENRES = 20

FORMATS = ("mp3", "flac", "wav", "aiff", "m4a", "ogg", "opus", "aac", "wma")
_SAME_FORMAT = {"aif": "aiff", "aifc": "aiff", "mp4": "m4a", "wave": "wav"}
_ID = re.compile(r"^[0-9a-f]{32}$")
_ISRC = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$")
_KEY = re.compile(r"^(1[0-2]|[1-9])[AB]$")
_DATE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

Song = dict[str, Any]


class ShareError(ValueError):
    """The file can't be used. The text is for the user."""


@dataclass(frozen=True)
class Header:
    id: str  # random, made once per install
    name: str  # chosen by the user
    updated: str
    serial: int  # goes up with every update


@dataclass
class Shared:
    songs: list[Song]
    playlists: list[dict[str, Any]]  # name, songs: places in `songs`
    # Only for the preview, never written: songs whose names come from the file name.
    left_out: list[dict[str, Any]] = field(default_factory=list)


# ---------------------------------------------------------------------- one value


def text(value: Any, limit: int = MAX_TEXT) -> str:
    """Plain text on one line: no control characters and none that turn the direction."""
    if not isinstance(value, str):
        return ""
    s = "".join(
        " " if c in "\t\r\n" else c
        for c in value[: 4 * limit]
        if c in "\t\r\n" or not (unicodedata.category(c) in ("Cc", "Cs") or _turns(c))
    )
    return " ".join(s.split())[:limit]


def _turns(c: str) -> bool:
    return c in "\u200e\u200f\u061c" or "\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069"


def _number(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        v = float(value)
    except OverflowError:
        return None
    return v if math.isfinite(v) and low <= v <= high else None


def _whole(value: Any, low: int, high: int) -> int | None:
    v = _number(value, low, high)
    return None if v is None or v != int(v) else int(v)


def _match(pattern: re.Pattern[str], value: Any) -> str | None:
    return value if isinstance(value, str) and pattern.match(value) else None


def clean_song(raw: dict[str, Any]) -> Song | None:
    """Exactly the allowed fields, each checked; None without artist or title. Used for
    writing and for reading, so nothing else can pass in either direction."""
    genres = raw.get("genres")
    names = [text(g, 100) for g in genres[:MAX_GENRES]] if isinstance(genres, list) else []
    duration = _number(raw.get("duration"), 0.1, 1_000_000)
    energy = _number(raw.get("energy"), 0, 1)
    bpm = _number(raw.get("bpm"), 20, 400)
    fmt = raw.get("format")
    song: Song = {
        "artist": text(raw.get("artist")),
        "title": text(raw.get("title")),
        "mix": text(raw.get("mix")),
        "album": text(raw.get("album")),
        "label": text(raw.get("label")),
        "year": _whole(raw.get("year"), 1000, 2200),
        "genres": [g for g in names if g],
        "bpm": None if bpm is None else round(bpm, 2),
        "key": _match(_KEY, raw.get("key")),
        "energy": None if energy is None else round(energy, 3),
        "duration": None if duration is None else round(duration, 1),
        "format": fmt if isinstance(fmt, str) and fmt in FORMATS else None,
        "isrc": _match(_ISRC, raw.get("isrc")),
    }
    if not song["artist"] or not song["title"]:
        return None
    return {k: v for k, v in song.items() if v not in (None, "", [])}


SONG = (
    "artist", "title", "mix", "album", "label", "year", "genres", "bpm", "key", "energy",
    "duration", "format", "isrc",
)  # fmt: skip


# ---------------------------------------------------------------------- what is shared


def _guessed(extra: str | None) -> set[str] | None:
    """The fields read from the file name, or None if that isn't known."""
    try:
        d = json.loads(extra) if extra else {}
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    names = d.get("from_filename") or []
    return set(names) if isinstance(names, list) else None


def _sources(value: str | None) -> dict[str, str]:
    with contextlib.suppress(ValueError):
        d = json.loads(value or "{}")
        if isinstance(d, dict):
            return d
    return {}


def _named_by_file(row: sqlite3.Row) -> bool:
    """Artist or title is only what the file is called, or we can't tell."""
    guessed = _guessed(row["extra"]) if row["ran"] else None
    sources = _sources(row["value_sources"])
    return any(
        f not in sources and (guessed is None or f in guessed or is_junk(f, row[f]))
        for f in ("artist", "title")
    )


def collect(conn: sqlite3.Connection, genres: bool = True, playlists: Sequence[int] = ()) -> Shared:
    """What would be shared now: one entry per recording, sorted by name. Nothing from a folder
    that is switched off."""
    rows = conn.execute(
        "SELECT t.id, t.artist, t.title, t.mix, t.album, t.label, t.year, t.bpm, t.key_camelot,"
        " t.energy, t.duration_s, t.ext, t.isrc, t.is_lossless, t.bitrate_kbps, t.match_key,"
        " t.value_sources, r.extra, r.track_id IS NOT NULL AS ran FROM tracks t"
        " JOIN library_roots f ON f.id = t.root_id AND f.enabled = 1"
        " LEFT JOIN analysis_runs r ON r.track_id = t.id AND r.analyzer = 'tags'"
        " WHERE t.status = 'present' ORDER BY t.id"
    ).fetchall()
    names: dict[int, list[str]] = defaultdict(list)
    if genres:
        for r in conn.execute(
            "SELECT tg.track_id, g.name FROM track_genres tg JOIN genres g ON g.id = tg.genre_id"
            " WHERE tg.shown = 1 GROUP BY tg.track_id, g.id ORDER BY tg.track_id, g.name"
        ):
            names[r[0]].append(r[1])

    left_out: list[dict[str, Any]] = []
    usable: dict[int, sqlite3.Row] = {}
    for r in rows:
        if not r["artist"] or not r["title"] or _named_by_file(r):
            left_out.append({"id": r["id"], "artist": r["artist"], "title": r["title"]})
        else:
            usable[r["id"]] = r

    entries: list[tuple[tuple[str, ...], Song, list[int]]] = []
    for ids in _recordings(conn, usable):
        best = min(
            ids,
            key=lambda i: (not usable[i]["is_lossless"], -(usable[i]["bitrate_kbps"] or 0), i),
        )
        r = usable[best]
        ext = (r["ext"] or "").lower()
        song = clean_song({
            "artist": r["artist"], "title": r["title"], "mix": r["mix"], "album": r["album"],
            "label": r["label"], "year": r["year"], "genres": names.get(best, []),
            "bpm": r["bpm"], "key": r["key_camelot"], "energy": r["energy"],
            "duration": r["duration_s"], "format": _SAME_FORMAT.get(ext, ext), "isrc": r["isrc"],
        })  # fmt: skip
        if song is not None:
            order = tuple(fold(song.get(k, "")) for k in ("artist", "title", "mix", "album"))
            entries.append(((*order, json.dumps(song, sort_keys=True)), song, ids))
    if len(entries) > MAX_SONGS:
        raise ShareError(f"More than {MAX_SONGS:,} songs can't be shared.")
    entries.sort(key=lambda e: e[0])  # never by id: that would show when a song came in
    place = {i: n for n, (_, _, ids) in enumerate(entries) for i in ids}

    lists = []
    for pid in playlists:
        row = conn.execute("SELECT name FROM playlists WHERE id = ?", (pid,)).fetchone()
        if row is None:
            continue
        tracks = [
            it["match"]["track"]["id"]
            for it in match_playlist(conn, pid)
            if it["match"]["track"] and it["match"]["status"] in ("owned", "owned_edit")
        ]
        lists.append({
            "name": text(row["name"]) or "Playlist",
            "songs": [place[i] for i in tracks if i in place],
        })  # fmt: skip
    return Shared([s for _, s, _ in entries], lists, left_out)


def _recordings(conn: sqlite3.Connection, usable: dict[int, sqlite3.Row]) -> Iterable[list[int]]:
    """The copies of one recording together: found as duplicates, or same name and length."""
    parent = {i: i for i in usable}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    groups: dict[Any, int] = {}
    for gid, tid in conn.execute(
        "SELECT m.group_id, m.track_id FROM duplicate_members m"
        " JOIN duplicate_groups g ON g.id = m.group_id WHERE g.status != 'ignored'"
    ):
        if tid in usable:
            parent[root(tid)] = root(groups.setdefault(gid, tid))
    alike: dict[str, list[int]] = defaultdict(list)
    for i, r in usable.items():
        if r["match_key"]:
            alike[r["match_key"]].append(i)
    for ids in alike.values():
        ids.sort(key=lambda i: usable[i]["duration_s"] or 0)
        for a, b in pairwise(ids):
            if durations_agree(usable[a]["duration_s"], usable[b]["duration_s"]):
                parent[root(b)] = root(a)
    out: dict[int, list[int]] = defaultdict(list)
    for i in usable:
        out[root(i)].append(i)
    return out.values()


# ---------------------------------------------------------------------- writing


def pack(shared: Shared, header: Header) -> bytes:
    lines: list[dict[str, Any]] = [{
        "format": FORMAT, "version": [MAJOR, MINOR], "id": header.id, "name": text(header.name, 80),
        "updated": header.updated, "serial": header.serial,
        "songs": len(shared.songs), "playlists": len(shared.playlists),
    }]  # fmt: skip
    lines += shared.songs
    lines += shared.playlists
    body = "".join(
        json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n" for line in lines
    ).encode("utf-8")
    end = json.dumps({"end": hashlib.sha256(body).hexdigest()}, separators=(",", ":")) + "\n"
    out = io.BytesIO()
    # No file name and no time of its own in the packed file.
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as z:
        z.write(body + end.encode())
    if len(body) > MAX_UNPACKED or out.tell() > MAX_PACKED:
        raise ShareError("Your library is too large to share as one file.")
    return out.getvalue()


def _replace(tmp: Path, file: Path) -> None:
    """Windows refuses while a sync program or a virus scanner reads the old file: that takes a
    moment, and giving up would tell the user that the folder is gone."""
    until = time.monotonic() + PATIENCE_S
    while True:
        try:
            tmp.replace(file)
            return
        except PermissionError:
            if time.monotonic() >= until:
                raise
            time.sleep(0.05)


def write(file: Path, data: bytes) -> None:
    """Never half: written next to it, then put in its place in one step."""
    tmp = file.with_name(f".{file.name}.tmp")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------- reading


PATIENCE_S = 3.0
BROKEN = "The file is damaged or not completely there yet."


def _unpack(file: Path) -> bytes:
    with file.open("rb") as f:
        packed = f.read(MAX_PACKED + 1)
    if len(packed) > MAX_PACKED:
        raise ShareError("The file is too large to be a Cratewise library.")
    if packed[:2] != b"\x1f\x8b":
        raise ShareError("This isn't a shared Cratewise library." if packed else BROKEN)
    z = zlib.decompressobj(wbits=31)
    try:
        data = z.decompress(packed, MAX_UNPACKED + 1)
    except zlib.error as e:
        raise ShareError(BROKEN) from e
    if len(data) > MAX_UNPACKED:
        raise ShareError("The file is too large to be a Cratewise library.")
    if not z.eof:
        raise ShareError(BROKEN)
    return data


def _line(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_LINE:
        raise ShareError(BROKEN)
    try:
        d = json.loads(raw)
    except (ValueError, RecursionError) as e:
        raise ShareError(BROKEN) from e
    if not isinstance(d, dict):
        raise ShareError(BROKEN)
    return d


def read(file: Path) -> tuple[Header, Shared]:
    """A friend's file, checked completely before anything is returned."""
    data = _unpack(file)
    head = _line(data[: data.find(b"\n") + 1] or b"{}")
    if head.get("format") != FORMAT:
        raise ShareError("This isn't a shared Cratewise library.")
    version = head.get("version")
    major = _whole(version[0], 0, 10**6) if isinstance(version, list) and version else None
    if major is None:
        raise ShareError(BROKEN)
    if major > MAJOR:
        raise ShareError("This file needs a newer Cratewise. Update yours to open it.")

    if not data.endswith(b"\n"):
        raise ShareError(BROKEN)
    cut = data.rfind(b"\n", 0, len(data) - 1) + 1
    if _line(data[cut:]).get("end") != hashlib.sha256(data[:cut]).hexdigest():
        raise ShareError(BROKEN)

    ident, updated = _match(_ID, head.get("id")), _match(_DATE, head.get("updated"))
    serial = _whole(head.get("serial"), 0, 2**53)
    n = _whole(head.get("songs"), 0, MAX_SONGS)
    m = _whole(head.get("playlists"), 0, MAX_PLAYLISTS)
    if ident is None or updated is None or serial is None or n is None or m is None:
        raise ShareError(BROKEN)
    lines = data[:cut].split(b"\n")[1:-1]
    if len(lines) != n + m:
        raise ShareError(BROKEN)
    songs = [clean_song(_line(raw)) for raw in lines[:n]]
    if any(s is None for s in songs):
        raise ShareError(BROKEN)
    playlists = []
    for raw in lines[n:]:
        d = _line(raw)
        places = d.get("songs")
        if not isinstance(places, list):
            raise ShareError(BROKEN)
        found = [_whole(p, 0, n - 1) for p in places]
        if None in found:
            raise ShareError(BROKEN)
        playlists.append({"name": text(d.get("name")) or "Playlist", "songs": found})
    name = text(head.get("name"), 80) or "A friend"
    return Header(ident, name, updated, serial), Shared([s for s in songs if s], playlists)
