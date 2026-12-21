"""Opening audio files with mutagen, shared by the cheap analyzers."""

from __future__ import annotations

from typing import Any

import mutagen

from cratewise.core.plugins import AnalysisContext, AnalyzerError


def open_audio(ctx: AnalysisContext) -> Any:
    """The parsed mutagen file, read once per track per job."""
    return ctx.cached("mutagen", lambda: _open(ctx))


def _open(ctx: AnalysisContext) -> Any:
    if ctx.track.size_bytes == 0:
        raise AnalyzerError("file is empty (0 bytes)")
    try:
        f = mutagen.File(ctx.path)
    except mutagen.MutagenError as e:
        raise AnalyzerError(f"not a readable audio file ({e})") from e
    except OSError as e:
        raise AnalyzerError(f"can't open file: {e.strerror or e}") from e
    # Careful: a mutagen file without tags is "falsy", so compare with None.
    if f is None:
        raise AnalyzerError("not a recognized audio format")
    if getattr(f, "info", None) is None:
        raise AnalyzerError("no audio stream information found")
    return f
