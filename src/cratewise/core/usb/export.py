"""Write playlists to a USB stick the way Rekordbox does, for Pioneer players (M18).

On the stick:
- `Contents/<artist>/<album>/<file>`: the audio files, copied unchanged;
- `PIONEER/USBANLZ/…/ANLZ0000.DAT|EXT`: per track beat grid and waveforms (anlz.py);
- `PIONEER/rekordbox/export.pdb`: the library the player browses (pdb.py);
- `PIONEER/cratewise-export.json`: what Cratewise put there, so a re-export knows.

Safety:
- The source files are only read.
- A stick that Rekordbox already wrote to is refused (Q-U3: plain sticks only), so
  the user's Rekordbox exports are never overwritten.
- Everything is written under a temporary name and renamed when complete; the database
  comes last, so a pulled stick never has a database pointing at half-copied files.
- Files already on the stick with the same size are not copied again.
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

import numpy as np
from numpy.typing import NDArray

from cratewise.core.usb import anlz, pdb

MARKER = "cratewise-export.json"
MAX_FAT32_BYTES = 4 * 1024**3 - 1
PLAYABLE = {".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff"}  # XDJ-1000MK2: no FLAC/ALAC
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ExportError(Exception):
    """User-facing: why the export can't run."""


@dataclass
class ExportTrack:
    source: Path
    title: str
    artist: str = ""
    album: str = ""
    genre: str = ""
    label: str = ""
    key: str = ""  # as Rekordbox shows it, e.g. "Am", "F#m", "Db"
    comment: str = ""
    mix: str = ""
    year: int = 0
    bpm: float = 0.0
    duration_s: float = 0.0
    bitrate: int = 0
    sample_rate: int = 0
    sample_depth: int = 0
    total_samples: int = 0
    beats: Sequence[anlz.Beat] = ()
    # mono samples + rate for the waveforms; called once, while the track is written
    audio: Callable[[], tuple[NDArray[np.float32], int]] | None = None


@dataclass
class Report:
    tracks: int = 0
    copied: int = 0
    skipped_same: int = 0
    without_grid: list[str] = field(default_factory=list)
    unplayable: list[str] = field(default_factory=list)
    too_big: list[str] = field(default_factory=list)


def check_stick(root: Path) -> None:
    """Refuse a stick Rekordbox wrote to (unless Cratewise made it)."""
    pioneer = root / "PIONEER"
    if not root.is_dir():
        raise ExportError(f"{root} isn't a folder or drive.")
    if (pioneer / "rekordbox").exists() and not (pioneer / MARKER).exists():
        raise ExportError(
            "Rekordbox already exported to this stick. Cratewise only writes to plain "
            "sticks, so your Rekordbox export stays untouched. Use another stick."
        )


def safe_name(name: str, fallback: str = "Unknown", limit: int = 100) -> str:
    """A file or folder name that FAT32 / exFAT accept and players can show."""
    s = unicodedata.normalize("NFC", name)
    s = _BAD_CHARS.sub("_", s).strip().rstrip(". ")
    if not s:
        s = fallback
    if s.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                   *(f"LPT{i}" for i in range(1, 10))}:  # fmt: skip
        s = "_" + s
    return s[:limit].rstrip(". ") or fallback


def stick_path(t: ExportTrack, taken: set[str]) -> str:
    """`/Contents/Artist/Album/file.ext`, unique on the stick (case-insensitively)."""
    stem = safe_name(t.source.stem, "Track", 120)
    ext = t.source.suffix.lower()
    folder = f"/Contents/{safe_name(t.artist)}/{safe_name(t.album, 'UnknownAlbum')}"
    candidate = f"{folder}/{stem}{ext}"
    n = 2
    while candidate.casefold() in taken:
        candidate = f"{folder}/{stem} ({n}){ext}"
        n += 1
    taken.add(candidate.casefold())
    return candidate


def _on_stick(root: Path, posix: str) -> Path:
    return root.joinpath(*PurePosixPath(posix).parts[1:])


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def _copy_atomic(src: Path, dest: Path) -> bool:
    """Copy unless an identical-size file is already there. True when copied."""
    size = src.stat().st_size
    if dest.exists() and dest.stat().st_size == size:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    shutil.copyfile(src, tmp)
    tmp.replace(dest)
    return True


class _Ids:
    """Names → row ids for artists, albums, genres, labels, keys."""

    def __init__(self) -> None:
        self.ids: dict[str, int] = {}

    def get(self, name: str) -> int:
        if not name:
            return 0
        k = unicodedata.normalize("NFC", name).casefold()
        if k not in self.ids:
            self.ids[k] = len(self.ids) + 1
        return self.ids[k]


def export(
    root: Path,
    tracks: Sequence[ExportTrack],
    playlists: Sequence[tuple[str, Sequence[int]]],
    *,
    today: date | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Report:
    """Write `tracks` and `playlists` (name, indexes into `tracks`) to the stick `root`."""
    check_stick(root)
    day = today or date.today()
    report = Report()
    db = pdb.Database(day=day)
    artists, albums, genres, labels, keys = _Ids(), _Ids(), _Ids(), _Ids(), _Ids()
    taken: set[str] = set()
    on_stick: dict[int, str] = {}
    written: dict[int, int] = {}  # index in `tracks` -> track id on the stick
    album_artist: dict[int, int] = {}
    for i, t in enumerate(tracks):
        if cancelled and cancelled():
            break
        label = f"{t.artist} - {t.title}" if t.artist else t.title
        if progress:
            progress(i, len(tracks), label)
        if t.source.suffix.lower() not in PLAYABLE:
            report.unplayable.append(label)
            continue
        size = t.source.stat().st_size
        if size > MAX_FAT32_BYTES:
            report.too_big.append(label)
            continue
        path = stick_path(t, taken)
        if _copy_atomic(t.source, _on_stick(root, path)):
            report.copied += 1
        else:
            report.skipped_same += 1
        analysis = anlz.analyze_path(path)
        if t.audio is not None:
            samples, rate = t.audio()
        else:
            samples, rate = np.zeros(1, dtype=np.float32), 44100
        files = anlz.build(path, samples, rate, t.beats, t.total_samples)
        del samples
        dat = _on_stick(root, analysis)
        _write_atomic(dat, files.dat)
        _write_atomic(dat.with_suffix(".EXT"), files.ext)
        if not t.beats:
            report.without_grid.append(label)

        tid = len(written) + 1
        written[i] = tid
        a_id = artists.get(t.artist)
        al_id = albums.get(t.album)
        if al_id:
            album_artist.setdefault(al_id, a_id)
        on_stick[i] = path
        db.tracks.append(
            pdb.track_row(
                pdb.Track(
                    id=tid, title=t.title, file_path=path,
                    filename=PurePosixPath(path).name, analyze_path=analysis,
                    artist_id=a_id, album_id=al_id, genre_id=genres.get(t.genre),
                    label_id=labels.get(t.label), key_id=keys.get(t.key),
                    sample_rate=t.sample_rate, sample_depth=t.sample_depth,
                    bitrate=t.bitrate, file_size=size, duration_s=round(t.duration_s),
                    tempo=t.bpm, year=t.year, mix_name=t.mix, comment=t.comment,
                    file_type=pdb.FILE_TYPES.get(t.source.suffix.lower().lstrip("."), 0),
                    date_added=day.isoformat(), analyze_date=day.isoformat(),
                )
            )
        )  # fmt: skip
        report.tracks += 1

    def rows(ids: _Ids, originals: Sequence[str]) -> list[tuple[int, str]]:
        first: dict[int, str] = {}
        for n in originals:
            if n:
                first.setdefault(ids.get(n), n)
        return sorted(first.items())

    done = [tracks[i] for i in written]
    db.artists = [pdb.artist_row(i, n) for i, n in rows(artists, [t.artist for t in done])]
    db.albums = [
        pdb.album_row(i, n, album_artist.get(i, 0))
        for i, n in rows(albums, [t.album for t in done])
    ]
    db.genres = [pdb.named_row(i, n) for i, n in rows(genres, [t.genre for t in done])]
    db.labels = [pdb.named_row(i, n) for i, n in rows(labels, [t.label for t in done])]
    db.keys = [pdb.key_row(i, n) for i, n in rows(keys, [t.key for t in done])]
    for p_id, (name, members) in enumerate(playlists, start=1):
        db.playlists.append(pdb.playlist_row(p_id, name, sort=p_id - 1))
        entries = [written[i] for i in members if i in written]
        db.entries.extend(pdb.entry_row(n, tid, p_id) for n, tid in enumerate(entries, start=1))

    pioneer = root / "PIONEER"
    _write_atomic(pioneer / "rekordbox" / "export.pdb", db.build())
    summary = {
        "app": "Cratewise",
        "date": day.isoformat(),
        "tracks": [{"source": str(tracks[i].source), "on_stick": on_stick[i]} for i in written],
        "playlists": [name for name, _ in playlists],
    }  # fmt: skip
    _write_atomic(
        pioneer / MARKER, json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8")
    )
    if progress:
        progress(len(tracks), len(tracks), "")
    return report
