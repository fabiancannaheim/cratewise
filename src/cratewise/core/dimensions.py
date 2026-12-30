"""Everything a song can be measured by, as axes for the pictures and as filters (D-096).

A dimension has steps (1 BPM, a twentieth of the library …). Filters and pictures use the same
steps, so a piece cut out of a picture holds exactly the songs it says. The outermost steps also
hold what lies beyond them: one song at 60 BPM doesn't squeeze all others together.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, replace
from typing import Any

from cratewise.core import traits
from cratewise.core.tracks import QueryError, TrackQuery, build_where, dimension_sql

OUTLIERS = 0.01  # so many songs may lie beyond each end of an axis
MOST_STEPS = 90
FEWEST_STEPS = 6


@dataclass(frozen=True)
class Dimension:
    key: str
    name: str
    low: str
    high: str
    group: str  # "facts", "feel", "sound", "groove", "bass" or "course"
    step: float
    start: float = 0.0  # where a step begins: 0.5 below whole numbers for BPM
    unit: str = ""
    place: bool = True  # measured against the library: always 0-1
    models: bool = False

    @property
    def sql(self) -> str:
        sql = dimension_sql(self.key)
        assert sql is not None, self.key
        return sql


ALL: dict[str, Dimension] = {
    d.key: d
    for d in (
        Dimension("bpm", "Tempo", "slow", "fast", "facts", 1, -0.5, "BPM", False),
        Dimension("energy", "Energy", "calm", "intense", "facts", 0.1),
        Dimension("year", "Year", "old", "new", "facts", 1, -0.5, "", False),
        Dimension("length", "Length", "short", "long", "facts", 0.25, 0, "min", False),
        Dimension("breaks", "Breaks", "none", "many", "facts", 1, -0.5, "", False),
        Dimension("intro", "Intro", "short", "long", "facts", 8, -4, "bars", False),
        Dimension("outro", "Outro", "short", "long", "facts", 8, -4, "bars", False),
        Dimension("tuning", "Tuning", "below 440 Hz", "above", "facts", 5, -52.5, "cents", False),
        Dimension("kick", "Kick tone", "deep", "high", "facts", 1, -0.5, "Hz", False),
        Dimension("kick_length", "Kick length", "short", "long", "facts", 20, 0, "ms", False),
        *(
            Dimension(t.key, t.name, t.low, t.high, group, 0.05, models=t.models)
            for group, some in (
                ("feel", traits.FEEL),
                ("sound", (*traits.SOUND, *traits.TONES)),
                ("groove", traits.GROOVE),
                ("bass", traits.BASS),
                ("course", traits.COURSE),
            )
            for t in some
        ),
    )
}
# The two directions of the sound map: they mean nothing by themselves, so nobody can choose them
# as an axis, but the map is drawn like any other picture.
_MAP = {k: Dimension(k, "Sound", "", "", "map", 0.05, models=True) for k in ("sound_x", "sound_y")}
# Dimensions that had a filter of their own before.
_OWN: dict[str, dict[str, Any]] = {
    "bpm": {"bpm_min": None, "bpm_max": None},
    "energy": {"energy_min": None, "energy_max": None},
    "year": {"year_min": None, "year_max": None},
    "breaks": {"breaks_min": None, "breaks_max": None},
    "intro": {"intro_min": None},
    "sound_x": {"sound_box": None},
    "sound_y": {"sound_box": None},
}


def get(key: str) -> Dimension:
    found = ALL.get(key) or _MAP.get(key)
    if found is None and dimension_sql(key):  # learned from the user's ear
        return Dimension(key, "Your ear", "", "", "ear", 0.05)
    if found is None:
        raise QueryError(f"There is no '{key}' to measure songs by.")
    return found


def every(conn: sqlite3.Connection) -> list[Dimension]:
    """All there are, with those the user taught Cratewise (first: they are about their own ear)."""
    from cratewise.core import ear

    taught = [
        Dimension(s.dim, s.shown, s.low, s.high, "ear", 0.05)
        for s in ear.scales(conn)
        if ear.in_use(conn, s.key)
    ]
    # Old links and filters still find what isn't offered any more.
    return [*taught, *(d for d in ALL.values() if d.key not in traits.UNSURE)]


def without(query: TrackQuery, *keys: str) -> TrackQuery:
    """The question without what it says about these: a picture shows that as a selection."""
    own: dict[str, Any] = {}
    for k in keys:
        own |= _OWN.get(k, {})
    return replace(query, **own, dims=[d for d in query.dims if d[0] not in keys])


@dataclass(frozen=True)
class Axis:
    key: str
    lo: float
    step: float
    steps: int

    def dict(self) -> dict[str, Any]:
        return {"key": self.key, "lo": self.lo, "step": self.step, "steps": self.steps}

    def at(self, value: float) -> float:
        """0-1, from the first to the last step."""
        return min(1.0, max(0.0, (value - self.lo) / (self.step * self.steps)))


def axis(conn: sqlite3.Connection, d: Dimension) -> Axis:
    """How far it goes, by the whole library: a filter must not move the ground."""
    if d.place:
        return Axis(d.key, 0.0, d.step, round(1 / d.step))
    cur = conn.cursor()
    cur.row_factory = None
    values = sorted(
        r[0]
        for r in cur.execute(
            f"SELECT {d.sql} AS v FROM tracks t WHERE t.status = 'present' AND v IS NOT NULL"
        )
        if d.key != "year" or 1900 < r[0] < 2100
    )
    if not values:
        return Axis(d.key, d.start, d.step, FEWEST_STEPS)
    first = values[int(len(values) * OUTLIERS)]
    last = values[len(values) - 1 - int(len(values) * OUTLIERS)]
    lo = math.floor((first - d.start) / d.step) * d.step + d.start
    steps = math.floor((last - lo) / d.step) + 1
    if steps < FEWEST_STEPS:  # all alike: some room on both sides, but nothing below zero
        lo = max(lo - (FEWEST_STEPS - steps) // 2 * d.step, d.start)
    return Axis(d.key, lo, d.step, max(FEWEST_STEPS, min(MOST_STEPS, steps)))


def known(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """What there is to choose from, and in how many songs it is known."""
    dims = every(conn)
    row = conn.execute(
        f"SELECT count(*), {', '.join(f'count({d.sql})' for d in dims)} FROM tracks t"
        " LEFT JOIN track_traits x ON x.track_id = t.id WHERE t.status = 'present'"
    ).fetchone()
    return [
        {
            "key": d.key, "name": d.name, "low": d.low, "high": d.high, "group": d.group,
            "unit": d.unit, "place": d.place, "models": d.models, "step": d.step, "known": n,
        }
        for d, n in zip(dims, list(row)[1:], strict=True)
    ]  # fmt: skip


def _join(*dims: Dimension) -> str:
    traits_needed = any(d.sql.startswith("x.") for d in dims)
    return " LEFT JOIN track_traits x ON x.track_id = t.id" if traits_needed else ""


def land(conn: sqlite3.Connection, query: TrackQuery, x: str, y: str) -> dict[str, Any]:
    """How many of the matching songs lie where, for two dimensions: [step of x, step of y,
    songs, genre], the genre as a place in `genres` (0 = none)."""
    if x == y:
        raise QueryError("The two directions have to be different.")
    dx, dy = get(x), get(y)
    ax, ay = axis(conn, dx), axis(conn, dy)
    where, args = build_where(without(query, x, y))

    def step(value: str, a: Axis) -> str:
        # A value on the border belongs to the upper step, as in the filter (0.3 / 0.1 = 2.999).
        return f"min({a.steps - 1}, max(0, CAST(({value} - {a.lo}) / {a.step} + 1e-6 AS INTEGER)))"

    source, start = f"tracks t{_join(dx, dy)}{where}", ""
    vx, vy, names = dx.sql, dy.sql, "t.genre_names"
    if "ear" in (dx.group, dy.group):  # looked up in a table of their own: once, not three times
        start = f"WITH v AS MATERIALIZED (SELECT {vx} AS x, {vy} AS y, {names} AS g FROM {source}) "
        source, vx, vy, names = "v", "x", "y", "g"
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        f"{start}SELECT CASE WHEN {vx} IS NULL OR {vy} IS NULL THEN -1 ELSE {step(vx, ax)} END,"
        f" CASE WHEN {vy} IS NULL THEN -1 ELSE {step(vy, ay)} END, {names}, count(*)"
        f" FROM {source} GROUP BY 1, 2, 3",
        args,
    ).fetchall()
    genres: dict[str, int] = {"": 0}
    cells: dict[tuple[int, int, int], int] = {}
    total = missing = 0
    for i, j, names, n in rows:
        total += n
        if i < 0 or j < 0:
            missing += n
            continue
        name = (names or "").split(", ")[0]
        at = (i, j, genres.setdefault(name, len(genres)))
        cells[at] = cells.get(at, 0) + n
    return {
        "x": ax.dict(), "y": ay.dict(), "total": total, "missing": missing,
        "genres": list(genres),
        "cells": [[i, j, n, g] for (i, j, g), n in sorted(cells.items())],
    }  # fmt: skip


def parse(values: list[str]) -> list[tuple[str, float | None, float | None]]:
    """The filter as text, "dark:0.8:" or "length:5:7.25": from, and up to but not including."""
    out: list[tuple[str, float | None, float | None]] = []
    for v in values:
        key, *ends = v.split(":")
        try:
            lo, hi = (float(e) if e else None for e in ends)
        except ValueError as e:
            raise QueryError(f"'{v}' is not a range like dark:0.8:1.") from e
        if any(e is not None and not math.isfinite(e) for e in (lo, hi)):
            raise QueryError(f"'{v}' is not a range like dark:0.8:1.")
        out.append((get(key).key, lo, hi))
    return out
