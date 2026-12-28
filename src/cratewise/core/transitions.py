"""Where one song goes over into the next (M37, D-078): from which moment to which, how long both
play together, and how much faster or slower the second has to run. Only for listening: no file is
changed, nothing is stored. Pure: no database, no audio.

Cues named "Outro" and "Intro" decide if they are set, then the parts of the songs (`turn`), else
the last and the first bars that sound.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

MAX_STRETCH = 0.08  # the pitch fader's usual range
LEAD_BARS = AFTER_BARS = 4  # heard before and after the blend
CUT_S = 15.0  # heard on each side of a cut without a beat grid
QUIET = 0.1  # of the loudest moment


@dataclass(frozen=True)
class Side:
    seconds: float
    bpm: float
    beats: Sequence[tuple[int, int]]  # (ms, place in the bar 1 to 4); empty: no reliable grid
    first_s: float  # from here to there it sounds
    last_s: float
    cue_s: float | None = None  # "Outro" of the first song, "Intro" of the second
    # A moment that decides, and which part of the blend falls on it: 0 = its start, 0.5 = its
    # middle, where the bass changes over, 1 = its end.
    turn: tuple[float, float] | None = None

    @property
    def bar_s(self) -> float:
        return 240 / self.bpm

    def on_beat(self, s: float) -> float:
        return min((ms / 1000 for ms, _ in self.beats), key=lambda t: abs(t - s))

    def ones(self) -> list[float]:
        return [ms / 1000 for ms, n in self.beats if n == 1]


def nearest(times: Sequence[float], s: float) -> float:
    return min(times, key=lambda t: abs(t - s))


def sounding(peaks: bytes, per_second: float) -> tuple[float, float]:
    """The first and the last moment that isn't nearly silent."""
    limit = max(peaks, default=0) * QUIET
    loud = [i for i, p in enumerate(peaks) if p > limit]
    return (loud[0] / per_second, (loud[-1] + 1) / per_second) if loud else (0.0, 0.0)


def go_on(beats: Sequence[tuple[int, int]], bpm: float, seconds: float) -> list[tuple[int, int]]:
    """The grid up to the end of a song of which only the first minutes were read."""
    out = list(beats)
    if not out or bpm <= 0:
        return out
    ms, n = out[-1]
    step = 60_000 / bpm
    for k in range(1, int((seconds * 1000 - ms) / step) + 1):
        out.append((round(ms + k * step), (n - 1 + k) % 4 + 1))
    return out


def turn_out(parts: Sequence[dict[str, Any]]) -> tuple[float, float] | None:
    """Going out: over the outro if its bass plays on, else the bass changes over as it stops."""
    if len(parts) < 2 or parts[-1]["kind"] != "outro":
        return None
    return parts[-1]["start_ms"] / 1000, 0.0 if parts[-1]["bass"] else 0.5


def turn_in(parts: Sequence[dict[str, Any]]) -> tuple[float, float] | None:
    """Coming in: the bass changes over as this song's bass starts. If it plays from the
    beginning, the blend ends as the intro does."""
    if len(parts) < 2 or parts[0]["kind"] != "intro":
        return None
    return parts[1]["start_ms"] / 1000, 1.0 if parts[0]["bass"] else 0.5


def tempo_for(a: float, b: float) -> float | None:
    """How fast the second song has to run, half and double time included. None: too far apart."""
    if a <= 0 or b <= 0:
        return None
    best = min((a * f / b for f in (0.5, 1.0, 2.0)), key=lambda r: abs(r - 1))
    return best if abs(best - 1) <= MAX_STRETCH else None


def plan(a: Side, b: Side, bars: int = 16, shift_a: int = 0, shift_b: int = 0) -> dict[str, Any]:
    """`bars`: how long both play together, 0 for a straight cut. `shift_*`: so many bars later
    (or earlier) than proposed. What doesn't fit is made shorter."""
    tempo = tempo_for(a.bpm, b.bpm)
    ones_a, ones_b = a.ones(), b.ones()
    grids = bool(ones_a and ones_b)
    why = "grid" if not grids else "tempo" if tempo is None else None
    if why:
        bars = 0
    speed = 1.0 if why or tempo is None else tempo
    end = a.last_s + 0.05

    # The first song: where the second comes in over it.
    bar = a.bar_s if ones_a else 2.0
    if a.cue_s is not None:
        out, from_a = a.on_beat(a.cue_s) if a.beats else a.cue_s, "cue"
        while bars and out + bars * bar > end:
            bars //= 2
    elif ones_a:
        while bars and ones_a[0] + bars * bar > end:
            bars //= 2
        fits = [t for t in ones_a if t + bars * bar <= end]
        out, from_a = fits[-1] if fits else a.last_s, "grid"
        if a.turn is not None and bars:
            at = nearest(ones_a, a.turn[0] - a.turn[1] * bars * bar)
            if at < out:
                out, from_a = at, "part"
    else:
        out, from_a = a.last_s, "sound"
    low_a = -max(0, int(out / bar) - LEAD_BARS)
    high_a = max(0, int((end - out) / bar) - bars)
    shift_a = min(max(shift_a, low_a), high_a)
    out += shift_a * bar

    blend = bars * bar

    # The second song: where it comes in.
    if b.cue_s is not None:
        into, from_b = b.on_beat(b.cue_s) if b.beats else b.cue_s, "cue"
    elif ones_b:
        into, from_b = next((t for t in ones_b if t >= b.first_s - 0.05), ones_b[0]), "grid"
        if b.turn is not None:
            at = nearest(ones_b, b.turn[0] - b.turn[1] * blend * speed)
            if at > into:
                into, from_b = at, "part"
    else:
        into, from_b = b.first_s, "sound"
    bar_b = b.bar_s if ones_b else 2.0
    low_b = -int((into + 0.01) / bar_b)
    room = b.last_s - into - blend * speed
    high_b = max(0, int(room / bar_b) - AFTER_BARS)
    shift_b = min(max(shift_b, low_b), high_b)
    into = max(0.0, into + shift_b * bar_b)
    lead = min(out, LEAD_BARS * bar if bars else CUT_S)
    after = min(AFTER_BARS * bar if bars else CUT_S, (b.seconds - into) / speed - blend)
    after = max(0.0, after)
    return {
        "bars": bars, "why": why, "bar_s": round(bar, 4),
        "lead_s": round(lead, 4), "blend_s": round(blend, 4), "after_s": round(after, 4),
        "a": {"start_s": round(out - lead, 4), "seconds": round(lead + blend, 4), "tempo": 1.0,
              "at_s": round(out, 3), "by": from_a, "shift": shift_a, "low": low_a, "high": high_a},
        "b": {"start_s": round(into, 4), "seconds": round((blend + after) * speed, 4),
              "tempo": round(speed, 5), "at_s": round(into, 3), "by": from_b, "shift": shift_b,
              "low": low_b, "high": high_b},
    }  # fmt: skip
