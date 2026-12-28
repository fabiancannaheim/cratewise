"""A loop of a song as a new WAV for the studio (S6, D-085). The song itself is only read, and
nothing that exists is ever overwritten."""

from __future__ import annotations

import sqlite3
import subprocess
import tempfile
from itertools import count
from pathlib import Path

from cratewise.core.binaries import find_tool, no_window
from cratewise.core.playlist_export import safe_filename
from cratewise.paths import long_path

LONGEST_S = 120.0
GRID_MS = 3.0  # rounding between a loop on the grid and its exact length


class LoopError(ValueError):
    """A sentence for the user."""


def length(time_ms: int, end_ms: int, beats: float | None, bpm: float) -> tuple[float, float]:
    """Seconds, and the tempo that belongs to them. Cues are kept in whole milliseconds; a loop
    that is to run in time for minutes needs its length from the tempo."""
    measured = (end_ms - time_ms) / 1000
    if not beats:
        return measured, bpm
    exact = beats * 60 / bpm if bpm > 0 else 0.0
    if abs(exact - measured) * 1000 <= GRID_MS:
        return exact, bpm
    return measured, beats * 60 / measured  # here the song runs at another tempo


def name(song: str, start_ms: int, beats: float | None, bpm: float, key: str | None) -> str:
    """Tempo and key in the name, where every sampler and browser shows them."""
    tempo = f"{bpm:.2f}".rstrip("0").rstrip(".")
    size = ""
    if beats:
        bars = beats / 4
        size = (
            f"{bars:g} bar{'' if bars == 1 else 's'}" if bars >= 1
            else f"{beats:g} beat{'' if beats <= 1 else 's'}"
        )  # fmt: skip
    at = f"{start_ms // 60000}m{start_ms // 1000 % 60:02d}"
    facts = [f"{tempo} BPM" if beats else "", key or "", size, f"at {at}"]
    return f"{song[:60].rstrip()} - {' '.join(f for f in facts if f)}"


def check_folder(conn: sqlite3.Connection, folder: str) -> Path:
    """Not a music folder: the next scan would take the loop for a song."""
    p = Path(folder)
    if not p.is_absolute() or not long_path(p).is_dir():
        raise LoopError("This folder doesn't exist.")
    real = p.resolve()
    for (root,) in conn.execute("SELECT path FROM library_roots"):
        if real.is_relative_to(Path(root).resolve()):
            raise LoopError(
                "This folder belongs to your music library. Choose another one, for example"
                " where your samples are, so the loop isn't taken for a song."
            )
    return p


def save(
    source: Path, folder: Path, title: str, start_ms: int, seconds: float, lossless: bool
) -> Path:
    """Cuts to the sample, at the song's own rate and channels. Lossy files can go above full
    scale when decoded, so their loops are kept as float instead of being clipped."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise LoopError("ffmpeg was not found.")
    if not 0.05 <= seconds <= LONGEST_S:
        raise LoopError(f"A loop can be up to {LONGEST_S:.0f} seconds long.")
    start = start_ms / 1000
    with tempfile.TemporaryDirectory(prefix="cratewise-loop-") as tmp:
        cut = Path(tmp) / "loop.wav"
        # No `-ss`: in an MP3 it only lands near the moment.
        cmd = [
            str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
            "-t", f"{start + seconds + 1:.6f}", "-i", str(long_path(source)),
            "-vn", "-map", "0:a:0", "-map_metadata", "-1",
            "-af", f"atrim=start={start:.6f}:duration={seconds:.6f},asetpts=PTS-STARTPTS",
            "-c:a", "pcm_s24le" if lossless else "pcm_f32le", "-f", "wav", str(cut),
        ]  # fmt: skip
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=180, check=False, **no_window())
        except subprocess.TimeoutExpired as e:
            raise LoopError("It took too long.") from e
        if proc.returncode != 0 or not cut.is_file() or cut.stat().st_size < 200:
            raise LoopError("There is no sound at this place, or the song can't be read.")
        data = cut.read_bytes()
    for n in count(1):
        target = folder / safe_filename(title if n == 1 else f"{title} ({n})", "wav")
        try:
            with long_path(target).open("xb") as f:  # x: fails if it exists
                try:
                    f.write(data)
                except OSError:
                    f.close()
                    long_path(target).unlink(missing_ok=True)  # the unfinished one is ours
                    raise
            return target
        except FileExistsError:
            continue
        except OSError as e:
            raise LoopError(f"Can't write into this folder: {e.strerror or e}") from e
    raise AssertionError
