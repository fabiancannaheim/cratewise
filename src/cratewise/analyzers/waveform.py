"""waveform: a small overview waveform for the player, the track detail and comparisons
(docs/UI_PLAN.md 4.1).

The decoded audio (already there for the other audio analyzers) is cut into `POINTS`
equal slices. For each slice we keep the sample peak and the strength of three frequency
bands (lows < 200 Hz: kick and bass, mids 200 Hz - 2 kHz, highs > 2 kHz: hats, air),
measured with one windowed FFT per slice. Each band is scaled to its own loud level
(99th percentile, but at most 20 dB of boost), so a quiet hi-hat line is still visible
next to a heavy kick; the UI draws the bands on top of each other in their own colours
(like the "3 band" view of DJ software). Everything is stored as 8-bit values: about 4 KB per track.

Blob layout (little endian): b"CWF1", float32 seconds covered, uint16 points,
uint16 flags (bit 0: the file is longer than what was decoded), then `points` bytes each
of peak, low, mid, high.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import Signal
from cratewise.core.lazy import load
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    registry,
)

POINTS = 1000
LOW_HZ = 200.0
HIGH_HZ = 2000.0
MIN_SECONDS = 1.0
BAND_FLOOR = 0.1  # -20 dB
_MAGIC = b"CWF1"
_HEADER = struct.Struct("<4sfHH")
_CHUNK = 64  # slices per FFT call (keeps memory small for long files)
FLAG_CAPPED = 1


@dataclass(frozen=True)
class Waveform:
    seconds: float
    capped: bool
    peak: NDArray[np.uint8]
    low: NDArray[np.uint8]
    mid: NDArray[np.uint8]
    high: NDArray[np.uint8]

    @property
    def points(self) -> int:
        return len(self.peak)


def _to_u8(values: NDArray[np.float64], ref: float) -> NDArray[np.uint8]:
    if ref <= 0 or not np.isfinite(ref):
        return np.zeros(len(values), dtype=np.uint8)
    return np.round(np.clip(values / ref, 0.0, 1.0) * 255).astype(np.uint8)


def compute(x: Signal, rate: int, *, points: int = POINTS, capped: bool = False) -> Waveform:
    if len(x) < rate * MIN_SECONDS:
        raise AnalyzerError("too short for a waveform (under 1 s)")
    points = min(points, len(x) // 64)  # at least 64 samples per slice
    size = len(x) // points
    frames = x[: size * points].reshape(points, size)
    load("scipy.fft")
    from scipy import fft as sfft  # slow to load, only needed for analysis

    n_fft = sfft.next_fast_len(size, real=True)  # odd lengths make the FFT 3-5x slower
    freqs = sfft.rfftfreq(n_fft, 1.0 / rate)
    cut1, cut2 = (int(np.searchsorted(freqs, hz)) for hz in (LOW_HZ, HIGH_HZ))
    bands = [slice(0, cut1), slice(cut1, cut2), slice(cut2, None)]  # contiguous: no copies
    # A window per slice: without it, a loud bass "leaks" into the high band.
    window = np.hanning(size).astype(np.float32)
    energy = np.zeros((3, points))
    for start in range(0, points, _CHUNK):
        block = frames[start : start + _CHUNK]
        spec = sfft.rfft(block * window, n=n_fft, axis=1, workers=1)
        power = spec.real**2 + spec.imag**2
        for b, band in enumerate(bands):
            energy[b, start : start + len(block)] = power[:, band].sum(axis=1)
    level = np.sqrt(energy)  # amplitude-like, so the picture matches what you hear
    peak = np.abs(frames).max(axis=1).astype(np.float64)
    # Each band against its own loud level, but never boosted more than 20 dB above the
    # strongest band: a track without highs mustn't show amplified noise as highs.
    refs = np.percentile(level, 99, axis=1)
    refs = np.maximum(refs, refs.max() * BAND_FLOOR)
    low, mid, high = (_to_u8(level[b], float(refs[b])) for b in range(3))
    return Waveform(
        seconds=round(len(x) / rate, 3),
        capped=capped,
        peak=_to_u8(peak, float(peak.max())),
        low=low,
        mid=mid,
        high=high,
    )


def to_blob(w: Waveform) -> bytes:
    header = _HEADER.pack(_MAGIC, w.seconds, w.points, FLAG_CAPPED if w.capped else 0)
    return header + b"".join(a.tobytes() for a in (w.peak, w.low, w.mid, w.high))


def from_blob(blob: bytes) -> Waveform:
    if len(blob) < _HEADER.size:
        raise ValueError("waveform blob too short")
    magic, seconds, points, flags = _HEADER.unpack_from(blob)
    if magic != _MAGIC or len(blob) != _HEADER.size + 4 * points:
        raise ValueError("not a waveform blob")
    data = np.frombuffer(blob, dtype=np.uint8, offset=_HEADER.size).reshape(4, points)
    return Waveform(float(seconds), bool(flags & FLAG_CAPPED), *(data[i] for i in range(4)))


class WaveformAnalyzer(Analyzer):
    name = "waveform"
    version = 1
    cost = "expensive"
    requires_audio = True
    depends_on = ("fileinfo",)
    blobs = ("waveform",)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio = ctx.audio()
        w = compute(audio.samples, audio.sample_rate, capped=audio.capped)
        return AnalyzerResult(blobs={"waveform": to_blob(w)})


registry.register(WaveformAnalyzer())
