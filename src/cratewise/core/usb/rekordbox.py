"""The beat grids Rekordbox already made (M18, PLAN_USB.md 3.1, D-046). Read-only.

Rekordbox keeps one analysis file per track (`ANLZ0000.DAT`) on this computer. It holds
the grid and a small waveform, but only the audio file's name, not its folder. So a track
is found by file name, and the waveform must agree with the audio before a grid is used:
another song with the same name never lends its grid. Rekordbox's encrypted database
(`master.db`) isn't needed and never opened.
"""

from __future__ import annotations

import logging
import os
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cratewise.config import HOME_ENV
from cratewise.core.usb import anlz

log = logging.getLogger(__name__)

HEAD_BYTES = 2048  # the path is the first entry of the file
COLUMNS = 400
# Same song: 0.77 or more on 99 % of 196 tracks. Different songs: below 0.57 on 99 %.
SAME_WAVEFORM = 0.7


def default_folder() -> Path | None:
    """Rekordbox's own analysis folder on this computer, or None.

    A custom CRATEWISE_HOME (tests, demos, development) never looks there by itself."""
    if os.environ.get(HOME_ENV):
        return None
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        folder = Path(base) / "Pioneer" if base else None
    elif sys.platform == "darwin":
        folder = Path.home() / "Library" / "Pioneer"
    else:
        folder = None
    if folder is None:
        return None
    folder = folder / "rekordbox" / "share" / "PIONEER" / "USBANLZ"
    return folder if folder.is_dir() else None


def _key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _file_name(head: bytes) -> str | None:
    """The audio file's name from the start of an analysis file."""
    if head[:4] != b"PMAI" or len(head) < 12:
        return None
    at = int.from_bytes(head[4:8], "big")
    if head[at : at + 4] != b"PPTH":
        return None
    start = at + int.from_bytes(head[at + 4 : at + 8], "big")
    end = at + int.from_bytes(head[at + 8 : at + 12], "big")
    if not at < start < end <= len(head):
        return None
    path = head[start:end].decode("utf-16-be", "replace").rstrip("\0")
    return path.replace("\\", "/").rsplit("/", 1)[-1] or None


def waveform(samples: NDArray[np.float32]) -> NDArray[np.float64]:
    """Loudness in 400 steps over the whole track, to compare with Rekordbox's preview."""
    n = len(samples) // COLUMNS
    if n == 0:
        return np.zeros(COLUMNS)
    x = np.asarray(samples[: n * COLUMNS], dtype=np.float32).reshape(COLUMNS, n)
    return np.asarray(np.sqrt(np.einsum("ij,ij->i", x, x, dtype=np.float64) / n))


def _alike(a: NDArray[np.float64], b: NDArray[np.float64]) -> float:
    if not a.std() or not b.std():
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


@dataclass
class Library:
    """Which analysis files belong to which audio file name."""

    files: dict[str, list[Path]] = field(default_factory=dict)

    def knows(self, name: str) -> bool:
        return _key(name) in self.files

    def beats(self, name: str, samples: NDArray[np.float32], rate: int) -> list[anlz.Beat]:
        """Rekordbox's grid for this audio, or [] when it has none."""
        best, found = SAME_WAVEFORM, list[anlz.Beat]()
        own = None
        for path in self.files.get(_key(name), []):
            try:
                tags = dict(anlz.read_tags(path.read_bytes()))
                beats = anlz.read_beats(tags["PQTZ"])
                preview = np.frombuffer(tags["PWAV"][20 : 20 + COLUMNS], np.uint8) & 0x1F
            except (OSError, ValueError, KeyError, IndexError, ArithmeticError) as e:
                log.info("can't use the Rekordbox analysis %s: %s", path, e)
                continue
            except Exception:  # a damaged file must not stop the export
                log.exception("broken Rekordbox analysis %s", path)
                continue
            if not beats or len(preview) != COLUMNS or beats[-1].time_s > len(samples) / rate + 2:
                continue
            own = waveform(samples) if own is None else own
            score = _alike(own, preview.astype(np.float64))
            if score >= best:
                best, found = score, beats
        return found


def read_library(folder: Path | None) -> Library:
    lib = Library()
    if folder is None or not folder.is_dir():
        return lib
    for path in sorted(folder.rglob("ANLZ0000.DAT")):
        try:
            with path.open("rb") as f:
                name = _file_name(f.read(HEAD_BYTES))
        except OSError:
            continue
        if name:
            lib.files.setdefault(_key(name), []).append(path)
    return lib
