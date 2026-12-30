"""Write playlists to a USB stick the way Rekordbox does, for Pioneer players (M18).

On the stick:
- `Contents/<artist>/<album>/<file>`: the audio files, copied unchanged;
- `PIONEER/USBANLZ/…/ANLZ0000.DAT|EXT`: per track beat grid and waveforms (anlz.py);
- `PIONEER/Artwork/…`: covers;
- `PIONEER/rekordbox/export.pdb`: the library the player browses (pdb.py);
- `PIONEER/cratewise-export.json`: what Cratewise put there, so a re-export knows.

Safety:
- The source files are only read.
- A stick that Rekordbox already wrote to is refused (Q-U3: plain sticks only), so
  the user's Rekordbox exports are never overwritten.
- Files on the stick that Cratewise didn't put there are never overwritten or deleted.
  The list in `cratewise-export.json` is written before the first file is copied; it
  also says what is in each file, because the user may have put another one there since.
- What the database on the stick points at stays as it is until the new one is there:
  a changed file gets a new name.
- Everything is written under a temporary name and renamed when complete; the database
  comes last, so a pulled stick never has a database pointing at half-copied files.
- Tracks no longer in a playlist are removed from the stick only after the new database
  is complete, and only files from Cratewise's own list, inside its own folders.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import struct
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import astuple, dataclass, field, replace
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core.usb import anlz, pdb, tags
from cratewise.core.usb.sticks import MARKER, library_problem, same_or_inside
from cratewise.paths import long_path

MAX_FAT32_BYTES = 4 * 1024**3 - 1
PLAYABLE = {".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff"}  # XDJ-1000MK2: no FLAC/ALAC
OWN_FOLDERS = ("/Contents/", "/PIONEER/USBANLZ/", "/PIONEER/Artwork/")
COPY_CHUNK = 4 * 1024 * 1024
PART = ".cratewise-part"
REKORDBOX_COPIES = ("exportLibrary.db", "exportSyncCore.db")
PROBE = 64 * 1024  # bytes looked at from both ends of a file
EXTRA_PER_TRACK = 512 * 1024  # analysis and cover, generously
EXTRA_FIXED = 16 * 1024 * 1024
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ExportError(Exception):
    """User-facing: why the export can't run."""


@dataclass
class Analysis:
    """What the player needs besides the file: made only when the track is written."""

    samples: NDArray[np.float32]  # the whole track, mono, as the player hears it
    rate: int
    beats: Sequence[anlz.Beat] = ()
    bpm: float = 0.0
    grid: str = ""  # "hand", "rekordbox", "own" or "" (none)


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
    analyse: Callable[[], Analysis] | None = None
    # Changes whenever `analyse` would give another result; "" = always analyse again.
    analysis_key: str = ""
    cover: Callable[[int], bytes | None] | None = None  # JPEG with sides of n pixels
    tags: Sequence[tags.Tag] = ()  # for the player's Track Filter
    cues: Sequence[anlz.Cue] = ()

    @property
    def name(self) -> str:
        return f"{self.artist} - {self.title}" if self.artist else self.title


@dataclass
class Report:
    tracks: int = 0
    copied: int = 0
    skipped_same: int = 0
    removed: int = 0
    grids_rekordbox: int = 0
    grids_own: int = 0
    grids_hand: int = 0
    with_cues: int = 0
    without_grid: list[str] = field(default_factory=list)
    unplayable: list[str] = field(default_factory=list)
    too_big: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)  # "name: reason"


def check_stick(root: Path, protected: Iterable[Path] = ()) -> None:
    """Refuse a stick Rekordbox wrote to, also after Cratewise did, and any drive with the
    music library on it."""
    if not root.is_dir():
        raise ExportError(f"{root} isn't there any more. Is the stick plugged in?")
    if problem := library_problem(root, protected):
        raise ExportError(problem)
    for name in ("Contents", "PIONEER", "PIONEER/USBANLZ", "PIONEER/Artwork", "PIONEER/rekordbox"):
        if not same_or_inside(root.joinpath(*name.split("/")), root):
            raise ExportError(f"The folder {name} on this stick is a link to another place.")
    database = root / "PIONEER" / "rekordbox"
    if not database.exists():
        return
    # Players add their history to the database, so it may differ from what was written.
    # But tracks or playlists that Cratewise didn't put there mean that Rekordbox exported
    # to it. Its own databases alone don't: it makes those as soon as it sees a stick (D-075).
    theirs = not (root / "PIONEER" / MARKER).exists() or (
        (database / tags.FILE).exists() and not tags.is_ours(database / tags.FILE)
    )
    if not theirs and (database / "export.pdb").exists():
        marker = _read_marker(root)
        ours = {f.casefold() for f in marker.files}
        try:
            theirs = any(p.casefold() not in ours for p in _database_paths(root))
            if not theirs and marker.playlists:
                lists = pdb.playlist_names((database / "export.pdb").read_bytes())
                theirs = not lists <= set(marker.playlists)
        except Exception:  # damaged, or written by something else
            theirs = True
    if theirs:
        raise ExportError(
            "Rekordbox already exported to this stick. Cratewise only writes to plain "
            "sticks, so your Rekordbox export stays untouched. Use another stick."
        )


def _database_paths(root: Path) -> list[str]:
    """The audio files the database on the stick points at."""
    file = root / "PIONEER" / "rekordbox" / "export.pdb"
    if not file.exists():
        return []
    rows = pdb.read_rows(file.read_bytes())[pdb.TRACKS]
    return [str(pdb.read_track(r)["file_path"]) for _offset, r in rows]


def safe_name(name: str, fallback: str = "Unknown", limit: int = pdb.MAX_NAME) -> str:
    """A file or folder name that FAT32 / exFAT accept, as short as Rekordbox makes them."""
    s = unicodedata.normalize("NFC", name)
    s = _BAD_CHARS.sub("_", s).strip().rstrip(". ")
    if not s:
        s = fallback
    if s.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                   *(f"LPT{i}" for i in range(1, 10))}:  # fmt: skip
        s = "_" + s
    cut = s.encode("utf-16-le")[: 2 * limit].decode("utf-16-le", "ignore")
    return cut.rstrip(". ") or fallback


def _on_stick(root: Path, posix: str) -> Path:
    return root.joinpath(*PurePosixPath(posix).parts[1:])


# ---------------------------------------------------------------------- what's already there


@dataclass
class _Entry:
    """One track in Cratewise's own list on the stick."""

    on_stick: str
    size: int = -1  # of the copied file; -1 = planned, maybe not copied yet
    mtime_ns: int = -1
    analysis_key: str = ""
    bpm: float = 0.0
    grid: str = ""
    cues: str = ""  # which cues the analysis files hold (`_cues_key`)


@dataclass
class _Marker:
    playlists: list[str] = field(default_factory=list)  # empty while an export is under way
    entries: dict[str, _Entry] = field(default_factory=dict)  # source id -> entry
    # Everything Cratewise put on the stick or was about to: path -> what may be in it
    # (`_content_id`; two of them while a file is being replaced). Empty for analysis
    # files and covers: they have names only Cratewise gives.
    files: dict[str, list[str]] = field(default_factory=dict)
    covers: dict[str, int] = field(default_factory=dict)  # hash of the picture -> its number


def _content_id(file: Path) -> str:
    """Tells files apart by size, start and end: reading them whole would take too long."""
    with file.open("rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(0)
        h = hashlib.sha256(f.read(PROBE))
        f.seek(max(0, size - PROBE))
        h.update(f.read(PROBE))
    return f"{size}-{h.hexdigest()[:24]}"


def _is_ours(root: Path, path: str, marker: _Marker) -> bool:
    """Is the file at this path still the one Cratewise put there?"""
    if path not in marker.files:
        return False
    if not path.startswith("/Contents/"):
        return True
    try:
        return _content_id(_on_stick(root, path)) in marker.files[path]
    except OSError:
        return False


def source_id(source: Path) -> str:
    """Names the source without writing the computer's folders onto the stick."""
    return hashlib.sha256(str(source).encode("utf-8", "surrogatepass")).hexdigest()[:24]


def sources(root: Path) -> dict[str, str]:
    """`source_id` of the library file -> its path on the stick, for all Cratewise put there."""
    return {i.split("/")[0]: e.on_stick for i, e in _read_marker(root).entries.items()}


def _is_own_path(path: object) -> bool:
    """A path from the list is only trusted inside Cratewise's own folders."""
    if not isinstance(path, str) or not path.startswith(OWN_FOLDERS):
        return False
    if "\\" in path or ":" in path or "\0" in path:
        return False
    return all(p not in ("", ".", "..") for p in path.split("/")[1:])


def _read_marker(root: Path) -> _Marker:
    m = _Marker()
    try:
        data = json.loads((root / "PIONEER" / MARKER).read_text(encoding="utf-8"))
        m.playlists = [str(p) for p in data.get("playlists", [])]
        for t in data.get("tracks", []):
            if _is_own_path(t.get("on_stick")) and t.get("id"):
                m.entries[str(t["id"])] = _Entry(
                    t["on_stick"], int(t.get("size", -1)), int(t.get("mtime_ns", -1)),
                    str(t.get("analysis_key", "")), float(t.get("bpm", 0)), str(t.get("grid", "")),
                    str(t.get("cues", "")),
                )  # fmt: skip
        m.files = {
            f: [str(c) for c in content]
            for f, content in data.get("files", {}).items() if _is_own_path(f)
        }  # fmt: skip
        m.covers = {str(c): int(n) for c, n in data.get("covers", {}).items() if 0 < int(n) < 2**24}
    except FileNotFoundError:
        pass
    except (ValueError, AttributeError, TypeError, ArithmeticError, RecursionError) as e:
        raise ExportError(
            "The list of what Cratewise put on this stick (PIONEER/cratewise-export.json) "
            "can't be read. Format the stick, or use another one."
        ) from e
    return m


# ---------------------------------------------------------------------- writing


@contextlib.contextmanager
def _part(path: Path) -> Iterator[Path]:
    """A temporary name that becomes `path` when all went well, else disappears."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + PART)
    try:
        yield tmp
        tmp.replace(path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def _write_atomic(path: Path, data: bytes) -> None:
    with _part(path) as tmp, tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _copy(src: Path, dest: Path, checkpoint: Callable[[], None]) -> int:
    """Copy one file; `checkpoint` may raise in between. Returns the bytes copied."""
    done = 0
    try:
        source = long_path(src).open("rb")
    except OSError as e:
        raise _SourceError(str(e.strerror or e)) from e
    with source, _part(dest) as tmp, tmp.open("wb") as out:
        while True:
            checkpoint()
            try:
                chunk = source.read(COPY_CHUNK)
            except OSError as e:
                raise _SourceError(str(e.strerror or e)) from e
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
        out.flush()
        os.fsync(out.fileno())
    return done


def _cues_key(t: ExportTrack) -> str:
    if not t.cues:
        return ""
    return hashlib.sha256(repr([astuple(c) for c in t.cues]).encode()).hexdigest()[:16]


def _checked(t: ExportTrack) -> Sequence[anlz.Cue]:
    """The cues, after reading back what would be written: a player doesn't complain about a
    wrong list, it freezes."""
    empty = anlz.AnalysisFiles(*(anlz.only_cues(tags) for tags in anlz.cue_tags(t.cues)))
    found = anlz.read_cues(empty.dat, empty.ext)
    if [(c.slot, c.time_ms, c.end_ms) for c in found] != [
        (c.slot, c.time_ms, c.end_ms)
        for c in sorted(t.cues, key=lambda c: (c.slot is None, c.slot or 0, c.time_ms))
    ]:
        raise _SourceError("its cues can't be written")
    return t.cues


def _swap_cues(root: Path, dat: str, ext: str, t: ExportTrack, entry: _Entry) -> bool:
    """Other cues in the files on the stick, without analysing the song again. False: the
    files aren't as expected and have to be made anew."""
    now = anlz.AnalysisFiles(*(_on_stick(root, f).read_bytes() for f in (dat, ext)))
    try:
        made = anlz.with_cues(now, _checked(t))
    except (ValueError, struct.error):
        return False
    entry.analysis_key = ""  # stopped between the two files: made anew next time
    _write_atomic(_on_stick(root, dat), made.dat)
    _write_atomic(_on_stick(root, ext), made.ext)
    entry.analysis_key, entry.cues = t.analysis_key, _cues_key(t)
    return True


class _SourceError(Exception):
    """The file in the library can't be read: skip this track, go on with the others."""


def _remove(root: Path, path: str, marker: _Marker) -> bool:
    """Delete one of our own files from the stick, and folders left empty by it."""
    if not _is_own_path(path) or not _is_ours(root, path, marker):
        return False
    file = _on_stick(root, path)
    top = _on_stick(root, "/" + path.split("/")[1])
    if not same_or_inside(file.parent, top):
        return False  # a link pointing elsewhere
    try:
        file.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return False  # stays; the database no longer mentions it
    folder = file.parent
    while folder != top and top in folder.parents:
        try:
            folder.rmdir()  # only works when empty
        except OSError:
            break
        folder = folder.parent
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


@dataclass
class _Planned:
    index: int
    track: ExportTrack
    id: str
    path: str
    size: int
    mtime_ns: int
    same: bool  # already on the stick, unchanged
    content: str  # `_content_id`, "" for the unchanged


def _plan(
    root: Path, tracks: Sequence[ExportTrack], old: _Marker, report: Report
) -> list[_Planned]:
    """Which files go where. Nothing is written yet."""
    out: list[_Planned] = []
    by_path = {e.on_stick.casefold(): i for i, e in old.entries.items()}
    by_content = {c: f for f, content in old.files.items() for c in content}
    try:
        in_use = {p.casefold() for p in _database_paths(root)}
    except Exception:  # check_stick says more about it
        in_use = set()
    taken: set[str] = set()
    # Two paths can lead to the same analysis folder (1 in 200,000): then one gets a new name.
    analysis_of = {pdb.analyze_path(e.on_stick): i for i, e in old.entries.items()}

    def free(path: str, sid: str) -> bool:
        k = path.casefold()
        if k in taken or k in in_use or by_path.get(k, sid) != sid:
            return False
        folder = pdb.analyze_path(path)
        if folder in taken or analysis_of.get(folder, sid) != sid:
            return False
        # A file that isn't from us stays where it is.
        return _is_ours(root, path, old) or not _on_stick(root, path).exists()

    for i, t in enumerate(tracks):
        if t.source.suffix.lower() not in PLAYABLE:
            report.unplayable.append(t.name)
            continue
        sid = source_id(t.source)
        before = old.entries.get(sid)
        try:
            st = long_path(t.source).stat()
            size, mtime_ns = st.st_size, st.st_mtime_ns
        except OSError:
            # The music drive may just not be connected: a good copy on the stick stays.
            if before is None or before.size < 0:
                report.failed.append(f"{t.name}: the file isn't there any more")
                continue
            size, mtime_ns = before.size, before.mtime_ns
        if size > MAX_FAT32_BYTES:
            report.too_big.append(t.name)
            continue
        content = ""
        if before is None or (before.size, before.mtime_ns) != (size, mtime_ns):
            try:
                content = _content_id(long_path(t.source))
            except OSError as e:
                report.failed.append(f"{t.name}: {e.strerror or e}")
                continue
            # The same file from another place (the library moved, another drive letter),
            # or with only its date changed.
            found = by_content.get(content, "")
            sid_there = by_path.get(found.casefold())
            before = old.entries.get(sid_there) if sid_there else None
            if before is not None and before.size not in (size, -1):  # -1: pulled out just then
                before = None
        same = (
            before is not None
            and before.on_stick.casefold() not in taken
            and pdb.analyze_path(before.on_stick) not in taken
            and _is_ours(root, before.on_stick, old)
            and pdb.names_fit(before.on_stick)  # until D-060 names could be longer
        )
        if before is not None and same:
            path = before.on_stick  # stays put, also when the artist's name was corrected
            old.entries[sid] = before
        else:
            ext = t.source.suffix.lower()
            folder = f"/Contents/{safe_name(t.artist)}/{safe_name(t.album, 'UnknownAlbum')}"
            end, n = ext, 2
            while True:  # the ending, and the number if one is needed, stay whole
                stem = safe_name(t.source.stem, "Track", pdb.MAX_NAME - len(end))
                path = f"{folder}/{stem}{end}"
                if free(path, sid):
                    break
                end, n = f" ({n}){ext}", n + 1
            if not content:  # unchanged in the library, but gone from the stick
                try:
                    content = _content_id(long_path(t.source))
                except OSError:
                    report.failed.append(f"{t.name}: the file isn't there any more")
                    continue
        taken |= {path.casefold(), pdb.analyze_path(path)}
        out.append(_Planned(i, t, sid, path, size, mtime_ns, same, content))
    return out


@dataclass
class Changes:
    """What an export would do to the stick (for the preview)."""

    copy_bytes: int
    copy_tracks: int
    remove_tracks: int
    need_bytes: int


def _changes(plan: Sequence[_Planned], old: _Marker) -> Changes:
    new = [p for p in plan if not p.same]
    copy = sum(p.size for p in new)
    stays = {p.path.casefold() for p in plan}
    gone = [e for e in old.entries.values() if e.on_stick.casefold() not in stays]
    return Changes(copy, len(new), len(gone), copy + len(new) * EXTRA_PER_TRACK + EXTRA_FIXED)


def changes(root: Path, tracks: Sequence[ExportTrack]) -> Changes:
    old = _read_marker(root)
    return _changes(_plan(root, tracks, old, Report()), old)


def _analysis_files(path: str) -> tuple[str, str]:
    dat = pdb.analyze_path(path)
    return dat, dat.removesuffix(".DAT") + ".EXT"


def export(
    root: Path,
    tracks: Sequence[ExportTrack],
    playlists: Sequence[tuple[str, Sequence[int]]],
    *,
    tag_columns: Sequence[str] = (),
    protected: Iterable[Path] = (),
    today: date | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    checkpoint: Callable[[], None] | None = None,
) -> Report:
    """Write `tracks` and `playlists` (name, indexes into `tracks`) to the stick `root`.

    With `tag_columns` the tracks' tags go on it too, in these columns.

    `checkpoint` is called often and may raise to stop: the stick then keeps its earlier
    database, and the next export goes on where this one stopped.
    """
    check_stick(root, protected)
    try:
        return _export(root, tracks, playlists, tag_columns, today or date.today(), progress,
                       checkpoint or (lambda: None))  # fmt: skip
    except OSError as e:
        if not root.is_dir():
            raise ExportError(
                "The stick was pulled out. Plug it in and export again: "
                "what's already copied is kept."
            ) from e
        raise ExportError(f"Can't write to the stick: {e.strerror or e}.") from e


def _export(
    root: Path,
    tracks: Sequence[ExportTrack],
    playlists: Sequence[tuple[str, Sequence[int]]],
    tag_columns: Sequence[str],
    day: date,
    progress: Callable[[int, int, str], None] | None,
    checkpoint: Callable[[], None],
) -> Report:
    report = Report()
    pioneer = root / "PIONEER"
    old = _read_marker(root)
    plan = _plan(root, tracks, old, report)
    if not plan:
        raise ExportError(
            "None of these tracks can go onto the stick (files missing, or in a format "
            "the player can't play). The stick wasn't changed."
        )
    need = _changes(plan, old).need_bytes
    free = shutil.disk_usage(root).free
    if need > free:
        raise ExportError(
            f"Not enough room on the stick: {need / 1e9:.1f} GB needed, "
            f"{free / 1e9:.1f} GB free. Choose fewer playlists or a bigger stick."
        )

    entries = {p.id: _Entry(p.path) for p in plan}
    for p in plan:
        if p.same:
            entries[p.id] = replace(old.entries[p.id], size=p.size, mtime_ns=p.mtime_ns)
    files: dict[str, list[str]] = {}
    for p in plan:
        files[p.path] = [p.content] if p.content else old.files.get(p.path, [])
        files |= {f: [] for f in _analysis_files(p.path)}

    def save_list(names: Sequence[str], finished: bool = False) -> None:
        listed, content = entries, files
        if not finished:  # while files are changing, the earlier list stays part of it
            listed = {**old.entries, **entries}
            content = {
                f: sorted({*old.files.get(f, []), *files.get(f, [])})
                for f in {**old.files, **files}
            }
        data: dict[str, Any] = {
            "app": "Cratewise", "version": 2, "date": day.isoformat(),
            "playlists": list(names), "files": dict(sorted(content.items())),
            "covers": covers if finished else {**old.covers, **covers},
            "tracks": [
                {"id": i, "on_stick": e.on_stick, "size": e.size, "mtime_ns": e.mtime_ns,
                 "analysis_key": e.analysis_key, "bpm": e.bpm, "grid": e.grid,
                 "cues": e.cues}
                for i, e in listed.items()
            ],
        }  # fmt: skip
        text = json.dumps(data, ensure_ascii=False, indent=1)
        _write_atomic(pioneer / MARKER, text.encode("utf-8"))

    covers: dict[str, int] = {}  # hash of the picture -> artwork id
    checkpoint()
    save_list([])
    for name in old.files:  # half-copied when the stick was pulled out
        half = _on_stick(root, name)
        with contextlib.suppress(OSError):
            half.with_name(half.name + PART).unlink(missing_ok=True)

    db = pdb.Database(day=day)
    artists, albums, genres, labels, keys = _Ids(), _Ids(), _Ids(), _Ids(), _Ids()
    written: dict[int, int] = {}  # index in `tracks` -> track id on the stick
    album_artist: dict[int, int] = {}
    try:
        for n, p in enumerate(plan):
            t = p.track
            checkpoint()
            if progress:
                progress(n, len(plan), t.name)
            entry = entries[p.id]
            dat, ext = _analysis_files(p.path)
            try:
                if not p.same:
                    if _copy(t.source, _on_stick(root, p.path), checkpoint) != p.size:
                        raise _SourceError("the file changed while it was copied")
                    entry.size, entry.mtime_ns, entry.analysis_key = p.size, p.mtime_ns, ""
                have = all(_on_stick(root, f).is_file() for f in (dat, ext))
                fresh = have and t.analysis_key and entry.analysis_key == t.analysis_key
                if fresh and entry.cues != _cues_key(t):  # only the cues are new
                    fresh = _swap_cues(root, dat, ext, t, entry)
                if not fresh:
                    try:
                        a = t.analyse() if t.analyse else Analysis(np.zeros(1, np.float32), 44100)
                    except Exception as e:
                        raise _SourceError(str(e) or type(e).__name__) from e
                    made = anlz.build(
                        p.path, a.samples, a.rate, a.beats, t.total_samples, _checked(t)
                    )
                    entry.bpm, entry.grid = a.bpm or t.bpm, a.grid if a.beats else ""
                    del a
                    _write_atomic(_on_stick(root, dat), made.dat)
                    _write_atomic(_on_stick(root, ext), made.ext)
                    entry.analysis_key, entry.cues = t.analysis_key, _cues_key(t)
            except _SourceError as e:
                report.failed.append(f"{t.name}: {e}")
                entries.pop(p.id)
                continue
            if p.same:
                report.skipped_same += 1
            else:
                report.copied += 1
            if entry.grid == "rekordbox":
                report.grids_rekordbox += 1
            elif entry.grid == "hand":
                report.grids_hand += 1
            elif entry.grid:
                report.grids_own += 1
            else:
                report.without_grid.append(t.name)

            report.with_cues += bool(t.cues)
            tid = len(written) + 1
            written[p.index] = tid
            a_id, al_id = artists.get(t.artist), albums.get(t.album)
            if al_id:
                album_artist.setdefault(al_id, a_id)
            db.tracks.append(
                pdb.track_row(
                    pdb.Track(
                        id=tid, title=t.title, file_path=p.path,
                        filename=PurePosixPath(p.path).name, analyze_path=dat,
                        artist_id=a_id, album_id=al_id, genre_id=genres.get(t.genre),
                        label_id=labels.get(t.label), key_id=keys.get(t.key),
                        artwork_id=_cover(root, t, covers, files, old),
                        sample_rate=t.sample_rate, sample_depth=t.sample_depth,
                        bitrate=t.bitrate, file_size=p.size, duration_s=round(t.duration_s),
                        tempo=entry.bpm, year=t.year, mix_name=t.mix, comment=t.comment,
                        file_type=pdb.FILE_TYPES.get(t.source.suffix.lower().lstrip("."), 0),
                        date_added=day.isoformat(), analyze_date=day.isoformat(),
                    )
                )
            )  # fmt: skip
            report.tracks += 1
        checkpoint()
    except BaseException:
        # Remember what is complete, so the next export goes on from here.
        with contextlib.suppress(OSError):
            save_list([])
        raise

    def rows(ids: _Ids, originals: Sequence[str]) -> list[tuple[int, str]]:
        first: dict[int, str] = {}
        for name in originals:
            if name:
                first.setdefault(ids.get(name), name)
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
        listed = [written[i] for i in members if i in written]
        db.entries.extend(pdb.entry_row(n, tid, p_id) for n, tid in enumerate(listed, start=1))

    db.artwork = [pdb.artwork_row(n, _cover_files(n)[0]) for n in sorted(covers.values())]

    names = [name for name, _ in playlists]
    save_list(names)
    database = db.build()
    # A player doesn't complain about a wrong database, it freezes. So look before writing.
    if wrong := pdb.problems(database):
        raise ExportError(
            "Cratewise made a faulty list for the player and didn't put it on the stick: "
            f"{wrong[0]}. Please report this."
        )
    tagged = b""
    if tag_columns:
        tagged = tags.build(tag_columns, {written[i]: tracks[i].tags for i in written})
        if wrong := tags.problems(tagged, set(written.values())):
            raise ExportError(
                "Cratewise made a faulty tag list for the player and changed nothing: "
                f"{wrong[0]}. Please report this, and export without tags."
            )
    # Tags name tracks by number: never leave old ones beside a new list of tracks.
    (pioneer / "rekordbox" / tags.FILE).unlink(missing_ok=True)
    _write_atomic(pioneer / "rekordbox" / "export.pdb", database)
    if tagged:
        _write_atomic(pioneer / "rekordbox" / tags.FILE, tagged)
    _set_aside(pioneer / "rekordbox")

    # The new database is in place: now what it no longer mentions can go.
    # Files of tracks that couldn't be read this time stay: maybe they can next time.
    keep = {f.casefold() for f in files}
    for name in sorted(set(old.files) - set(files)):
        gone = name.casefold() not in keep and _remove(root, name, old)
        report.removed += gone and name.startswith("/Contents/")
    save_list(names, finished=True)
    if progress:
        progress(len(plan), len(plan), "")
    return report


def _set_aside(folder: Path) -> None:
    """Rekordbox's own copies of the list, made when it saw the stick, are now out of date, and
    newer players would show them. Renamed, not deleted; Rekordbox makes them again."""
    for name in REKORDBOX_COPIES:
        with contextlib.suppress(OSError):
            if (folder / name).is_file():
                (folder / name).replace(folder / f"{name}.old")


def _cover_files(number: int) -> tuple[str, str]:
    """Small and large picture, named and sorted into folders as Rekordbox does."""
    base = f"/PIONEER/Artwork/{number // 20 + 1:05d}/a{number}"
    return f"{base}.jpg", f"{base}_m.jpg"


def _cover(
    root: Path,
    t: ExportTrack,
    covers: dict[str, int],
    files: dict[str, list[str]],
    old: _Marker,
) -> int:
    """Put the track's cover on the stick; its artwork id, 0 without one."""
    if t.cover is None:
        return 0
    try:
        small = t.cover(80)
        big = t.cover(240) if small else None
    except Exception:  # a broken picture must not stop the export
        return 0
    if not small:
        return 0
    digest = hashlib.sha256(small).hexdigest()
    if digest in covers:
        return covers[digest]
    # A picture keeps its number at a re-export, and a new one never gets a number that was
    # used: so a cover the earlier database points at never changes under it.
    number = old.covers.get(digest, 0)
    if not number:
        number = max([0, *old.covers.values(), *covers.values()]) + 1
        while any(_on_stick(root, f).exists() for f in _cover_files(number)):
            number += 1  # not from us, or left over from a stick pulled out half-way
    for path, data in zip(_cover_files(number), (small, big or small), strict=True):
        files[path] = []
        target = _on_stick(root, path)
        if not (target.is_file() and target.stat().st_size == len(data)):
            _write_atomic(target, data)
    covers[digest] = number
    return number
