"""Audio for the browser's preview player.

Most files are sent as they are. Formats browsers can't play (AIFF, ALAC, an MP3 hidden
in a .wav, WMA …) are converted once with ffmpeg into a FLAC copy in the app's cache
folder: lossless, played by every current browser, and a normal file, so seeking works.
The library file itself is only ever read.
"""

from __future__ import annotations

import io
import subprocess
import threading
import wave
from pathlib import Path

from cratewise.core.binaries import find_tool, no_window
from cratewise.paths import long_path

CACHE_LIMIT_BYTES = 1 << 30  # converted previews kept (oldest removed first)
CLIP_RATE = 44100

# (container, codec) combinations browsers play directly, with their content type.
_DIRECT: dict[str, str] = {"mp3": "audio/mpeg", "flac": "audio/flac", "ogg": "audio/ogg"}
_WAV_PCM_OK = ("pcm_u8", "pcm_s16le", "pcm_s24le", "pcm_f32le")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class PreviewError(RuntimeError):
    pass


def direct_media_type(container: str | None, codec: str | None, ext: str | None) -> str | None:
    """Content type if the browser can play the file as is, else None."""
    container, codec = (container or "").lower(), (codec or "").lower()
    if container in _DIRECT and codec in ("mp3", "flac", "vorbis", "opus"):
        return _DIRECT[container]
    if container == "wav" and codec in _WAV_PCM_OK:
        return "audio/wav"
    if container in ("mp4", "adts") and codec == "aac":
        return "audio/mp4" if container == "mp4" else "audio/aac"
    if not container and (ext or "").lower() in ("mp3", "flac"):
        return _DIRECT[(ext or "").lower()]  # not analyzed yet; extension is a good guess
    return None


def seeks_exactly(container: str | None, ext: str | None) -> bool:
    """False for MP3 and bare AAC: browsers only estimate where a moment is in them, which can
    be off by a beat. Cues are set on a converted copy instead."""
    return (container or ext or "").lower() not in ("mp3", "adts", "aac")


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _prune(cache_dir: Path, keep: Path) -> None:
    files = sorted(
        (p for p in cache_dir.glob("*.flac") if p != keep), key=lambda p: p.stat().st_mtime
    )
    total = sum(p.stat().st_size for p in files) + (keep.stat().st_size if keep.exists() else 0)
    for p in files:
        if total <= CACHE_LIMIT_BYTES:
            break
        total -= p.stat().st_size
        p.unlink(missing_ok=True)


def converted_preview(source: Path, cache_dir: Path, track_id: int, mtime_ns: int) -> Path:
    """Path of a browser-playable FLAC copy of `source`, converting it if needed."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{track_id}-{mtime_ns}.flac"
    with _lock_for(target.name):
        if target.is_file():
            target.touch()  # recently used: pruned last
            return target
        ffmpeg = find_tool("ffmpeg")
        if ffmpeg is None:
            raise PreviewError("ffmpeg was not found, so this format can't be previewed.")
        for old in cache_dir.glob(f"{track_id}-*.flac"):  # an older version of the file
            old.unlink(missing_ok=True)
        tmp = target.with_suffix(".tmp")
        cmd = [
            str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(long_path(source)), "-vn", "-map", "0:a:0",
            "-c:a", "flac", "-compression_level", "0", "-sample_fmt", "s16",
            "-f", "flac", str(tmp),
        ]  # fmt: skip
        proc = subprocess.run(cmd, capture_output=True, timeout=300, **no_window())
        if proc.returncode != 0 or not tmp.is_file():
            tmp.unlink(missing_ok=True)
            msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            raise PreviewError(msg[-1] if msg else "ffmpeg could not convert the file.")
        tmp.replace(target)
        _prune(cache_dir, target)
        return target


def clip(source: Path, start_s: float, seconds: float, tempo: float = 1.0) -> bytes:
    """`seconds` of the file from `start_s` as a 16-bit stereo WAV, played `tempo` times as
    fast with the key left as it is. The file is only read."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise PreviewError("ffmpeg was not found.")
    cmd = [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-ss", f"{start_s:.4f}", "-t", f"{seconds:.4f}", "-i", str(long_path(source)),
        "-vn", "-map", "0:a:0",
        *(["-af", f"atempo={tempo:.5f}"] if abs(tempo - 1) > 0.0002 else []),
        "-ac", "2", "-ar", str(CLIP_RATE), "-f", "s16le", "-",
    ]  # fmt: skip
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120, **no_window())
    except subprocess.TimeoutExpired as e:
        raise PreviewError("It took too long.") from e
    if proc.returncode != 0 or not proc.stdout:
        msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise PreviewError(msg[-1] if msg else "There is no sound at this place.")
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(CLIP_RATE)
        w.writeframes(proc.stdout)
    return out.getvalue()
