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
Tonal chroma (energy per pitch class, 50 Hz-2.5 kHz, drums filtered out), averaged over
the excerpt and correlated
with major/minor key profiles in all 24 keys. Confidence = gap between best and
second-best key.

Energy
Raw ingredients only (loudness, onset density, brightness); the 0-1 `energy` value is
computed afterwards relative to the whole library (core/energy.py).
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import keys
from cratewise.core.audio import Signal, excerpt, resample
from cratewise.core.lazy import load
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
CHROMA_LO_HZ, CHROMA_HI_HZ = 50.0, 2500.0
HARMONIC_FILTER = 21  # frames / bins of the harmonic-vs-percussive median filters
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
    load("scipy.fft")
    from scipy import fft as sfft  # slow to load; more than twice as fast as numpy's

    chunk = max(16, (1 << 20) // n_fft)  # ~1M samples per step
    for i in range(0, count, chunk):
        out[i : i + chunk] = np.abs(sfft.rfft(view[i : i + chunk] * window, axis=1, workers=1))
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
    load("scipy.ndimage")
    from scipy.ndimage import uniform_filter1d  # slow to load, only needed for analysis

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


TERNARY_WEIGHT = 0.9  # 3:2 candidates must be clearly stronger to win


def estimate_bpm(env: Floats, fps: float) -> tuple[float, float, float]:
    """(bpm, confidence 0-1, raw unfolded estimate)."""
    ac = autocorrelation(env)
    grid = np.arange(50.0, 250.0, 0.25)
    score = comb_score(ac, fps, grid, np.array([1.0, 2.0, 3.0, 4.0]))
    raw = float(grid[int(np.argmax(score))])

    def candidate_score(cand: tuple[float, float]) -> float:
        b, weight = cand
        s = float(comb_score(ac, fps, np.array([b]), np.array([1.0, 2.0, 3.0, 4.0]))[0])
        prior = 1.0 if 100 <= b <= 150 else (0.9 if b > 150 else 0.8)
        return s * prior * weight

    # Half/double tempo, plus 3:2 relatives: triplet grooves can make e.g. 80.67 look
    # stronger than the real 121 (D-018).
    candidates = [(raw * f, 1.0) for f in (0.25, 0.5, 1.0, 2.0, 4.0)] + [
        (raw * f, TERNARY_WEIGHT) for f in (1 / 3, 2 / 3, 0.75, 4 / 3, 1.5, 3.0)
    ]
    candidates = [c for c in candidates if BPM_MIN <= c[0] <= BPM_MAX]
    if not candidates:
        candidates = [(min(max(raw, BPM_MIN), BPM_MAX), 1.0)]
    coarse = max(candidates, key=candidate_score)[0]

    fine = np.arange(coarse - 1.5, coarse + 1.5, 0.01)
    long_score = comb_score(ac, fps, fine, np.arange(1.0, 33.0))
    bpm = float(fine[int(np.argmax(long_score))])
    if abs(bpm - round(bpm)) <= SNAP_TOLERANCE:
        bpm = float(round(bpm))
    best = float(score.max())
    median = float(np.median(score))
    confidence = float(np.clip((best - median) / max(1e-9, 1.0 - median), 0.0, 1.0))
    return round(bpm, 2), round(confidence, 3), raw


FAST = 150.0
# How much the kick repeats from beat to beat. Of 54 real songs, those shown at 150 and more had
# 0.41 at most, house and techno 0.48 and more (one 0.34).
EVERY_BEAT = 0.45
_FAST_GENRE = re.compile(
    r"drum\s*(?:&|and|'?n'?|\+)\s*bass|\bd\s*[&n]\s*b\b|jungle|hard\s*(?:core|style|\s?techno)"
    r"|gabber|breakcore|frenchcore|speedcore|footwork|juke|schranz|psy",
    re.IGNORECASE,
)


def slower(bpm: float, kick: Floats, fps: float, genre: str | None, tag: float | None) -> bool:
    """Is a tempo of 150 or more really one of half of that (D-134)? Hip-hop at 88 has hi-hats twice
    a beat and looks like 176. A straight song at 176 has a kick on every beat; drum and bass
    hasn't, so there the names in the file have to say it."""
    if bpm < FAST or bpm / 2 < BPM_MIN:
        return False
    if tag and abs(tag / bpm - 1) <= TAG_BPM_TOLERANCE:
        return False
    if tag and abs(2 * tag / bpm - 1) <= TAG_BPM_TOLERANCE:
        return True
    if genre and _FAST_GENRE.search(genre):
        return False
    ac = autocorrelation(kick)
    return bool(_sample(ac, np.array([1.0, 3.0]) * 60 * fps / bpm).mean() < EVERY_BEAT)


def kick_curve(mag: NDArray[np.float32]) -> Floats:
    """Where the low end hits, 30 to 150 Hz, a little smoothed."""
    low = np.sqrt((mag[:, 3:14].astype(np.float64) ** 2).sum(axis=1))
    return np.convolve(np.maximum(np.diff(low), 0), np.ones(5) / 5, "same")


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
    """Average pitch-class profile from the tonal part of the signal (D-018).

    Drums are removed by comparing two median-smoothed spectrograms: smoothing along time
    keeps sustained tones, smoothing along frequency keeps broadband hits. Only bins that
    are local spectral peaks count, so the noise between notes doesn't blur the profile.
    """
    mag = magnitude(x, CHROMA_FFT, CHROMA_HOP)
    freqs = np.fft.rfftfreq(CHROMA_FFT, 1.0 / rate)
    band = (freqs >= CHROMA_LO_HZ) & (freqs <= CHROMA_HI_HZ)
    spec = np.ascontiguousarray(mag[:, band])
    del mag
    load("scipy.ndimage")
    from scipy.ndimage import median_filter

    tonal = median_filter(spec, size=(HARMONIC_FILTER, 1)) >= median_filter(
        spec, size=(1, HARMONIC_FILTER)
    )
    peaks = np.zeros_like(tonal)
    peaks[:, 1:-1] = (spec[:, 1:-1] > spec[:, :-2]) & (spec[:, 1:-1] > spec[:, 2:])
    spec = np.where(tonal & peaks, np.sqrt(spec), 0.0).astype(np.float32)  # sqrt: tame bass
    del tonal, peaks
    midi = 69.0 + 12.0 * np.log2(freqs[band] / 440.0)
    nearest = np.round(midi)
    # Weight bins near the semitone centre; ignore those in between two notes.
    weight = np.clip(1.0 - 2.0 * np.abs(midi - nearest), 0.0, 1.0).astype(np.float32)
    mapping = np.zeros((len(midi), 12), dtype=np.float32)
    mapping[np.arange(len(midi)), nearest.astype(int) % 12] = weight
    result: Floats = (spec @ mapping).mean(axis=0).astype(np.float64)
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


def excerpt_11k(ctx: AnalysisContext, seconds: float) -> Signal:
    """A centred excerpt at 11.025 kHz (only the excerpt is resampled: much faster)."""
    audio = ctx.audio()
    part = excerpt(audio.samples, audio.sample_rate, seconds)
    return resample(np.ascontiguousarray(part), audio.sample_rate, RATE)


class TempoKey(Analyzer):
    name = "tempo_key"
    version = 5  # 5: slow songs aren't doubled any more (D-134); see migration 0048
    cost = "expensive"
    requires_audio = True
    depends_on = ("fileinfo",)
    columns = ("bpm", "bpm_confidence", "key", "key_camelot", "key_confidence", "energy")

    @staticmethod
    def _tag(ctx: AnalysisContext, key: str) -> Any:
        read = ctx.results.get("tags")  # read in the same run, or before
        return read.fields.get(key) if read else ctx.track.fields.get(key)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        seconds = float(ctx.options.get("analyze_seconds", 90))
        x = excerpt_11k(ctx, seconds)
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
        kick = kick_curve(mag)
        flux_raw = spectral_flux(mag)
        del mag
        env = onset_envelope(flux_raw, fps)
        bpm, bpm_conf, raw = estimate_bpm(env, fps)
        tag_bpm, genre = (self._tag(ctx, k) for k in ("tag_bpm", "genre_tag"))
        if slower(bpm, kick, fps, genre, float(tag_bpm) if tag_bpm else None):
            bpm = round(bpm / 2, 2)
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
