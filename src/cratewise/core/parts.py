"""The parts of a song: intro, groove, break, build-up, drop, outro (S1, docs/PLAN_SOUND.md, D-082).

Pure: no database, no audio. From how loud each frequency band is on every beat:
1. The bars are cut where the sound changes for good. All cuts are chosen together (dynamic
   programming): few parts, each alike inside, their lengths mostly multiples of 8 or 4 bars.
2. Each part gets a name from its bass and from how full it is, compared with the song's own
   loudest bars. That is a guess: a song without breaks simply has fewer kinds of parts.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from itertools import pairwise
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import Signal
from cratewise.core.lazy import load

Floats = NDArray[np.float64]

VERSION = 2  # raise it when songs that were read before would get other parts
SURE = 0.6  # confidence of the beat grid, as in the export: below, there are no parts
MIN_BARS = 16  # shorter songs have no parts worth showing
LONGEST = 64  # bars in one part, before parts with the same name are joined
RANGE_DB = 30.0  # below a band's own loud level, everything counts as silent
CUT = 0.35  # what one more part has to be worth
UNEVEN = {0: 0.0, 4: 0.15}  # charge for a length by its remainder of 8 bars
ODD = 0.6  # the same for a length that isn't a multiple of 4
FILL = 1000.0  # under 4 bars it is a fill, never a part
BASS_HZ = 150.0
BRIGHT_HZ = 2000.0
BASS_ON_DB = -8.0
FULL = 0.72  # how full a part has to be to count as the main sound
LONGEST_EDGE = 32  # bars an intro or outro can have
LONGEST_BUILD = 16
LONGEST_DROP = 32  # after that the song has settled: groove
SHORTEST_REST = 8  # bars; less than this isn't cut off the end of a drop
STRENGTH_DB = 20.0  # this far below the loud bars a band counts as gone
SHORTEST = 4  # bars; less at the start or the end is a pick-up or the last sound fading
TOP_HZ = 11025.0
BANDS = 28


@dataclass(frozen=True)
class Part:
    kind: str  # intro, groove, break, build, drop, outro
    start: int  # beats, counted from the first of the song
    end: int
    bars: int
    bass: bool  # kick and bass are playing
    level: float  # 0 to 1: how full it is, compared with the loudest bars


def beat_levels(x: Signal, rate: int, starts_s: Sequence[float]) -> tuple[Floats, list[float]]:
    """How loud each band is on every beat (beats x bands, as power), and where the bands start."""
    load("scipy.fft")
    from scipy import fft as sfft  # slow to load

    fft = 2048 if rate > 32000 else 1024
    hop = fft // 2
    top = min(fft // 2, int(TOP_HZ * fft / rate))
    edges = np.unique(np.geomspace(1, top, BANDS).astype(int))
    if len(x) < fft:
        x = np.pad(x, (0, fft - len(x)))
    windows = np.lib.stride_tricks.sliding_window_view(x, fft)[::hop]
    shape = np.hanning(fft).astype(np.float32)
    rows = []
    for at in range(0, len(windows), 256):  # a few at a time: a long song takes a lot of memory
        spectrum = sfft.rfft(windows[at : at + 256] * shape, axis=1, workers=1)
        power = spectrum.real**2 + spectrum.imag**2
        rows.append(np.stack([power[:, a:b].mean(axis=1) for a, b in pairwise(edges)], axis=1))
    frames = np.concatenate(rows).astype(np.float64)
    # Only windows that lie inside the beat: the kick of the next bar mustn't leak into this one.
    begin = np.asarray(starts_s) * rate / hop
    end = np.append(begin[1:], len(x) / hop) - fft // hop - 1
    first = np.clip(np.ceil(begin).astype(int), 0, len(frames) - 1)
    last = np.clip(np.floor(end).astype(int), first + 1, len(frames))
    total = np.concatenate([np.zeros((1, frames.shape[1])), np.cumsum(frames, axis=0)])
    levels = (total[last] - total[first]) / (last - first)[:, None]
    return levels, [float(e) * rate / fft for e in edges[:-1]]


def of_song(x: Signal, rate: int, beats: Sequence[tuple[int, int]]) -> list[dict[str, Any]]:
    """The parts with their times. `beats`: (ms, place in the bar)."""
    return with_bars(x, rate, beats)[0]


def with_bars(
    x: Signal, rate: int, beats: Sequence[tuple[int, int]]
) -> tuple[list[dict[str, Any]], list[list[int]]]:
    """The parts with their times, and for each bar how strong bass, mids and highs are
    (0 to 9, against the song's own loud bars)."""
    if len(beats) < 4 * MIN_BARS:
        return [], []
    levels, hz = beat_levels(x, rate, [ms / 1000 for ms, _ in beats])
    end = round(len(x) / rate * 1000)
    out = []
    numbers = [n for _, n in beats]
    for p in find(levels, hz, numbers):
        d = asdict(p)
        a, b = d.pop("start"), d.pop("end")
        times = {"start_ms": beats[a][0], "end_ms": beats[b][0] if b < len(beats) else end}
        out.append({**d, **times})
    groups = _by_bar(levels, hz, numbers)[2]
    strength = np.rint(9 * np.clip(1 + groups / STRENGTH_DB, 0, 1)).astype(int)
    return out, [[int(v) for v in bar] for bar in strength]


def summary(song: Sequence[dict[str, Any]], whole: bool = True) -> dict[str, int | None]:
    """The parts in numbers, for lists and filters. `whole`: the song was read to its end."""
    if not song:
        return {}
    bass = 0
    for p in song:
        if p["bass"]:
            break
        bass += p["bars"]
    ends = {k: sum(p["bars"] for p in song if p["kind"] == k) for k in ("intro", "outro")}
    return {
        "intro_bars": ends["intro"],
        "bass_in_bars": bass,
        "breaks": sum(p["kind"] == "break" for p in song) if whole else None,
        "outro_bars": ends["outro"] if whole else None,
    }


def _db(power: Floats) -> Floats:
    """Against the loud bars of each band: 0 = loud, -RANGE_DB = silent."""
    loud = np.maximum(np.percentile(power, 90, axis=0), 1e-12)
    floor = 10 ** (-RANGE_DB / 10)
    return np.asarray(10 * np.log10(np.clip(power / loud, floor, 1.0)))


def cuts(sound: Floats) -> list[int]:
    """Where the parts start (in bars), and the end. `sound`: bars x bands, in dB."""
    n = len(sound)
    x = sound / RANGE_DB
    one = np.concatenate([np.zeros((1, x.shape[1])), np.cumsum(x, axis=0)])
    two = np.concatenate([[0.0], np.cumsum((x**2).sum(axis=1))])
    length = np.arange(LONGEST + 1)
    charge = np.array([FILL if k < 4 else UNEVEN.get(int(k) % 8, ODD) for k in length])
    best = np.full(n + 1, np.inf)
    best[0] = 0.0
    came = np.zeros(n + 1, dtype=int)
    for j in range(1, n + 1):
        i = np.arange(max(0, j - LONGEST), j)
        size = j - i
        apart = two[j] - two[i] - ((one[j] - one[i]) ** 2).sum(axis=1) / size
        # The first bars may be a pick-up, and the last ones fade: no charge for their length.
        even = np.where((size >= 4) & ((i == 0) | (j == n)), 0.0, charge[size])
        total = best[i] + apart * 8 / x.shape[1] + CUT + even
        k = int(np.argmin(total))
        best[j], came[j] = total[k], i[k]
    out = [n]
    while out[-1] > 0:
        out.append(int(came[out[-1]]))
    return out[::-1]


def _by_bar(
    levels: Floats, hz: Sequence[float], numbers: Sequence[int]
) -> tuple[NDArray[np.int_], Floats, Floats]:
    """The beats where bars start (and the end), the bars x bands as power, and bass, mids and
    highs of each bar in dB against the loud bars."""
    ones = [i for i, n in enumerate(numbers) if n == 1]
    edges = np.array([0, *ones[1:], len(numbers)] if ones[0] else [*ones, len(numbers)])
    total = np.concatenate([np.zeros((1, levels.shape[1])), np.cumsum(levels, axis=0)])
    bars = (total[edges[1:]] - total[edges[:-1]]) / np.diff(edges)[:, None]
    low = np.asarray(hz) < BASS_HZ
    high = np.asarray(hz) >= BRIGHT_HZ
    groups = _db(np.stack([bars[:, g].sum(axis=1) for g in (low, ~low & ~high, high)], axis=1))
    return edges, bars, groups


def find(levels: Floats, hz: Sequence[float], numbers: Sequence[int]) -> list[Part]:
    """`levels`: beats x bands, as power. `hz`: where each band starts. `numbers`: each beat's
    place in the bar (1 to 4)."""
    if sum(n == 1 for n in numbers) < MIN_BARS:
        return []
    edges, bars, groups = _by_bar(levels, hz, numbers)
    at = cuts(_db(bars))
    if len(at) > 2 and at[1] < SHORTEST:
        del at[1]
    if len(at) > 2 and at[-1] - at[-2] < SHORTEST:
        del at[-2]
    parts = []
    for a, b in pairwise(at):
        db = 10 * np.log10((10 ** (groups[a:b] / 10)).mean(axis=0))
        level = float(np.clip(1 + db / 15, 0, 1) @ [0.5, 0.25, 0.25])
        parts.append(
            Part("", int(edges[a]), int(edges[b]), b - a, bool(db[0] > BASS_ON_DB), round(level, 2))
        )
    return _joined(_drops_end(_named(parts), edges))


def _named(parts: list[Part]) -> list[Part]:
    kinds = [""] * len(parts)
    main = [k for k, p in enumerate(parts) if p.bass and p.level >= FULL]
    if not main:
        return []
    first, last = main[0], main[-1]
    # The edges: from outside in, up to the main sound.
    for way, kind in ((range(first), "intro"), (range(len(parts) - 1, last, -1), "outro")):
        used = 0
        for k in way:
            if used and used + parts[k].bars > LONGEST_EDGE:
                break
            kinds[k] = kind
            used += parts[k].bars
    for k, p in enumerate(parts):
        if kinds[k]:
            continue
        before = kinds[k - 1] if k else ""
        if not p.bass:
            kinds[k] = "break"
        elif before in ("break", "drop") and p.level >= FULL - (0.1 if before == "break" else 0):
            kinds[k] = "drop"
        else:
            kinds[k] = "groove"
    # A break that gets fuller right before the drop is a build-up.
    for k in range(1, len(parts)):
        a, b = parts[k - 1], parts[k]
        if (
            kinds[k] == kinds[k - 1] == "break" and k + 1 < len(parts)
            and kinds[k + 1] == "drop" and b.bars <= LONGEST_BUILD and b.level > a.level
        ):  # fmt: skip
            kinds[k] = "build"
    return [Part(kinds[k], p.start, p.end, p.bars, p.bass, p.level) for k, p in enumerate(parts)]


def _drops_end(parts: list[Part], edges: NDArray[np.int_]) -> list[Part]:
    """A drop is where the bass comes back, not everything up to the next break. It ends where the
    sound changes, or after LONGEST_DROP bars; the rest is groove."""
    out: list[Part] = []
    used = 0  # bars of the drop so far
    for p in parts:
        if p.kind != "drop":
            used = 0
            out.append(p)
            continue
        room = LONGEST_DROP - used
        if p.bars < room + SHORTEST_REST and room > 0:
            out.append(p)
        elif used >= LONGEST_DROP // 2:  # long enough: it ends at the change before this part
            out.append(replace(p, kind="groove"))
            room = 0
        else:
            at = int(edges[int(np.searchsorted(edges, p.start)) + room])
            out.append(replace(p, end=at, bars=room))
            out.append(replace(p, kind="groove", start=at, bars=p.bars - room))
            room = 0
        used = used + p.bars if room else LONGEST_DROP
    return out


def _joined(parts: list[Part]) -> list[Part]:
    out: list[Part] = []
    for p in parts:
        if out and out[-1].kind == p.kind:
            q = out[-1]
            bars = q.bars + p.bars
            level = round((q.level * q.bars + p.level * p.bars) / bars, 2)
            bass = p.bass if p.kind == "intro" else q.bass
            out[-1] = Part(p.kind, q.start, p.end, bars, bass, level)
        else:
            out.append(p)
    return out
