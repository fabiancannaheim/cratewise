"""How a song is built, bar by bar (S2): its parts, and when bass, mids and highs play.

Works for any audio file, so also for a bounce that isn't in the library. Only read."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from cratewise.core import kick, parts
from cratewise.core.audio import DecodedAudio, decode
from cratewise.core.keep import kept
from cratewise.core.usb import grid
from cratewise.paths import long_path

VERSION = 3
KEPT = 400


def tempo(audio: DecodedAudio) -> float:
    """As the analysis finds it, for files it has never seen. 0 if they are too short."""
    from cratewise.analyzers import tempo_key as tk
    from cratewise.core.audio import excerpt, resample

    part = excerpt(audio.samples, audio.sample_rate, 90)
    x = resample(np.ascontiguousarray(part), audio.sample_rate, tk.RATE)
    if len(x) < tk.RATE * 5:
        return 0.0
    fps = tk.RATE / tk.ONSET_HOP
    flux = tk.spectral_flux(tk.magnitude(x, tk.ONSET_FFT, tk.ONSET_HOP))
    return tk.estimate_bpm(tk.onset_envelope(flux, fps), fps)[0]


def of_audio(audio: DecodedAudio, bpm: float | None) -> dict[str, Any]:
    """`bars`: for each bar the strength of bass, mids and highs, 0 to 9, against the song's own
    loud bars. Without a sure beat there are none."""
    x, rate = audio.samples, audio.sample_rate
    found = grid.find(x, rate, bpm or tempo(audio))
    out: dict[str, Any] = {
        "bpm": None, "bars": [], "parts": [], "seconds": round(audio.seconds, 1),
        "capped": audio.capped, "kick": None,
    }  # fmt: skip
    if found is None or found.confidence < parts.SURE:
        return out
    beats = [(round(b.time_s * 1000), b.beat_in_bar) for b in found.beats(audio.seconds)]
    song, strength = parts.with_bars(x, rate, beats)
    k = kick.measure(x, rate, [b / 1000 for b, _ in beats])
    return {
        **out, "bpm": round(found.bpm, 2), "bars": strength, "parts": song,
        "kick": k and {"hz": k.hz, "ms": k.ms, "note": kick.note(k.hz)},
    }  # fmt: skip


def of_file(path: Path, bpm: float | None, keep: Path) -> dict[str, Any]:
    key = f"arrangement{VERSION}|{round((bpm or 0) * 100)}"
    return kept(keep, path, key, KEPT, lambda: of_audio(decode(long_path(path)), bpm))
