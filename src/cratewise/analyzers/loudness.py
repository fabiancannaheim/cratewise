"""loudness: integrated loudness (LUFS), true peak (dBTP), clipping.

LUFS and true peak come from ffmpeg's EBU R128 meter during the shared decode.
Clipping ratio: share of samples at full scale (|x| >= 0.999) that are part of a run of
at least 3 such samples in a row (single full-scale samples are normal in loud masters).
Measured on the mono mix, so clipping in only one channel is underestimated.
"""

from __future__ import annotations

import numpy as np

from cratewise.core.audio import Signal
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry

CLIP_LEVEL = 0.999
CLIP_RUN = 3


def clipping_ratio(x: Signal) -> float:
    if len(x) == 0:
        return 0.0
    hot = np.abs(x) >= CLIP_LEVEL
    if not hot.any():
        return 0.0
    # Run lengths of consecutive "hot" samples.
    padded = np.concatenate(([False], hot, [False])).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded))
    starts, ends = edges[::2], edges[1::2]
    lengths = ends - starts
    clipped = int(lengths[lengths >= CLIP_RUN].sum())
    return clipped / len(x)


class Loudness(Analyzer):
    name = "loudness"
    version = 1
    cost = "expensive"
    requires_audio = True
    depends_on = ("fileinfo",)
    columns = ("lufs", "true_peak_db", "clipping_ratio")

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio = ctx.audio()
        result = AnalyzerResult(
            fields={
                "lufs": audio.lufs,
                "true_peak_db": audio.true_peak_db,
                "clipping_ratio": round(clipping_ratio(audio.samples), 6),
            },
            warnings=list(audio.warnings),
        )
        if audio.capped:
            result.extra["measured_seconds"] = round(audio.seconds, 1)
        return result


registry.register(Loudness())
