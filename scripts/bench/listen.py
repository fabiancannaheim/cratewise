# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "numpy", "torch>=2.6", "torchaudio", "transformers>=4.45,<5", "open_clip_torch>=4.2.1",
#   "nnAudio", "einops", "safetensors", "huggingface-hub", "psutil",
# ]
# ///
"""Let sound models listen to the songs of a database, for docs/BENCHMARK_GENRES.md (G2).

    uv run scripts/bench/listen.py DB OUT MODEL [--limit N] [--ids FILE]

Not part of the app: PyTorch and the models live only in this script's own environment. Music is
only read. Every model hears the same four excerpts of a song, 30 seconds each. One file per
model in OUT, with one vector per song and layer; stopping and starting again goes on where it
was. The models are pinned to the version that was looked at.
"""

from __future__ import annotations

import argparse
import sqlite3
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import torch

WINDOWS = (0.2, 0.4, 0.6, 0.8)  # middle of each excerpt, as a share of the song
SECONDS = 30
SAVE_EVERY = 50
FFMPEG = next((Path(__file__).parents[2] / "src/cratewise/bin").glob("ffmpeg*"))

Listen = Callable[[np.ndarray], np.ndarray]  # (excerpts, samples) -> (layers, numbers)


def clap2(size: str, revision: str) -> tuple[int, Listen]:
    import open_clip
    from huggingface_hub import snapshot_download

    folder = snapshot_download(
        f"laion/clap2-{size}-audioxl-s1B", revision=revision,
        allow_patterns=["open_clip*", "*.json"],
    )  # fmt: skip
    model, preprocess = open_clip.create_model_from_pretrained(f"local-dir:{folder}")
    model.eval()
    prepare = preprocess()

    def listen(x: np.ndarray) -> np.ndarray:
        items = [prepare((torch.from_numpy(w)[None], 32000)) for w in x]
        batch = {k: torch.stack([i[k] for i in items]) for k in items[0]}
        return np.asarray(model.encode_audio(batch, normalize=True).mean(0)[None])

    return 32000, listen


def maest(revision: str) -> tuple[int, Listen]:
    from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

    name = "mtg-upf/discogs-maest-30s-pw-129e"
    prepare = AutoFeatureExtractor.from_pretrained(name, revision=revision, trust_remote_code=True)
    model = AutoModelForAudioClassification.from_pretrained(name, revision=revision).eval()

    def listen(x: np.ndarray) -> np.ndarray:
        inputs = prepare(list(x), sampling_rate=16000, return_tensors="pt")
        out = model(**inputs, output_hidden_states=True)
        # The paper: the middle layers say most. First two tokens: class and distillation.
        layers = [h[:, :2].mean(1).mean(0) for h in out.hidden_states]
        return np.asarray(torch.stack(layers))

    return 16000, listen


def mert(revision: str) -> tuple[int, Listen]:
    from transformers import AutoModel, Wav2Vec2FeatureExtractor

    name = "m-a-p/MERT-v1-95M"
    prepare = Wav2Vec2FeatureExtractor.from_pretrained(name, revision=revision)
    model = AutoModel.from_pretrained(name, revision=revision, trust_remote_code=True).eval()

    def listen(x: np.ndarray) -> np.ndarray:
        # Trained on 5 seconds at a time.
        parts = x.reshape(-1, x.shape[1] // 6)
        inputs = prepare(list(parts), sampling_rate=24000, return_tensors="pt")
        out = model(**inputs, output_hidden_states=True)
        return np.asarray(torch.stack([h.mean((0, 1)) for h in out.hidden_states]))

    return 24000, listen


def muq(revision: str) -> tuple[int, Listen]:
    from huggingface_hub import snapshot_download
    from muq import MuQ  # uv run --with muq

    folder = snapshot_download(
        "OpenMuQ/MuQ-large-msd-iter", revision=revision,
        allow_patterns=["config.json", "model.safetensors"],
    )  # fmt: skip
    model = MuQ.from_pretrained(folder).eval()

    def listen(x: np.ndarray) -> np.ndarray:
        out = model(torch.from_numpy(x), output_hidden_states=True)
        return np.asarray(torch.stack([h.mean((0, 1)) for h in out.hidden_states]))

    return 24000, listen


MODELS: dict[str, Callable[[], tuple[int, Listen]]] = {
    "clap2-s": lambda: clap2("small", "c36ea6e8f98edc0e2ae847c6cf534f72655337d0"),
    "clap2-m": lambda: clap2("medium", "e4cfb5be492691f1da7104b0d02b9de1596782db"),
    "maest": lambda: maest("e5d670316c61b18aaef46ce66242fcd73870d792"),
    "mert": lambda: mert("12af15fef9d0ac838c3f475bfbbf26d2060dd4f5"),
    "muq": lambda: muq("0562a57814f6f8bbd9fdea0a25921a2fce1a841a"),
}


def excerpts(path: str, duration: float, rate: int) -> np.ndarray | None:
    out = []
    for middle in WINDOWS:
        start = max(0.0, min(duration * middle - SECONDS / 2, duration - SECONDS - 1))
        raw = subprocess.run(
            [str(FFMPEG), "-v", "error", "-ss", f"{start:.2f}", "-t", str(SECONDS), "-i", path,
             "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
            capture_output=True, stdin=subprocess.DEVNULL, check=False,
        ).stdout  # fmt: skip
        x = np.frombuffer(raw, dtype="<f4")[: SECONDS * rate]
        if len(x) < 5 * rate:
            return None
        out.append(np.pad(x, (0, SECONDS * rate - len(x))))
    return np.stack(out)


def peak() -> int:
    info = psutil.Process().memory_info()
    return int(getattr(info, "peak_wset", info.rss))


def save(file: Path, done: dict[int, np.ndarray]) -> None:
    ids = sorted(done)
    part = file.with_suffix(".part.npz")
    np.savez(part, ids=np.array(ids), vectors=np.stack([done[i] for i in ids]))
    part.replace(file)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("model", choices=MODELS)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--ids", type=Path, help="these songs first, one number per line")
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    if hasattr(
        psutil, "BELOW_NORMAL_PRIORITY_CLASS"
    ):  # Windows: whoever uses the computer goes first
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    conn = sqlite3.connect(f"{a.db.resolve().as_uri()}?mode=ro", uri=True)
    songs = {
        r[0]: r[1:]
        for r in conn.execute(
            "SELECT id, path, duration_s FROM tracks WHERE status = 'present'"
            " AND duration_s >= 40 ORDER BY id"
        )
    }
    first = [int(x) for x in a.ids.read_text().split()] if a.ids else []
    order = list(dict.fromkeys([i for i in first if i in songs] + list(songs)))
    a.out.mkdir(parents=True, exist_ok=True)
    file = a.out / f"{a.model}.npz"
    done: dict[int, Any] = {}
    if file.exists():
        with np.load(file) as old:
            done = dict(zip(old["ids"].tolist(), old["vectors"], strict=True))
    todo = [i for i in order if i not in done][: a.limit]
    print(f"{a.model}: {len(done)} done, {len(todo)} to go", flush=True)
    rate, listen = MODELS[a.model]()
    began, spent = time.time(), 0.0
    for n, i in enumerate(todo, 1):
        x = excerpts(songs[i][0], songs[i][1], rate)
        if x is None:
            print(f"song {i}: can't be read", flush=True)
            continue
        t = time.time()
        with torch.inference_mode():
            # One excerpt at a time: all four at once need too much memory on a laptop.
            done[i] = np.mean([listen(w[None]) for w in x], axis=0).astype(np.float16)
        spent += time.time() - t
        if n % SAVE_EVERY == 0 or n == len(todo):
            save(file, done)
            each = (time.time() - began) / n
            print(f"{n}/{len(todo)}  {each:.2f} s a song, {spent / n:.2f} listening", flush=True)
    if done:
        save(file, done)
    print(f"most memory: {peak() / 1e9:.1f} GB")


if __name__ == "__main__":
    main()
