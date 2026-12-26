"""Getting the sound models (M13): downloaded when the user asks, after reading the licence,
from the Essentia project's own site; every file must match the checksum below. They live in
Cratewise's data folder and never ship with Cratewise.
"""

from __future__ import annotations

import hashlib
import sqlite3
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cratewise.core.online import USER_AGENT
from cratewise.db import transaction, utc_now

BASE_URL = "https://essentia.upf.edu/models/"
FOLDER = "sound-models"
ACCEPTED_KEY = "sound_models_accepted"
TIMEOUT_S = 60
_CHUNK = 1 << 16

LICENCE = {
    "name": "Creative Commons BY-NC-ND 4.0",
    "url": "https://creativecommons.org/licenses/by-nc-nd/4.0/",
    "owner": "Music Technology Group, Universitat Pompeu Fabra, Barcelona (Essentia)",
    "home": "https://essentia.upf.edu/models.html",
    "terms": "https://essentia.upf.edu/licensing_information.html",
}


class ModelError(Exception):
    """A download problem, worded for the user."""


@dataclass(frozen=True)
class ModelFile:
    path: str
    size: int
    sha256: str

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


FILES = (
    ModelFile(
        "classification-heads/danceability/danceability-discogs-effnet-1.onnx",
        514_101,
        "9ce9b8c44f1dd5df5ffc124e5d41d67acf254232c1b90c7e057e079ab7cead73",
    ),
    ModelFile(
        "classification-heads/deam/deam-msd-musicnn-2.onnx",
        82_032,
        "2cb8f33f188d73fcb651f7c065b049959166c7852f454a59c13e66fe2c092bde",
    ),
    ModelFile(
        "music-style-classification/discogs-effnet/discogs-effnet-bsdynamic-1.json",
        14_995,
        "1e140159496f7f932e4267b478e246bd60fbd526a7a67d3e12684a2978916420",
    ),
    ModelFile(
        "music-style-classification/discogs-effnet/discogs-effnet-bsdynamic-1.onnx",
        18_027_718,
        "a280825b334797cf677939db8cd5762c0392aedd0ca6415dbc1cd083f045e43c",
    ),
    ModelFile(
        "classification-heads/mood_acoustic/mood_acoustic-discogs-effnet-1.onnx",
        514_103,
        "56b02abf772b9c1cf528e4d6521d6e09515cedccce47895ee5de8de33fbdf848",
    ),
    ModelFile(
        "classification-heads/mood_aggressive/mood_aggressive-discogs-effnet-1.onnx",
        514_107,
        "de36550b5d1660791ad732ed6de6ebfdc3e65dcf50b928b2578ddf103dbfb400",
    ),
    ModelFile(
        "classification-heads/mood_electronic/mood_electronic-discogs-effnet-1.onnx",
        514_107,
        "4cc09140d5b078cf39e55975a23cba813e6bd4014092b78e8c415fa32a382149",
    ),
    ModelFile(
        "classification-heads/mood_happy/mood_happy-discogs-effnet-1.onnx",
        514_097,
        "0ca322819ef137b4b87e9866bffe7370a630e6f1165184ec106326cef6f81e06",
    ),
    ModelFile(
        "classification-heads/mood_party/mood_party-discogs-effnet-1.onnx",
        514_097,
        "c50ac2106ec2f209dd04ad48756582df0e3f3512235310d1a4a3fcc453745f04",
    ),
    ModelFile(
        "classification-heads/mood_relaxed/mood_relaxed-discogs-effnet-1.onnx",
        514_101,
        "8ba6515a1e5943a72b3b475e3a25fc7a2ff04142c3eaa6aa0716fca371efdfff",
    ),
    ModelFile(
        "classification-heads/mood_sad/mood_sad-discogs-effnet-1.onnx",
        514_093,
        "1a50d11c23181bdfdeabc7d6032a2dad829dfc19c3776d2ee57ef1724cb08805",
    ),
    ModelFile(
        "feature-extractors/musicnn/msd-musicnn-1.onnx",
        3_168_334,
        "49668ffec47e52e94b96f45930bb46a28a1368d4bdfb5c05378fa834aca616e1",
    ),
    ModelFile(
        "classification-heads/mtg_jamendo_moodtheme/mtg_jamendo_moodtheme-discogs-effnet-1.json",
        3_646,
        "d62cd90263e4d613fa7fcce7a831e339450394794af63685f96e065c1a896ab0",
    ),
    ModelFile(
        "classification-heads/mtg_jamendo_moodtheme/mtg_jamendo_moodtheme-discogs-effnet-1.onnx",
        2_739_322,
        "7d6270acaa5f4bba4b115a0d6849aca05ed6bd153dcb6d9da4f6ab9f99ef10ff",
    ),
    ModelFile(
        "classification-heads/voice_instrumental/voice_instrumental-discogs-effnet-1.onnx",
        514_114,
        "20155e4c439714b0c45c08644b73c8e12d9dccb173bd4ab9934bf1e5aee837ca",
    ),
)


def folder(data_dir: Path) -> Path:
    return data_dir / FOLDER


def installed(data_dir: Path) -> bool:
    """All files there with the right size (their content was checked when downloaded)."""
    try:
        return all((folder(data_dir) / f.name).stat().st_size == f.size for f in FILES)
    except OSError:
        return False


def intact(data_dir: Path) -> bool:
    """Like `installed`, but reads every file again: asked before the models are loaded."""
    where = folder(data_dir)
    return installed(data_dir) and all(
        hashlib.sha256((where / f.name).read_bytes()).hexdigest() == f.sha256 for f in FILES
    )


def status(conn: sqlite3.Connection, data_dir: Path) -> dict[str, Any]:
    heard, total = conn.execute(
        "SELECT COUNT(CASE WHEN t.arousal IS NOT NULL THEN 1 END), COUNT(*) FROM tracks t"
        " WHERE t.status = 'present'"
    ).fetchone()
    return {
        "installed": installed(data_dir),
        "size_bytes": sum(f.size for f in FILES),
        "files": len(FILES),
        "licence": LICENCE,
        "tracks_heard": heard,
        "tracks": total,
    }


def accept(conn: sqlite3.Connection) -> None:
    """Remember that the user read and accepted the licence, and when."""
    with transaction(conn):
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (ACCEPTED_KEY, utc_now())
        )


def _fetch(f: ModelFile, target: Path, step: Callable[[int], None]) -> None:
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    size = 0
    request = urllib.request.Request(BASE_URL + f.path, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as resp, part.open("wb") as out:
            while chunk := resp.read(_CHUNK):
                size += len(chunk)
                if size > f.size:
                    break
                digest.update(chunk)
                out.write(chunk)
                step(len(chunk))
        if size != f.size or digest.hexdigest() != f.sha256:
            raise ModelError(
                f"{f.name} isn't the file Cratewise expects, so it wasn't kept. The project may"
                " have published a new version: please look for a Cratewise update."
            )
        part.replace(target)
    except urllib.error.HTTPError as e:
        raise ModelError(f"essentia.upf.edu answered with error {e.code}. Try again later.") from e
    except urllib.error.URLError as e:
        raise ModelError(
            f"Can't reach essentia.upf.edu ({e.reason}). Check the internet connection."
        ) from e
    except OSError as e:
        raise ModelError(f"The download stopped: {e}") from e
    finally:
        part.unlink(missing_ok=True)


def download(data_dir: Path, progress: Callable[[int, int], None]) -> dict[str, int]:
    """Fetch what's missing. `progress` (bytes so far, all bytes) may raise to cancel."""
    where = folder(data_dir)
    where.mkdir(parents=True, exist_ok=True)
    total = sum(f.size for f in FILES)
    done = fetched = 0
    for f in FILES:
        target = where / f.name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == f.sha256:
            done += f.size
            progress(done, total)
            continue

        def step(n: int) -> None:
            nonlocal done
            done += n
            progress(done, total)

        _fetch(f, target, step)
        fetched += 1
    return {"files": len(FILES), "downloaded": fetched, "bytes": total}


def remove(data_dir: Path) -> None:
    """Delete the model files (only those named above). What they found stays."""
    where = folder(data_dir)
    for f in FILES:
        (where / f.name).unlink(missing_ok=True)
    if where.is_dir() and not any(where.iterdir()):
        where.rmdir()
