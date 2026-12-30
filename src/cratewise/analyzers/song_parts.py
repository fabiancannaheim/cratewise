"""parts: intro, groove, break, build-up, drop and outro of a song (S1, D-082).

The beat grid is the one set by hand, else Cratewise's own (`usb.grid`), the parts come from
`core/parts.py`. Without a sure grid there are none. `extra.parts` has them with their times, the
columns count bars.
"""

from __future__ import annotations

from cratewise.core import grids, parts
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry
from cratewise.core.usb import grid


def beat_grid(ctx: AnalysisContext) -> grid.Grid | grids.HandGrid | None:
    """Found once per song: `kick` needs it too."""

    if by_hand := ctx.track.fields.get("beat_grid"):
        return grids.HandGrid(by_hand)

    def find() -> grid.Grid | None:
        tempo = ctx.results.get("tempo_key")
        bpm = tempo.fields.get("bpm") if tempo else ctx.track.fields.get("bpm")
        audio = ctx.audio()
        return grid.find(audio.samples, audio.sample_rate, float(bpm or 0))

    found: grid.Grid | None = ctx.cached("beat_grid", find)
    return found


class SongParts(Analyzer):
    name = "parts"
    version = parts.VERSION
    cost = "expensive"
    requires_audio = True
    on_request = True
    depends_on = ("tempo_key",)
    rerun_with_deps = True  # another tempo is another grid
    columns = ("intro_bars", "bass_in_bars", "breaks", "outro_bars")

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        audio, found = ctx.audio(), beat_grid(ctx)
        if found is None or found.confidence < parts.SURE:
            return AnalyzerResult(extra={"no_beat": True})
        beats = [(round(b.time_s * 1000), b.beat_in_bar) for b in found.beats(audio.seconds)]
        song = parts.of_song(audio.samples, audio.sample_rate, beats)
        return AnalyzerResult(
            fields=parts.summary(song, whole=not audio.capped), extra={"parts": song}
        )


registry.register(SongParts())
