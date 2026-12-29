"""The library's anatomy (D-106): which attributes go together in the user's own music, and where
some songs stand in all of them at once. Read-only."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import dimensions
from cratewise.core.tracks import TrackQuery, build_where

WEAKEST = 0.3  # ties below this are hard to hear and often chance
FEWEST = 30  # songs that have both values
MOST = 70  # ties to draw
ENDS = 0.1  # the songs with the least and the most of something

Floats = NDArray[np.float64]


def places(values: Floats) -> Floats:
    """Every value as its place in its column, 0 to 1; equal values share one, unknown stays NaN."""
    out = np.full(values.shape, np.nan)
    for k in range(values.shape[1]):
        there = np.flatnonzero(~np.isnan(values[:, k]))
        if not len(there):
            continue
        _, which, n = np.unique(values[there, k], return_inverse=True, return_counts=True)
        out[there, k] = ((np.cumsum(n) - n / 2) / len(there))[which]
    return out


def ties(at: Floats, guessed: Sequence[bool] = ()) -> list[tuple[int, int, float]]:
    """Pairs of columns that rise together (up to 1) or against each other (down to -1).
    Two that a sound model `guessed` are left out: that would say more about the model."""
    there = (~np.isnan(at)).astype(np.float64)
    x = np.nan_to_num(at)
    n = there.T @ there
    # Mean and spread only over the songs that have both values of a pair.
    a, squares = x.T @ there, (x * x).T @ there
    with np.errstate(divide="ignore", invalid="ignore"):
        both = x.T @ x / n - (a / n) * (a.T / n)
        spread = np.sqrt(np.maximum(squares / n - (a / n) ** 2, 0))
        r = np.where(n >= FEWEST, both / (spread * spread.T), 0)
    r = np.nan_to_num(r, posinf=0, neginf=0)
    if len(guessed):
        g = np.array(guessed, bool)
        r[np.outer(g, g)] = 0
    i, j = np.triu_indices(len(r), 1)
    strong = np.argsort(-np.abs(r[i, j]), kind="stable")[:MOST]
    return [
        (int(i[k]), int(j[k]), round(float(np.clip(r[i[k], j[k]], -1, 1)), 3))
        for k in strong
        if abs(r[i[k], j[k]]) >= WEAKEST
    ]


def anatomy(conn: sqlite3.Connection, query: TrackQuery) -> dict[str, Any]:
    """`dims`: the attributes that are known, each with where the middle one of the matching songs
    stands in the whole library (`at`, 0.5 = like the library) and where its lowest and highest
    tenth begin. `ties`: [attribute, attribute, how strongly they go together]."""
    every = list(dimensions.ALL.values())
    where, args = build_where(query)
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        f"SELECT t.id, {', '.join(d.sql for d in every)} FROM tracks t"
        " LEFT JOIN track_traits x ON x.track_id = t.id WHERE t.status = 'present'"
    ).fetchall()
    chosen = {r[0] for r in cur.execute(f"SELECT t.id FROM tracks AS t{where}", args)}
    table = np.array(rows, dtype=np.float64).reshape(len(rows), len(every) + 1)
    values = table[:, 1:]
    kept = [k for k in range(len(every)) if (~np.isnan(values[:, k])).any()]
    values = values[:, kept]
    at = places(values)
    mine = np.fromiter((r[0] in chosen for r in rows), bool, len(rows))
    out = []
    for k, d in enumerate(every[k] for k in kept):
        some = at[mine, k]
        some = some[~np.isnan(some)]
        low, high = np.nanquantile(values[:, k], [ENDS, 1 - ENDS])
        out.append({
            "key": d.key, "at": round(float(np.median(some)), 3) if len(some) else None,
            "low": round(float(low), 4), "high": round(float(high), 4),
        })  # fmt: skip
    shown = [every[k] for k in kept]
    found = ties(at, [d.models for d in shown])
    return {
        "total": len(rows),
        "songs": int(mine.sum()),
        "dims": out,
        "ties": [[shown[i].key, shown[j].key, r] for i, j, r in found],
    }
