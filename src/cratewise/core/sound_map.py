"""Tracks by how they sound (M13): "sounds like this", and the sound map.

Both work on the embeddings the sound models left in `track_blobs`. Read-only except for
the map's own two columns.

The map puts tracks that sound alike next to each other: each track is tied to its nearest
neighbours, and a simple force layout (after UMAP: ties pull, random others push) settles
them in two dimensions. Up, down, left and right mean nothing; only closeness does.
"""

from __future__ import annotations

import sqlite3
import threading
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.analyzers.sound import SIZES, embedding_bytes
from cratewise.db import transaction

Floats = NDArray[np.float32]

NEIGHBOURS = 12
PUSHES = 6  # random others per track and step
REDO_SHARE = 0.15  # new tracks above this share: draw the map again
SAME_RECORDING = 0.995  # copies of one file, not "another track like this"

_lock = threading.Lock()
_cache: tuple[tuple[Any, ...], NDArray[np.int64], Floats] | None = None


def embeddings(conn: sqlite3.Connection) -> tuple[NDArray[np.int64], Floats]:
    """(track ids, unit vectors) of all present tracks; kept in memory until they change."""
    global _cache
    key = (
        conn.execute("PRAGMA database_list").fetchone()[2],
        *conn.execute(
            "SELECT COUNT(*), MAX(r.ran_at), SUM(t.id) FROM analysis_runs r"
            " JOIN tracks t ON t.id = r.track_id"
            " WHERE r.analyzer = 'sound' AND r.status = 'ok' AND t.status = 'present'"
        ).fetchone(),
    )
    with _lock:
        if _cache is not None and _cache[0] == key:
            return _cache[1], _cache[2]
    ids: list[int] = []
    packed: list[bytes] = []
    for tid, blob in conn.execute(
        "SELECT b.track_id, b.data FROM track_blobs b JOIN tracks t ON t.id = b.track_id"
        " WHERE b.name = 'sound' AND t.status = 'present' ORDER BY b.track_id"
    ):
        if (part := embedding_bytes(blob)) is not None:
            ids.append(tid)
            packed.append(part)
    matrix = np.frombuffer(b"".join(packed), "<f2").reshape(-1, SIZES[0]).astype(np.float32)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9)
    found = np.array(ids, dtype=np.int64)
    with _lock:
        _cache = (key, found, matrix)
    return found, matrix


def similar(
    conn: sqlite3.Connection, track_id: int, limit: int | None = None
) -> list[tuple[int, float]]:
    """The tracks that sound most like this one, closest first. Each song once. Without a
    limit: the closest 5 % of the library, 20 to 100 tracks."""
    ids, vectors = embeddings(conn)
    if limit is None:
        limit = min(100, max(20, len(ids) // 20))
    at = np.flatnonzero(ids == track_id)
    if len(at) == 0:
        return []
    scores = vectors @ vectors[at[0]]
    order = np.argsort(-scores)
    order = order[scores[order] <= SAME_RECORDING]
    seen = set(song_names(conn, [track_id]).values())
    out: list[tuple[int, float]] = []
    for start in range(0, len(order), 500):  # the first few are nearly always enough
        part = [(int(ids[i]), float(scores[i])) for i in order[start : start + 500]]
        names = song_names(conn, [tid for tid, _ in part])
        for tid, score in part:
            song = names.get(tid)
            if tid == track_id or song is None or song in seen:
                continue
            seen.add(song)
            out.append((tid, round(score, 4)))
            if len(out) == limit:
                return out
    return out


def song_names(conn: sqlite3.Connection, ids: list[int]) -> dict[int, tuple[str, str, str]]:
    marks = ",".join("?" * len(ids))
    return {
        r["id"]: (
            (r["artist"] or "").casefold(),
            (r["title"] or r["filename"]).casefold(),
            (r["mix"] or "").casefold(),
        )
        for r in conn.execute(
            f"SELECT id, artist, title, mix, filename FROM tracks WHERE id IN ({marks})", ids
        )
    }


# ------------------------------------------------------------------------ the map


def _neighbours(vectors: Floats, count: int) -> tuple[NDArray[np.int64], Floats]:
    n = len(vectors)
    near = np.empty((n, count), np.int64)
    score = np.empty((n, count), np.float32)
    for start in range(0, n, 1024):
        s = vectors[start : start + 1024] @ vectors.T
        rows = np.arange(len(s))
        s[rows, start + rows] = -np.inf
        top = np.argpartition(-s, count - 1, axis=1)[:, :count]
        near[start : start + len(s)] = top
        score[start : start + len(s)] = np.take_along_axis(s, top, axis=1)
    return near, score


def layout(vectors: Floats, seed: int = 7) -> Floats:
    """Two coordinates (0-1) per vector. The same input gives the same map."""
    n = len(vectors)
    if n < 3:
        return np.full((n, 2), 0.5, np.float32)
    rng = np.random.default_rng(seed)
    count = min(NEIGHBOURS, n - 1)
    near, score = _neighbours(vectors, count)
    dist = 1 - score
    dist -= dist.min(axis=1, keepdims=True)
    tie = np.exp(-dist / (dist.mean(axis=1, keepdims=True) + 1e-6)).ravel()
    a, b = np.repeat(np.arange(n), count), near.ravel()

    centred = vectors - vectors.mean(axis=0)
    _, axes = np.linalg.eigh(centred.T @ centred)
    pos = centred @ axes[:, :-3:-1]
    pos = pos / (np.abs(pos).max(axis=0) + 1e-9) * 10 + rng.normal(0, 1e-2, (n, 2))

    def collect(where: NDArray[np.int64], force: NDArray[Any]) -> NDArray[Any]:
        return np.stack([np.bincount(where, force[:, k], n) for k in (0, 1)], axis=1)

    steps = 300 if n < 10_000 else 120
    each = np.arange(n)
    for step in range(steps):
        rate = 1 - step / steps
        d = pos[a] - pos[b]
        pull = d * (-2 * tie / (1 + (d**2).sum(axis=1)))[:, None]
        move = collect(a, pull) - collect(b, pull)
        for _ in range(PUSHES):
            other = rng.integers(0, n, n)
            d = pos[each] - pos[other]
            sq = (d**2).sum(axis=1)
            move += d * (4 / ((0.05 + sq) * (1 + sq)))[:, None]
        pos += np.clip(move * 0.25, -3, 3) * rate

    # The bulk fills the picture; a few loners far out are pulled to its edge.
    lo, hi = np.percentile(pos, [1, 99], axis=0)
    middle, half = (lo + hi) / 2, (hi - lo) / 2 + 1e-9
    unit = (pos - middle) / half.max()
    size = np.linalg.norm(unit, axis=1, keepdims=True)
    unit *= np.where(size > 1, (1 + np.tanh(size - 1) * 0.15) / np.maximum(size, 1e-9), 1)
    span = np.abs(unit).max(axis=0) + 1e-9
    return np.asarray(0.5 + unit / span * 0.48, dtype=np.float32)


def update(conn: sqlite3.Connection) -> int:
    """Give every heard track its place. A few new tracks slot in beside the ones they sound
    like, so the map the user knows stays put; many new ones draw it again."""
    global _cache
    with _lock:
        _cache = None
    ids, vectors = embeddings(conn)
    placed = {
        r[0]: (r[1], r[2])
        for r in conn.execute("SELECT id, sound_x, sound_y FROM tracks WHERE sound_x IS NOT NULL")
    }
    new = np.array([int(i) not in placed for i in ids], dtype=bool)
    if not new.any():
        return 0
    if new.mean() > REDO_SHARE:
        rows = [
            (float(x), float(y), int(i)) for i, (x, y) in zip(ids, layout(vectors), strict=True)
        ]
    else:
        known = np.array([placed[int(i)] for i in ids[~new]])
        rows = []
        for i, scores in zip(ids[new], vectors[new] @ vectors[~new].T, strict=True):
            top = np.argsort(-scores)[:3]
            x, y = np.median(known[top], axis=0)
            rows.append((float(x), float(y), int(i)))
    with transaction(conn):
        conn.executemany("UPDATE tracks SET sound_x = ?, sound_y = ? WHERE id = ?", rows)
    return len(rows)


def track_sound(conn: sqlite3.Connection, track_id: int) -> dict[str, Any] | None:
    """What the models heard in one track. `rank`: share of the library below it (0-1),
    which says more than the raw number."""
    import json

    from cratewise.core.sound import COLUMNS

    row = conn.execute(
        f"SELECT {', '.join(f't.{c}' for c in COLUMNS)}, r.extra FROM tracks t"
        " JOIN analysis_runs r ON r.track_id = t.id AND r.analyzer = 'sound'"
        " WHERE t.id = ? AND r.status = 'ok'",
        (track_id,),
    ).fetchone()
    if row is None or row["arousal"] is None:
        return None
    # All in one go: the table is read once, not once per value.
    total, *below = conn.execute(
        f"SELECT COUNT(*), {', '.join(f'COALESCE(SUM({c} < ?), 0)' for c in COLUMNS)}"
        " FROM tracks WHERE arousal IS NOT NULL",
        [row[c] for c in COLUMNS],
    ).fetchone()
    values = {
        c: {"value": row[c], "rank": round(n / max(1, total - 1), 3)}
        for c, n in zip(COLUMNS, below, strict=True)
    }
    extra = json.loads(row["extra"] or "{}")
    return {"values": values, "styles": extra.get("styles", []), "themes": extra.get("themes", [])}
