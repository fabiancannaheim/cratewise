"""club: faults that only show on a big system (M20, D-055).

- dropouts: the sound is cut to digital silence and comes back, loud on both sides. A
  fade-out or a break that dies away isn't one.
- silence: a stretch of 3 seconds or more inside the track, or 5 at its start.
- mono_loss_db: how much bass (below 150 Hz) is lost when left and right are added up, as
  many club systems do. Measured by ffmpeg during the shared decode.

Everything goes into `extra`; core/issues.py turns it into sentences.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import Signal
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry

DIGITAL_ZERO = 10 ** (-90 / 20)
LOUD = 10 ** (-40 / 20)
GAP_MIN_S, GAP_MAX_S = 0.03, 3.0
EDGE_S = 0.005  # must be loud right before and after the gap
SILENT = 10 ** (-60 / 20)
SILENCE_S, LEAD_S = 3.0, 5.0
BASS_HEARD_DB = -45.0  # with less bass than this, losing it doesn't matter
MAX_LISTED = 50


def _runs(mask: NDArray[np.bool_]) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    edges = np.flatnonzero(np.diff(np.concatenate(([False], mask, [False])).astype(np.int8)))
    return edges[::2], edges[1::2]


def dropouts(x: Signal, rate: int) -> list[list[float]]:
    """[start in seconds, length in milliseconds] of every hole in the music."""
    starts, ends = _runs(np.abs(x) < DIGITAL_ZERO)
    long = (ends - starts >= GAP_MIN_S * rate) & (ends - starts < GAP_MAX_S * rate)
    edge = int(EDGE_S * rate)
    out = []
    for a, b in zip(starts[long], ends[long], strict=True):
        before, after = x[max(0, a - edge) : a], x[b : b + edge]
        if before.size and after.size and min(np.abs(before).max(), np.abs(after).max()) > LOUD:
            out.append([round(float(a) / rate, 2), round(float(b - a) / rate * 1000)])
    return out


def silences(x: Signal, rate: int) -> tuple[float, list[list[float]]]:
    """Seconds of silence at the start, and [start, seconds] of long ones inside."""
    step = rate // 100
    n = len(x) // step
    level = np.sqrt(np.square(x[: n * step].reshape(n, step)).mean(axis=1)) if n else np.empty(0)
    starts, ends = _runs(level < SILENT)
    lead = 0.0
    inside = []
    for a, b in zip(starts, ends, strict=True):
        if b == n:
            continue  # how a track ends doesn't matter
        if a == 0:
            lead = float(b) / 100
        elif b - a >= SILENCE_S * 100:
            inside.append([round(float(a) / 100, 1), round(float(b - a) / 100, 1)])
    return round(lead, 1), inside


class Club(Analyzer):
    name = "club"
    version = 1
    cost = "expensive"
    requires_audio = True
    on_request = True
    depends_on = ("fileinfo",)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio = ctx.audio()
        result = AnalyzerResult()
        holes = dropouts(audio.samples, audio.sample_rate)
        lead, inside = silences(audio.samples, audio.sample_rate)
        result.extra = {"dropouts": len(holes), "holes": holes[:MAX_LISTED], "silences": inside}
        if lead >= LEAD_S:
            result.extra["lead_s"] = lead
        if audio.bass_db is not None and audio.bass_mono_db is not None:
            heard = audio.bass_db > BASS_HEARD_DB
            loss = max(0.0, audio.bass_db - audio.bass_mono_db) if heard else 0.0
            result.extra["mono_loss_db"] = round(loss, 1)
        if audio.capped:
            result.extra["measured_seconds"] = round(audio.seconds, 1)
        return result


registry.register(Club())
