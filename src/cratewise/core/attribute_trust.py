"""How far each attribute can be trusted (D-136): where it comes from, for how many songs it is
known, whether it says the same as another one, and how often it agrees with the user's ear.
Read-only. Nothing here is a grade Cratewise gives itself: without answers it says so."""

from __future__ import annotations

import sqlite3
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import dimensions, ear, traits
from cratewise.core.anatomy import places

FOLLOWS = 0.75  # from here on two attributes put the songs in nearly the same order
FEWEST = 100  # songs with both values, before that is said
ENDS = 5

Floats = NDArray[np.float64]


def _all(conn: sqlite3.Connection) -> list[tuple[dimensions.Dimension, bool]]:
    """What is offered, and what is held back because it doesn't measure what it says."""
    held = [dimensions.ALL[k] for k in sorted(traits.UNSURE)]
    return [*((d, False) for d in dimensions.every(conn)), *((d, True) for d in held)]


def _origin(d: dimensions.Dimension) -> str:
    if d.group == "ear":
        return "ear"
    return "tags" if d.key == "year" else "model" if d.models else "measured"


def _values(conn: sqlite3.Connection, dims: list[dimensions.Dimension]) -> tuple[Floats, Floats]:
    """(song ids, songs x dims), NaN where unknown."""
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        f"SELECT t.id, {', '.join(d.sql for d in dims)} FROM tracks t"
        " LEFT JOIN track_traits x ON x.track_id = t.id WHERE t.status = 'present' ORDER BY t.id"
    ).fetchall()
    table = np.array(rows, dtype=np.float64).reshape(len(rows), len(dims) + 1)
    return table[:, 0], table[:, 1:]


def _follows(at: Floats, held: list[bool]) -> list[tuple[int, float] | None]:
    """For every column the one that puts the songs in the most similar order, if any does. One
    that is held back is no measure for the others."""
    there = (~np.isnan(at)).astype(np.float64)
    x = np.nan_to_num(at)
    n = there.T @ there
    a, squares = x.T @ there, (x * x).T @ there
    with np.errstate(divide="ignore", invalid="ignore"):
        both = x.T @ x / n - (a / n) * (a.T / n)
        spread = np.sqrt(np.maximum(squares / n - (a / n) ** 2, 0))
        r = np.where(n >= FEWEST, both / (spread * spread.T), 0)
    r = np.clip(np.nan_to_num(r, posinf=0, neginf=0), -1, 1)
    np.fill_diagonal(r, 0)
    r[:, np.array(held, bool)] = 0
    best = np.abs(r).argmax(1).tolist()
    return [
        (j, round(float(r[i, j]), 2)) if abs(r[i, j]) >= FOLLOWS else None
        for i, j in enumerate(best)
    ]


def _agree(conn: sqlite3.Connection, scale: str, ids: Floats, column: Floats) -> dict[str, int]:
    """How often it puts two songs in the order the user heard. Clear first answers only."""
    value = dict(zip(ids.astype(int).tolist(), column.tolist(), strict=True))
    right = of = 0
    for left, other, said in conn.execute(
        "SELECT left_id, right_id, answer FROM comparisons"
        " WHERE scale = ? AND again = 0 AND answer != 'same'",
        (scale,),
    ):
        d = value.get(left, np.nan) - value.get(other, np.nan)
        if np.isnan(d):
            continue
        of += 1
        right += d > 0 if said == "left" else d < 0
    return {"right": int(right), "of": of}


def report(conn: sqlite3.Connection) -> dict[str, Any]:
    dims = _all(conn)
    ids, values = _values(conn, [d for d, _ in dims])
    follows = _follows(places(values), [h for _, h in dims])
    learned = {s.dim: s.key for s in ear.scales(conn)}
    out = []
    for i, (d, held) in enumerate(dims):
        scale = learned.get(d.key) or (d.key if d.key in ear.SCALES else None)
        same = follows[i]
        # What was learned from the answers can't be checked with the same answers.
        checked = _agree(conn, scale, ids, values[:, i]) if scale and d.group != "ear" else None
        out.append({
            "key": d.key, "name": d.name, "low": d.low, "high": d.high, "group": d.group,
            "origin": _origin(d), "known": int((~np.isnan(values[:, i])).sum()), "held": held,
            "scale": scale, "agree": checked,
            "follows": same and {"key": dims[same[0]][0].key, "name": dims[same[0]][0].name,
                                 "r": same[1]},
        })  # fmt: skip
    return {"songs": len(ids), "enough": ear.ENOUGH, "attributes": out}


def ends(conn: sqlite3.Connection, key: str) -> dict[str, Any]:
    """Songs with the least and the most of it, to hear whether that is true."""
    d = dimensions.get(key)
    ids, values = _values(conn, [d])
    playable = np.isin(ids, ear._songs(conn)) & ~np.isnan(values[:, 0])
    order = np.flatnonzero(playable)[np.argsort(values[playable, 0], kind="stable")]
    copies = dict(conn.execute("SELECT id, coalesce(match_key, '#' || id) FROM tracks").fetchall())

    def some(rows: NDArray[np.int64]) -> list[int]:
        out: dict[str, int] = {}
        for i in rows:
            out.setdefault(copies[int(ids[i])], int(ids[i]))  # two copies are one song
            if len(out) == ENDS:
                break
        return list(out.values())

    half = len(order) // 2
    return {
        "low": ear._described(conn, some(order[:half])),
        "high": ear._described(conn, some(order[::-1][:half])),
    }
