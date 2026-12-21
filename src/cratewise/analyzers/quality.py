"""quality: effective bandwidth ("cutoff") and a verdict.

MP3/AAC encoders remove the highest frequencies with a steep low-pass filter (128 kbps
MP3 ~16 kHz, 320 kbps ~20 kHz). A "lossless" file made from an MP3 keeps that hole, so
a sharp "cliff" in the spectrum well below 20 kHz in a WAV/FLAC/AIFF is the giveaway.

Method: average power spectrum of 5 x 10 s excerpts in 100 Hz bands. A cliff at f means
the level drops by >= CLIFF_DB between [f-500, f-100] and [f+100, f+500] and stays down
above. Highest such f wins. Music that just gets quieter towards the top (no cliff) is
not flagged; dark or quiet material gives `unknown` instead of a false alarm.

Verdicts (docs/ANALYSIS.md): lossless with cliff <= 19.5 kHz -> fake_lossless;
19.5-20.5 kHz -> suspicious; lossy below 256 kbps (or cliff < 17 kHz) -> low_bitrate.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import Signal, excerpts
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry

N_FFT, HOP = 4096, 2048
BAND_HZ = 100
CLIFF_DB = 25.0
STAYS_DOWN_DB = 8.0  # above the cliff, nothing may come back up by more than this
SEARCH_FROM_HZ, SEARCH_TO_HZ = 11000, 21800
FAKE_MAX_HZ, SUSPICIOUS_MAX_HZ = 19500, 20500
LOSSY_MIN_KBPS, LOSSY_MIN_CUTOFF_HZ = 256, 17000
VBR_OK_KBPS, VBR_OK_CUTOFF_HZ = 200, 18500
SILENT_DB = -90.0
TRUNCATED_RATIO = 0.9

Floats = NDArray[np.float64]


def band_spectrum(x: Signal, rate: int) -> tuple[Floats, Floats]:
    """(band centre frequencies, level in dB) averaged over a few excerpts."""
    window = np.hanning(N_FFT)
    acc = np.zeros(N_FFT // 2 + 1)
    count = 0
    for part in excerpts(x, rate, 5, 10.0):
        if len(part) < N_FFT:
            continue
        n = 1 + (len(part) - N_FFT) // HOP
        idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
        spec = np.abs(np.fft.rfft(part[idx] * window, axis=1)) ** 2
        acc += spec.sum(axis=0)
        count += n
    if count == 0:
        return np.array([]), np.array([])
    power = acc / count
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / rate)
    edges = np.arange(0, rate / 2 + BAND_HZ, BAND_HZ)
    which = np.digitize(freqs, edges) - 1
    bands = np.bincount(which, weights=power, minlength=len(edges))[: len(edges) - 1]
    sizes = np.bincount(which, minlength=len(edges))[: len(edges) - 1]
    level = 10 * np.log10(bands / np.maximum(sizes, 1) + 1e-20)
    centres = edges[:-1] + BAND_HZ / 2
    return centres, level


def find_cliff(centres: Floats, level: Floats) -> int | None:
    """Highest frequency with a steep, lasting drop; None if the spectrum just fades."""

    def mean_db(lo: float, hi: float) -> float:
        sel = (centres >= lo) & (centres < hi)
        return float(np.mean(level[sel])) if np.any(sel) else SILENT_DB

    top = float(centres[-1])
    for f in range(SEARCH_TO_HZ, SEARCH_FROM_HZ - 1, -BAND_HZ):
        below = mean_db(f - 500, f - 100)
        above = mean_db(f + 100, min(f + 500, top))
        if below - above < CLIFF_DB:
            continue
        rest = level[centres > f + 100]
        if rest.size and float(rest.max()) > above + STAYS_DOWN_DB:
            continue
        return int(f)
    return None


def verdict(lossless: int | None, kbps: int | None, mode: str | None, cliff: int | None) -> str:
    if lossless == 1:
        if cliff is None or cliff > SUSPICIOUS_MAX_HZ:
            return "ok"
        return "fake_lossless" if cliff <= FAKE_MAX_HZ else "suspicious"
    if lossless == 0:
        if mode == "VBR" and kbps and kbps >= VBR_OK_KBPS and (cliff or 22050) >= VBR_OK_CUTOFF_HZ:
            return "ok"
        if (kbps and kbps < LOSSY_MIN_KBPS) or (cliff is not None and cliff < LOSSY_MIN_CUTOFF_HZ):
            return "low_bitrate"
        return "ok"
    return "unknown"


class Quality(Analyzer):
    name = "quality"
    version = 1
    cost = "expensive"
    requires_audio = True
    depends_on = ("fileinfo",)
    columns = ("cutoff_hz", "quality_verdict")

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio = ctx.audio()
        f = ctx.track.fields
        result = AnalyzerResult()
        duration = f.get("duration_s")
        if duration and not audio.capped and audio.seconds < duration * TRUNCATED_RATIO - 1:
            result.extra["truncated"] = True
            result.warnings.append(
                f"file seems cut off: only {audio.seconds:.0f} of {duration:.0f} s play"
            )

        centres, level = band_spectrum(audio.samples, audio.sample_rate)
        reference = (
            float(np.mean(level[(centres >= 2000) & (centres <= 10000)]))
            if level.size
            else SILENT_DB
        )
        source_rate = f.get("sample_rate") or audio.sample_rate
        if reference <= SILENT_DB or source_rate < 44100:
            result.extra["reason"] = "silent" if reference <= SILENT_DB else "low sample rate"
            result.fields = {"cutoff_hz": None, "quality_verdict": "unknown"}
            return result

        cliff = find_cliff(centres, level)
        if cliff is None:
            audible = centres[level > reference - 60]
            cutoff = int(audible.max()) if audible.size else None
        else:
            cutoff = cliff
        v = verdict(f.get("is_lossless"), f.get("bitrate_kbps"), f.get("bitrate_mode"), cliff)
        # Very low "cliffs" in lossless files are more likely dark music than an MP3 source.
        if v == "fake_lossless" and cliff is not None and cliff < 13000:
            v = "unknown"
            result.extra["reason"] = "very dark or band-limited audio"
        result.extra["sharp_cutoff"] = cliff is not None
        result.extra["reference_db"] = round(reference, 1)
        result.fields = {"cutoff_hz": cutoff, "quality_verdict": v}
        return result


registry.register(Quality())
