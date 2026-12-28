"""moments: what every 8 seconds of a song sound like (S5, core/moments.py). Needs the optional
sound models, so the analyze job adds it like `sound`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from cratewise.analyzers.sound import OPTION
from cratewise.core import moments, sound
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerError, AnalyzerResult


@lru_cache(maxsize=1)
def _model(folder: Path) -> Any:
    return sound.session(folder / sound.EFFNET)


class Moments(Analyzer):
    name = "moments"
    version = moments.VERSION
    cost = "expensive"
    requires_audio = True
    on_request = True
    blobs = ("moments",)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio = ctx.audio()
        model = _model(Path(str(ctx.options[OPTION])))
        pieces = moments.listen(model, audio.samples, audio.sample_rate)
        if len(pieces) == 0:
            raise AnalyzerError(f"too short (under {moments.PIECE_S:.0f} s)")
        return AnalyzerResult(blobs={"moments": moments.pack(pieces)})
