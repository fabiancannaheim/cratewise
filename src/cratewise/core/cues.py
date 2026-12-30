"""Hot cues, memory points and loops (M34, docs/PLAN_CUES.md).

They belong to the user: nothing here guesses one. Times are whole milliseconds from the
start of the audio as Cratewise decodes and plays it; the few milliseconds a player adds in front
of an MP3 are the export's business (`grid.mp3_offset_s`).
"""

from __future__ import annotations

import base64
import json
import logging
import math
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

from cratewise.core import grids
from cratewise.core.audio import (
    MAX_DECODE_SECONDS,
    WHOLE_SECONDS,
    DecodeError,
    Signal,
    decode,
    resample,
)
from cratewise.core.binaries import is_quiet, quietly
from cratewise.core.lazy import load
from cratewise.db import transaction, utc_now
from cratewise.paths import long_path

log = logging.getLogger(__name__)

HOT_SLOTS = 8
MAX_MEMORY = 10
MAX_NAME = 40
MAX_MS = 24 * 3600 * 1000
# The colours a Rekordbox library knows by name.
COLORS = ("green", "aqua", "blue", "purple", "pink", "red", "orange", "yellow")
FIELDS = ("kind", "slot", "time_ms", "end_ms", "beats", "color", "name")

PER_SECOND = 150  # columns of the large waveform, as many as a player shows
VERSION = 5  # part of the cache name: raise it when the picture, the grid or the parts change
KEEP_PREPARED = 400  # 0.3 MB each


class CueError(ValueError):
    """The cues can't be saved like this; the message is for the user."""


class CuesChanged(CueError):
    """Somebody else (another window) changed them meanwhile."""


# ---------------------------------------------------------------------- the user's cues


def of_track(conn: sqlite3.Connection, track_id: int) -> list[dict[str, Any]]:
    """Hot cues A to H, then the memory points in the order of the song."""
    return [
        dict(r)
        for r in conn.execute(
            f"SELECT {', '.join(FIELDS)} FROM cues WHERE track_id = ?"
            " ORDER BY slot IS NULL, slot, time_ms",
            (track_id,),
        )
    ]


def _clean(cue: dict[str, Any]) -> dict[str, Any]:
    c = {f: cue.get(f) for f in FIELDS}
    if c["kind"] not in ("hot", "memory"):
        raise CueError("A cue is either a hot cue or a memory point.")
    if c["kind"] == "memory":
        c["slot"] = None
    elif not isinstance(c["slot"], int) or not 0 <= c["slot"] < HOT_SLOTS:
        raise CueError("Hot cues have the letters A to H.")
    start, end = c["time_ms"], c["end_ms"]
    if not isinstance(start, int) or not 0 <= start <= MAX_MS:
        raise CueError("The cue is outside the song.")
    if end is None:
        c["beats"] = None
    elif not isinstance(end, int) or not start < end <= MAX_MS:
        raise CueError("A loop has to end after its start.")
    if c["beats"] is not None and not (math.isfinite(c["beats"]) and 0 < c["beats"] <= 512):
        raise CueError("That isn't a loop length.")
    if c["color"] not in COLORS:
        raise CueError(f"No such colour: {c['color']}")
    name = "".join(ch for ch in str(c["name"] or "") if ch.isprintable()).strip()
    if len(name) > MAX_NAME:
        raise CueError(f"A cue's name can have {MAX_NAME} letters.")
    c["name"] = name
    return c


def counts(conn: sqlite3.Connection) -> dict[int, int]:
    """How many cues each prepared song has. Only those: a short list in any library."""
    return {
        int(r[0]): int(r[1])
        for r in conn.execute("SELECT track_id, count(*) FROM cues GROUP BY track_id")
    }


def save(
    conn: sqlite3.Connection,
    track_id: int,
    cues: list[dict[str, Any]],
    was: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Replace the song's cues. With `was`, only if they are still what the caller saw."""
    new = [_clean(c) for c in cues]
    slots = [c["slot"] for c in new if c["kind"] == "hot"]
    if len(slots) != len(set(slots)):
        raise CueError("Two hot cues have the same letter.")
    points = [c["time_ms"] for c in new if c["kind"] == "memory"]
    if len(points) != len(set(points)):
        raise CueError("There is a memory point here already.")
    if len(points) > MAX_MEMORY:
        raise CueError(f"A song can have {MAX_MEMORY} memory points.")
    with transaction(conn):
        if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is None:
            raise LookupError(f"No track {track_id}.")
        if was is not None:
            now = of_track(conn, track_id)
            if now != [{f: c.get(f) for f in FIELDS} for c in was]:
                raise CuesChanged("The cues of this song were changed in another window.")
        conn.execute("DELETE FROM cues WHERE track_id = ?", (track_id,))
        _insert(conn, track_id, new, None)
    return of_track(conn, track_id)


def _insert(
    conn: sqlite3.Connection, track_id: int, cues: list[dict[str, Any]], origin: int | None
) -> None:
    conn.executemany(
        f"INSERT INTO cues (track_id, {', '.join(FIELDS)}, updated_at, inherited_from)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(track_id, *(c[f] for f in FIELDS), utc_now(), origin) for c in cues],
    )


# ---------------------------------------------------------------------- duplicates

ALIGN_RATE = 11025
PIECE_S = 20.0
SAME_SOUND = 0.8  # how alike the two pieces have to be (1 = the same)
SAME_PLACE_S = 0.003  # both pieces have to lie equally far apart


def _place(piece: Signal, whole: Signal) -> tuple[int, float]:
    """Where `piece` sits in `whole` (in samples) and how alike they are there."""
    load("scipy.signal")
    from scipy.signal import correlate

    n = len(piece)
    x, y = piece.astype(np.float64), whole.astype(np.float64)
    hits = correlate(y, x, mode="valid", method="fft")
    power = np.concatenate([[0.0], np.cumsum(y**2)])
    scale = np.sqrt(np.maximum(power[n:] - power[:-n], 1e-9) * max(float((x**2).sum()), 1e-9))
    at = int(np.argmax(hits / scale))
    return at, float(hits[at] / scale[at])


def shift_s(a: Signal, b: Signal, rate: int) -> float | None:
    """How much later the same music comes in `b` than in `a`. None if it isn't the same recording
    from start to end (another edit or master, another speed)."""
    a, b = resample(a, rate, ALIGN_RATE), resample(b, rate, ALIGN_RATE)
    n = min(int(PIECE_S * ALIGN_RATE), len(a) // 4)
    if n < ALIGN_RATE or len(b) < n:
        return None
    found = []
    for start in (len(a) // 5, len(a) - len(a) // 5 - n):
        at, alike = _place(a[start : start + n], b)
        if alike < SAME_SOUND:
            return None
        found.append((at - start) / ALIGN_RATE)
    return found[0] if abs(found[0] - found[1]) <= SAME_PLACE_S else None


def _file_now(conn: sqlite3.Connection, track_id: int) -> Path:
    """Where the audio of a track in quarantine lies."""
    r = conn.execute(
        "SELECT dst_path FROM action_log WHERE track_id = ? AND status = 'applied'"
        " AND action = 'quarantine' ORDER BY id DESC LIMIT 1",
        (track_id,),
    ).fetchone()
    if r is None or not r[0]:
        raise DecodeError("not in quarantine")
    return Path(r[0])


# What was made for the sound of a song by hand: the same for both.
_BY_HAND = ("cues", "track_grids")


def _has(conn: sqlite3.Connection, table: str, track_id: int) -> bool:
    sql = f"SELECT 1 FROM {table} WHERE track_id = ? LIMIT 1"
    return conn.execute(sql, (track_id,)).fetchone() is not None


def take_over(conn: sqlite3.Connection, group_ids: list[int]) -> int:
    """After duplicates were cleared: the kept file gets the cues and the beat grid of a removed
    copy, where it has none and both are the same recording. Two files of one song rarely start
    at the same millisecond, so the sound decides by how much they move. Reads audio: never call
    it inside a transaction."""
    done = 0
    for gid in group_ids:
        g = conn.execute(
            "SELECT g.keeper_track_id AS keeper, t.path, t.content_hash FROM duplicate_groups g"
            " JOIN tracks t ON t.id = g.keeper_track_id"
            " WHERE g.id = ? AND g.status != 'ignored' AND t.status = 'present'",
            (gid,),
        ).fetchone()
        if g is None:
            continue
        missing = {t for t in _BY_HAND if not _has(conn, t, g["keeper"])}
        copies = conn.execute(
            "SELECT t.id, t.content_hash, max(c.updated_at) AS at FROM duplicate_members m"
            " JOIN tracks t ON t.id = m.track_id"
            " JOIN (SELECT track_id, updated_at FROM cues"
            "       UNION ALL SELECT track_id, updated_at FROM track_grids) c ON c.track_id = t.id"
            " WHERE m.group_id = ? AND t.id != ? AND t.status = 'quarantined'"
            " GROUP BY t.id ORDER BY at DESC",
            (gid, g["keeper"]),
        ).fetchall()
        kept = None
        for copy in copies:
            useful = {t for t in missing if _has(conn, t, copy["id"])}
            if not useful:
                continue
            shift: float | None = 0.0
            length = math.inf
            if copy["content_hash"] is None or copy["content_hash"] != g["content_hash"]:
                try:
                    kept = kept or decode(long_path(Path(g["path"])))
                    other = decode(long_path(_file_now(conn, copy["id"])))
                except (DecodeError, OSError):
                    continue
                own = resample(kept.samples, kept.sample_rate, other.sample_rate)
                shift = shift_s(other.samples, own, other.sample_rate)
                # Of a very long song only the first minutes were read: its end isn't known.
                length = math.inf if kept.capped else kept.seconds * 1000
            if shift is None:
                continue
            moved = []
            for c in of_track(conn, copy["id"]) if "cues" in useful else []:
                c["time_ms"] += round(shift * 1000)
                c["end_ms"] = c["end_ms"] and c["end_ms"] + round(shift * 1000)
                if c["time_ms"] >= 0 and (c["end_ms"] or c["time_ms"]) <= length:
                    moved.append(c)
            with transaction(conn):
                if moved and not _has(conn, "cues", g["keeper"]):
                    _insert(conn, g["keeper"], moved, copy["id"])
                grid = grids.of_track(conn, copy["id"]) if "track_grids" in useful else None
                if grid and not _has(conn, "track_grids", g["keeper"]):
                    grids.save(
                        conn, g["keeper"], grids.moved(grid, shift), origin=copy["id"],
                        source=grids.source_of(conn, copy["id"]) or "user",
                    )  # fmt: skip
            missing -= useful
            done += 1
    return done


def left_behind(conn: sqlite3.Connection, group_ids: list[int]) -> int:
    """Groups where a removed copy has cues or a beat grid and the kept file got none."""
    lost = " OR ".join(
        f"(EXISTS (SELECT 1 FROM {t} c WHERE c.track_id = m.track_id)"
        f" AND NOT EXISTS (SELECT 1 FROM {t} k WHERE k.track_id = g.keeper_track_id))"
        for t in _BY_HAND
    )
    row = conn.execute(
        f"""SELECT count(DISTINCT g.id) FROM duplicate_groups g
           JOIN duplicate_members m ON m.group_id = g.id AND m.track_id != g.keeper_track_id
           JOIN tracks t ON t.id = m.track_id AND t.status = 'quarantined'
           WHERE g.id IN (SELECT value FROM json_each(?)) AND g.status != 'ignored'
             AND ({lost})""",
        (json.dumps(group_ids),),
    ).fetchone()
    return int(row[0])


def drop_inherited(conn: sqlite3.Connection, restored: int) -> None:
    """The removed copy is back: what the kept file took from it goes again."""
    conn.execute("DELETE FROM cues WHERE inherited_from = ?", (restored,))
    grids.drop_inherited(conn, restored)


# ---------------------------------------------------------------------- the large waveform

_lock = threading.Lock()  # the cache folder and the list of locks; never held for long
_song_locks: dict[int, threading.Lock] = {}  # those who wait for a song share the work
_ahead_song = threading.Condition()
_ahead_id: int | None = None  # the song being prepared ahead
PATIENCE_S = 3.0
_rekordbox_lock = threading.Lock()
_rekordbox: tuple[float, Path, Any] | None = None


def _rekordbox_library(folder: Path | None) -> Any:
    """Looking through Rekordbox's folder takes a moment, so it is remembered for a while."""
    from cratewise.core.usb import rekordbox

    global _rekordbox
    if folder is None:
        return rekordbox.Library()
    with _rekordbox_lock:
        now = time.monotonic()
        if _rekordbox is None or _rekordbox[1] != folder or now - _rekordbox[0] > 600:
            _rekordbox = (now, folder, rekordbox.read_library(folder))
        return _rekordbox[2]


@contextmanager
def _turn(track_id: int) -> Iterator[None]:
    """One song is prepared once at a time, with one exception: what is prepared ahead runs at
    the lowest priority and can take minutes on a busy computer. Someone who waits for that
    song gives it a moment, then does the work themselves."""
    global _ahead_id
    with _lock:
        song = _song_locks.setdefault(track_id, threading.Lock())
    if not is_quiet():
        with _ahead_song:
            _ahead_song.wait_for(lambda: _ahead_id != track_id, PATIENCE_S)
        with song:
            yield
        return
    with song:  # someone is at it already: then it is in the cache afterwards
        pass
    with _ahead_song:
        _ahead_id = track_id
    try:
        yield
    finally:
        with _ahead_song:
            _ahead_id = None
            _ahead_song.notify_all()


def prepare(
    path: Path,
    cache_dir: Path,
    track_id: int,
    mtime_ns: int,
    bpm: float,
    rekordbox: Path | None,
    by_hand: Sequence[grids.Section] | None = None,
) -> dict[str, Any]:
    """The waveform in detail and the beats the export would write, from the cache or
    freshly made (a few seconds). The music file is only read."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    source = "h" + grids.mark(by_hand) if by_hand else "r" if rekordbox else "o"
    file = cache_dir / f"{track_id}-{mtime_ns}-{round(bpm * 100)}{source}-v{VERSION}.json"
    with _turn(track_id):
        if file.is_file():
            try:
                found: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
                # Ones made when less of a long song was read are made again.
                if not found.get("capped") or found["seconds"] >= WHOLE_SECONDS - 1:
                    file.touch()  # the oldest unused ones go first
                    return found
            except ValueError:
                pass
        data = _prepare(path, bpm, rekordbox, by_hand)
        with _lock:
            for old in cache_dir.glob(f"{track_id}-*.json"):
                old.unlink(missing_ok=True)
            file.write_text(json.dumps(data), encoding="utf-8")
            files = sorted(cache_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
            for old in files[:-KEEP_PREPARED]:
                old.unlink(missing_ok=True)
        return data


_ahead: list[Callable[[], object]] = []
_ahead_lock = threading.Lock()
_ahead_thread: threading.Thread | None = None


_asked = threading.Condition()
_asked_now = 0


@contextmanager
def someone_waits() -> Iterator[None]:
    """While this is open, no further song is prepared in the background."""
    global _asked_now
    with _asked:
        _asked_now += 1
    try:
        yield
    finally:
        with _asked:
            _asked_now -= 1
            _asked.notify_all()


def prepare_ahead(songs: Sequence[Callable[[], object]]) -> None:
    """Prepare these in the background, one after the other, instead of what still waited.
    Nobody waits for them, so a song that fails is left for when it is asked for."""
    global _ahead_thread
    with _ahead_lock:
        _ahead[:] = songs
        if _ahead and _ahead_thread is None:
            _ahead_thread = threading.Thread(target=_work_ahead, name="cw-ahead", daemon=True)
            _ahead_thread.start()


def _work_ahead() -> None:
    global _ahead_thread
    while True:
        with _ahead_lock:
            if not _ahead:
                _ahead_thread = None
                return
            song = _ahead.pop(0)
        with _asked:
            _asked.wait_for(lambda: _asked_now == 0)
        try:
            with quietly():
                song()
        except Exception as e:
            log.info("not prepared ahead: %s", e)


def _prepare(
    path: Path, bpm: float, rekordbox: Path | None, by_hand: Sequence[grids.Section] | None
) -> dict[str, Any]:
    from cratewise.analyzers.waveform import compute
    from cratewise.core import parts
    from cratewise.core.usb import grid

    audio = decode(long_path(path), WHOLE_SECONDS)
    x, rate = audio.samples, audio.sample_rate
    size = max(64, round(rate / PER_SECOND))
    points = max(1, len(x) // size)
    w = compute(x[: points * size], rate, points=points, capped=audio.capped)
    beats: list[tuple[int, int]] = []
    origin, sure = "", 0.0
    sections: list[list[float]] = []  # to start correcting from
    offset = grid.mp3_offset_s(path)  # Rekordbox's grids count from there
    if by_hand:
        beats = grids.in_ms(by_hand, audio.seconds)
        sections = grids.as_lists(by_hand)
        origin, sure, bpm = "hand", 1.0, grids.main_bpm(by_hand, audio.seconds)
    elif theirs := _rekordbox_library(rekordbox).beats(path.name, x, rate):
        beats = [(round((b.time_s - offset) * 1000), b.beat_in_bar) for b in theirs]
        sections = [[round(at - offset * 1000, 3), b, n] for at, b, n in grids.of_beats(theirs)]
        origin, sure, bpm = "rekordbox", 1.0, theirs[0].bpm
    elif own := grid.find(x[: MAX_DECODE_SECONDS * rate], rate, bpm):
        beats = [(round(b.time_s * 1000), b.beat_in_bar) for b in own.beats(audio.seconds)]
        sections = [[round(own.first_beat_s * 1000, 3), own.bpm, own.first_number]]
        origin, sure, bpm = "own", own.confidence, own.bpm
    beats = [b for b in beats if b[0] >= 0]
    certain = sure >= parts.SURE  # else snapping to the beat starts switched off
    bands = np.concatenate([w.peak, w.low, w.mid, w.high])
    return {
        "seconds": round(audio.seconds, 3),
        "capped": audio.capped,
        "per_second": rate / size,
        "points": w.points,
        "data": base64.b64encode(bands.tobytes()).decode("ascii"),
        "bpm": round(float(bpm), 2),
        "beats": beats,
        "sections": sections,
        "grid": origin,
        "sure": certain,
        "parts": parts.of_song(x, rate, beats) if certain else [],
    }
