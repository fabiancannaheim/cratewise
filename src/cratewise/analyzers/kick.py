"""kick: the tone and length of a song's kick (S5, D-097). Runs along with the parts."""

from __future__ import annotations

from cratewise.analyzers.song_parts import beat_grid
from cratewise.core import kick, parts
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry


class KickAnalyzer(Analyzer):
    name = "kick"
    version = kick.VERSION
    cost = "expensive"
    requires_audio = True
    on_request = True
    depends_on = ("tempo_key",)
    rerun_with_deps = True
    columns = ("kick_hz", "kick_ms")

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio, found = ctx.audio(), beat_grid(ctx)
        if found is None or found.confidence < parts.SURE:
            return AnalyzerResult(fields={"kick_hz": None, "kick_ms": None})
        beats = [b.time_s for b in found.beats(audio.seconds)]
        k = kick.measure(audio.samples, audio.sample_rate, beats)
        return AnalyzerResult(
            fields={"kick_hz": k.hz if k else None, "kick_ms": k.ms if k else None}
        )


registry.register(KickAnalyzer())
