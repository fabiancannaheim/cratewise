"""Take playlists, cues, loops and beat grids over from Rekordbox (M40, D-148, PLAN_REKORDBOX.md 4).

The source is the XML file Rekordbox writes itself (File > Export Collection in xml format).
Cratewise gets a copy of that one file and opens nothing else of Rekordbox. First `plan` says what
would come, then `run` does what the user ticked, and `undo` takes back what is still as it came.

The file is read as untrusted data: a size limit, no document type (so no entities), and every
number is checked.
"""

from __future__ import annotations

import colorsys
import json
import math
import re
import sqlite3
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote

from cratewise.core import cues, grids, own_playlists
from cratewise.core.usb.grid import mp3_offset_s
from cratewise.db import transaction, utc_now
from cratewise.paths import path_key

MAX_BYTES = 300 * 1024 * 1024
MAX_DEPTH = 40
SAME_LENGTH_S = 1.5  # TotalTime has whole seconds
LISTED = 500  # names in a report
HOT, MEMORY, LOOP = range(8), -1, 4
# Rekordbox writes red, green, blue; ours by their nearest colour.
RGB = {
    "green": (40, 226, 20), "aqua": (0, 224, 255), "blue": (48, 90, 255), "purple": (180, 50, 255),
    "pink": (255, 18, 123), "red": (230, 40, 40), "orange": (224, 100, 27), "yellow": (195, 175, 4),
}  # fmt: skip


class ImportFileError(ValueError):
    """The file can't be used; the message is for the user."""


@dataclass
class Song:
    path: str
    name: str
    size: int
    seconds: float
    bpm: float
    grid: list[list[float]] = field(default_factory=list)  # [ms, BPM, place in the bar]
    cues: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Exported:
    songs: dict[str, Song] = field(default_factory=dict)  # by TrackID
    playlists: list[tuple[str, list[str]]] = field(default_factory=list)  # name, TrackIDs


# ---------------------------------------------------------------------- reading


def _number(text: str | None, default: float = 0.0) -> float:
    try:
        value = float(text or default)
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def location(uri: str) -> str:
    """file://localhost/C:/Music/a%20b.mp3 -> C:/Music/a b.mp3"""
    text = unquote(re.sub(r"^file://(localhost)?", "", uri, flags=re.IGNORECASE))
    return text[1:] if re.match(r"^/[A-Za-z]:", text) else text


def _color(mark: ET.Element, slot: int | None) -> str:
    if slot is None:
        return "red"
    if mark.get("Red") is None:
        return cues.COLORS[slot]
    red, green, blue = (
        min(255.0, max(0.0, _number(mark.get(c)))) for c in ("Red", "Green", "Blue")
    )
    # By hue: a pale green is still green, though its numbers are closer to our yellow.
    want = colorsys.rgb_to_hsv(red, green, blue)[0]

    def off(name: str) -> float:
        d = abs(colorsys.rgb_to_hsv(*RGB[name])[0] - want)
        return min(d, 1 - d)

    return min(RGB, key=off)


def _loop_beats(ms: float, bpm: float) -> float | None:
    """The length in beats if it is one of the usual ones."""
    n = ms * bpm / 60_000
    if n <= 0:
        return None
    near = 2.0 ** round(math.log2(n))
    return near if 1 / 32 <= near <= 512 and abs(n - near) <= 0.02 * near else None


def _tempo_at(grid: list[list[float]], ms: float, bpm: float) -> float:
    return next((g[1] for g in reversed(grid) if g[0] <= ms), grid[0][1] if grid else bpm)


def _song(e: ET.Element) -> Song | None:
    path = location(e.get("Location") or "")
    name = PurePosixPath(path.replace("\\", "/")).name
    if not name:
        return None
    song = Song(path, name, int(_number(e.get("Size"))), _number(e.get("TotalTime")),
                _number(e.get("AverageBpm")))  # fmt: skip
    for t in e.iter("TEMPO"):
        bar, bpm = int(_number(t.get("Battito"), 1)), _number(t.get("Bpm"))
        if (t.get("Metro") or "4/4") != "4/4":
            song.grid = []  # players count to four, and so does Cratewise
            break
        if bpm > 0 and 1 <= bar <= 4:
            song.grid.append([_number(t.get("Inizio")) * 1000, bpm, bar])
    try:
        song.grid = grids.as_lists(grids.clean(song.grid)) if song.grid else []
    except grids.GridError:
        song.grid = []
    seen: set[tuple[str, int]] = set()
    points = 0
    for m in e.iter("POSITION_MARK"):
        num, kind = int(_number(m.get("Num"), MEMORY)), int(_number(m.get("Type")))
        start = round(_number(m.get("Start"), -1) * 1000)
        if start < 0 or (num != MEMORY and num not in HOT):
            continue
        slot = None if num == MEMORY else num
        key = ("m", start) if slot is None else ("h", slot)
        if key in seen or (slot is None and points == cues.MAX_MEMORY):
            continue
        seen.add(key)
        points += slot is None
        end = round(_number(m.get("End")) * 1000) if kind == LOOP else 0
        text = "".join(c for c in m.get("Name") or "" if c.isprintable()).strip()
        song.cues.append({
            "kind": "memory" if slot is None else "hot", "slot": slot, "time_ms": start,
            "end_ms": end if end > start else None,
            "beats": _loop_beats(end - start, _tempo_at(song.grid, start, song.bpm))
            if end > start else None,
            "color": _color(m, slot), "name": text[: cues.MAX_NAME],
        })  # fmt: skip
    return song


def _lists(
    node: ET.Element, by_path: dict[str, str], folder: str = "", depth: int = 0
) -> Iterator[tuple[str, list[str]]]:
    if depth > MAX_DEPTH:
        raise ImportFileError("The playlist folders in this file are nested too deep.")
    for n in node.findall("NODE"):
        name = f"{folder}{(n.get('Name') or 'Playlist').strip()}"
        if n.get("Type") == "0":
            yield from _lists(n, by_path, f"{name} / ", depth + 1)
            continue
        keys = [t.get("Key") or "" for t in n.findall("TRACK")]
        if n.get("KeyType") == "1":  # by path instead of number
            keys = [by_path.get(path_key(location(k)), "") for k in keys]
        yield name, keys


def read(file: Path) -> Exported:
    if file.stat().st_size > MAX_BYTES:
        raise ImportFileError("The file is too large to be a Rekordbox collection.")
    with file.open("rb") as f:
        head = f.read(65_536)
    before = head.split(b"<DJ_PLAYLISTS", 1)
    if len(before) != 2 or b"<!DOCTYPE" in before[0] or b"<!ENTITY" in before[0]:
        raise ImportFileError(
            "This isn't a collection from Rekordbox. In Rekordbox: File, then"
            " “Export Collection in xml format”."
        )
    out = Exported()
    by_path: dict[str, str] = {}
    try:
        inside: list[ET.Element] = []
        for event, e in ET.iterparse(file, events=("start", "end")):
            if event == "start":
                inside.append(e)
                if len(inside) > MAX_DEPTH + 10:
                    raise ImportFileError("The playlist folders in this file are nested too deep.")
                continue
            inside.pop()
            parent = inside[-1].tag if inside else ""
            if e.tag == "TRACK" and parent == "COLLECTION":
                if (song := _song(e)) and (tid := e.get("TrackID")):
                    out.songs[tid] = song
                    by_path[path_key(song.path)] = tid
                inside[-1].remove(e)  # a large collection doesn't pile up in memory
            elif e.tag == "PLAYLISTS":
                for root in e.findall("NODE"):
                    out.playlists += _lists(root, by_path)
    except ET.ParseError as e:
        raise ImportFileError("The file is damaged or not complete. Export it again.") from e
    return out


# ---------------------------------------------------------------------- finding the songs


def match(conn: sqlite3.Connection, songs: dict[str, Song]) -> tuple[dict[str, int], set[str]]:
    """TrackID -> song in the library, and those where more than one fits. By path, else by file
    name and length: never guessed."""
    paths: dict[str, int] = {}
    names: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in conn.execute(
        "SELECT id, path_key, filename, duration_s, size_bytes FROM tracks WHERE status = 'present'"
    ):
        paths[r["path_key"]] = r["id"]
        names[path_key(r["filename"] or "")].append(r)
    found: dict[str, int] = {}
    unsure: set[str] = set()
    for tid, s in songs.items():
        if (exact := paths.get(path_key(s.path))) is not None:
            found[tid] = exact
            continue
        fits = [
            r for r in names.get(path_key(s.name), [])
            if r["duration_s"] and s.seconds and abs(r["duration_s"] - s.seconds) <= SAME_LENGTH_S
        ]  # fmt: skip
        if len(fits) > 1:
            fits = [r for r in fits if s.size and r["size_bytes"] == s.size] or fits
        if len(fits) == 1:
            found[tid] = int(fits[0]["id"])
        elif fits:
            unsure.add(tid)
    return found, unsure


def _shifted(song: Song, late_ms: float) -> tuple[list[dict[str, Any]], list[list[float]]]:
    """Rekordbox counts from the start of the file, Cratewise from the first sound of an MP3."""
    marks = []
    for c in song.cues:
        at = max(0, round(c["time_ms"] - late_ms))
        end = None if c["end_ms"] is None else round(c["end_ms"] - late_ms)
        marks.append({**c, "time_ms": at, "end_ms": end if end and end > at else None})
    grid = [[at - late_ms, bpm, bar] for at, bpm, bar in song.grid]
    return marks, grids.as_lists(grids.clean(grid)) if grid else []


def _late(path: str) -> float | None:
    try:
        return mp3_offset_s(Path(path)) * 1000
    except OSError:
        return None  # the drive isn't there: where the marks belong can't be said


def _plain(marks: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """What makes cues the same: not their colour or name."""
    return sorted(
        (c["slot"] is None, c["slot"] or 0, c["time_ms"], c["end_ms"] or 0) for c in marks
    )


@dataclass
class _Ready:
    file: Exported
    found: dict[str, int]
    unsure: set[str]
    cues: dict[int, list[dict[str, Any]]] = field(default_factory=dict)  # new ones
    other: dict[int, list[dict[str, Any]]] = field(default_factory=dict)  # the song has its own
    grids: dict[int, list[list[float]]] = field(default_factory=dict)
    kept_grids: int = 0
    playlists: list[tuple[str, list[int], int, str]] = field(default_factory=list)


def _ready(
    conn: sqlite3.Connection, file: Path, progress: Callable[[int, int], None] | None = None
) -> _Ready:
    data = read(file)
    found, unsure = match(conn, data.songs)
    out = _Ready(data, found, unsure)
    mine = {
        int(r[0]): str(r[1])
        for r in conn.execute("SELECT track_id, source FROM track_grids")
    }  # fmt: skip
    where = dict(conn.execute("SELECT id, path FROM tracks").fetchall())
    for n, (key, tid) in enumerate(found.items()):
        if progress and n % 50 == 0:
            progress(n, len(found))
        song = data.songs[key]
        if not song.cues and not song.grid:
            continue
        late = _late(where[tid])
        if late is None:
            continue
        marks, grid = _shifted(song, late)
        if marks:
            have = cues.of_track(conn, tid)
            if not have:
                out.cues[tid] = marks
            elif _plain(have) != _plain(marks):
                out.other[tid] = marks
        if grid:
            now = grids.of_track(conn, tid)
            if now and grids.as_lists(now) == grid:
                continue
            if mine.get(tid) == "user":
                out.kept_grids += 1
            else:
                out.grids[tid] = grid
    have_lists: dict[str, list[list[int]]] = defaultdict(list)
    for r in conn.execute("SELECT id, name FROM playlists WHERE source = ?", (own_playlists.OWN,)):
        items = conn.execute(
            "SELECT track_id FROM playlist_items WHERE playlist_id = ? ORDER BY position", (r[0],)
        )
        have_lists[r[1]].append([i[0] for i in items])
    for name, keys in data.playlists:
        ids = list(dict.fromkeys(found[k] for k in keys if k in found))
        name = " ".join(name.split())[: own_playlists.MAX_NAME].strip() or "Playlist"
        state = "new"
        if name in have_lists:
            state = "same" if ids in have_lists[name] else "name"
        out.playlists.append((name, ids, len(keys), state))
    return out


def plan(
    conn: sqlite3.Connection, file: Path, progress: Callable[[int, int], None] | None = None
) -> dict[str, Any]:
    """What the file would bring. Changes nothing."""
    r = _ready(conn, file, progress)
    missing = [s.name for k, s in r.file.songs.items() if k not in r.found and k not in r.unsure]
    unsure = [r.file.songs[k].name for k in r.unsure]
    songs = {
        int(t["id"]): {**dict(t), "title": t["title"] or t["filename"]}
        for t in conn.execute("SELECT id, artist, title, mix, duration_s, filename FROM tracks")
        if t["id"] in r.other
    }
    return {
        "songs": len(r.file.songs), "found": len(r.found),
        "missing": sorted(missing, key=str.casefold)[:LISTED], "missing_count": len(missing),
        "unsure": sorted(unsure, key=str.casefold)[:LISTED], "unsure_count": len(unsure),
        "playlists": [
            {"name": n, "songs": total, "found": len(ids), "state": state}
            for n, ids, total, state in r.playlists
        ],
        "cues": len(r.cues),
        "other_cues": [
            {"song": songs[tid], "mine": len(cues.of_track(conn, tid)), "theirs": len(c)}
            for tid, c in r.other.items()
        ],
        "grids": len(r.grids), "changing": sum(len(g) > 1 for g in r.grids.values()),
        "kept_grids": r.kept_grids,
    }  # fmt: skip


# ---------------------------------------------------------------------- doing it


def run(
    conn: sqlite3.Connection,
    file: Path,
    *,
    playlists: Collection[int] = (),
    take_cues: bool = False,
    take_grids: bool = False,
    replace: Collection[int] = (),
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """`playlists`: their places in the plan. `replace`: songs whose own cues go. All or nothing."""
    r = _ready(conn, file, progress)
    before: dict[str, Any] = {"playlists": [], "cues": {}, "grids": {}}
    marks = dict(r.cues) if take_cues else {}
    marks |= {tid: c for tid, c in r.other.items() if tid in set(replace)}
    wanted = [r.playlists[i] for i in sorted(set(playlists)) if 0 <= i < len(r.playlists)]
    with transaction(conn):
        for name, ids, _, state in wanted:
            if state == "same" or not ids:
                continue
            new = own_playlists.create(conn, name, ids)
            before["playlists"].append([new, _items(conn, new)])
        for tid, theirs in marks.items():
            was = cues.of_track(conn, tid)
            before["cues"][tid] = [was, cues.save(conn, tid, theirs)]
        for tid, grid in r.grids.items() if take_grids else ():
            old, runs = grids.of_track(conn, tid), grids.measured(conn, tid)
            now = grids.save(conn, tid, grid, source="rekordbox")
            assert now
            before["grids"][tid] = [old and grids.as_lists(old), grids.as_lists(now), runs]
        result: dict[str, Any] = {
            "playlists": len(before["playlists"]),
            "cues": len(marks), "grids": len(before["grids"]),
        }  # fmt: skip
        if any(result.values()):
            cur = conn.execute(
                "INSERT INTO rekordbox_imports (at, result, before) VALUES (?, ?, ?)",
                (utc_now(), json.dumps(result), json.dumps(before)),
            )
            result["id"] = cur.lastrowid
        # Song parts, kick and groove belong to the beats they were measured with.
        result["again"] = [tid for tid in before["grids"] if grids.to_measure(conn, tid)]
    return result


def _items(conn: sqlite3.Connection, playlist_id: int) -> list[int]:
    sql = "SELECT track_id FROM playlist_items WHERE playlist_id = ? ORDER BY position"
    return [r[0] for r in conn.execute(sql, (playlist_id,))]


def undo(conn: sqlite3.Connection, number: int) -> dict[str, int]:
    """Take an import back. What the user changed since then stays."""
    with transaction(conn):
        row = conn.execute(
            "SELECT before FROM rekordbox_imports WHERE id = ? AND undone_at IS NULL", (number,)
        ).fetchone()
        if row is None:
            raise LookupError("This import is undone already.")
        before = json.loads(row[0])
        kept = 0
        for pid, items in before["playlists"]:
            if _items(conn, pid) == items:
                conn.execute("DELETE FROM playlists WHERE id = ?", (pid,))
            else:
                there = conn.execute("SELECT 1 FROM playlists WHERE id = ?", (pid,)).fetchone()
                kept += there is not None
        for tid, (was, became) in before["cues"].items():
            if cues.of_track(conn, int(tid)) == became:
                cues.save(conn, int(tid), was)
            else:
                kept += 1
        for tid, (old, now, runs) in before["grids"].items():
            have = grids.of_track(conn, int(tid))
            if have and grids.as_lists(have) == now:
                untouched = not any(grids.measured(conn, int(tid)).values())
                grids.save(conn, int(tid), old, source="rekordbox")
                if untouched:
                    grids.still_measured(conn, int(tid), runs)
            else:
                kept += have is not None
        conn.execute("UPDATE rekordbox_imports SET undone_at = ? WHERE id = ?", (utc_now(), number))
    return {"kept": kept}


def last(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The latest import that can be undone."""
    r = conn.execute(
        "SELECT id, at, result FROM rekordbox_imports WHERE undone_at IS NULL"
        " ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return {"id": r["id"], "at": r["at"], **json.loads(r["result"])} if r else None
