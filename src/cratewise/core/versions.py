"""Versions of an own track (S4): which files belong together, and what changed between two.

Two versions are lined up piece by piece, so eight bars added in the intro don't make everything
after them "different". Files are only read, and project files are never opened.
"""

from __future__ import annotations

import base64
import os
import re
import sqlite3
import unicodedata
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import reference
from cratewise.core.audio import SAMPLE_RATE
from cratewise.core.keep import kept
from cratewise.core.lazy import load
from cratewise.core.scanner import AUDIO_EXTENSIONS
from cratewise.db import transaction
from cratewise.paths import long_path

Floats = NDArray[np.floating[Any]]

VERSION = 1  # of the kept traces: raise it when they change
KEPT = 200
MAX_FILES = 5000
MAX_DEPTH = 6
# Of Ableton and other programs: recordings and samples, not bounces.
NOT_BOUNCES = {"samples", "backup", "ableton project info", "presets", "audio files", "freeze"}

FPS = 100
WINDOW = 2048
BANDS = (("bass", 20, 150), ("mids", 150, 2000), ("highs", 2000, 16000))
STEP_S = 1  # the pieces are found in steps of this
SWITCH = 4.0  # what a jump has to win, in seconds of a perfect match
NOTHING = 0.6  # how alike two moments must be: versions of real songs are at 0.9, chance at 0.5
CHANGED_DB = 1.5
CHANGED_S = 3
HEARD_DB = -50.0
SAME = 0.25  # of the shorter one has to be found again, or they are different tracks

# ---------------------------------------------------------------- which belong together

_MARKS = re.compile(
    r"""\(\d+\)|\[\d+\]
    |\b(19|20)\d\d[ ]?\d\d[ ]?\d\d\b|\b\d\d[ ]\d\d[ ](19|20)?\d\d\b|\b\d{6}\b
    |\bv(er|ersion)?[ ]?\d+([ ]\d+)*[a-z]?\b
    |\b(mix|mixdown|master|bounce|render|export|rev|take|draft|demo)[ ]?\d+\b
    |\b(final|pre[ ]?master(ed)?|master(ed)?|mastering|mixdown|bounce|render|export|draft|wip
       |rough|copy|kopie|new|neu|alt|old|unmastered|loud|limited|clean[ ]?up)\b
    |\b\d+[ ]?(bit|khz|kbps|k)\b""",
    re.IGNORECASE | re.VERBOSE,
)
_NUMBER = re.compile(r"(?<=\S) \d{1,3}$")
_COUNTED = re.compile(  # "Idea 12" is another idea than "Idea 13"
    r"^(idea|untitled|unbenannt|track|beat|loop|sketch|project|song|jam|test|audio|spur)s? \d+$",
    re.IGNORECASE,
)


def name_of(file: Path) -> str:
    """The track's name without what only tells its versions apart."""
    for text in (file.stem, file.parent.name):  # "Night Bus/final 2.wav"
        plain = re.sub(r"[\s_.\-\u2013\u2014]+", " ", unicodedata.normalize("NFC", text)).strip()
        short = re.sub(r"\s+", " ", re.sub(r"[(\[]\s*[)\]]", " ", _MARKS.sub(" ", plain))).strip()
        if short and not _COUNTED.match(short):
            short = _NUMBER.sub("", short)
        if short and not short.isdigit():
            return short
    return file.stem


def find(folder: Path) -> dict[str, Any]:
    """The tracks in a folder with their versions, the newest first."""
    songs: dict[str, dict[str, Any]] = {}
    count, more = 0, False
    todo = [(folder, 0)]
    while todo and not more:
        here, depth = todo.pop()
        try:
            entries = sorted(os.scandir(long_path(here)), key=lambda e: e.name)
        except OSError:
            if here == folder:
                raise
            continue
        for e in entries:
            if e.name.startswith(".") or e.is_symlink():
                continue
            path = here / e.name
            if e.is_dir():
                if depth < MAX_DEPTH and e.name.casefold() not in NOT_BOUNCES:
                    todo.append((path, depth + 1))
                continue
            if path.suffix[1:].lower() not in AUDIO_EXTENSIONS:
                continue
            if count >= MAX_FILES:
                more = True
                break
            count += 1
            changed = e.stat().st_mtime
            name = name_of(path)
            song = songs.setdefault(name.casefold(), {"key": name.casefold(), "versions": []})
            song["versions"].append(
                {
                    "path": str(path), "name": path.name, "at": changed, "title": name,
                    "folder": "" if here == folder else str(here.relative_to(folder)),
                }
            )  # fmt: skip
    for song in songs.values():
        song["versions"].sort(key=lambda v: (v["at"], v["name"]), reverse=True)
        song["title"] = song["versions"][0]["title"]
        for v in song["versions"]:
            del v["title"]
            v["at"] = datetime.fromtimestamp(v["at"], UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "songs": sorted(songs.values(), key=lambda s: s["versions"][0]["at"], reverse=True),
        "more": more,
    }


# ------------------------------------------------------------------------ one file


def trace(mono: NDArray[np.float32], rate: int = SAMPLE_RATE) -> NDArray[np.uint8]:
    """Bass, mids and highs `FPS` times a second, in half decibels from -100 dB."""
    load("scipy.fft")
    from scipy import fft as sfft

    n = len(mono) * FPS // rate
    padded = np.pad(mono, WINDOW // 2)
    starts = np.arange(n) * rate // FPS
    window = np.hanning(WINDOW).astype(np.float32)
    scale = 2 / (float((window**2).sum()) * WINDOW)
    hz = np.fft.rfftfreq(WINDOW, 1 / rate)
    inside = [(hz >= low) & (hz < high) for _, low, high in BANDS]
    out = np.zeros((n, len(BANDS)))
    frames = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)
    for i in range(0, n, 1024):
        spec = np.abs(sfft.rfft(frames[starts[i : i + 1024]] * window, axis=1, workers=1)) ** 2
        for k, bins in enumerate(inside):
            out[i : i + 1024, k] = spec[:, bins].sum(axis=1) * scale
    db = 10 * np.log10(np.maximum(out, 1e-10))
    return np.asarray(np.clip(np.round((db + 100) * 2), 0, 255), dtype=np.uint8)


def measure(path: Path, keep: Path) -> dict[str, Any]:
    def work() -> dict[str, Any]:
        sound = reference.read(path)
        rows = trace(sound.mono)
        return {
            "numbers": reference.numbers(sound),
            "trace": base64.b64encode(rows.tobytes()).decode("ascii"),
        }

    return kept(keep, path, f"version{VERSION}", KEPT, work)


def _levels(measured: dict[str, Any]) -> Floats:
    raw = np.frombuffer(base64.b64decode(measured["trace"]), np.uint8)
    return raw.reshape(-1, len(BANDS)) / 2 - 100.0


# ------------------------------------------------------------------ lining two up


def _features(db: Floats) -> tuple[Floats, Floats]:
    """What happens (hits) and how it sounds (levels), both without the overall volume."""
    level = np.maximum(db, db.max() - 60)
    hits = np.zeros_like(level)
    hits[2:-2] = np.maximum(0, level[4:] - level[:-4])
    hits /= np.maximum(1e-6, np.sqrt((hits**2).mean(axis=0)))
    return hits, level - np.median(level, axis=0)


def _shifts(new: Floats, old: Floats) -> list[int]:
    """By how many frames the old version may have moved: the best guesses, over all and for
    every stretch by itself."""
    size = 1 << int(np.ceil(np.log2(len(new) + len(old))))
    new, old = new - new.mean(axis=0), old - old.mean(axis=0)
    energy = np.concatenate([[0.0], np.cumsum((old**2).sum(axis=1))])
    every = np.arange(size)
    every = np.where(every < len(new), every, every - size)
    there = np.conj(np.fft.rfft(old, size, axis=0))
    votes: dict[int, float] = {0: np.inf}
    chunk = 25 * FPS
    stretches = [(0, len(new), 8)]
    stretches += [(a, min(len(new), a + chunk), 4) for a in range(0, len(new), chunk // 2)]
    for a, b, most in stretches:
        part = np.zeros_like(new)
        part[a:b] = new[a:b]
        fit = np.fft.irfft(np.fft.rfft(part, size, axis=0) * there, size, axis=0).sum(axis=1)
        # Beside what lies there: a dense, loud part would win everywhere otherwise.
        there_s = np.clip(a - every, 0, len(old)), np.clip(b - every, 0, len(old))
        weight = energy[there_s[1]] - energy[there_s[0]]
        fit /= np.sqrt(
            np.maximum(weight, 0.3 * energy[-1] * (b - a) / len(old)) * (part**2).sum() + 1e-9
        )
        for _ in range(most):
            k = int(np.argmax(fit))
            if fit[k] <= 0:
                break
            shift = k if k < len(new) else k - size
            votes[shift] = votes.get(shift, 0) + float(fit[k])
            fit[np.arange(k - 8, k + 9) % size] = 0
    # Neighbours within 40 ms are the same guess: the strongest counts. 0 always stays.
    out: list[int] = []
    for s in sorted(votes, key=lambda s: -votes[s]):
        if all(abs(s - o) > 4 for o in out):
            out.append(s)
    return out


def _alike(new: tuple[Floats, Floats], old: tuple[Floats, Floats], shift: int) -> Floats:
    """Per step, 0 to 1: how alike both are if the old one is moved by `shift`."""
    n, m = len(new[0]), len(old[0])
    steps = n // (STEP_S * FPS)
    a, b = max(0, shift), min(n, m + shift)
    if b <= a:
        return np.zeros(steps)
    x, y = new[0][a:b], old[0][a - shift : b - shift]
    apart = np.abs(new[1][a:b] - old[1][a - shift : b - shift]).mean(axis=1, keepdims=True)
    rows = np.zeros((n, 3 * len(BANDS) + 1))
    rows[a:b] = np.hstack([x * y, x * x, y * y, np.maximum(0, 1 - apart / 15)])
    sums = rows[: steps * STEP_S * FPS].reshape(steps, STEP_S * FPS, -1).sum(axis=1)
    around = np.ones(3)  # "same" would give three values for one or two steps
    sums = np.stack([np.convolve(row, around)[1:-1] for row in sums.T], axis=1)
    size = np.convolve(np.full(steps, STEP_S * FPS), around)[1:-1]
    both, one, two = (sums[:, k : k + len(BANDS)] for k in range(0, 3 * len(BANDS), len(BANDS)))
    hits = both / np.maximum(1e-9, np.sqrt(one * two))
    # Every band counts the same: many songs share a kick. One where nothing happens doesn't.
    counts = np.maximum(one, two) >= 0.02 * size[:, None]
    alike = np.where(counts, hits, 0).sum(axis=1) / np.maximum(1, counts.sum(axis=1))
    return np.asarray(np.where(counts.any(axis=1), alike, 1.0) * 0.6 + 0.4 * sums[:, -1] / size)


def line_up(new_db: Floats, old_db: Floats) -> list[dict[str, float]]:
    """Pieces of the new version that are in the old one too: from, to, and by how much later
    they come now. What lies between them is new or can't be recognised."""
    if min(len(new_db), len(old_db)) < STEP_S * FPS:
        return []
    new, old = _features(new_db), _features(old_db)
    shifts = _shifts(new[0], old[0])
    fit = np.stack([_alike(new, old, s) for s in shifts])
    steps = fit.shape[1]
    fit = np.vstack([fit, np.full(steps, NOTHING)])  # the last one: in no piece
    # The best way through: stay with a shift unless another one fits better for a while.
    total = fit[:, 0].copy()
    came = np.zeros(fit.shape, dtype=np.int64)
    for t in range(1, steps):
        best = int(np.argmax(total))
        jump = total[best] - SWITCH / STEP_S
        came[:, t] = np.where(total >= jump, np.arange(len(total)), best)
        total = np.maximum(total, jump) + fit[:, t]
    way = [int(np.argmax(total))]
    for t in range(steps - 1, 0, -1):
        way.append(int(came[way[-1], t]))
    way.reverse()
    pieces: list[dict[str, float]] = []
    end = len(new_db) / FPS
    for t, k in enumerate(way):
        if k == len(shifts):
            continue
        shift = shifts[k] / FPS
        start, stop = t * STEP_S, end if t == steps - 1 else (t + 1) * STEP_S
        if pieces and pieces[-1]["to"] == start and pieces[-1]["shift"] == shift:
            pieces[-1]["to"] = stop
        else:
            pieces.append({"from": start, "to": stop, "shift": shift})
    for p in pieces:  # not beyond the ends of the old one
        p["from"] = max(p["from"], p["shift"])
        p["to"] = min(p["to"], len(old_db) / FPS + p["shift"])
    return [p for p in pieces if p["to"] - p["from"] >= 1]


def moved(pieces: list[dict[str, float]], new_s: float, old_s: float) -> list[dict[str, Any]]:
    """What was added, taken out or replaced, in seconds of the new version."""
    if not pieces:
        return []
    out: list[dict[str, Any]] = []

    def say(at: float, longer: float, both: float, where: str) -> None:
        if abs(longer) >= 0.1:
            kind = "added" if longer > 0 else "removed"
            out.append({"kind": kind, "at": round(at, 1), "seconds": round(abs(longer), 2),
                        "where": where})  # fmt: skip
        elif both >= 3:
            out.append({"kind": "replaced", "at": round(at, 1), "seconds": round(both, 1),
                        "where": where})  # fmt: skip

    first, last = pieces[0], pieces[-1]
    say(0.0, first["shift"], first["from"], "start")
    for p, q in pairwise(pieces):
        say(p["to"], q["shift"] - p["shift"], q["from"] - p["to"], "")
    rest_new, rest_old = new_s - last["to"], old_s - (last["to"] - last["shift"])
    longer = rest_new - rest_old
    say(last["to"], longer if abs(longer) >= 1 else 0.0, min(rest_new, rest_old), "end")
    return out


def changes(new_db: Floats, old_db: Floats, pieces: list[dict[str, float]]) -> list[dict[str, Any]]:
    """Where bass, mids or highs got louder or quieter, apart from the overall volume."""
    n = len(new_db)
    diff = np.full((n, len(BANDS)), np.nan)
    kernel = np.ones(FPS) / FPS

    def smooth(db: Floats) -> Floats:
        power = 10 ** (db / 10)
        out = np.stack([np.convolve(power[:, k], kernel, "same") for k in range(power.shape[1])], 1)
        return np.asarray(10 * np.log10(np.maximum(out, 1e-10)))

    a, b = smooth(new_db), smooth(old_db)
    for p in pieces:
        i, j = round(p["from"] * FPS), min(n, round(p["to"] * FPS))
        s = round(p["shift"] * FPS)
        j = min(j, len(b) + s)
        # The seams belong to neither.
        i, j = i + FPS // 2, j - FPS // 2
        if j > i:
            diff[i:j] = a[i:j] - b[i - s : j - s]
            diff[i:j][np.maximum(a[i:j], b[i - s : j - s]) < HEARD_DB] = np.nan
    known = ~np.isnan(diff)
    if not known.any():
        return []
    base = float(np.median(diff[known]))
    out: list[dict[str, Any]] = []
    for k, (band, _, _) in enumerate(BANDS):
        x = np.nan_to_num(diff[:, k] - base)
        for sign in (1, -1):
            on = np.flatnonzero(sign * x >= CHANGED_DB)
            if not len(on):
                continue
            for run in np.split(on, np.flatnonzero(np.diff(on) > 2 * FPS) + 1):
                stretch = x[run[0] : run[-1] + 1]
                heard = known[run[0] : run[-1] + 1, k]
                if len(run) < CHANGED_S * FPS or len(run) < 0.6 * heard.sum():
                    continue
                out.append(
                    {
                        "band": band,
                        "from": round(float(run[0]) / FPS, 1),
                        "to": round(float(run[-1] + 1) / FPS, 1),
                        "db": round(float(np.median(stretch[heard])), 1),
                        "whole": bool(len(run) >= 0.8 * known[:, k].sum()),
                    }
                )
    return sorted(out, key=lambda c: (c["from"], c["to"]))


def _drawn(db: Floats) -> list[int]:
    """Twice a second, 0 to 100, for the picture."""
    power = (10 ** (db / 10)).sum(axis=1)
    half = FPS // 2
    n = -(-len(power) // half)
    power = np.pad(power, (0, n * half - len(power))).reshape(n, half).mean(axis=1)
    level = 10 * np.log10(np.maximum(power, 1e-10))
    return [int(v) for v in np.clip((level - level.max() + 40) * 2.5, 0, 100)]


def compare(new: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """`old` is None for the first version: then there is only something to hear and to note."""
    a = _levels(new)
    alone = {"new": {**new["numbers"], "drawn": _drawn(a)}, "old": None}
    if old is None:
        return {**alone, "sound": None, "same": True, "pieces": [], "moved": [], "changes": []}
    b = _levels(old)
    pieces = line_up(a, b)
    covered = sum(p["to"] - p["from"] for p in pieces)
    same = covered >= SAME * min(len(a), len(b)) / FPS
    return {
        **alone,
        "old": {**old["numbers"], "drawn": _drawn(b)},
        "sound": reference.compare(new["numbers"], [old["numbers"]], fine=True),
        "same": same,
        "pieces": pieces if same else [],
        "moved": moved(pieces, len(a) / FPS, len(b) / FPS) if same else [],
        "changes": changes(a, b, pieces) if same else [],
    }


# -------------------------------------------------------------------------- notes


def notes(conn: sqlite3.Connection, song: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, song, version, at_ms, text, done, created_at FROM studio_notes"
        " WHERE song = ? ORDER BY at_ms, id", (song,),
    )  # fmt: skip
    return [{**dict(r), "done": bool(r["done"])} for r in rows]


def open_notes(conn: sqlite3.Connection) -> dict[str, int]:
    return dict(
        conn.execute("SELECT song, count(*) FROM studio_notes WHERE NOT done GROUP BY song")
    )


def add_note(
    conn: sqlite3.Connection, song: str, version: str, at_ms: int, text: str, done: bool, now: str
) -> int:
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO studio_notes (song, version, at_ms, text, done, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)", (song, version, at_ms, text, done, now),
        )  # fmt: skip
    return int(cur.lastrowid or 0)


def tick_note(conn: sqlite3.Connection, note: int, done: bool) -> bool:
    with transaction(conn):
        cur = conn.execute("UPDATE studio_notes SET done = ? WHERE id = ?", (done, note))
    return cur.rowcount > 0


def drop_note(conn: sqlite3.Connection, note: int) -> bool:
    with transaction(conn):
        return conn.execute("DELETE FROM studio_notes WHERE id = ?", (note,)).rowcount > 0
