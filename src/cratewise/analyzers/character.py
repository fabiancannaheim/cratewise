"""character: groove, bass, sound and course of a song in numbers (D-098). Runs along with the
parts. The numbers are kept in `extra`; `core/traits.py` compares them with the library."""

from __future__ import annotations

from cratewise.analyzers.song_parts import beat_grid
from cratewise.core import character, parts
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry


class CharacterAnalyzer(Analyzer):
    name = "character"
    version = character.VERSION
    cost = "expensive"
    requires_audio = True
    on_request = True
    depends_on = ("tempo_key",)
    rerun_with_deps = True
    columns = ("tuning",)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio, found = ctx.audio(), beat_grid(ctx)
        sure = found is not None and found.confidence >= parts.SURE
        beats = [b.time_s for b in found.beats(audio.seconds)] if found and sure else []
        numbers = character.measure(audio.samples, audio.sample_rate, beats)
        width = character.width(ctx.path)
        if width is not None:
            numbers["width"] = width
        return AnalyzerResult(
            fields={"tuning": numbers.pop("tuning", None)},
            extra={k: round(v, 4) for k, v in numbers.items()},
        )


registry.register(CharacterAnalyzer())
