"""An own track against references (S3): what differs, never what is right.

`measure` reads one file (stereo, never changed), `compare` sets the numbers side by side. The
frequencies are compared as if every song were equally loud, so a quiet bounce isn't "duller"
only because it isn't mastered yet.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import DECODE_TIMEOUT_S, MAX_DECODE_SECONDS, SAMPLE_RATE, DecodeError
from cratewise.core.binaries import find_tool, no_window
from cratewise.paths import long_path

Floats = NDArray[np.floating[Any]]

VERSION = 1  # of the kept numbers: raise it when they change
KEPT = 400  # songs whose numbers are kept
EXCERPT_S = 20  # what is played to compare: the loudest stretch of this length
FFT = 8192
# A third of an octave each, from 25 Hz to 16 kHz.
CENTRES = tuple(1000 * 2 ** (n / 3) for n in range(-16, 13))
# What a producer calls them, with their edges in Hz.
RANGES = (
    ("sub", 20, 60),
    ("bass", 60, 150),
    ("low_mids", 150, 500),
    ("mids", 500, 2000),
    ("high_mids", 2000, 6000),
    ("highs", 6000, 16000),
)
GATE_DB = 20.0  # frames this far below the average are pauses and fades: not counted
FLOOR_DB = -120.0
NARROW_DB = 3.0  # a hole or a bump inside a range that is alike as a whole
HEARD_DB = -50.0  # below this a band is too quiet to matter
# Smaller differences than these aren't worth a sentence.
MARGIN = {"level": 1.5, "lufs": 1.0, "peak": 0.5, "range": 2.0, "punch": 1.5, "width": 8.0}

_FRAME = re.compile(r"t:\s*([\d.]+)\s.*?S:\s*(-?[\d.]+|-?inf|nan)")
_SUMMARY = {
    "lufs": re.compile(r"^\s*I:\s+(-?[\d.]+)\s+LUFS", re.MULTILINE),
    "range_lu": re.compile(r"^\s*LRA:\s+(-?[\d.]+)\s+LU\s*$", re.MULTILINE),
    "peak_db": re.compile(r"^\s*Peak:\s+(-?[\d.]+)\s+dBFS", re.MULTILINE),
}


@dataclass(frozen=True, slots=True)
class Sound:
    samples: NDArray[np.float32]  # frames x 2
    lufs: float
    peak_db: float  # true peak
    range_lu: float
    loudness: list[tuple[float, float]]  # second, LUFS of the 3 s before it
    capped: bool

    @property
    def mono(self) -> NDArray[np.float32]:
        return np.asarray(self.samples.mean(axis=1), dtype=np.float32)


def read(path: Path, max_seconds: float = MAX_DECODE_SECONDS) -> Sound:
    """The file as stereo, with the loudness ffmpeg measures (EBU R128)."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise DecodeError("ffmpeg not found")
    args = [
        str(ffmpeg), "-hide_banner", "-nostdin", "-nostats", "-v", "info",
        "-t", str(max_seconds), "-i", str(long_path(path)),
        "-filter_complex", "[0:a:0]asplit=2[m][o];[m]ebur128=peak=true:framelog=info[l]",
        "-map", "[l]", "-f", "null", "-",
        "-map", "[o]", "-ac", "2", "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1",
    ]  # fmt: skip
    try:
        proc = subprocess.run(
            args, capture_output=True, timeout=DECODE_TIMEOUT_S, check=False, **no_window()
        )
    except subprocess.TimeoutExpired as e:
        raise DecodeError(f"decoding took longer than {DECODE_TIMEOUT_S} s") from e
    raw = np.frombuffer(proc.stdout, dtype="<f4", count=len(proc.stdout) // 8 * 2)
    if proc.returncode != 0 or not raw.size:
        raise DecodeError("This file can't be read as audio.")
    log = proc.stderr.decode("utf-8", "replace")
    tail = log[log.rfind("Summary:") :]
    found = {name: pattern.search(tail) for name, pattern in _SUMMARY.items()}
    lufs, peak, spread = (found[k] for k in ("lufs", "peak_db", "range_lu"))
    if not lufs or not peak or float(lufs[1]) <= -70:
        raise DecodeError("This file is silent.")
    curve = [
        (float(m[1]), float(m[2])) for m in _FRAME.finditer(log) if m[2].lstrip("-")[0].isdigit()
    ]
    return Sound(
        raw.reshape(-1, 2), float(lufs[1]), float(peak[1]), float(spread[1]) if spread else 0.0,
        [(t, s) for t, s in curve if t >= 3][::10],  # one a second
        len(raw) // 2 >= int((max_seconds - 0.5) * SAMPLE_RATE),
    )  # fmt: skip


def spectra(x: NDArray[np.float32], rate: int = SAMPLE_RATE) -> tuple[Floats, Floats, Floats]:
    """Frequencies, and the mean power of the middle (L+R) and the sides (L-R) over all
    frames that aren't a pause."""
    from scipy import fft as sfft

    window = np.hanning(FFT).astype(np.float32)
    scale = 2 / (float((window**2).sum()) * FFT)  # so that the bins add up to the power
    pair = np.stack([x.sum(axis=1) / 2, (x[:, 0] - x[:, 1]) / 2])
    if pair.shape[1] < FFT:
        pair = np.pad(pair, ((0, 0), (0, FFT - pair.shape[1])))
    frames = np.lib.stride_tricks.sliding_window_view(pair, FFT, axis=1)[:, :: FFT // 2]
    power = (frames**2).mean(axis=2).sum(axis=0)
    loud = np.flatnonzero(power >= power.mean() * 10 ** (-GATE_DB / 10))
    total = np.zeros((2, FFT // 2 + 1))
    for i in range(0, len(loud), 128):
        spec = sfft.rfft(frames[:, loud[i : i + 128]] * window, axis=2, workers=1)
        total += (np.abs(spec) ** 2).sum(axis=1)
    mean = total * scale / max(1, len(loud))
    return np.fft.rfftfreq(FFT, 1 / rate), mean[0], mean[1]


def _share(hz: Floats, power: Floats, low: float, high: float) -> float:
    """The power between two frequencies. Bins count in part, as low bands hold only a few."""
    step = float(hz[1])
    part = np.clip(np.minimum(hz + step / 2, high) - np.maximum(hz - step / 2, low), 0, step)
    return float((power * part).sum() / step)


def _db(power: float) -> float:
    return max(FLOOR_DB, 10 * math.log10(max(power, 1e-20)))


def numbers(s: Sound) -> dict[str, Any]:
    hz, mid, side = spectra(s.samples)
    both = mid + side
    edge = 2 ** (1 / 6)
    ranges = []
    for name, low, high in RANGES:
        m, d = _share(hz, mid, low, high), _share(hz, side, low, high)
        ranges.append(
            {
                "name": name,
                "level": round(_db(m + d) - s.lufs, 1),
                "width": round(100 * d / (m + d)) if m + d > 0 else 0,
            }
        )
    loudest = max((v for _, v in s.loudness), default=s.lufs)
    start, level = loudest_stretch(s.loudness)
    return {
        "lufs": round(s.lufs, 1),
        "loudest": round(loudest, 1),
        "peak_db": round(s.peak_db, 1),
        "range_lu": round(s.range_lu, 1),
        "punch": round(s.peak_db - loudest, 1),  # how far peaks stand out of the loudest part
        "curve": [round(_db(_share(hz, both, c / edge, c * edge)) - s.lufs, 1) for c in CENTRES],
        "ranges": ranges,
        "loudness": [[round(t), round(v, 1)] for t, v in s.loudness],
        "excerpt": {"start_s": round(start, 2), "lufs": round(level, 1)},
        "seconds": round(len(s.samples) / SAMPLE_RATE, 1),
        "capped": s.capped,
    }


def loudest_stretch(curve: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """Where the loudest `EXCERPT_S` seconds start, and how loud they are. The curve has one
    value a second, each for the 3 seconds before it."""
    if not curve:
        return 0.0, -70.0
    power = 10 ** (np.array([v for _, v in curve]) / 10)
    n = min(len(power), EXCERPT_S - 2)
    mean = np.convolve(power, np.ones(n) / n, mode="valid")
    k = int(np.argmax(mean))
    return max(0.0, curve[k][0] - 3), 10 * math.log10(float(mean[k]))


_one = threading.Lock()  # a whole song as stereo takes a few hundred megabytes


def measure(path: Path, keep: Path) -> dict[str, Any]:
    """The numbers of one file, from `keep` if it hasn't changed since."""
    st = long_path(path).stat()
    key = f"{VERSION}|{path}|{st.st_mtime_ns}|{st.st_size}"
    kept = keep / f"{hashlib.sha256(key.encode('utf-8', 'surrogatepass')).hexdigest()[:32]}.json"
    with _one:
        try:
            found: dict[str, Any] = json.loads(kept.read_text(encoding="utf-8"))
            return found
        except (OSError, ValueError):
            pass
        found = numbers(read(path))
        keep.mkdir(parents=True, exist_ok=True)
        tmp = kept.with_suffix(".tmp")
        tmp.write_text(json.dumps(found), encoding="utf-8")
        tmp.replace(kept)
        old = sorted(keep.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in old[KEPT:]:
            p.unlink(missing_ok=True)
        return found


def _beside(kind: str, mine: float, refs: Sequence[float]) -> dict[str, Any]:
    """`off`: how far outside the span of the references, 0 inside it or too little to matter."""
    low, high = min(refs), max(refs)
    off = mine - high if mine > high else mine - low if mine < low else 0.0
    return {
        "mine": mine,
        "low": low,
        "high": high,
        "off": round(off, 1) if abs(off) >= MARGIN[kind] else 0.0,
    }


def _narrow(mine: Sequence[float], low: Sequence[float], high: Sequence[float],
            alike: set[str]) -> list[dict[str, Any]]:  # fmt: skip
    """Two or more neighbouring bands outside the span, in ranges that are alike as a whole."""
    out: list[dict[str, Any]] = []
    run: list[tuple[int, float]] = []
    for i in range(len(mine) + 1):
        off = 0.0
        if i < len(mine) and any(a <= CENTRES[i] < b for n, a, b in RANGES if n in alike):
            off = mine[i] - high[i] if mine[i] > high[i] else min(0.0, mine[i] - low[i])
            if abs(off) < NARROW_DB or max(mine[i], high[i]) < HEARD_DB:
                off = 0.0
        if run and off * run[-1][1] <= 0:
            if len(run) > 1:
                worst = max((v for _, v in run), key=abs)
                ends = CENTRES[run[0][0]], CENTRES[run[-1][0]]
                out.append({"from": round(ends[0]), "to": round(ends[1]), "off": round(worst, 1)})
            run = []
        if off:
            run.append((i, off))
    return out


def compare(mine: dict[str, Any], refs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    if not refs:
        raise ValueError("no references")
    whole = {
        name: _beside(kind, mine[name], [r[name] for r in refs])
        for name, kind in (
            ("lufs", "lufs"), ("loudest", "lufs"), ("peak_db", "peak"),
            ("range_lu", "range"), ("punch", "punch"),
        )
    }  # fmt: skip
    ranges = [
        {
            "name": r["name"],
            "level": _beside("level", r["level"], [x["ranges"][i]["level"] for x in refs]),
            "width": _beside("width", r["width"], [x["ranges"][i]["width"] for x in refs]),
        }
        for i, r in enumerate(mine["ranges"])
    ]
    alike = {str(r["name"]) for r in ranges if not r["level"]["off"]}
    curves = list(zip(*(r["curve"] for r in refs), strict=True))
    low, high = [min(c) for c in curves], [max(c) for c in curves]
    return {
        "whole": whole,
        "narrow": _narrow(mine["curve"], low, high, alike),
        "ranges": ranges,
        "hz": [round(c) for c in CENTRES],
        "low": low,
        "high": high,
    }
