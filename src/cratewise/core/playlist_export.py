"""Export an imported playlist (M10, docs/PLAN_V2.md).

- An M3U8 of the owned files in playlist order, for Rekordbox (File -> Import ->
  Import Playlist).
- The missing tracks as a shopping list: text, CSV and Beatport / Bandcamp search links.

Read-only: nothing here touches the music files (it only checks that they still exist).
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import unicodedata
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cratewise.core import playlist_match, playlists

OWNED = ("owned", "owned_edit")
DASH = "\u2013"  # en dash: "Artist - Title" like the rest of the app

# Mix names that add nothing to a shop search (the shop finds the song anyway).
_PLAIN_MIXES = {
    "original", "original mix", "extended", "extended mix", "radio edit", "radio mix",
    "radio version", "extended version", "club mix", "album version", "single version",
}  # fmt: skip

_WINDOWS_RESERVED = {
    "con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}  # fmt: skip


class ExportError(LookupError):
    """The playlist doesn't exist."""


@dataclass
class M3U8:
    filename: str
    text: str
    tracks: int
    skipped: list[str] = field(default_factory=list)  # files gone since the last scan


def safe_filename(name: str, ext: str) -> str:
    """A file name that works on Windows, macOS and Linux; keeps Unicode."""
    base = unicodedata.normalize("NFC", name)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', " ", base)
    base = re.sub(r"\s+", " ", base).strip().rstrip(". ")
    if base.split(".")[0].casefold() in _WINDOWS_RESERVED:
        base = f"_{base}"
    base = base[:120].rstrip(". ") or "playlist"
    return f"{base}.{ext}"


def _one_line(text: str | None) -> str:
    return re.sub(r"[\r\n\t]+", " ", text or "").strip()


def _detail(conn: sqlite3.Connection, playlist_id: int) -> tuple[dict[str, Any], list[Any]]:
    p = playlists.get_playlist(conn, playlist_id)
    if p is None:
        raise ExportError(f"No playlist {playlist_id}.")
    return p, playlist_match.match_playlist(conn, playlist_id)


def _wanted(item: dict[str, Any], include_uncertain: bool) -> bool:
    m = item["match"]
    if m["track"] is None or m["status"] == "missing":
        return False
    return m["status"] in OWNED or (include_uncertain and m["status"] == "uncertain")


def m3u8(conn: sqlite3.Connection, playlist_id: int, include_uncertain: bool = False) -> M3U8:
    """The owned files in playlist order. Songs listed twice stay twice (it's the list)."""
    p, items = _detail(conn, playlist_id)
    lines = ["#EXTM3U", f"#PLAYLIST:{_one_line(p['name'])}"]
    tracks = 0
    skipped: list[str] = []
    for it in items:
        if not _wanted(it, include_uncertain):
            continue
        f = it["match"]["track"]
        if not Path(f["path"]).is_file():
            skipped.append(f["path"])
            continue
        seconds = round(f["duration_s"]) if f.get("duration_s") else -1
        mix = f" ({f['mix']})" if f.get("mix") else ""
        lines.append(f"#EXTINF:{seconds},{_one_line(f['artist'])} - {_one_line(f['title'])}{mix}")
        lines.append(f["path"])
        tracks += 1
    return M3U8(safe_filename(p["name"], "m3u8"), "\n".join(lines) + "\n", tracks, skipped)


# ---------------------------------------------------------------------- shopping list


def search_query(artists: list[str], artist: str | None, title: str | None, mix: str | None) -> str:
    names = artists[:2] or [a.strip() for a in (artist or "").split(",")[:2]]
    words = [*names, title or ""]
    if mix and mix.strip().casefold() not in _PLAIN_MIXES:
        words.append(mix)
    return " ".join(w for w in (x.strip() for x in words) if w)


def beatport_search(q: str) -> str:
    return "https://www.beatport.com/search?q=" + urllib.parse.quote_plus(q)


def bandcamp_search(q: str) -> str:
    return "https://bandcamp.com/search?q=" + urllib.parse.quote_plus(q) + "&item_type=t"


def song_label(artist: str | None, title: str | None, mix: str | None) -> str:
    return f"{artist or '?'} {DASH} {title or '?'}" + (f" ({mix})" if mix else "")


def missing(
    conn: sqlite3.Connection, playlist_id: int, include_uncertain: bool = False
) -> list[dict[str, Any]]:
    """The songs to buy, in playlist order, with search links and "you own another
    version" hints."""
    _p, items = _detail(conn, playlist_id)
    out = []
    for it in items:
        m = it["match"]
        if not (m["status"] == "missing" or (include_uncertain and m["status"] == "uncertain")):
            continue
        q = search_query(it.get("artists") or [], it["artist"], it["title"], it["mix"])
        other = m["others"][0] if m["others"] else None
        out.append({
            "position": it["position"], "status": m["status"], "artist": it["artist"],
            "title": it["title"], "mix": it["mix"], "album": it["album"], "isrc": it["isrc"],
            "duration_s": it["duration_s"], "url": it["url"],
            "label": song_label(it["artist"], it["title"], it["mix"]), "query": q,
            "beatport": beatport_search(q), "bandcamp": bandcamp_search(q),
            "other_version": song_label(other["artist"], other["title"], other.get("mix"))
            if other else None,
        })  # fmt: skip
    return out


def shopping_text(rows: list[dict[str, Any]]) -> str:
    return "".join(f"{r['label']}\n" for r in rows)


CSV_COLUMNS = [
    ("position", "#"), ("artist", "Artist"), ("title", "Title"), ("mix", "Mix"),
    ("album", "Album"), ("length", "Length"), ("isrc", "ISRC"), ("status", "Status"),
    ("other_version", "You own another version"), ("url", "Spotify"),
    ("beatport", "Beatport search"), ("bandcamp", "Bandcamp search"),
]  # fmt: skip


def _length(seconds: float | None) -> str:
    if not seconds:
        return ""
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def missing_csv(rows: list[dict[str, Any]]) -> str:
    """UTF-8 with a byte order mark, so Excel shows umlauts and accents correctly."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([label for _key, label in CSV_COLUMNS])
    for r in rows:
        values = {
            **r, "position": r["position"] + 1, "length": _length(r["duration_s"]),
            "status": "missing" if r["status"] == "missing" else "to check",
        }  # fmt: skip
        w.writerow(["" if values.get(k) is None else values[k] for k, _label in CSV_COLUMNS])
    return "﻿" + buf.getvalue()
