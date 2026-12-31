"""Songs with a similar moment (S5, D-095): "this break, but in other songs".

"Sounds like this" (core/sound_map.py) has one value per song. Here every 8 seconds have one, from
the same sound model, made small enough to keep: 1280 numbers become 128 by a fixed random
projection, one byte each, about 5 KB per song.

Blob 'moments': b"CWM1", the step as a little-endian float32, then 128 int8 per piece.
"""

from __future__ import annotations

import json
import sqlite3
import struct
from collections.abc import Iterator, Sequence
from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import sound
from cratewise.core.audio import resample
from cratewise.core.keys import compatible
from cratewise.core.set_order import tempo_change
from cratewise.core.sound_map import song_names

VERSION = 1
MAGIC = b"CWM1"
HEAD = len(MAGIC) + 4
SIZE = 128
FRAMES = 512  # of the spectrogram, per piece; the model hears the 1st and 3rd quarter of it
PIECE_S = FRAMES * sound.HOP / sound.RATE  # 8.192
LONGEST = 4  # pieces compared in a row
TEMPO = 6.0  # percent: what a player's fader does without the song sounding wrong
SAMPLE = 300  # songs that say what is usual in this library
CHUNK = 1000

Floats = NDArray[np.float32]


@lru_cache(maxsize=1)
def _projection() -> Floats:
    # RandomState: the only generator NumPy promises never to change.
    numbers = np.random.RandomState(20261228).standard_normal((1280, SIZE))
    return np.asarray(numbers / SIZE**0.5, dtype=np.float32)


def listen(effnet: Any, samples: Floats, rate: int) -> Floats:
    """One row per 8 seconds. A rest at the end is left out."""
    m = sound.mel(resample(samples, rate, sound.RATE))
    n = len(m) // FRAMES
    patches = sound.patches(m[: n * FRAMES], 128, 256)
    name = effnet.get_inputs()[0].name
    heard = [
        np.asarray(effnet.run(["embeddings"], {name: patches[i : i + 32]})[0], np.float32)
        for i in range(0, len(patches), 32)  # a long song in one go takes a lot of memory
    ]
    if not n:
        return np.empty((0, SIZE), np.float32)
    pieces = np.concatenate(heard).reshape(n, 2, -1).mean(axis=1)
    return np.asarray(pieces @ _projection(), dtype=np.float32)


def pack(pieces: Floats) -> bytes:
    step = float(np.abs(pieces).max()) / 127 if len(pieces) else 0.0
    whole = np.round(pieces / (step or 1.0)).astype(np.int8)
    return MAGIC + struct.pack("<f", step) + whole.tobytes()


def unpack(blob: bytes) -> Floats | None:
    if len(blob) < HEAD or not blob.startswith(MAGIC) or (len(blob) - HEAD) % SIZE:
        return None
    (step,) = struct.unpack_from("<f", blob, len(MAGIC))
    whole = np.frombuffer(blob, np.int8, offset=HEAD).reshape(-1, SIZE)
    return np.asarray(whole * step, dtype=np.float32)


def known(conn: sqlite3.Connection) -> dict[str, int]:
    """How many songs there are, and how many were read for this (too short ones too)."""
    row = conn.execute(
        "SELECT count(*), count(r.track_id) FROM tracks t LEFT JOIN analysis_runs r"
        " ON r.track_id = t.id AND r.analyzer = 'moments' AND r.version = ?"
        " WHERE t.status = 'present'",
        (VERSION,),
    ).fetchone()
    return {"songs": int(row[0]), "done": int(row[1])}


def _blobs(conn: sqlite3.Connection, ids: Sequence[int]) -> Iterator[tuple[int, bytes]]:
    """`ids` in order. Reads straight through: ten times faster than looking up each song."""
    asked = set(ids)
    rows = conn.execute(
        "SELECT track_id, data FROM track_blobs WHERE track_id BETWEEN ? AND ?"
        " AND name = 'moments' ORDER BY track_id",
        (ids[0], ids[-1]) if ids else (0, -1),
    )
    return ((tid, blob) for tid, blob in rows if tid in asked)


def _pieces(conn: sqlite3.Connection, track_id: int) -> Floats | None:
    row = conn.execute(
        "SELECT data FROM track_blobs WHERE track_id = ? AND name = 'moments'", (track_id,)
    ).fetchone()
    pieces = unpack(row[0]) if row else None
    return pieces if pieces is not None and len(pieces) else None


def _unit(x: Floats) -> Floats:
    return np.asarray(
        x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9), dtype=np.float32
    )


def _asked(pieces: Floats, start_ms: int, end_ms: int) -> tuple[Floats, int]:
    """The marked stretch: the pieces it covers, by how much of them, and how many that is."""
    a, b = start_ms / 1000 / PIECE_S, end_ms / 1000 / PIECE_S
    at = np.arange(len(pieces))
    share = np.clip(np.minimum(at + 1, b) - np.maximum(at, a), 0, None)
    if share.sum() < 1e-6:  # in the rest at the end
        share[-1] = 1
    count = min(LONGEST, len(pieces), max(1, round(b - a)))
    return np.asarray(share @ pieces / share.sum(), dtype=np.float32), count


def find(
    conn: sqlite3.Connection,
    track_id: int,
    start_ms: int,
    end_ms: int,
    *,
    tempo: bool = False,
    key: bool = False,
    limit: int = 40,
) -> list[dict[str, Any]] | None:
    """Other songs with a moment like this one, closest first, each song once: {id, at_ms, part}.
    `tempo`, `key`: only what mixes with it. None: this song wasn't read yet."""
    mine = _pieces(conn, track_id)
    if mine is None:
        return None
    rows = conn.execute(
        "SELECT t.id, coalesce(t.bpm, t.tag_bpm) AS bpm, t.key_camelot AS code FROM tracks t"
        " JOIN analysis_runs r ON r.track_id = t.id AND r.analyzer = 'moments' AND r.status = 'ok'"
        " WHERE t.status = 'present' ORDER BY t.id",
    ).fetchall()
    me = conn.execute(
        "SELECT coalesce(bpm, tag_bpm) AS bpm, key_camelot AS code FROM tracks WHERE id = ?",
        (track_id,),
    ).fetchone()
    every = [r["id"] for r in rows] or [track_id]
    some = (_pieces(conn, i) for i in every[:: 1 + len(every) // SAMPLE])
    usual = np.mean([p.mean(axis=0) for p in some if p is not None] or [mine.mean(axis=0)], axis=0)
    wanted, count = _asked(mine, start_ms, end_ms)
    wanted = _unit(wanted - usual)

    ids = [
        r["id"]
        for r in rows
        if r["id"] != track_id
        and (not tempo or _in_tempo(me["bpm"], r["bpm"]))
        and (not key or bool(me["code"] and r["code"] and compatible(me["code"], r["code"])))
    ]
    best: list[tuple[float, int, int]] = []  # likeness, song, piece
    for start in range(0, len(ids), CHUNK):
        best += _best(
            conn, ids[start : start + CHUNK], wanted, np.asarray(usual, np.float32), count
        )
    best.sort(key=lambda b: (-b[0], b[1]))

    out: list[dict[str, Any]] = []
    seen = set(song_names(conn, [track_id]).values())
    for start in range(0, len(best), 200):  # the first few are nearly always enough
        group = best[start : start + 200]
        names = song_names(conn, [tid for _, tid, _ in group])
        for _, tid, at in group:
            if names[tid] in seen:
                continue
            seen.add(names[tid])
            out.append({"id": tid, "at_ms": round(at * PIECE_S * 1000), "part": None})
            if len(out) == limit:
                break
        if len(out) == limit:
            break
    _name_parts(conn, out)
    return out


def _best(
    conn: sqlite3.Connection, ids: Sequence[int], wanted: Floats, usual: Floats, count: int
) -> list[tuple[float, int, int]]:
    """The closest place of each song: `count` pieces in a row, by their average likeness. Works
    on the stored bytes of many songs at once: a large library has millions of pieces."""
    songs: list[int] = []
    steps: list[float] = []
    sizes: list[int] = []
    data: list[bytes] = []
    for tid, blob in _blobs(conn, ids):
        n = (len(blob) - HEAD) // SIZE
        if blob.startswith(MAGIC) and n >= count:
            songs.append(tid)
            steps.append(struct.unpack_from("<f", blob, len(MAGIC))[0])
            sizes.append(n)
            data.append(blob[HEAD : HEAD + n * SIZE])
    if not songs:
        return []
    raw = np.frombuffer(b"".join(data), np.int8).reshape(-1, SIZE).astype(np.float32)
    step = np.repeat(np.array(steps, np.float32), sizes)
    to_wanted, to_usual = (raw @ np.stack([wanted, usual], axis=1)).T
    # The length of (step * raw - usual), without making those rows.
    size = step**2 * np.einsum("ij,ij->i", raw, raw) - 2 * step * to_usual + usual @ usual
    likeness = (step * to_wanted - usual @ wanted) / np.sqrt(np.maximum(size, 1e-9))
    total = np.concatenate([[0.0], np.cumsum(likeness, dtype=np.float64)])
    found = []
    first = 0
    for tid, n in zip(songs, sizes, strict=True):
        own = total[first + count : first + n + 1] - total[first : first + n + 1 - count]
        at = int(own.argmax())
        found.append((float(own[at]) / count, tid, at))
        first += n
    return found


def _in_tempo(a: float | None, b: float | None) -> bool:
    return bool(a and b) and abs(tempo_change(float(a or 0), float(b or 0))[0]) <= TEMPO


def _name_parts(conn: sqlite3.Connection, found: list[dict[str, Any]]) -> None:
    """Which part of the song it is, where the parts are known (S1). If that part begins within the
    first half of the piece, that is the place to play from."""
    rows = conn.execute(
        "SELECT track_id, extra FROM analysis_runs WHERE analyzer = 'parts' AND status = 'ok'"
        " AND track_id IN (SELECT value FROM json_each(?))",
        (json.dumps([f["id"] for f in found]),),
    )
    parts = {r[0]: json.loads(r[1] or "{}").get("parts") or [] for r in rows}
    for f in found:
        middle = f["at_ms"] + PIECE_S * 500
        for p in parts.get(f["id"], []):
            if p["start_ms"] <= middle < p["end_ms"]:
                f["part"] = p["kind"]
                f["at_ms"] = max(f["at_ms"], p["start_ms"])
