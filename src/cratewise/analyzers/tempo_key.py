"""tempo_key: BPM, musical key (+ Camelot) and the raw inputs for "energy".

Baseline signal processing with numpy/scipy (no ML model), tuned for electronic music.
It can be replaced by a better model later by bumping `version` (docs/ANALYSIS.md).

BPM
1. Onset strength: positive spectral change per frame (where new sounds start),
   on a centered excerpt (`analyze_seconds`, default 90 s, skips intro/outro).
2. Autocorrelation of that curve: a beat period shows up as a peak at its lag.
3. Each candidate tempo is scored over one bar (lags of 1-4 beats). Half and double
   tempo are compared, folded into 70-180 BPM, preferring 100-150 when it's a tie.
4. Refined to 0.01 BPM by scoring 32 beats instead of 4 (longer span = finer
   resolution); snapped to a whole number if within 0.1 (most electronic tracks).

Key
Chroma (energy per pitch class, 55 Hz-2 kHz) averaged over the excerpt and correlated
with major/minor key profiles in all 24 keys. Confidence = gap between best and
second-best key.

Energy
Raw ingredients only (loudness, onset density, brightness); the 0-1 `energy` value is
computed afterwards relative to the whole library (core/energy.py).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import uniform_filter1d

from cratewise.core import keys
from cratewise.core.audio import Signal, excerpt, resample
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    registry,
)

RATE = 11025
ONSET_FFT, ONSET_HOP = 1024, 128  # ~86 onset frames per second
CHROMA_FFT, CHROMA_HOP = 8192, 2048
BPM_MIN, BPM_MAX = 70.0, 180.0
SNAP_TOLERANCE = 0.1
TAG_BPM_TOLERANCE = 0.02  # 2 %, after octave folding

# Krumhansl-Kessler key profiles (index 0 = tonic).
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

Floats = NDArray[np.float64]


def magnitude(x: Signal, n_fft: int, hop: int) -> NDArray[np.float32]:
    """STFT magnitudes (frames x bins), computed a few hundred frames at a time so the
    temporary complex spectrum stays small (memory matters with one worker per core)."""
    if len(x) < n_fft:
        x = np.pad(x, (0, n_fft - len(x)))
    count = 1 + (len(x) - n_fft) // hop
    view = np.lib.stride_tricks.as_strided(
        x, shape=(count, n_fft), strides=(x.strides[0] * hop, x.strides[0]), writeable=False
    )
    window = np.hanning(n_fft).astype(np.float32)
    out = np.empty((count, n_fft // 2 + 1), dtype=np.float32)
    chunk = max(16, (1 << 20) // n_fft)  # ~1M samples per step
    for i in range(0, count, chunk):
        out[i : i + chunk] = np.abs(np.fft.rfft(view[i : i + chunk] * window, axis=1))
    return out


# ---------------------------------------------------------------------- tempo


def spectral_flux(mag: NDArray[np.float32]) -> Floats:
    """Positive change of log magnitude per frame. Overwrites `mag` (saves memory)."""
    np.multiply(mag, 1000.0, out=mag)
    np.log1p(mag, out=mag)
    flux = np.zeros(max(0, len(mag) - 1))
    for i in range(0, len(flux), 1024):
        d = np.diff(mag[i : i + 1025], axis=0)
        flux[i : i + len(d)] = np.maximum(d, 0.0).sum(axis=1)
    return flux


def onset_envelope(flux: Floats, fps: float) -> Floats:
    env = flux - uniform_filter1d(flux, size=max(3, int(fps * 0.5)))  # remove slow drift
    env = np.maximum(env, 0.0)
    std = env.std()
    return env / std if std > 0 else env


def autocorrelation(env: Floats) -> Floats:
    n = len(env)
    spec = np.fft.rfft(env - env.mean(), 2 * n)
    ac = np.fft.irfft(np.abs(spec) ** 2)[:n]
    return ac / ac[0] if ac[0] > 0 else ac


def _sample(ac: Floats, lags: Floats) -> Floats:
    return np.interp(lags, np.arange(len(ac)), ac, right=0.0)


def comb_score(ac: Floats, fps: float, bpm: Floats, beats: Floats) -> Floats:
    """Mean autocorrelation at multiples of the beat period, for each candidate BPM."""
    lag = 60.0 * fps / bpm
    return _sample(ac, np.outer(lag, beats)).mean(axis=1)


def estimate_bpm(env: Floats, fps: float) -> tuple[float, float, float]:
    """(bpm, confidence 0-1, raw unfolded estimate)."""
    ac = autocorrelation(env)
    grid = np.arange(50.0, 250.0, 0.25)
    score = comb_score(ac, fps, grid, np.array([1.0, 2.0, 3.0, 4.0]))
    raw = float(grid[int(np.argmax(score))])

    def octave_score(b: float) -> float:
        s = float(comb_score(ac, fps, np.array([b]), np.array([1.0, 2.0, 3.0, 4.0]))[0])
        prior = 1.0 if 100 <= b <= 150 else (0.9 if b > 150 else 0.8)
        return s * prior

    candidates = [b for b in (raw / 4, raw / 2, raw, raw * 2, raw * 4) if BPM_MIN <= b <= BPM_MAX]
    if not candidates:
        candidates = [min(max(raw, BPM_MIN), BPM_MAX)]
    coarse = max(candidates, key=octave_score)

    fine = np.arange(coarse - 1.5, coarse + 1.5, 0.01)
    long_score = comb_score(ac, fps, fine, np.arange(1.0, 33.0))
    bpm = float(fine[int(np.argmax(long_score))])
    if abs(bpm - round(bpm)) <= SNAP_TOLERANCE:
        bpm = float(round(bpm))
    best = float(score.max())
    median = float(np.median(score))
    confidence = float(np.clip((best - median) / max(1e-9, 1.0 - median), 0.0, 1.0))
    return round(bpm, 2), round(confidence, 3), raw


def fold_ratio(a: float, b: float) -> float:
    """a/b folded into [0.75, 1.5) by factors of two (120 vs 60 -> 1.0)."""
    r = a / b
    while r >= 1.5:
        r /= 2
    while r < 0.75:
        r *= 2
    return r


# ---------------------------------------------------------------------- key


def chroma(x: Signal, rate: int) -> Floats:
    mag = magnitude(x, CHROMA_FFT, CHROMA_HOP)
    freqs = np.fft.rfftfreq(CHROMA_FFT, 1.0 / rate)
    band = (freqs >= 55.0) & (freqs <= 2000.0)
    f = freqs[band]
    midi = 69.0 + 12.0 * np.log2(f / 440.0)
    nearest = np.round(midi)
    # Weight bins near the semitone centre; ignore those in between two notes.
    weight = np.clip(1.0 - 2.0 * np.abs(midi - nearest), 0.0, 1.0)
    classes = (nearest.astype(int)) % 12
    mapping = np.zeros((len(f), 12))
    mapping[np.arange(len(f)), classes] = weight
    per_frame = np.sqrt(mag[:, band]) @ mapping  # sqrt: tame very loud bass notes
    norms = np.linalg.norm(per_frame, axis=1, keepdims=True)
    per_frame = per_frame / np.where(norms > 0, norms, 1.0)
    result: Floats = per_frame.mean(axis=0)
    return result


def estimate_key(chroma_vec: Floats) -> tuple[int, bool, float, list[tuple[str, float]]]:
    """(tonic pitch class, minor?, confidence, top 3 candidates)."""
    if not np.any(chroma_vec > 0):
        raise AnalyzerError("no tonal content found for key detection")
    scores: list[tuple[float, int, bool]] = []
    for minor, profile in ((False, MAJOR_PROFILE), (True, MINOR_PROFILE)):
        for tonic in range(12):
            r = float(np.corrcoef(chroma_vec, np.roll(profile, tonic))[0, 1])
            scores.append((r, tonic, minor))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    confidence = float(np.clip(best[0] - second[0], 0.0, 1.0) * 5)  # ~0.2 gap = sure
    top = [(keys.camelot(t, m), round(r, 3)) for r, t, m in scores[:3]]
    return best[1], best[2], round(min(confidence, 1.0), 3), top


# ---------------------------------------------------------------------- analyzer


def signal_11k(ctx: AnalysisContext) -> Signal:
    """Mono signal at 11.025 kHz, shared by tempo/key and fingerprinting."""
    audio = ctx.audio()

    def make() -> Signal:
        return resample(audio.samples, audio.sample_rate, RATE)

    result: Signal = ctx.cached("audio_11k", make)
    return result


class TempoKey(Analyzer):
    name = "tempo_key"
    version = 1
    cost = "expensive"
    requires_audio = True
    depends_on = ("fileinfo",)
    columns = ("bpm", "bpm_confidence", "key", "key_camelot", "key_confidence", "energy")

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        seconds = float(ctx.options.get("analyze_seconds", 90))
        x = excerpt(signal_11k(ctx), RATE, seconds)
        if len(x) < RATE * 5:
            raise AnalyzerError("too short for tempo/key analysis (under 5 s)")
        mag = magnitude(x, ONSET_FFT, ONSET_HOP)
        fps = RATE / ONSET_HOP
        # Brightness first: spectral_flux() below overwrites `mag` to save memory.
        freqs = np.fft.rfftfreq(ONSET_FFT, 1.0 / RATE).astype(np.float32)
        power = np.square(mag)
        total = power.sum(axis=1)
        weighted = power @ freqs
        del power
        centroid = (
            float(np.median(weighted[total > 0] / total[total > 0])) if np.any(total > 0) else 0.0
        )
        flux_raw = spectral_flux(mag)
        del mag
        env = onset_envelope(flux_raw, fps)
        bpm, bpm_conf, raw = estimate_bpm(env, fps)
        tonic, minor, key_conf, top = estimate_key(chroma(x, RATE))
        code = keys.camelot(tonic, minor)

        rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))

        extra: dict[str, object] = {
            "bpm_raw": raw,
            "key_candidates": top,
            "open_key": keys.open_key(code),
            "energy_raw": {
                "rms_db": round(20 * np.log10(max(rms, 1e-9)), 2),
                "onset_density": round(float(flux_raw.mean()), 3),
                "brightness_hz": round(centroid, 1),
            },
        }
        tag_bpm = ctx.track.fields.get("tag_bpm")
        if tag_bpm:
            ratio = fold_ratio(bpm, float(tag_bpm))
            extra["tag_bpm_agrees"] = abs(ratio - 1.0) <= TAG_BPM_TOLERANCE
        tag_key = keys.parse_key(ctx.track.fields.get("tag_key"))
        if tag_key:
            extra["tag_key_camelot"] = tag_key
            extra["tag_key_agrees"] = tag_key == code

        return AnalyzerResult(
            fields={
                "bpm": bpm,
                "bpm_confidence": bpm_conf,
                "key": keys.key_name(tonic, minor),
                "key_camelot": code,
                "key_confidence": key_conf,
                "energy": None,  # set by the library-wide post-pass
            },
            extra=extra,
        )


registry.register(TempoKey())
