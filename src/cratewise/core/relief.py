"""The sound of a whole song as a relief: loudness over time and pitch (D-104). Only read."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import decode, resample
from cratewise.core.keep import kept
from cratewise.paths import long_path

VERSION = 1
KEPT = 100
RATE = 44100
FFT = 4096
HOP = 2048  # 46 ms: single kicks can still be told apart
BANDS = 60
LOW_HZ, HIGH_HZ = 30.0, 16000.0
RANGE_DB = 60.0  # what is this far below the loudest is flat ground
TILT_DB = 3.0  # per octave: music gets quieter towards the highs, the ear doesn't mind


def of_sound(x: NDArray[np.float32], rate: int) -> dict[str, Any]:
    """`data`: for each moment the strength of every band from low to high, 0 to 255, base64."""
    seconds = len(x) / rate
    x = resample(x, rate, RATE)
    if len(x) < FFT:
        x = np.pad(x, (0, FFT - len(x)))
    edges = np.geomspace(LOW_HZ, HIGH_HZ, BANDS + 1)
    middle = np.sqrt(edges[1:] * edges[:-1])
    hz = np.fft.rfftfreq(FFT, 1 / RATE)
    first = np.searchsorted(hz, edges[:-1])
    last = np.searchsorted(hz, edges[1:])
    wide = last - first >= 2
    # The lowest bands are narrower than the steps of the transform: in between two of them.
    below = np.clip(np.searchsorted(hz, middle) - 1, 0, len(hz) - 2)
    share = (middle - hz[below]) / (hz[1] - hz[0])
    window = np.hanning(FFT).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, FFT)[::HOP]
    out = np.empty((len(frames), BANDS), dtype=np.float32)
    for i in range(0, len(frames), 1024):
        power = np.abs(np.fft.rfft(frames[i : i + 1024] * window, axis=1)) ** 2
        total = np.concatenate([np.zeros((len(power), 1)), np.cumsum(power, axis=1)], axis=1)
        mean = (total[:, last] - total[:, first]) / np.maximum(last - first, 1)
        between = power[:, below] * (1 - share) + power[:, below + 1] * share
        out[i : i + 1024] = np.where(wide, mean, between)
    level = 10 * np.log10(out + 1e-9) + TILT_DB * np.log2(middle / LOW_HZ)
    top = float(np.quantile(level.max(axis=1), 0.98))
    height = np.clip((level - top) / RANGE_DB + 1, 0, 1)
    if float(np.abs(x).max()) < 1e-4:
        height[:] = 0
    data = np.round(height * 255).astype(np.uint8)
    return {
        "seconds": round(seconds, 3), "step": HOP / RATE, "start": FFT / 2 / RATE, "bands": BANDS,
        "low_hz": LOW_HZ, "high_hz": HIGH_HZ, "data": base64.b64encode(data.tobytes()).decode(),
    }  # fmt: skip


def of_file(path: Path, keep: Path) -> dict[str, Any]:
    def work() -> dict[str, Any]:
        audio = decode(long_path(path))
        return {**of_sound(audio.samples, audio.sample_rate), "capped": audio.capped}

    return kept(keep, path, f"relief{VERSION}", KEPT, work)
