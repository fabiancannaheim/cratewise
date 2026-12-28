"""Cratewise's own beat grid for tracks Rekordbox never analysed (M18, PLAN_USB.md 3.2).

A constant-tempo grid, like Rekordbox's default for electronic music:
1. Tempo: the measured BPM (tempo analyzer), fine-tuned here over the whole track,
   because 0.01 BPM off drifts ~30 ms over six minutes. A round tempo (128.00) wins
   when it fits almost as well: Rekordbox grids of club tracks are nearly always round.
2. Phase: where sound below 1 kHz sets in, in short windows, over the whole track. Higher
   sounds are left out: they would put the grid on the off-beat hi-hats of house.
3. Downbeat: which beat is "1": where the arrangement changes (new sounds and phrases
   start on the one), helped by the first audible beat, which mostly is a one.

Measured against 196 of the user's own Rekordbox grids (2026-12-26): within 10 ms on
86 %, the same "1" on 88 %, both on 78 % (docs/PLAN_USB.md 3.2). MP3 files need
`mp3_offset_s` on top, see there.

`confidence` (0-1) says how well the beats line up with the music; a drifting tempo
(live drums, old disco) gives a low value, and the export then reports
"grid uncertain".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cratewise.analyzers.tempo_key import magnitude, onset_envelope, spectral_flux
from cratewise.core.audio import Signal, resample
from cratewise.core.usb.anlz import Beat
from cratewise.paths import long_path

RATE = 11025
HOP = 64  # ~172 onset frames per second (5.8 ms)
FFT = 1024
ROUND_SLACK = 0.985  # a round tempo wins if it scores at least this share of the best
BASS_HZ = 150.0
BASS_MIN_CONFIDENCE = 0.3
FINE_FFT = 256
FINE_HOP = 32
FINE_HZ = 1000.0
# An attack counts when it enters the analysis window, before the attack itself. Measured
# against Rekordbox's grids of WAV files.
FINE_LAG_S = 0.015
# A file cut right on its first beat: measured a hair before 0, that beat still counts.
EARLY_S = 0.02
FIRST_BEAT_BONUS = 0.2  # weight of "the first audible beat is a one"
MP3_DECODER_DELAY = 529  # samples every MP3 decoder adds


Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Grid:
    bpm: float
    first_beat_s: float  # the first beat; a little below 0 if the file starts right on it
    first_number: int  # its position in the bar (1..4)
    confidence: float

    def beats(self, seconds: float) -> list[Beat]:
        period = 60.0 / self.bpm
        n = int((seconds - self.first_beat_s) / period) + 1
        return [
            Beat(max(0.0, round(self.first_beat_s + i * period, 4)), self.bpm,
                 (self.first_number - 1 + i) % 4 + 1)
            for i in range(max(0, n))
        ]  # fmt: skip


def _envelopes(x: Signal) -> tuple[Floats, Floats]:
    """(onset envelope, bass onset envelope) at RATE / HOP frames per second."""
    mag = magnitude(x, FFT, HOP)
    bass_bins = int(BASS_HZ * FFT / RATE) + 1
    bass = np.array(mag[:, :bass_bins])
    fps = RATE / HOP
    env = onset_envelope(spectral_flux(mag), fps)
    benv = onset_envelope(spectral_flux(bass), fps)
    return env, benv


def _attacks(x: Signal) -> Floats:
    """How much sound below 1 kHz sets in, RATE / FINE_HOP values per second."""
    bins = int(FINE_HZ * FINE_FFT / RATE) + 1
    level = np.log1p(20 * np.asarray(magnitude(x, FINE_FFT, FINE_HOP)[:, :bins]))
    rise = np.maximum(level[2:] - level[:-2], 0).sum(axis=1)
    return np.concatenate([np.zeros(2), np.asarray(rise, dtype=np.float64)])


def _phase_scores(env: Floats, fps: float, bpm: float, steps: int) -> Floats:
    """Mean envelope on the grid for `steps` phases across one beat period."""
    period = 60.0 * fps / bpm
    n = int((len(env) - 1) / period)
    if n < 1:
        return np.zeros(steps)
    pos = np.arange(n)[None, :] * period + (np.arange(steps) * period / steps)[:, None]
    at = pos.astype(np.int64)  # between two neighbours; faster than np.interp
    after = np.minimum(at + 1, len(env) - 1)
    vals = env[at] + (env[after] - env[at]) * (pos - at)
    return np.asarray(vals.mean(axis=1), dtype=np.float64)


def _changes(beats: Floats, w: int) -> Floats:
    """How different the `w` beats from here on sound from the `w` beats before."""
    n = len(beats)
    out = np.zeros(n)
    if n <= 2 * w:
        return out
    total = np.concatenate([np.zeros((1, beats.shape[1])), np.cumsum(beats, axis=0)])
    k = np.arange(w, n - w)
    step = (total[k + w] - total[k]) - (total[k] - total[k - w])
    out[k] = ((step / w) ** 2).sum(axis=1)
    return out


def _shares(values: Floats, only_peaks: bool) -> Floats:
    """The part of `values` that falls on each of the four positions in the bar."""
    v = values
    if only_peaks and len(v) >= 8:
        limit = np.sort(v)[-max(4, len(v) // 32)]
        v = np.where((v >= limit) & (v >= np.roll(v, 1)) & (v >= np.roll(v, -1)), v, 0.0)
    s = np.array([v[i::4].sum() for i in range(4)])
    return np.asarray(s / s.sum() if s.sum() > 0 else np.full(4, 0.25))


def _downbeat(x: Signal, first: float, period: float) -> int:
    """Which of the first four beats is a "1" (0-3)."""
    fft, hop = 512, 128
    mag = magnitude(x, fft, hop)
    edges = np.unique(np.geomspace(1, mag.shape[1], 28).astype(int))
    level = np.log1p(20 * np.stack(
        [mag[:, a:b].mean(axis=1) for a, b in pairwise(edges)], axis=1
    ))  # fmt: skip
    total = np.concatenate([np.zeros((1, level.shape[1])), np.cumsum(level, axis=0)])
    # Two halves per beat: where in the beat something happens matters too.
    n = int((len(x) / RATE - first) / period)
    cuts = ((first + np.arange(2 * n + 1) * period / 2) * RATE / hop).astype(int)
    cuts = np.clip(cuts, 0, len(level))
    if n < 12:
        return 0
    means = (total[cuts[1:]] - total[cuts[:-1]]) / np.maximum(np.diff(cuts), 1)[:, None]
    beats = np.asarray(means.reshape(n, -1), dtype=np.float64)
    score = (
        _shares(_changes(beats, 4), True)
        + _shares(_changes(beats, 8), False)
        + _shares(_changes(beats, 16), True)
    ) / 3
    loud = beats.mean(axis=1)
    score[int(np.argmax(loud > 0.25 * np.median(loud))) % 4] += FIRST_BEAT_BONUS
    return int(np.argmax(score))


def find(samples: Signal, rate: int, bpm: float) -> Grid | None:
    """The grid for a whole track (mono samples), or None when there's nothing to go on."""
    if bpm <= 0 or len(samples) < rate * 5:
        return None
    x = resample(np.ascontiguousarray(samples, dtype=np.float32), rate, RATE)
    env, benv = _envelopes(x)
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
    confidence = conf(best(top_bpm, steps, main)[0], main)
    attacks = _phase_scores(_attacks(x), RATE / FINE_HOP, top_bpm, steps)
    first = (int(np.argmax(attacks)) * period_s / steps + FINE_LAG_S) % period_s
    if period_s - first <= EARLY_S:
        first -= period_s

    # 3. which beat is the one
    one = _downbeat(x, first, period_s)
    first_number = (-one) % 4 + 1
    return Grid(
        round(float(top_bpm), 3), round(float(first), 4), first_number, round(confidence, 3)
    )


def shifted(grid: Grid, seconds: float) -> Grid:
    """The same grid with all beats later (`seconds` >= 0), again starting near 0."""
    period = 60.0 / grid.bpm
    beats_before = int((grid.first_beat_s + seconds) / period)
    return replace(
        grid,
        first_beat_s=round(grid.first_beat_s + seconds - beats_before * period, 4),
        first_number=(grid.first_number - 1 - beats_before) % 4 + 1,
    )


def mp3_offset_s(path: Path) -> float:
    """How much later Rekordbox and the players hear an MP3 than ffmpeg does.

    ffmpeg skips the silence an encoder puts in front, Rekordbox plays it: 25 ms at
    44.1 kHz. For files from the LAME encoder Rekordbox also plays the information frame at
    the very start, 26 ms more. Checked on 147 of the user's MP3s; 7 of them sit
    another 26 ms later in Rekordbox, for a reason their headers don't show.
    """
    if path.suffix.lower() != ".mp3":
        return 0.0
    with long_path(path).open("rb") as f:
        head = f.read(10)
        start = 0
        if head[:3] == b"ID3" and len(head) == 10:
            size = 0
            for byte in head[6:10]:
                size = size << 7 | (byte & 0x7F)
            start = 10 + size
        f.seek(start)
        frame = f.read(2048)
    sync = re.search(rb"\xff[\xe2-\xff]", frame)
    mark = re.search(rb"Xing|Info", frame[:1600])
    if sync is None or mark is None or mark.start() < sync.start() + 4:
        return 0.0
    version, rate_bits = frame[sync.start() + 1] >> 3 & 3, frame[sync.start() + 2] >> 2 & 3
    if rate_bits == 3 or version == 1:
        return 0.0
    rate = (44100, 48000, 32000)[rate_bits] // {3: 1, 2: 2, 0: 4}[version]
    if len(frame) < mark.start() + 160:
        return 0.0
    flags = frame[mark.start() + 7]
    at = mark.start() + 8 + 4 * (flags & 1) + 4 * (flags >> 1 & 1)
    at += 100 * (flags >> 2 & 1) + 4 * (flags >> 3 & 1)
    encoder, delay = frame[at : at + 4], frame[at + 21 : at + 23]
    if len(delay) < 2 or not encoder.strip(b"\0"):
        return 0.0
    skipped = (delay[0] << 4 | delay[1] >> 4) + MP3_DECODER_DELAY
    if encoder == b"LAME":
        skipped += 1152 if version == 3 else 576
    return skipped / rate
