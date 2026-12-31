"""Cover art for the UI: read the picture embedded in the file (or a cover image in the
same folder), make a small square JPEG and keep it in the app's cache.

Read-only on the music library: files are only opened for reading. Thumbnails live in
`<data dir>/artwork-cache/<size>/<id // 1000>/<id>-<mtime_ns>.jpg`; a file without any
picture gets an empty `.none` marker so it isn't read again on every scroll.
"""

from __future__ import annotations

import base64
import io
import os
import threading
from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import Picture
from PIL import Image, ImageOps

from cratewise.paths import long_path

SIZES = (64, 160, 512)
FOLDER_IMAGES = ("cover", "folder", "front", "album", "artwork")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
MAX_SOURCE_BYTES = 30 * 1024 * 1024  # ignore absurdly large embedded pictures
FRONT_COVER = 3  # picture type in ID3 / FLAC

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def nearest_size(size: int) -> int:
    """The smallest stored size that is at least `size` (or the largest one)."""
    return next((s for s in SIZES if s >= size), SIZES[-1])


def _pick(pictures: list[Any]) -> bytes | None:
    if not pictures:
        return None
    front = [p for p in pictures if getattr(p, "type", None) == FRONT_COVER]
    data = (front or pictures)[0].data
    return bytes(data) if data else None


def embedded_picture(path: Path) -> bytes | None:
    """The front cover embedded in the file, if any (ID3, FLAC, Vorbis/Opus, MP4)."""
    try:
        f = mutagen.File(long_path(path))
    except Exception:  # damaged file, unknown format: simply no artwork
        return None
    if f is None:
        return None
    pictures = getattr(f, "pictures", None)  # FLAC
    if pictures:
        return _pick(list(pictures))
    tags = f.tags
    if tags is None:
        return None
    if hasattr(tags, "getall"):  # ID3 (MP3, WAV, AIFF)
        return _pick(list(tags.getall("APIC")))
    try:
        covr = tags.get("covr")  # MP4
        if covr:
            return bytes(covr[0])
        blocks = tags.get("metadata_block_picture")  # Ogg Vorbis / Opus
        if blocks:
            return _pick([Picture(base64.b64decode(b)) for b in blocks])  # type: ignore[no-untyped-call]
    except Exception:
        return None
    return None


def folder_picture(path: Path) -> bytes | None:
    """cover.jpg / folder.jpg / … next to the file (case-insensitive)."""
    wanted = {n + e for n in FOLDER_IMAGES for e in IMAGE_EXTS}
    try:
        with os.scandir(long_path(path.parent)) as it:
            found = sorted(e.path for e in it if e.is_file() and e.name.casefold() in wanted)
    except OSError:
        return None
    for p in found:
        try:
            return Path(p).read_bytes()
        except OSError:
            continue
    return None


def make_thumbnail(data: bytes, size: int) -> bytes | None:
    """A square JPEG of `size` pixels (centre crop), or None if it's not an image."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.draft("RGB", (size, size))  # JPEG: decode at reduced size, much faster
            img = ImageOps.exif_transpose(im).convert("RGB")
            img = ImageOps.fit(img, (size, size), Image.Resampling.LANCZOS)
    except Exception:  # not an image, truncated, too large (decompression bomb) …
        return None
    out = io.BytesIO()
    img.info.clear()  # else a comment in the picture is copied too; Rekordbox writes none
    img.save(out, "JPEG", quality=85 if size > 100 else 80, optimize=True)
    return out.getvalue()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def thumbnail(
    cache_dir: Path, track_id: int, source: Path, mtime_ns: int, size: int
) -> Path | None:
    """Path of the cached thumbnail, made if needed; None if the track has no artwork."""
    size = nearest_size(size)
    folder = cache_dir / str(size) / str(track_id // 1000)
    target = folder / f"{track_id}-{mtime_ns}.jpg"
    marker = target.with_suffix(".none")
    with _lock_for(target.name + str(size)):
        if target.is_file():
            return target
        if marker.is_file():
            return None
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob(f"{track_id}-*"):  # an older version of the file
            old.unlink(missing_ok=True)
        data = embedded_picture(source) or folder_picture(source)
        thumb = make_thumbnail(data, size) if data and len(data) <= MAX_SOURCE_BYTES else None
        if thumb is None:
            marker.touch()
            return None
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(thumb)
        tmp.replace(target)
        return target


def thumbnail_of_file(cache_dir: Path, key: str, source: Path, size: int) -> Path | None:
    """Thumbnail of a picture file Cratewise keeps itself (a cover found online)."""
    size = nearest_size(size)
    folder = cache_dir / str(size) / "online"
    target = folder / f"{key}.jpg"
    with _lock_for(target.name + str(size)):
        if target.is_file():
            return target
        try:
            data = source.read_bytes()
        except OSError:
            return None
        thumb = make_thumbnail(data, size) if len(data) <= MAX_SOURCE_BYTES else None
        if thumb is None:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(thumb)
        tmp.replace(target)
        return target
