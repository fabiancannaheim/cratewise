"""Beat grids set by hand (M39, D-147, docs/PLAN_REKORDBOX.md 3).

A grid is a list of sections: where a beat is, how fast it goes on from there, and which beat of
the bar it is. Most songs have one; a song that changes its tempo has several. The first section
also counts backwards, to the start of the song.

The order: set by hand, then Rekordbox's (imported or beside the file), then found by Cratewise.
Only the user changes a grid
set by hand; the BPM of the song follows it.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from cratewise.core.usb.anlz import Beat
from cratewise.core.usb.grid import EARLY_S
from cratewise.db import transaction, utc_now

MAX_SECTIONS = 2000  # a live drummer, one for every bar
MIN_BPM, MAX_BPM = 20.0, 400.0
MAX_MS = 24 * 3_600_000
# Measured with the beat grid: due again when it changes.
MEASURED_WITH = ("parts", "kick", "character")


class GridError(ValueError):
    """The grid can't be saved like this; the message is for the user."""


class GridChanged(GridError):
    """Somebody else (another window) changed it meanwhile."""


@dataclass(frozen=True)
class Section:
    at_ms: float
    bpm: float
    bar: int  # 1..4

    @property
    def period(self) -> float:
        return 60_000 / self.bpm


@dataclass(frozen=True)
class HandGrid:
    """Looks to the analyzers like a grid they found themselves (`usb.grid.Grid`)."""

    sections: tuple[Section, ...]
    confidence: float = 1.0

    @property
    def bpm(self) -> float:
        return main_bpm(self.sections, None)

    def beats(self, seconds: float) -> list[Beat]:
        return beats(self.sections, seconds)


def clean(sections: Iterable[Sequence[float]]) -> tuple[Section, ...]:
    """Checked, in order, the first one moved to the start of the song."""
    out: list[Section] = []
    for s in sections:
        if len(s) != 3 or not all(math.isfinite(v) for v in s):
            raise GridError("That isn't a beat grid.")
        at, bpm, bar = float(s[0]), float(s[1]), int(s[2])
        if not MIN_BPM <= bpm <= MAX_BPM:
            raise GridError(f"The tempo has to be between {MIN_BPM:.0f} and {MAX_BPM:.0f} BPM.")
        if bar not in (1, 2, 3, 4):
            raise GridError("A bar has the beats 1 to 4.")
        if abs(at) > MAX_MS:
            raise GridError("The beat is outside the song.")
        out.append(Section(round(at, 3), round(bpm, 3), bar))
    if not out:
        raise GridError("A beat grid needs a tempo.")
    if len(out) > MAX_SECTIONS:
        raise GridError(f"A song can have {MAX_SECTIONS} changes of tempo.")
    out.sort(key=lambda s: s.at_ms)
    first = out[0]
    # As near to the start as it goes; a hair before it still counts (as when a grid is found).
    back = math.floor((first.at_ms + EARLY_S * 1000) / first.period)
    out[0] = Section(
        round(first.at_ms - back * first.period, 3), first.bpm, (first.bar - 1 - back) % 4 + 1
    )
    for a, b in pairwise(out):
        if b.at_ms - a.at_ms < min(a.period, b.period) / 2:
            raise GridError("Two changes of tempo are less than a beat apart.")
    return tuple(out)


def beats(sections: Sequence[Section], seconds: float, late_s: float = 0.0) -> list[Beat]:
    """Every beat of the song. `late_s`: how much later the players hear the file (MP3)."""
    late, end = late_s * 1000, seconds * 1000
    out: list[Beat] = []
    for i, s in enumerate(sections):
        at, last = s.at_ms + late, i + 1 == len(sections)
        k = 0
        if i == 0:  # backwards, into the silence an MP3 has in front too
            k = -math.floor((at + EARLY_S * 1000) / s.period)
        stop = end if last else min(end, sections[i + 1].at_ms + late - s.period / 2)
        while (t := at + k * s.period) <= stop:
            out.append(Beat(max(0.0, round(t / 1000, 4)), s.bpm, (s.bar - 1 + k) % 4 + 1))
            k += 1
    return out


def in_ms(sections: Sequence[Section], seconds: float) -> list[tuple[int, int]]:
    """[time in ms, place in the bar], as the cue page wants them."""
    return [(round(b.time_s * 1000), b.beat_in_bar) for b in beats(sections, seconds)]


def main_bpm(sections: Sequence[Section], seconds: float | None) -> float:
    """The tempo that most of the song has."""
    end = (seconds or 0) * 1000
    long: dict[float, float] = {}
    for i, s in enumerate(sections):
        to = sections[i + 1].at_ms if i + 1 < len(sections) else max(end, s.at_ms + s.period)
        long[s.bpm] = long.get(s.bpm, 0.0) + to - (0 if i == 0 else s.at_ms)
    return max(long, key=lambda b: long[b])


def of_beats(those: Sequence[Beat]) -> list[list[float]]:
    """The sections behind a list of beats (Rekordbox's grid), to start correcting from."""
    out: list[list[float]] = []
    for b in those:
        if not out or b.bpm != out[-1][1]:
            out.append([round(b.time_s * 1000, 3), b.bpm, b.beat_in_bar])
    return out


def as_lists(sections: Sequence[Section]) -> list[list[float]]:
    return [[s.at_ms, s.bpm, s.bar] for s in sections]


def read(stored: str | None) -> tuple[Section, ...] | None:
    return tuple(Section(*s) for s in json.loads(stored)) if stored else None


def mark(sections: Sequence[Section]) -> str:
    """Another grid has another mark: for names in the cache and on the stick."""
    return hashlib.sha256(json.dumps(as_lists(sections)).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------- the user's grids


def of_track(conn: sqlite3.Connection, track_id: int) -> tuple[Section, ...] | None:
    row = conn.execute(
        "SELECT sections FROM track_grids WHERE track_id = ?", (track_id,)
    ).fetchone()
    return read(row[0]) if row else None


def source_of(conn: sqlite3.Connection, track_id: int) -> str | None:
    """'user' or 'rekordbox' (an import); None without a kept grid."""
    sql = "SELECT source FROM track_grids WHERE track_id = ?"
    row = conn.execute(sql, (track_id,)).fetchone()
    return str(row[0]) if row else None


def of_all(conn: sqlite3.Connection) -> dict[int, tuple[Section, ...]]:
    """Only songs with a grid set by hand: a short list in any library."""
    return {
        int(r[0]): tuple(Section(*s) for s in json.loads(r[1]))
        for r in conn.execute("SELECT track_id, sections FROM track_grids")
    }


def save(
    conn: sqlite3.Connection,
    track_id: int,
    sections: Iterable[Sequence[float]] | None,
    was: Iterable[Sequence[float]] | None = None,
    *,
    check: bool = False,
    origin: int | None = None,
    source: str = "user",
) -> tuple[Section, ...] | None:
    """Set the song's grid; None: back to the one that is found. With `check`, only if it still
    is what the caller saw (`was`)."""
    from cratewise.core import genres

    new = None if sections is None else clean(sections)
    with transaction(conn):
        row = conn.execute(
            "SELECT t.duration_s, t.bpm, g.sections, g.found_bpm FROM tracks t"
            " LEFT JOIN track_grids g ON g.track_id = t.id WHERE t.id = ?",
            (track_id,),
        ).fetchone()
        if row is None:
            raise LookupError(f"No track {track_id}.")
        now = read(row["sections"])
        if check and now != (None if was is None else clean(was)):
            raise GridChanged("The beat grid of this song was changed in another window.")
        if new == now:
            return now
        found = row["found_bpm"] if now else row["bpm"]
        if new is None:
            conn.execute("DELETE FROM track_grids WHERE track_id = ?", (track_id,))
        else:
            conn.execute(
                "INSERT OR REPLACE INTO track_grids"
                " (track_id, sections, found_bpm, updated_at, inherited_from, source)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (track_id, json.dumps(as_lists(new)), found, utc_now(), origin, source),
            )
        bpm = found if new is None else round(main_bpm(new, row["duration_s"]), 2)
        conn.execute("UPDATE tracks SET bpm = ? WHERE id = ?", (bpm, track_id))
        marks = ",".join("?" * len(MEASURED_WITH))
        conn.execute(
            f"UPDATE analysis_runs SET version = 0 WHERE track_id = ? AND analyzer IN ({marks})",
            (track_id, *MEASURED_WITH),
        )
        genres.recompute(conn, [track_id])  # the BPM can decide between two of them
    return new


def measured(conn: sqlite3.Connection, track_id: int) -> dict[str, int]:
    """With which version each thing that depends on the grid was measured (0: another grid)."""
    marks = ",".join("?" * len(MEASURED_WITH))
    return dict(
        conn.execute(
            "SELECT analyzer, version FROM analysis_runs"
            f" WHERE track_id = ? AND analyzer IN ({marks})",
            (track_id, *MEASURED_WITH),
        ).fetchall()
    )


def still_measured(conn: sqlite3.Connection, track_id: int, was: dict[str, int]) -> None:
    """The grid is again the one these were measured with, and nothing was measured since."""
    conn.executemany(
        "UPDATE analysis_runs SET version = ? WHERE track_id = ? AND analyzer = ? AND version = 0",
        [(version, track_id, name) for name, version in was.items()],
    )


def to_measure(conn: sqlite3.Connection, track_id: int) -> bool:
    """Something was measured with an earlier grid and isn't up to date."""
    sql = "SELECT 1 FROM analysis_runs WHERE track_id = ? AND version = 0 LIMIT 1"
    return conn.execute(sql, (track_id,)).fetchone() is not None


def keep_bpm(conn: sqlite3.Connection, track_ids: Sequence[int]) -> None:
    """After an analysis wrote its own tempo: remember it, and show the one set by hand."""
    for tid in track_ids:
        row = conn.execute(
            "SELECT g.sections, t.bpm, t.duration_s FROM track_grids g"
            " JOIN tracks t ON t.id = g.track_id WHERE t.id = ?",
            (tid,),
        ).fetchone()
        if row is None:
            continue
        sections = read(row["sections"])
        assert sections
        conn.execute("UPDATE track_grids SET found_bpm = ? WHERE track_id = ?", (row["bpm"], tid))
        conn.execute(
            "UPDATE tracks SET bpm = ? WHERE id = ?",
            (round(main_bpm(sections, row["duration_s"]), 2), tid),
        )


def moved(sections: Sequence[Section], seconds: float) -> list[list[float]]:
    """The same beats in a copy of the song that starts at another moment."""
    return [[s.at_ms + seconds * 1000, s.bpm, s.bar] for s in sections]


def drop_inherited(conn: sqlite3.Connection, restored: int) -> None:
    """The removed copy is back: what the kept file took from it goes again."""
    ids: list[Any] = conn.execute(
        "SELECT track_id FROM track_grids WHERE inherited_from = ?", (restored,)
    ).fetchall()
    for r in ids:
        save(conn, int(r[0]), None)
