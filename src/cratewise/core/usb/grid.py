"""Cratewise's own beat grid for tracks Rekordbox never analysed (M18, PLAN_USB.md 3.2).

A constant-tempo grid, like Rekordbox's default for electronic music:
1. Tempo: the measured BPM (tempo analyzer), fine-tuned here over the whole track,
   because 0.01 BPM off drifts ~30 ms over six minutes. A round tempo (128.00) wins
   when it fits almost as well: Rekordbox grids of club tracks are nearly always round.
2. Phase: where the beats sit, by lining the grid up with the bass attacks (kicks) of
   the whole track, to ~1 ms. Lining up with all attacks would put the grid on the
   off-beat hi-hats of a typical house track; all attacks are used only when the bass
   has no clear pulse.
3. Downbeat: which beat is "1": the beat position where the bass hits are strongest
   every 4 beats (kicks, bass changes and new phrases start on the one).

`confidence` (0-1) says how well the beats line up with the music; a drifting tempo
(live drums, old disco) gives a low value, and the export then reports
"grid uncertain".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cratewise.analyzers.tempo_key import magnitude, onset_envelope, spectral_flux
from cratewise.core.audio import Signal, resample
from cratewise.core.usb.anlz import Beat

RATE = 11025
HOP = 64  # ~172 onset frames per second (5.8 ms)
FFT = 1024
ROUND_SLACK = 0.985  # a round tempo wins if it scores at least this share of the best
BASS_HZ = 150.0
BASS_MIN_CONFIDENCE = 0.3
# A flux frame peaks when an attack enters the analysis window, about one window
# before the attack's time at the frame's start (measured on clicks: ~88 ms).
LAG_S = (FFT - HOP) / RATE


Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Grid:
    bpm: float
    first_beat_s: float  # the first beat at or after 0 s
    first_number: int  # its position in the bar (1..4)
    confidence: float

    def beats(self, seconds: float) -> list[Beat]:
        period = 60.0 / self.bpm
        n = int((seconds - self.first_beat_s) / period) + 1
        return [
            Beat(round(self.first_beat_s + i * period, 4), self.bpm,
                 (self.first_number - 1 + i) % 4 + 1)
            for i in range(max(0, n))
        ]  # fmt: skip


def _envelopes(x: Signal) -> tuple[Floats, Floats, Floats]:
    """(onset envelope, bass onset envelope, bass level) at RATE / HOP frames per second.
    Frame i of the level is the window starting at sample i * HOP."""
    mag = magnitude(x, FFT, HOP)
    bass_bins = int(BASS_HZ * FFT / RATE) + 1
    bass = np.array(mag[:, :bass_bins])
    level = np.asarray(bass.sum(axis=1), dtype=np.float64)
    fps = RATE / HOP
    env = onset_envelope(spectral_flux(mag), fps)
    benv = onset_envelope(spectral_flux(bass), fps)
    return env, benv, level


def _phase_scores(env: Floats, fps: float, bpm: float, steps: int) -> Floats:
    """Mean envelope on the grid for `steps` phases across one beat period."""
    period = 60.0 * fps / bpm
    n = int((len(env) - 1) / period)
    if n < 1:
        return np.zeros(steps)
    pos = np.arange(n)[None, :] * period + (np.arange(steps) * period / steps)[:, None]
    vals = np.interp(pos, np.arange(len(env)), env)
    return np.asarray(vals.mean(axis=1), dtype=np.float64)


def find(samples: Signal, rate: int, bpm: float) -> Grid | None:
    """The grid for a whole track (mono samples), or None when there's nothing to go on."""
    if bpm <= 0 or len(samples) < rate * 5:
        return None
    x = resample(np.ascontiguousarray(samples, dtype=np.float32), rate, RATE)
    env, benv, level = _envelopes(x)
    fps = RATE / HOP
    if not env.any():
        return None

    def conf(score: float, e: Floats) -> float:
        return float(np.clip((score - e.mean()) / max(score, 1e-9), 0.0, 1.0))

    def best(b: float, steps: int = 48, e: Floats = env) -> tuple[float, float]:
        s = _phase_scores(e, fps, b, steps)
        k = int(np.argmax(s))
        return float(s[k]), k / steps

    # Line up with the kicks when the bass has a clear pulse, else with all attacks.
    steps_coarse = 240
    main = env
    if benv.any() and conf(best(bpm, steps_coarse, benv)[0], benv) >= BASS_MIN_CONFIDENCE:
        main = benv

    # 1. tempo: fine search around the measured value, preferring a round tempo
    tried = {
        round(float(b), 3): best(float(b), steps_coarse, main)[0]
        for b in np.arange(bpm - 0.05, bpm + 0.0501, 0.005)
    }
    top_bpm = max(tried, key=lambda b: tried[b])
    for r in sorted({round(bpm), round(bpm * 2) / 2}, key=lambda r: abs(r - bpm)):
        if abs(r - bpm) <= 0.06 and best(r, steps_coarse, main)[0] >= ROUND_SLACK * tried[top_bpm]:
            top_bpm = float(r)
            break

    # 2. phase, to ~1 ms
    period_s = 60.0 / top_bpm
    steps = max(steps_coarse, int(period_s * 1000))
    score, frac = best(top_bpm, steps, main)
    confidence = conf(score, main)
    first = (frac * period_s + LAG_S) % period_s

    # 3. downbeat: the most bass energy (first 100 ms after the beat) of the four
    # positions in the bar. Level frames are centred half a window after their start.
    times = first + np.arange(int((len(level) / fps - first) / period_s)) * period_s
    frames = (times + 0.05 - FFT / 2 / RATE) * fps
    keep = (frames >= 0) & (frames <= len(level) - 1)
    if keep.sum() >= 8:
        vals = np.interp(frames[keep], np.arange(len(level)), level)
        pos = np.flatnonzero(keep) % 4
        per_pos = np.array([vals[pos == k].mean() if np.any(pos == k) else 0.0 for k in range(4)])
        one = int(np.argmax(per_pos))
    else:
        one = 0
    first_number = (-one) % 4 + 1
    return Grid(
        round(float(top_bpm), 3), round(float(first), 4), first_number, round(confidence, 3)
    )
