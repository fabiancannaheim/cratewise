"""quality: effective bandwidth ("cutoff") and a verdict.

MP3/AAC encoders remove the highest frequencies with a steep low-pass filter (128 kbps
MP3 ~16 kHz, 320 kbps ~20 kHz). A "lossless" file made from an MP3 keeps that hole, so
a sharp "cliff" in the spectrum well below 20 kHz in a WAV/FLAC/AIFF is the giveaway.

Method: average power spectrum of 5 x 10 s excerpts in 100 Hz bands. Real encoders roll
off over ~1 kHz, then leave a flat floor. So, scanning down from the top, a cliff is found
where everything above is flat (within FLAT_DB of its median) and the music 0.5-1.5 kHz
below sits at least CLIFF_DB above that floor; the cutoff is where the level crosses
halfway. Music that just gets quieter towards the top keeps falling, so it isn't flat and
isn't flagged; dark or quiet material gives `unknown` instead of a false alarm.
Tuned on 410 files of the user's test copy (D-018).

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
CLIFF_DB = 20.0  # music must be this far above the floor
FLAT_DB = 4.0  # the floor above the cutoff may vary this much
MIN_FLOOR_HZ = 500  # need at least this much flat floor above a cutoff
NEAR_SILENCE_DB = 60.0  # this far below the 2-8 kHz level counts as silence (flat)
SEARCH_FROM_HZ, SEARCH_TO_HZ = 8000, 21800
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
    """Encoder low-pass frequency, or None if the spectrum just fades out."""
    ref_sel = (centres >= 2000) & (centres < 8000)
    if not np.any(ref_sel):
        return None
    lv = np.maximum(level, float(level[ref_sel].mean()) - NEAR_SILENCE_DB)
    for f in range(SEARCH_TO_HZ - MIN_FLOOR_HZ, SEARCH_FROM_HZ - 1, -BAND_HZ):
        rest = lv[centres > f]
        floor = float(np.median(rest))
        if float(rest.max()) - floor > FLAT_DB:
            continue
        content = lv[(centres >= f - 1500) & (centres < f - 500)]
        if not content.size or float(content.mean()) - floor < CLIFF_DB:
            continue
        loud = np.flatnonzero((centres < f) & (lv >= floor + CLIFF_DB / 2))
        return int(centres[loud[-1]] + BAND_HZ / 2) if loud.size else f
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
    version = 2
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
