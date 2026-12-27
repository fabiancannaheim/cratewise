"""Proof you can see and hear (M19, D-051, docs/PLAN_UPGRADE.md section 3): how sure the
quality verdict is, a picture of the whole track, and a listen to only the sound above the
cutoff. Worked out when the user opens it (one decode, a few seconds) and kept in the
app's cache folder. The music file is only ever read.
"""

from __future__ import annotations

import io
import json
import subprocess
import threading
import wave
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from cratewise.analyzers.quality import (
    CLIFF_DB,
    FAKE_MAX_HZ,
    LOSSY_MIN_KBPS,
    NEAR_SILENCE_DB,
    Floats,
    band_spectrum,
    find_cliff,
)
from cratewise.core.audio import SAMPLE_RATE, DecodeError, Signal, decode
from cratewise.core.binaries import find_tool, no_window
from cratewise.paths import long_path

VERSION = 1  # part of the cache name: raise it when the numbers or the picture change
PARTS = 6
SAME_CUT_HZ = 700  # a real cliff sits at the same place in every part of the track
EXCERPT_S = 20.0
ABOVE_HZ = 16000
FULL_HZ = 20500  # sound up to here or higher isn't cut off
BOOST_DB = 20.0  # the air up there is quiet
PEAK = 0.8  # ... but never louder than this
WIDTH, HEIGHT = 900, 256
TOP_HZ = 22050
CLEAR, LIKELY = 75, 50
CACHE_FILES = 400  # tracks whose proof is kept

_lock = threading.Lock()  # one at a time: a decode takes a lot of memory

# Dark to bright, in the app's own colours.
_COLOURS = np.array(
    [(10, 12, 16), (18, 44, 74), (22, 104, 128), (52, 196, 176), (255, 196, 84), (255, 246, 222)],
    dtype=float,
)


# ---------------------------------------------------------------------- how sure


def _share(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _heard_parts(x: Signal, rate: int) -> list[tuple[Floats, Floats]]:
    out = []
    for part in np.array_split(x, PARTS):
        centres, level = band_spectrum(part, rate)
        if level.size and float(level[(centres >= 2000) & (centres < 8000)].mean()) > -70:
            out.append((centres, level))
    return out


def confidence(
    x: Signal, rate: int, verdict: str | None, cutoff: int | None, kbps: int | None
) -> int | None:
    """0-100: how much the sound itself backs the verdict. None if there is no verdict."""
    if verdict in (None, "unknown"):
        return None
    if verdict == "low_bitrate" and kbps and kbps < LOSSY_MIN_KBPS:
        return 100  # the file says so itself
    parts = _heard_parts(x, rate)
    if not parts:
        return 0
    cuts = [find_cliff(c, lv) for c, lv in parts]
    centres, level = band_spectrum(x, rate)
    ref = float(level[(centres >= 2000) & (centres < 8000)].mean())
    if cutoff is None or verdict == "ok":
        # "Nothing is missing": no part may show the hole an MP3 leaves.
        limit = cutoff - SAME_CUT_HZ if cutoff else FAKE_MAX_HZ
        whole = sum(c is None or c > limit for c in cuts) / len(cuts)
        # A dark track has so little up there that nobody could tell if it were gone. In 12
        # real tracks: -17 to -36 dB at 19 kHz for bright ones, -44 to -70 for dark ones.
        air = float(level[(centres >= 19000) & (centres < 20000)].mean()) - ref
        return round(100 * whole * (0.3 + 0.7 * _share(air, -50, -35)))
    same = sum(c is not None and abs(c - cutoff) <= SAME_CUT_HZ for c in cuts) / len(cuts)
    # Digital silence is endlessly far down; the music isn't clearer for it.
    level = np.maximum(level, ref - NEAR_SILENCE_DB)
    below = float(level[(centres >= cutoff - 1500) & (centres < cutoff - 500)].mean())
    above = level[centres > cutoff + 500]
    floor = float(np.median(above)) if above.size else below
    edge = float(
        level[(centres >= cutoff - 400) & (centres < cutoff - 200)].mean()
        - level[(centres >= cutoff + 200) & (centres < cutoff + 400)].mean()
    )
    height = _share(below - floor, CLIFF_DB, CLIFF_DB + 15)
    return round(100 * (0.6 * same + 0.2 * height + 0.2 * _share(edge, 3, 20)))


def word(percent: int | None) -> str | None:
    if percent is None:
        return None
    return "clear" if percent >= CLEAR else "likely" if percent >= LIKELY else "unsure"


# ---------------------------------------------------------------------- what to hear


def loudest(x: Signal, rate: int, seconds: float = EXCERPT_S) -> float:
    """Where the loudest stretch of the track starts, in seconds."""
    n = len(x) // rate
    if n <= seconds:
        return 0.0
    power = np.square(x[: n * rate].reshape(n, rate), dtype=np.float64).mean(axis=1)
    run = np.convolve(power, np.ones(int(seconds)), "valid")
    return float(np.argmax(run))


def above_hz(cutoff: int | None) -> int:
    """From where to listen: just below a cutoff. Without a real one (sound up to the top)
    the usual place, as nobody hears what lies above 20 kHz."""
    if cutoff is None or not ABOVE_HZ + 1000 < cutoff <= FULL_HZ:
        return ABOVE_HZ
    return cutoff - 1000


def excerpt_wav(path: Path, start: float, above: int | None) -> bytes:
    """20 seconds as a WAV file (never MP3: that would itself cut the highs). `above`: only
    what lies above this frequency, made louder."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise DecodeError("ffmpeg not found")
    args = [
        str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{start:.3f}",
        "-t", str(EXCERPT_S), "-i", str(long_path(path)), "-map", "0:a:0", "-ac", "2",
        "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1",
    ]  # fmt: skip
    try:
        proc = subprocess.run(args, capture_output=True, timeout=60, check=False, **no_window())
    except subprocess.TimeoutExpired as e:
        raise DecodeError("reading the excerpt took too long") from e
    x = np.frombuffer(proc.stdout, dtype="<f4", count=len(proc.stdout) // 8 * 2)
    if proc.returncode != 0 or not x.size:
        raise DecodeError("nothing to play there")
    y = np.nan_to_num(x.reshape(-1, 2).astype(np.float64))
    if above is not None:
        y = only_above(y, SAMPLE_RATE, above)
        gain = 10 ** (BOOST_DB / 20)
        peak = float(np.abs(y).max())
        y *= min(gain, PEAK / peak) if peak > 0 else gain
        fade = np.minimum(1, np.minimum(np.arange(len(y)), np.arange(len(y))[::-1]) / 2205)
        y *= fade[:, None]
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def only_above(y: Floats, rate: int, hz: int) -> Floats:
    """A filter steep enough that nothing from below slips through and spoils the proof."""
    spec = np.fft.rfft(y, axis=0)
    freqs = np.fft.rfftfreq(len(y), 1 / rate)
    rise = np.clip((freqs - hz) / 200, 0, 1)
    spec *= (0.5 - 0.5 * np.cos(np.pi * rise))[:, None]
    return np.asarray(np.fft.irfft(spec, len(y), axis=0))


# ---------------------------------------------------------------------- the picture


def spectrogram_png(x: Signal, rate: int) -> bytes:
    """Time from left to right, 0 to 22 kHz from bottom to top."""
    from PIL import Image

    n_fft = 2048
    window = np.hanning(n_fft)
    if len(x) < n_fft + WIDTH:
        x = np.pad(x, (0, n_fft + WIDTH - len(x)))
    looks = 6  # per column, so a hi-hat isn't missed between two of them
    starts = np.linspace(0, len(x) - n_fft, WIDTH * looks).astype(int)
    columns = np.empty((WIDTH, n_fft // 2 + 1))
    for i in range(WIDTH):
        s = starts[i * looks : (i + 1) * looks]
        parts = x[s[:, None] + np.arange(n_fft)[None, :]] * window
        columns[i] = np.square(np.abs(np.fft.rfft(parts, axis=1))).mean(axis=0)
    rows = np.linspace(0, TOP_HZ / (rate / 2) * (n_fft // 2), HEIGHT + 1).astype(int)
    rows = np.minimum(rows, n_fft // 2)
    power = np.stack([columns[:, a : max(b, a + 1)].mean(axis=1) for a, b in pairwise(rows)])
    level = 10 * np.log10(power + 1e-12)
    top = float(np.percentile(level, 99.5))
    shade = np.clip((level - (top - 85)) / 85, 0, 1)[::-1]
    at = shade * (len(_COLOURS) - 1)
    lower = np.minimum(at.astype(int), len(_COLOURS) - 2)
    rest = (at - lower)[..., None]
    rgb = _COLOURS[lower] * (1 - rest) + _COLOURS[lower + 1] * rest
    out = io.BytesIO()
    Image.fromarray(rgb.astype(np.uint8), "RGB").save(out, "PNG", optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------------- all together


def proof(
    path: Path,
    cache_dir: Path,
    track_id: int,
    mtime_ns: int,
    verdict: str | None,
    cutoff: int | None,
    kbps: int | None,
) -> tuple[dict[str, Any], Path]:
    """(numbers, picture file), from the cache or freshly measured."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    name = f"{track_id}-{mtime_ns}-v{VERSION}"
    numbers, picture = cache_dir / f"{name}.json", cache_dir / f"{name}.png"
    with _lock:
        if picture.is_file() and numbers.is_file():
            data = json.loads(numbers.read_text(encoding="utf-8"))
            if data.get("for") == [verdict, cutoff, kbps]:
                return {**data, "above_hz": above_hz(cutoff)}, picture
        audio = decode(long_path(path))
        x, rate = audio.samples, audio.sample_rate
        centres, level = band_spectrum(x, rate)
        sel = (centres >= 2000) & (centres <= 10000)
        ref = float(level[sel].mean()) if level.size else 0.0
        sure = confidence(x, rate, verdict, cutoff, kbps)
        data = {
            "for": [verdict, cutoff, kbps],
            "hz": [int(c) for c in centres],
            "db": [round(float(v) - ref, 1) for v in level],
            "cutoff_hz": cutoff,
            "verdict": verdict,
            "confidence": sure,
            "word": word(sure),
            "above_hz": above_hz(cutoff),
            "start_s": loudest(x, rate),
            "seconds": round(audio.seconds, 1),
            "whole": not audio.capped,
        }
        for old in cache_dir.glob(f"{track_id}-*"):
            old.unlink(missing_ok=True)
        picture.write_bytes(spectrogram_png(x, rate))
        numbers.write_text(json.dumps(data), encoding="utf-8")
        _prune(cache_dir)
        return data, picture


def _prune(cache_dir: Path) -> None:
    files = sorted(cache_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
    for p in files[:-CACHE_FILES]:
        p.with_suffix(".png").unlink(missing_ok=True)
        p.unlink(missing_ok=True)
