"""Sound models (M13, docs/PLAN_ENRICH.md section 8): what a track sounds like.

The models come from the Essentia project (Music Technology Group, UPF Barcelona). They are
for non-commercial use only, so they are never part of Cratewise: the user downloads them in
Settings after reading the licence (`core/sound_models.py`).

One pass per track over three excerpts of 30 s, about 1.2 s of work. The pieces don't overlap
(Essentia's do): 4x faster, and the results differ by less than a tenth of their spread.
- EffNet-Discogs hears ~1 s patches and gives 1280 numbers (the "embedding": tracks that
  sound alike have similar ones) and 400 Discogs styles;
- small heads turn the embedding into moods, danceability, voice;
- MusiCNN and a head trained on DEAM give arousal and valence (1-9).

The mel spectrogram is our own, with Essentia's published settings. It agrees with the
reference values in Essentia's own tests to 0.02 (scripts/check_sound_mel.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import Signal, excerpts, resample

RATE = 16_000
FFT = 512
HOP = 256
MELS = 96
FADE_HZ = (7000.0, 7750.0)
EXCERPTS = 3
EXCERPT_S = 30.0
MIN_SECONDS = 3.0

Floats32 = NDArray[np.float32]


@dataclass(frozen=True)
class Head:
    """A small yes / no model on the EffNet embedding; `yes` = index of the "yes" class."""

    column: str
    file: str
    yes: int


HEADS = (
    Head("mood_happy", "mood_happy-discogs-effnet-1.onnx", 0),
    Head("mood_sad", "mood_sad-discogs-effnet-1.onnx", 1),
    Head("mood_relaxed", "mood_relaxed-discogs-effnet-1.onnx", 1),
    Head("mood_aggressive", "mood_aggressive-discogs-effnet-1.onnx", 0),
    Head("mood_party", "mood_party-discogs-effnet-1.onnx", 1),
    Head("sound_electronic", "mood_electronic-discogs-effnet-1.onnx", 0),
    Head("sound_acoustic", "mood_acoustic-discogs-effnet-1.onnx", 0),
    Head("danceability", "danceability-discogs-effnet-1.onnx", 0),
    Head("voice", "voice_instrumental-discogs-effnet-1.onnx", 1),
)
EFFNET = "discogs-effnet-bsdynamic-1.onnx"
MOODTHEME = "mtg_jamendo_moodtheme-discogs-effnet-1.onnx"
MUSICNN = "msd-musicnn-1.onnx"
DEAM = "deam-msd-musicnn-2.onnx"
COLUMNS = (*(h.column for h in HEADS), "arousal", "valence")


def _to_mel(hz: NDArray[np.float64]) -> NDArray[np.float64]:
    """Slaney's mel scale: straight up to 1000 Hz, logarithmic above."""
    step = np.log(6.4) / 27
    return np.where(hz < 1000, hz * 3 / 200, 15 + np.log(np.maximum(hz, 1e-9) / 1000) / step)


def _to_hz(mel: NDArray[np.float64]) -> NDArray[np.float64]:
    step = np.log(6.4) / 27
    return np.where(mel < 15, mel * 200 / 3, 1000 * np.exp(step * (mel - 15)))


@lru_cache(maxsize=1)
def _filters() -> Floats32:
    top = _to_mel(np.array([RATE / 2]))[0]
    edges = _to_hz(np.linspace(0, top, MELS + 2))
    low, mid, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    hz = np.arange(FFT // 2 + 1) * RATE / FFT
    rise, fall = (hz - low) / (mid - low), (high - hz) / (high - mid)
    weights = np.maximum(0, np.minimum(rise, fall)) * 2 / (high - low)  # equal areas
    # Essentia's resampler fades out towards 8 kHz, and the models learned from that.
    fade = np.clip((hz - FADE_HZ[0]) / (FADE_HZ[1] - FADE_HZ[0]), 0, 1)
    return np.asarray(weights * (0.5 + 0.5 * np.cos(np.pi * fade)) ** 2, dtype=np.float32)


def mel(x: Signal) -> Floats32:
    """Log-mel spectrogram (frames x 96) of a 16 kHz signal."""
    from cratewise.analyzers.tempo_key import magnitude

    padded = np.concatenate([np.zeros(FFT // 2, np.float32), x, np.zeros(FFT // 2, np.float32)])
    power = magnitude(padded, FFT, HOP) ** 2
    return np.asarray(np.log10(1 + 10_000 * (power @ _filters().T)), dtype=np.float32)


def patches(m: Floats32, size: int, hop: int) -> Floats32:
    """Overlapping pieces of `size` frames; a rest at the end is left out."""
    if len(m) < size:
        return np.empty((0, size, MELS), dtype=np.float32)
    view = np.lib.stride_tricks.sliding_window_view(m, size, axis=0)[::hop]
    return np.ascontiguousarray(view.transpose(0, 2, 1))


def session(file: Path, threads: int = 1) -> Any:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    return ort.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])


class Models:
    """The loaded models. One thread each: the analysis already runs several processes."""

    def __init__(self, folder: Path, threads: int = 1) -> None:
        def load(name: str) -> Any:
            return session(folder / name, threads)

        self.effnet = load(EFFNET)
        self.musicnn = load(MUSICNN)
        self.deam = load(DEAM)
        self.moodtheme = load(MOODTHEME)
        self.heads = [(h, load(h.file)) for h in HEADS]


@lru_cache(maxsize=1)
def load_models(folder: Path) -> Models:
    return Models(folder)


@dataclass
class Sound:
    values: dict[str, float]  # COLUMNS
    embedding: Floats32  # 1280, length 1
    styles: Floats32  # 400 probabilities
    themes: Floats32  # 56 probabilities


def _run(session: Any, x: Floats32, output: int = 0) -> Floats32:
    name = session.get_inputs()[0].name
    return np.asarray(session.run(None, {name: x})[output], dtype=np.float32)


def listen(models: Models, samples: Signal, rate: int) -> Sound | None:
    """What the models hear, or None when the track is too short."""
    parts = excerpts(samples, rate, EXCERPTS, EXCERPT_S)
    mels = [mel(resample(np.ascontiguousarray(p), rate, RATE)) for p in parts]
    eff = np.concatenate([patches(m, 128, 128) for m in mels])
    mus = np.concatenate([patches(m, 187, 374) for m in mels])
    if len(eff) == 0 or len(mus) == 0:
        return None
    styles, embeddings = models.effnet.run(["activations", "embeddings"], {"melspectrogram": eff})
    values = {h.column: float(_run(s, embeddings)[:, h.yes].mean()) for h, s in models.heads}
    mood = _run(models.deam, _run(models.musicnn, mus, 1)).mean(axis=0)
    values["valence"], values["arousal"] = float(mood[0]), float(mood[1])
    mean = embeddings.mean(axis=0)
    return Sound(
        values={k: round(v, 4) for k, v in values.items()},
        embedding=np.asarray(mean / max(float(np.linalg.norm(mean)), 1e-9), dtype=np.float32),
        styles=np.asarray(styles.mean(axis=0), dtype=np.float32),
        themes=_run(models.moodtheme, embeddings).mean(axis=0),
    )
