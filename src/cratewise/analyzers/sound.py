"""sound: mood, voice, styles and the "sounds like" embedding from the optional sound models
(core/sound.py). Only runs when the user has downloaded them, so it isn't in the registry:
the analyze job adds it (core/jobs.py).

Blob 'sound': b"CWS1", then float16 values: embedding (1280), styles (400), themes (56).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cratewise.core import sound
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerError, AnalyzerResult

MAGIC = b"CWS1"
SIZES = (1280, 400, 56)
OPTION = "sound_models"  # analysis option: the folder with the models
TOP = 5
MIN_STYLE = 0.1


@dataclass(frozen=True)
class Heard:
    embedding: NDArray[np.float32]
    styles: NDArray[np.float32]
    themes: NDArray[np.float32]


def pack(s: sound.Sound) -> bytes:
    values = np.concatenate([s.embedding, s.styles, s.themes])
    return MAGIC + values.astype("<f2").tobytes()


def unpack(blob: bytes) -> Heard | None:
    if len(blob) != len(MAGIC) + 2 * sum(SIZES) or not blob.startswith(MAGIC):
        return None
    values = np.frombuffer(blob, "<f2", offset=len(MAGIC)).astype(np.float32)
    a, b, c = np.split(values, np.cumsum(SIZES)[:-1])
    return Heard(a, b, c)


def embedding_bytes(blob: bytes) -> bytes | None:
    """The part with the embedding, as stored ("<f2"): for reading a whole library at once."""
    if len(blob) != len(MAGIC) + 2 * sum(SIZES) or not blob.startswith(MAGIC):
        return None
    return blob[len(MAGIC) : len(MAGIC) + 2 * SIZES[0]]


@lru_cache(maxsize=4)
def _classes(folder: Path, model: str) -> list[str]:
    info = json.loads((folder / model).with_suffix(".json").read_text(encoding="utf-8"))
    return [str(c) for c in info["classes"]]


def _top(names: list[str], values: NDArray[np.float32], least: float) -> list[list[object]]:
    order = np.argsort(values)[::-1][:TOP]
    # "Electronic---Tech House": the style is the last part.
    return [
        [names[i].split("---")[-1], round(float(values[i]), 3)] for i in order if values[i] >= least
    ]


class SoundAnalyzer(Analyzer):
    name = "sound"
    version = 1
    cost = "expensive"
    requires_audio = True
    # The place on the sound map isn't set here, so a new run clears it (core/sound_map.py).
    columns = (*sound.COLUMNS, "sound_x", "sound_y")
    blobs = ("sound",)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        folder = Path(str(ctx.options[OPTION]))
        audio = ctx.audio()
        heard = sound.listen(sound.load_models(folder), audio.samples, audio.sample_rate)
        if heard is None:
            raise AnalyzerError(f"too short for the sound models (under {sound.MIN_SECONDS:.0f} s)")
        return AnalyzerResult(
            fields=dict(heard.values),
            blobs={"sound": pack(heard)},
            extra={
                "styles": _top(_classes(folder, sound.EFFNET), heard.styles, MIN_STYLE),
                "themes": _top(_classes(folder, sound.MOODTHEME), heard.themes, 0.05),
            },
        )
