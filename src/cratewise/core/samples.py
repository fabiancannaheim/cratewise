"""The user's sounds for producing: what each one is, and which ones are alike (D-099).

A name or folder that says "conga" is right more often than any ear of a computer, so it counts
first. The sound decides for the rest, but only where it is sure: Cratewise learns that on this
computer from the samples whose names do say it. Files are only ever read.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import struct
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from cratewise.analyzers import tempo_key as tk
from cratewise.core import kick, parts, sound_map
from cratewise.core.arrangement import tempo
from cratewise.core.audio import decode, excerpt, resample
from cratewise.core.binaries import find_tool, no_window
from cratewise.core.keep import kept
from cratewise.core.keys import FLATS, PITCHES, camelot, compatible, from_camelot
from cratewise.core.plugins import AnalyzerError
from cratewise.core.scanner import AUDIO_EXTENSIONS
from cratewise.core.usb import grid
from cratewise.db import transaction, utc_now
from cratewise.paths import is_cloud_placeholder, is_under, long_path, path_key

VERSION = 2
RATE = 44100
RATE_80 = bytes.fromhex("400eac44000000000000")  # the same number, as AIFF writes it
HEARD_S = 30  # of each file; a sample is rarely longer
WINDOW = 1024
HOP = 256
START_S = 4  # the first seconds say what it is
EDGES_HZ = (0, 60, 120, 250, 500, 1000, 2000, 4000, 8000, 12000, 22050)
AT_ONCE = 4
STEP = 48
SONGS_KEPT = 200
LEARN_MOST = 2500
TONE_RATE = 11025
TONE_GAP = 0.12  # by how much the best note has to beat the second
TEMPO_OFF = 0.06  # how far a loop is stretched at most to fit
LEARN_LEAST = 40  # named samples; fewer teach nothing
RIGHT = 0.85  # how often the sound has to be right before it may name a sample

Floats = NDArray[np.float64]

# In this order: the first word found decides ("vocal chord" is a voice).
_WORDS = (
    ("vocal", r"vocals?|vox|adlibs?|acapp?ellas?|choir|shouts?"),
    ("kick", r"kicks?|bd|bassdrums?"),
    ("clap", r"claps?|snaps?"),
    ("snare", r"snares?|sd|rims?|rimshots?|sidestick"),
    ("hat", r"hats?|hihats?|hh|ohh?|chh?"),
    ("cymbal", r"crash(?:es)?|rides?|cymbals?"),
    ("shaker", r"shakers?|tamb|tambourines?|maracas?|cabasas?|rainsticks?|guiros?"),
    ("hand drum", r"congas?|bongos?|timbales?|djembes?|darbukas?|tablas?|cajons?|toms?"),
    ("wood", r"claves?|woodblocks?|woods?|blocks?|cowbells?|agogos?"),
    ("percussion", r"percs?|percussions?"),
    ("bass", r"bass|basses|sub|subs|808s?|reese"),
    (
        "melodic",
        r"guitars?|ouds?|flutes?|duduks?|kalimbas?|pianos?|keys|chords?|synths?|pads?|notes?"
        r"|strings?|plucks?|leads?|organs?|neys?|bells?|mallets?|stabs?|brass|arps?|melod(?:y|ies|ic)",
    ),
    (
        "fx",
        r"fx|sfx|risers?|impacts?|sweeps?|whoosh(?:es)?|noises?|atmos(?:pheres?)?|ambien(?:t|ce)"
        r"|textures?|foley|nature|water|fire|ice|insects?|wind|rain|birds?",
    ),
    ("drums", r"drums?|beats?|breaks?|breakbeats?"),
)
TONAL = ("bass", "melodic", None)  # what plays a note, or might
KINDS = tuple(k for k, _ in _WORDS)
_FIND = tuple((k, re.compile(rf"\b(?:{w})\b")) for k, w in _WORDS)
_BPM = re.compile(r"(?<!\d)(\d{2,3})\s*bpm(?![a-z])", re.IGNORECASE)
_BARE_BPM = re.compile(r"(?<![\w.])(\d{2,3})(?![\w.])")
_NOTE = re.compile(r"(?<![A-Za-z])([A-G])(#|b)?\s?([Mm]aj(?:or)?|[Mm]in(?:or)?|m)?\d?(?![A-Za-z#])")


class SampleError(ValueError):
    """A sentence for the user."""


# ---------------------------------------------------------------------- what the name says


def words(text: str) -> str:
    """ "KickDrum_01-Hat" -> "kick drum hat"."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"(?<![0-9])\d{1,2}(?![0-9])", " ", text.lower()))


def kind_by_name(name: str, folders: Iterable[str] = ()) -> str | None:
    """The file's own name first, then the folders from the nearest to the farthest."""
    for text in (name, *folders):
        plain = words(text)
        for kind, found in _FIND:
            if found.search(plain):
                return kind
    return None


def facts_by_name(name: str, seconds: float, folders: str) -> dict[str, Any]:
    """Tempo and note, where the name has them. A bare number is a tempo only in loops."""
    text = name.replace("_", " ").replace("-", " ")
    is_loop = bool(re.search(r"\bloops?\b", words(f"{folders} {name}"))) and seconds > 1
    m = _BPM.search(text)
    bpm = float(m.group(1)) if m else None
    if bpm is None and is_loop:
        likely = [float(n) for n in _BARE_BPM.findall(text) if 70 <= int(n) <= 180]
        bpm = likely[0] if len(likely) == 1 else None
    # A single letter is a note at the end of a name, or with its octave ("A3").
    notes = [
        n
        for n in _NOTE.finditer(text)
        if n.group(2) or n.group(3) or n.end() == len(text) or text[n.start() + 1].isdigit()
    ]
    note = None
    if notes:
        letter = notes[-1].group(1) + (notes[-1].group(2) or "")
        mode = (notes[-1].group(3) or "").lower()
        note = FLATS.get(letter, letter)
        if mode:
            note += " major" if mode.startswith("maj") else " minor"
    return {"loop": is_loop or (m is not None and seconds > 1), "bpm": bpm, "note": note}


# ---------------------------------------------------------------------- what is heard


@dataclass(frozen=True)
class Heard:
    seconds: float
    features: NDArray[np.float32]
    digest: str
    kick: kick.Alone
    tone: str | None


def listen(path: Path, kind: str | None = "kick") -> Heard:
    x = _plain(path)
    if x is None:
        x = _decoded(path)
    if float(np.abs(x).max()) < 1e-4:
        raise SampleError("There is no sound in it.")
    # In 16 bits, so the same sound saved as WAV and as AIFF is still the same.
    exact = np.round(x * 32767).astype("<i4").tobytes()
    return Heard(
        len(x) / RATE,
        measure(x, RATE),
        hashlib.sha1(exact, usedforsecurity=False).hexdigest(),
        kick.of_one(x, RATE) if kind == "kick" else kick.Alone(),
        tone(x, RATE) if kind in TONAL else None,
    )


def _plain(path: Path) -> NDArray[np.float32] | None:
    """Uncompressed WAV and AIFF at the usual rate, without starting ffmpeg for each of
    thousands of files. None: something else, for ffmpeg."""
    try:
        with long_path(path).open("rb") as f:
            head = f.read(12)
            wav = head[:4] == b"RIFF" and head[8:] == b"WAVE"
            if not wav and not (head[:4] == b"FORM" and head[8:] == b"AIFF"):
                return None
            order: Literal["little", "big"] = "little" if wav else "big"
            channels = bits = 0
            while len(part := f.read(8)) == 8:
                size = int.from_bytes(part[4:], order)
                if part[:4] in (b"fmt ", b"COMM"):
                    if size > 200:
                        return None
                    about = f.read(size + size % 2)
                    if wav:
                        tag, channels = struct.unpack("<HH", about[:4])
                        rate, bits = int.from_bytes(about[4:8], order), about[14]
                        if tag == 0xFFFE and len(about) >= 26:
                            tag = int.from_bytes(about[24:26], order)
                        usual = tag == 1 and rate == RATE
                    else:
                        channels, _, bits = struct.unpack(">hIh", about[:8])
                        usual = about[8:18] == RATE_80
                    if not usual or channels not in (1, 2) or bits not in (16, 24):
                        return None
                elif part[:4] in (b"data", b"SSND"):
                    if not channels:
                        return None
                    if not wav:
                        if f.read(8) != bytes(8):
                            return None
                        size -= 8
                    frame = channels * bits // 8
                    data = f.read(min(size, HEARD_S * RATE * frame))
                    return _numbers(data[: len(data) // frame * frame], channels, bits, wav)
                else:
                    f.seek(size + size % 2, os.SEEK_CUR)
    except (OSError, struct.error, IndexError):
        return None
    return None


def _numbers(data: bytes, channels: int, bits: int, little: bool) -> NDArray[np.float32] | None:
    if len(data) < 64 * channels * bits // 8:
        return None
    if bits == 16:
        x = np.frombuffer(data, "<i2" if little else ">i2").astype(np.float32) / 2**15
    else:
        three = np.frombuffer(data, np.uint8).reshape(-1, 3)
        four = np.zeros((len(three), 4), np.uint8)
        four[:, 1:] = three if little else three[:, ::-1]
        x = four.view("<i4")[:, 0].astype(np.float32) / 2**31
    if channels == 2:  # mixed as ffmpeg does it
        x = (x[::2] + x[1::2]) * np.float32(0.5**0.5)
    return np.asarray(x, dtype=np.float32)


def _decoded(path: Path) -> NDArray[np.float32]:
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise SampleError("ffmpeg was not found.")
    args = [
        str(ffmpeg), "-v", "error", "-nostdin", "-t", str(HEARD_S), "-i", str(long_path(path)),
        "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-",
    ]  # fmt: skip
    try:
        run = subprocess.run(args, capture_output=True, timeout=60, check=False, **no_window())
    except subprocess.TimeoutExpired as e:
        raise SampleError("It took too long to read.") from e
    x = np.frombuffer(run.stdout[: len(run.stdout) // 4 * 4], "<f4")
    if run.returncode != 0 or len(x) < 64:
        raise SampleError("This file can't be read.")
    return x


def measure(x: NDArray[np.float32], rate: int) -> NDArray[np.float32]:
    """Balance, attack, decay, brightness and tone in 32 numbers."""
    y = x.astype(np.float64)
    top = float(np.abs(y).max()) + 1e-9
    y = y[int(np.argmax(np.abs(y) > 0.02 * top)) :] / top
    seconds = len(y) / rate
    padded = np.pad(y[: rate * START_S], (0, WINDOW))
    frames = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::HOP]
    power = np.abs(np.fft.rfft(frames * np.hanning(WINDOW), axis=1)) ** 2
    hz = np.fft.rfftfreq(WINDOW, 1 / rate)
    level = power.sum(axis=1) + 1e-9
    whole = float(level.sum())
    bands = np.stack([power[:, (hz >= a) & (hz < b)].sum(axis=1) for a, b in pairwise(EDGES_HZ)])
    share = np.log10(bands.sum(axis=1) / whole + 1e-4)
    first = np.log10(bands[:, :4].sum(axis=1) / level[:4].sum() + 1e-4)
    loud = np.sqrt(level)
    at = int(loud.argmax())
    step = HOP / rate
    fades = [
        float(np.argmax(np.append(loud[at:] < loud[at] * q, True))) * step for q in (0.5, 0.1, 0.03)
    ]
    centre = power @ hz / level
    part = level / whole
    middle = float((centre * part).sum())
    flat = np.exp(np.log(power + 1e-12).mean(axis=1)) / (power.mean(axis=1) + 1e-12)
    peak = power.max(axis=1) / level
    rise = np.maximum(np.diff(loud), 0)
    hits = 0
    if len(rise) and rise.max() > 0:
        hits = int(((rise > 0.25 * rise.max()) & (rise >= np.append(rise[1:], 0))).sum())
    out = [
        *share, *first, *np.log10(np.array(fades) + 0.005),
        np.log10(seconds + 1e-3), np.log10(at * step + 0.003), np.log10(middle + 1),
        np.log10(centre[:4].mean() + 1), np.sqrt((((centre - middle) ** 2) * part).sum()) / 5000,
        (np.log10(flat + 1e-6) * part).sum(), (peak * part).sum(), np.log10(1 + hits),
        np.abs(np.diff(np.sign(y))).mean() if len(y) > 1 else 0.0,
    ]  # fmt: skip
    return np.asarray(out, dtype=np.float32)


def tone(x: NDArray[np.float32], rate: int) -> str | None:
    """The note a sample plays, if its two halves and the whole agree on one. Tried on 478
    samples with a note in their name: an answer for 77 %, of those 91 % right (D-101)."""
    x = x[int(np.argmax(np.abs(x) > 0.05 * np.abs(x).max())) :]
    x = x[int(0.04 * rate) : int(1.6 * rate)]  # without the attack
    if len(x) < 0.12 * rate:
        return None
    y = resample(np.ascontiguousarray(x), rate, TONE_RATE).astype(np.float64)
    half = len(y) // 2
    found = [_loudest_note(part) for part in (y, y[:half], y[half:])]
    if len({note for note, _ in found}) > 1 or found[0][1] < TONE_GAP:
        return None
    return PITCHES[found[0][0]]


def _loudest_note(y: Floats) -> tuple[int, float]:
    """The pitch class whose overtones are there, and by how much it wins."""
    size = 32768
    power = np.abs(np.fft.rfft(y * np.hanning(len(y)), size))
    level = np.sqrt(power / (power.max() + 1e-12))
    quarters = np.arange(23 * 4, 95 * 4) / 4  # in quarters of a semitone
    hz = 440 * 2 ** ((quarters - 69) / 12)
    there = []
    for h in range(1, 11):
        at = np.clip((hz * h * size / TONE_RATE).round().astype(int), 2, len(level) - 3)
        near = np.max([level[at + d] for d in range(-2, 3)], axis=0)
        there.append(near * (hz * h < 0.49 * TONE_RATE))
    weight = 0.84 ** np.arange(10)[:, None]
    tones = np.array(there)
    # A low overtone that is missing while higher ones are there: only a relative of the note.
    higher = np.cumsum(tones[::-1], axis=0)[::-1][:4] > 0.3
    missing = np.maximum(0.35 - tones[:4], 0) * weight[:4] * higher
    score = (tones * weight).sum(axis=0) - missing.sum(axis=0)
    notes = np.round(quarters).astype(int) % 12
    best = np.array([score[notes == n].max() for n in range(12)])
    first, second = np.sort(best)[::-1][:2]
    return int(best.argmax()), float((first - second) / max(first, 1e-9))


# ---------------------------------------------------------------------- folders


def suggestions(home: Path | None = None) -> list[Path]:
    """Places where Splice and Ableton Live keep their sounds, if they exist."""
    if "CRATEWISE_SAMPLES" in os.environ:  # for the tests: never this computer's own sounds
        return [p for p in [Path(os.environ["CRATEWISE_SAMPLES"])] if p.is_dir()]
    home = home or Path.home()
    found = [home / "Documents" / "Splice" / "Samples", home / "Splice" / "sounds"]
    live = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Ableton"
    if live.is_dir():
        found += sorted(live.glob("Live */Resources/Core Library/Samples"), reverse=True)[:1]
    found += sorted(
        Path("/Applications").glob("Ableton Live*.app/Contents/App-Resources/Core Library/Samples")
    )[-1:]
    return [p for p in found if p.is_dir()]


def add_folder(conn: sqlite3.Connection, path: str) -> int:
    folder = Path(path)
    if not folder.is_absolute() or not long_path(folder).is_dir():
        raise SampleError("This folder can't be found.")
    text = os.path.normpath(path)
    key = path_key(text)
    with transaction(conn):
        for row in conn.execute("SELECT path, path_key FROM sample_folders"):
            if row["path_key"] == key or is_under(key, row["path_key"]):
                raise SampleError(f"This folder is in the list already ({row['path']}).")
            if is_under(row["path_key"], key):
                raise SampleError(f"It contains {row['path']}. Take that one out first.")
        cur = conn.execute(
            "INSERT INTO sample_folders (path, path_key, added_at) VALUES (?, ?, ?)",
            (text, key, utc_now()),
        )
    return int(cur.lastrowid or 0)


def remove_folder(conn: sqlite3.Connection, folder_id: int) -> None:
    """Only forgets it: the files stay where they are."""
    with transaction(conn):
        conn.execute("DELETE FROM sample_folders WHERE id = ?", (folder_id,))


def folders(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT f.id, f.path, count(s.id) AS samples, count(s.error) AS failed"
            " FROM sample_folders f LEFT JOIN samples s ON s.folder_id = f.id"
            " GROUP BY f.id ORDER BY f.id"
        )
    ]


# ---------------------------------------------------------------------- reading


def _files(folder: Path) -> Iterable[tuple[Path, os.stat_result]]:
    for base, dirs, names in os.walk(long_path(folder)):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.startswith(".") or Path(name).suffix[1:].lower() not in AUDIO_EXTENSIONS:
                continue
            path = Path(base) / name
            try:
                st = path.stat()
            except OSError:
                continue
            if not is_cloud_placeholder(st):
                yield folder / path.relative_to(long_path(folder)), st


def pack_of(folder: Path, path: Path) -> str:
    """The first folder that isn't only "Samples" or "packs"."""
    for part in path.relative_to(folder).parts[:-1]:
        if words(part).strip() not in ("samples", "packs", "sounds", "one shots", "loops"):
            return part
    return folder.name


def read(
    conn: sqlite3.Connection,
    progress: Callable[[int, int], None] = lambda _d, _t: None,
) -> dict[str, int]:
    """Look through all folders: new and changed files are heard, gone ones forgotten."""
    known = {
        r["path_key"]: (r["size"], r["mtime_ns"], r["version"])
        for r in conn.execute("SELECT path_key, size, mtime_ns, version FROM samples")
    }
    todo: list[tuple[int, Path, Path, os.stat_result]] = []
    for row in conn.execute("SELECT id, path FROM sample_folders ORDER BY id").fetchall():
        folder = Path(row["path"])
        if not long_path(folder).is_dir():
            continue  # a drive that isn't plugged in: keep what is known
        seen = set()
        for path, st in _files(folder):
            key = path_key(str(path))
            seen.add(key)
            if known.get(key) != (st.st_size, st.st_mtime_ns, VERSION):
                todo.append((row["id"], folder, path, st))
        gone = [
            (r[0],)
            for r in conn.execute(
                "SELECT id, path_key FROM samples WHERE folder_id = ?", (row["id"],)
            )
            if r[1] not in seen
        ]
        with transaction(conn):
            conn.executemany("DELETE FROM samples WHERE id = ?", gone)

    def one(job: tuple[int, Path, Path, os.stat_result]) -> Heard | str:
        _, folder, path, _ = job
        named = kind_by_name(path.stem, reversed(path.relative_to(folder).parts[:-1]))
        try:
            return listen(path, named)
        except SampleError as e:
            return str(e)

    failed = 0
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for i in range(0, len(todo), STEP):
            some = todo[i : i + STEP]
            progress(i, len(todo))
            results = list(pool.map(one, some))
            with transaction(conn):
                for (folder_id, folder, path, st), heard in zip(some, results, strict=True):
                    failed += isinstance(heard, str)
                    _keep(conn, folder_id, folder, path, st, heard)
    progress(len(todo), len(todo))
    if todo or conn.execute("SELECT 1 FROM samples WHERE x IS NULL AND error IS NULL").fetchone():
        name_by_sound(conn)
        place(conn)
    return {"read": len(todo), "failed": failed}


def _keep(
    conn: sqlite3.Connection,
    folder_id: int,
    folder: Path,
    path: Path,
    st: os.stat_result,
    heard: Heard | str,
) -> None:
    inside = path.relative_to(folder).parts[:-1]
    kind = kind_by_name(path.stem, reversed(inside))
    values: dict[str, Any] = {
        "folder_id": folder_id, "path": str(path), "path_key": path_key(str(path)),
        "name": path.stem, "pack": pack_of(folder, path), "size": st.st_size,
        "mtime_ns": st.st_mtime_ns, "version": VERSION, "kind": kind,
        "kind_from": "name" if kind else None, "x": None, "y": None,
    }  # fmt: skip
    if isinstance(heard, str):
        values |= {"error": heard, "features": None, "digest": None}
    else:
        shape = heard.kick.shape
        facts = facts_by_name(path.stem, heard.seconds, " ".join(inside))
        values |= {
            "error": None, "seconds": round(heard.seconds, 3), "digest": heard.digest,
            "features": heard.features.tobytes(), "tone": None if facts["loop"] else heard.tone,
            "kick_hz": heard.kick.hz,
            "kick_shape": None if shape is None else shape.astype("<f2").tobytes(),
            **facts,
        }  # fmt: skip
    names = ", ".join(values)
    # What the user said about it stays.
    keep = ("kind", "kind_from")
    change = ", ".join(
        f"{k} = CASE WHEN kind_from = 'user' THEN {k} ELSE excluded.{k} END"
        if k in keep
        else f"{k} = excluded.{k}"
        for k in values
        if k != "path_key"
    )
    conn.execute(
        f"INSERT INTO samples ({names}) VALUES ({', '.join('?' * len(values))})"
        f" ON CONFLICT (path_key) DO UPDATE SET {change}",
        list(values.values()),
    )


# ---------------------------------------------------------------------- learning by sound


def _features(rows: list[sqlite3.Row]) -> Floats:
    return np.stack([np.frombuffer(r["features"], "<f4") for r in rows]).astype(np.float64)


def _even(table: Floats) -> Floats:
    return np.asarray((table - table.mean(axis=0)) / (table.std(axis=0) + 1e-9), dtype=np.float64)


def _away(a: Floats, b: Floats) -> Floats:
    return np.asarray(
        np.maximum((a**2).sum(axis=1)[:, None] + (b**2).sum(axis=1) - 2 * a @ b.T, 0),
        dtype=np.float64,
    )


class Ear:
    """Learned from named samples: which kind a sound most likely is, and by how much."""

    def __init__(self, table: Floats, kinds: list[str]) -> None:
        self.kinds = sorted(set(kinds))
        goal = np.array([[1.0 if k == c else -1.0 for c in self.kinds] for k in kinds])
        count = Counter(kinds)
        weight = np.array([count[k] ** -0.5 for k in kinds])
        self.table = table
        self.wide = 1 / float(np.median(_away(table[:400], table)) + 1e-9)
        near = np.exp(-self.wide * _away(table, table))
        self.learned = np.linalg.solve(near + np.diag(0.1 * weight.mean() / weight), goal)

    def hear(self, table: Floats) -> tuple[list[str], Floats]:
        said = np.exp(-self.wide * _away(table, self.table)) @ self.learned
        two = np.sort(said, axis=1)[:, -2:]
        return [self.kinds[i] for i in said.argmax(axis=1)], two[:, 1] - two[:, 0]


def name_by_sound(conn: sqlite3.Connection) -> int:
    """Name the samples whose names say nothing, if the sound is right often enough: that is
    tried out on packs it didn't learn from. Returns how many got a kind."""
    rows = conn.execute(
        "SELECT id, pack, kind, kind_from, features FROM samples WHERE features IS NOT NULL"
        " ORDER BY id"
    ).fetchall()
    with transaction(conn):
        conn.execute("UPDATE samples SET kind = NULL, kind_from = NULL WHERE kind_from = 'sound'")
    if not rows:
        return 0
    table = _even(_features(rows))
    sure = np.array([r["kind_from"] in ("user", "name") for r in rows])
    # These two are anything, so nothing can be learned from them.
    taught = np.flatnonzero(
        sure & np.array([r["kind"] not in ("percussion", "drums") for r in rows])
    )
    asked = np.flatnonzero(~sure)
    if len(taught) > LEARN_MOST:
        taught = np.sort(np.random.default_rng(5).choice(taught, LEARN_MOST, replace=False))
    kinds = [str(rows[i]["kind"]) for i in taught]
    if len(taught) < LEARN_LEAST or len(set(kinds)) < 2 or not len(asked):
        return 0
    # Whole folders of a pack stand together, so a kick isn't judged by its twin.
    order = np.arange(len(taught))
    fold = order % 5
    packs = sorted({str(rows[i]["pack"]) for i in taught})
    if len(packs) >= 5:
        fold = np.array([packs.index(rows[i]["pack"]) % 5 for i in taught])
    right, gap = np.zeros(len(taught), bool), np.zeros(len(taught))
    for i in range(5):
        test = fold == i
        rest = [k for k, t in zip(kinds, test, strict=True) if not t]
        if not test.any() or len(set(rest)) < 2:
            continue
        said, by = Ear(table[taught[~test]], rest).hear(table[taught[test]])
        right[test] = [a == kinds[j] for a, j in zip(said, order[test], strict=True)]
        gap[test] = by
    best = np.argsort(-gap)
    share = np.cumsum(right[best]) / np.arange(1, len(best) + 1)
    enough = np.flatnonzero((share >= RIGHT) & (np.arange(len(best)) >= 19))
    if not len(enough):
        return 0
    least = float(gap[best[enough[-1]]])
    said, by = Ear(table[taught], kinds).hear(table[asked])
    named = [
        (kind, rows[i]["id"]) for i, kind, g in zip(asked, said, by, strict=True) if g >= least
    ]
    with transaction(conn):
        conn.executemany("UPDATE samples SET kind = ?, kind_from = 'sound' WHERE id = ?", named)
    return len(named)


def place(conn: sqlite3.Connection) -> None:
    """The map: alike sounds lie close together."""
    rows = conn.execute(
        "SELECT id, features FROM samples WHERE features IS NOT NULL ORDER BY id"
    ).fetchall()
    if not rows:
        return
    table = _even(_features(rows))
    table /= np.linalg.norm(table, axis=1, keepdims=True) + 1e-9
    spots = sound_map.layout(np.asarray(table, dtype=np.float32))
    with transaction(conn):
        conn.executemany(
            "UPDATE samples SET x = ?, y = ? WHERE id = ?",
            [(round(float(a), 4), round(float(b), 4), r["id"])
             for r, (a, b) in zip(rows, spots, strict=True)],
        )  # fmt: skip


# ---------------------------------------------------------------------- asking

_SHOWN = "id, name, pack, seconds, loop, bpm, note, tone, kick_hz, kind, kind_from, x, y"


def everything(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """All samples for the map and the list; `twin`: the first one with the same sound."""
    return [
        dict(r)
        for r in conn.execute(
            f"SELECT {_SHOWN}, (SELECT min(t.id) FROM samples t WHERE t.digest = s.digest"
            " HAVING count(*) > 1) AS twin"
            " FROM samples s WHERE error IS NULL ORDER BY name COLLATE NOCASE, id"
        )
    ]


def path_of(conn: sqlite3.Connection, sample_id: int) -> Path:
    row = conn.execute("SELECT path FROM samples WHERE id = ?", (sample_id,)).fetchone()
    if row is None:
        raise LookupError("This sample isn't in the list any more.")
    return Path(row["path"])


def alike(conn: sqlite3.Connection, sample_id: int, limit: int = 30) -> list[int]:
    """The samples that sound most like this one, the closest first. Not its own twins."""
    rows = conn.execute(
        "SELECT id, digest, features FROM samples WHERE features IS NOT NULL ORDER BY id"
    ).fetchall()
    mine = next((i for i, r in enumerate(rows) if r["id"] == sample_id), None)
    if mine is None:
        raise LookupError("This sample isn't in the list any more.")
    table = _even(_features(rows))
    away = _away(table[mine : mine + 1], table)[0]
    found, heard = [], {rows[mine]["digest"]}
    for i in np.argsort(away, kind="stable"):
        if rows[i]["digest"] in heard:
            continue
        heard.add(rows[i]["digest"])
        found.append(int(rows[i]["id"]))
        if len(found) == limit:
            break
    return found


def kick_of_song(path: Path, bpm: float | None, keep: Path) -> dict[str, Any] | None:
    """The low end of a song's kick. A few seconds the first time. None: it has no clear one."""

    def find() -> dict[str, Any]:
        audio = decode(long_path(path))
        found = grid.find(audio.samples, audio.sample_rate, bpm or tempo(audio))
        shape = None
        if found is not None and found.confidence >= parts.SURE:
            beats = [b.time_s for b in found.beats(audio.seconds)]
            shape = kick.shape(audio.samples, audio.sample_rate, beats)
        return {"shape": None if shape is None else [round(float(v), 5) for v in shape]}

    key = f"kickshape{kick.VERSION}|{round((bpm or 0) * 100)}"
    found: dict[str, Any] = kept(keep, path, key, SONGS_KEPT, find)
    return found if found["shape"] else None


def kicks_like(
    conn: sqlite3.Connection, shape: list[float], limit: int = 30
) -> list[dict[str, Any]]:
    """The kick samples with the most similar low end, the closest first. 1: the same one."""
    mine = np.asarray(shape)
    rows = [
        r
        for r in conn.execute(
            "SELECT id, digest, kick_shape FROM samples WHERE kick_shape IS NOT NULL ORDER BY id"
        )
        if len(r["kick_shape"]) == 2 * len(mine)
    ]
    if not rows:
        return []
    others = np.stack([np.frombuffer(r["kick_shape"], "<f2") for r in rows]).astype(np.float64)
    match = kick.alike(mine, others)
    out: list[dict[str, Any]] = []
    heard: set[str] = set()
    for i in np.argsort(-match, kind="stable"):
        if rows[i]["digest"] not in heard and len(out) < limit:
            heard.add(rows[i]["digest"])
            out.append({"id": rows[i]["id"], "match": round(float(match[i]), 3)})
    return out


@dataclass(frozen=True)
class SongFacts:
    bpm: float | None
    key: str | None  # Camelot


def facts_of_song(path: Path, keep: Path) -> SongFacts:
    """Tempo and key of a file that isn't in the library, like a fresh bounce."""

    def find() -> dict[str, Any]:
        audio = decode(long_path(path))
        part = resample(
            np.ascontiguousarray(excerpt(audio.samples, audio.sample_rate, 90)),
            audio.sample_rate,
            tk.RATE,
        )
        try:
            tonic, minor, _, _ = tk.estimate_key(tk.chroma(part, tk.RATE))
            key = camelot(tonic, minor)
        except AnalyzerError:
            key = None
        return {"bpm": round(tempo(audio), 2) or None, "key": key}

    return SongFacts(**kept(keep, path, "samplefacts1", SONGS_KEPT, find))


def fitting(conn: sqlite3.Connection, song: SongFacts) -> list[dict[str, Any]]:
    """What goes with a song: loops near its tempo, and sounds whose note is in its key. The root
    first. Drum hits without a note fit everywhere, so they aren't listed."""
    root, minor = from_camelot(song.key) if song.key else (None, False)
    steps = (0, 2, 3, 5, 7, 8, 10) if minor else (0, 2, 4, 5, 7, 9, 11)
    out: list[tuple[int, float, dict[str, Any]]] = []
    for r in conn.execute(
        "SELECT id, loop, bpm, coalesce(note, tone) AS note, kick_hz FROM samples"
        " WHERE error IS NULL ORDER BY name COLLATE NOCASE, id"
    ):
        note = r["note"] or (kick.note(r["kick_hz"]) if r["kick_hz"] else None)
        rank, why, stretch = 0, [], 0.0
        if note and root is not None:
            name, _, mode = note.partition(" ")
            step = (PITCHES.index(name) - root) % 12
            if mode:
                code = camelot(PITCHES.index(name), mode == "minor")
                if not compatible(code, song.key or code):
                    continue
                rank = 0 if code == song.key else 2
                why.append("same key" if rank == 0 else "related key")
            elif step not in steps:
                continue
            else:
                rank = {0: 0, 7: 1}.get(step, 3)
                why.append({0: "root", 7: "fifth"}.get(step, "in the key"))
        if r["loop"]:
            if not r["bpm"] or not song.bpm:
                continue
            stretch = min(abs(r["bpm"] * k / song.bpm - 1) for k in (0.5, 1, 2))
            if stretch > TEMPO_OFF:
                continue
            why.append(f"{r['bpm']:g} BPM")
        if why:
            out.append((rank, stretch, {"id": r["id"], "why": ", ".join(why)}))
    return [item for _, _, item in sorted(out, key=lambda o: o[:2])]


def set_kind(conn: sqlite3.Connection, ids: list[int], kind: str | None) -> None:
    """The user's word. None: back to what the name says."""
    if kind is not None and kind not in KINDS:
        raise SampleError("There is no such kind.")
    with transaction(conn):
        for i in ids:
            if kind:
                conn.execute(
                    "UPDATE samples SET kind = ?, kind_from = 'user' WHERE id = ?", (kind, i)
                )
                continue
            row = conn.execute(
                "SELECT s.path, f.path AS folder FROM samples s"
                " JOIN sample_folders f ON f.id = s.folder_id WHERE s.id = ?",
                (i,),
            ).fetchone()
            if row is None:
                continue
            path = Path(row["path"])
            inside = path.relative_to(Path(row["folder"])).parts[:-1]
            named = kind_by_name(path.stem, reversed(inside))
            conn.execute(
                "UPDATE samples SET kind = ?, kind_from = ? WHERE id = ?",
                (named, "name" if named else None, i),
            )
