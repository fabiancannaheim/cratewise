"""The kick of a song: the tone it comes to rest on, and how long it lasts (S5, D-097).

All beats laid on top of each other leave the kick, because the bassline changes and the kick
doesn't. A kick starts high and glides down within a moment, so its tone is found by fitting such a
glide; the average pitch would be 1 to 2 semitones too high. Measured on made-up kicks under
four kinds of basslines: tests/test_kick.py.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import resample
from cratewise.core.keys import PITCHES

VERSION = 1
RATE = 2205
BAND_HZ = (28.0, 220.0)
BEFORE = int(0.03 * RATE)  # samples kept before the beat
LENGTH = int(0.42 * RATE)  # and after it: a beat at 140 BPM
SHIFT = int(0.012 * RATE)  # so far the grid may be off
FEWEST = 24  # beats in each half of the song
MOST = 160
ALIKE = 0.7  # how much the beats have to resemble each other
AGREE = 0.5  # semitones between both halves of the song
ENDS_DB = 18.0  # so far below its loudest moment a kick counts as over
GLIDES_S = (0.006, 0.01, 0.015, 0.022, 0.032, 0.045, 0.065)
TONES_HZ = (28.0, 120.0)

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Kick:
    hz: float
    ms: float


@dataclass(frozen=True)
class _Fit:
    hz: float
    ms: float
    alike: float


def note(hz: float) -> str:
    """The nearest note, as "G" (A = 440 Hz)."""
    return PITCHES[round(69 + 12 * math.log2(hz / 440)) % 12]


def measure(x: NDArray[np.float32], rate: int, beats_s: Sequence[float]) -> Kick | None:
    """None where it isn't sure: no clear kick, a bass on every beat, or two different kicks."""
    pieces = _pieces(x, rate, beats_s)
    half = len(pieces) // 2
    first, second = _fit(pieces[:half]), _fit(pieces[half:])
    if first is None or second is None or min(first.alike, second.alike) < ALIKE:
        return None
    if abs(12 * math.log2(first.hz / second.hz)) > AGREE:
        return None
    return Kick(round(math.sqrt(first.hz * second.hz), 1), round((first.ms + second.ms) / 2))


def of_one(x: NDArray[np.float32], rate: int) -> float | None:
    """The tone of a kick that stands alone, as a sample does (Hz)."""
    top = float(np.abs(x).max()) if len(x) else 0.0
    if top < 1e-4:
        return None
    start = int(np.argmax(np.abs(x) > 0.05 * top)) / rate
    room = np.zeros(int(0.1 * rate), dtype=np.float32)
    alone = np.concatenate([room, x[: 2 * rate], np.zeros(rate, dtype=np.float32)])
    piece = _pieces(alone, rate, [start + 0.1])
    found = _fit(np.repeat(piece, FEWEST, axis=0)) if len(piece) else None
    return round(found.hz, 1) if found else None


def _pieces(x: NDArray[np.float32], rate: int, beats_s: Sequence[float]) -> Floats:
    from scipy.signal import butter, sosfiltfilt

    width = LENGTH + BEFORE + 2 * SHIFT
    low = resample(x, rate, RATE).astype(np.float64)
    if len(low) < width:
        return np.empty((0, width))
    low = sosfiltfilt(butter(4, BAND_HZ, "bandpass", fs=RATE, output="sos"), low)
    starts = [int(b * RATE) - BEFORE - SHIFT for b in beats_s]
    return np.array([low[a : a + width] for a in starts if 0 <= a <= len(low) - width]).reshape(
        -1, width
    )


def _fit(pieces: Floats) -> _Fit | None:
    from scipy.signal import hilbert

    if len(pieces) < FEWEST:
        return None
    loud = np.sqrt((pieces**2).mean(axis=1))
    top_level = float(np.quantile(loud, 0.9))
    if top_level < 1e-5:
        return None
    pieces = pieces[loud > 0.25 * top_level]  # breaks have no kick
    if len(pieces) < FEWEST:
        return None
    if len(pieces) > MOST:
        pieces = pieces[np.linspace(0, len(pieces) - 1, MOST).astype(int)]
    n = pieces.shape[1] - 2 * SHIFT
    # Every beat at every small shift, each at the same loudness.
    moved = np.stack([pieces[:, s : s + n] for s in range(2 * SHIFT + 1)], axis=1)
    moved = moved / (np.linalg.norm(moved, axis=2, keepdims=True) + 1e-12)
    seen = moved[:, SHIFT]
    mean = seen[int(np.median(seen @ seen.T, axis=1).argmax())]  # the most typical beat
    for _ in range(4):
        match = moved @ mean
        alike = match.max(axis=1)
        best = moved[np.arange(len(moved)), match.argmax(axis=1)]
        mean = best[alike >= np.quantile(alike, 0.6)].mean(axis=0)
        mean = mean / (np.linalg.norm(mean) + 1e-12)

    wave = hilbert(mean)
    level, phase = np.abs(wave), np.unwrap(np.angle(wave))
    top = int(level.argmax())
    over = np.nonzero(level[top:] < level[top] * 10 ** (-ENDS_DB / 20))[0]
    end = top + int(over[0]) if len(over) else n - 1
    start = int(np.nonzero(level > level[top] * 0.3)[0][0])
    part = slice(start + int(0.01 * RATE), end)
    t, w = (np.arange(n)[part] - start) / RATE, level[part]
    if len(t) < 0.04 * RATE:
        return None
    error, hz = math.inf, 0.0
    for glide in GLIDES_S:
        shape = np.stack([t, np.exp(-t / glide), np.ones_like(t)], axis=1)
        found = np.linalg.lstsq(shape * w[:, None], phase[part] * w, rcond=None)[0]
        off = float((((shape @ found - phase[part]) * w) ** 2).sum())
        if off < error:
            error, hz = off, float(found[0]) / (2 * math.pi)
    if not TONES_HZ[0] <= hz <= TONES_HZ[1]:
        return None
    return _Fit(hz, (end - start) / RATE * 1000, float(np.median(alike)))
