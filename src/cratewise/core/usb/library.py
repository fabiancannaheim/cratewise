"""From playlists to a stick: which files, which values, which beat grid.

The library and Rekordbox's analysis files are only read. Values are the ones Cratewise
shows (the user's own edits win); the genre comes from the own genre tree.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from cratewise.config import Config
from cratewise.core import artwork, club, grids, keys, playlist_match, playlists
from cratewise.core.audio import MAX_DECODE_SECONDS, WHOLE_SECONDS
from cratewise.core.cues import of_track as cues_of
from cratewise.core.usb import anlz, grid, history, rekordbox, sticks
from cratewise.core.usb import export as usb
from cratewise.core.usb.export import Analysis, ExportError, ExportTrack
from cratewise.paths import long_path

# Part of every track's analysis key: raise it when grids or waveforms change, so the
# next export makes them again.
ANALYSIS_VERSION = 2  # 2: a beat at the very start counts (D-072)
# The colours of the cue page as the nearest ones in Rekordbox's palette: number, r, g, b.
CUE_COLORS = {
    "green": (0x16, 0x28, 0xE2, 0x14), "aqua": (0x09, 0x00, 0xE0, 0xFF),
    "blue": (0x01, 0x30, 0x5A, 0xFF), "purple": (0x38, 0xB4, 0x32, 0xFF),
    "pink": (0x2D, 0xFF, 0x12, 0x7B), "red": (0x2A, 0xE6, 0x28, 0x28),
    "orange": (0x26, 0xE0, 0x64, 0x1B), "yellow": (0x20, 0xC3, 0xAF, 0x04),
}  # fmt: skip
# From a song and the grid set by hand, if there is one, to what reads its sound.
Analyser = Callable[[sqlite3.Row, "Sequence[grids.Section] | None"], Callable[[], Analysis]]
MIN_GRID_CONFIDENCE = 0.6  # below: no grid is better than one that's off

__all__ = ["ExportError", "find_stick", "gather", "preview", "protected_folders", "run"]


@dataclass
class Selection:
    ids: list[int] = field(default_factory=list)  # in the library, same order as tracks
    tracks: list[ExportTrack] = field(default_factory=list)
    playlists: list[tuple[str, list[int]]] = field(default_factory=list)
    swapped: list[str] = field(default_factory=list)  # another copy, as the player can't play
    instead_of: dict[int, int] = field(default_factory=dict)  # that copy -> the playlist's file
    left_out: list[str] = field(default_factory=list)  # the user wants no songs with faults
    missing: int = 0  # songs of the playlists that aren't in the library


def protected_folders(conn: sqlite3.Connection, data_dir: Path) -> list[Path]:
    return [data_dir, *(Path(r[0]) for r in conn.execute("SELECT path FROM library_roots"))]


def find_stick(
    conn: sqlite3.Connection, data_dir: Path, path: str, stick_id: str | None = None
) -> sticks.Stick:
    """The plugged-in stick with this path, if it can be used. Never any other folder.
    With `stick_id`: only the one the user chose, not another in the same USB port."""
    for s in sticks.list_sticks(protected_folders(conn, data_dir)):
        if s.path == path:
            if stick_id is not None and s.id != stick_id:
                raise ExportError(
                    "That's another stick than the one you chose. Choose it again to use it."
                )
            if s.problem:
                raise ExportError(s.problem)
            return s
    raise ExportError("The stick isn't there any more. Plug it in and choose it again.")


def rekordbox_key(camelot: str | None) -> str:
    if not camelot:
        return ""
    try:
        pitch, minor = keys.from_camelot(camelot)
    except (ValueError, StopIteration):
        return ""
    return keys.key_name(pitch, minor).split()[0] + ("m" if minor else "")


def _playable_copy(conn: sqlite3.Connection, track_id: int) -> int | None:
    """A copy of the same song (duplicate search) in a format the player reads."""
    marks = ",".join("?" * len(usb.PLAYABLE))
    row = conn.execute(
        f"""SELECT t.id FROM duplicate_members a
            JOIN duplicate_members b ON b.group_id = a.group_id AND b.track_id != a.track_id
            JOIN duplicate_groups g ON g.id = a.group_id AND g.status != 'ignored'
            JOIN tracks t ON t.id = b.track_id AND t.status = 'present'
            JOIN library_roots r ON r.id = t.root_id AND r.enabled = 1
            WHERE a.track_id = ? AND '.' || lower(ltrim(t.ext, '.')) IN ({marks})
            ORDER BY t.is_lossless DESC, t.bitrate_kbps DESC, t.id LIMIT 1""",
        (track_id, *sorted(usb.PLAYABLE)),
    ).fetchone()
    return int(row[0]) if row else None


def _playable(path: str) -> bool:
    return Path(path).suffix.lower() in usb.PLAYABLE


def gather(
    conn: sqlite3.Connection,
    playlist_ids: list[int],
    uncertain: bool,
    analyser: Analyser | None = None,
    cache_dir: Path | None = None,
    cues: bool = False,
    leave_out: club.LeaveOut = "none",
) -> Selection:
    """The files of these playlists, each once, in playlist order."""
    sel = Selection()
    faulty = club.flagged(conn, leave_out)
    index: dict[int, int] = {}  # track id -> position in sel.tracks
    for pid in dict.fromkeys(playlist_ids):
        p = playlists.get_playlist(conn, pid)
        if p is None:
            raise ExportError("One of the playlists doesn't exist any more.")
        members: list[int] = []
        for it in playlist_match.match_playlist(conn, pid):
            m = it["match"]
            wanted = m["status"] in ("owned", "owned_edit") or (
                uncertain and m["status"] == "uncertain"
            )
            if not wanted or m["track"] is None:
                sel.missing += 1
                continue
            tid, path = int(m["track"]["id"]), m["track"]["path"]
            if not _playable(path) and (other := _playable_copy(conn, tid)) is not None:
                if other not in index and other not in faulty:
                    sel.swapped.append(_song(it))
                sel.instead_of[other] = tid
                tid = other
            if tid in faulty:
                if (name := _song(it)) not in sel.left_out:
                    sel.left_out.append(name)
                continue
            if tid not in index:
                index[tid] = len(sel.tracks)
                sel.ids.append(tid)
                sel.tracks.append(_track(conn, tid, analyser, cache_dir, cues))
            members.append(index[tid])
        sel.playlists.append((p["name"], members))
    return sel


def _song(item: dict[str, Any]) -> str:
    return f"{item['artist'] or '?'} - {item['title'] or '?'}"


def _track(
    conn: sqlite3.Connection,
    track_id: int,
    analyser: Analyser | None,
    cache_dir: Path | None,
    with_cues: bool = False,
) -> ExportTrack:
    t = conn.execute(
        "SELECT t.*, g.source AS grid_source FROM tracks t"
        " LEFT JOIN track_grids g ON g.track_id = t.id WHERE t.id = ?", (track_id,),
    ).fetchone()  # fmt: skip
    genre = conn.execute(
        "SELECT g.name FROM track_genres tg JOIN genres g ON g.id = tg.genre_id"
        " WHERE tg.track_id = ? AND tg.shown = 1 ORDER BY tg.confidence DESC,"
        " tg.share DESC, g.name LIMIT 1",
        (track_id,),
    ).fetchone()
    source = Path(t["path"])
    title = t["title"] or source.stem
    bpm = float(t["bpm"] or t["tag_bpm"] or 0.0)
    rate = int(t["sample_rate"] or 44100)
    seconds = float(t["duration_s"] or 0.0)

    by_hand = grids.of_track(conn, track_id)

    def cover(size: int) -> bytes | None:
        if cache_dir is None or not t["has_artwork"]:
            return None
        found = artwork.thumbnail(cache_dir, track_id, source, t["mtime_ns"], 512)
        return artwork.make_thumbnail(found.read_bytes(), size) if found else None

    return ExportTrack(
        source=source,
        title=f"{title} ({t['mix']})" if t["mix"] else title,
        artist=t["artist"] or "",
        album=t["album"] or "",
        genre=genre[0] if genre else (t["genre_tag"] or ""),
        label=t["label"] or "",
        key=rekordbox_key(t["key_camelot"]),
        mix=t["mix"] or "",
        year=int(t["year"] or 0),
        bpm=bpm,
        duration_s=seconds,
        bitrate=int(t["bitrate_kbps"] or 0),
        sample_rate=rate,
        sample_depth=int(t["bit_depth"] or 16),
        total_samples=round(seconds * rate),
        analyse=analyser(t, by_hand) if analyser else None,
        analysis_key=f"{ANALYSIS_VERSION}/{bpm:.2f}"
        + (f"/hand-{grids.mark(by_hand)}" if by_hand else "")
        # Up to 2026-12 only the first ten minutes were read (D-088).
        + ("/whole" if seconds >= MAX_DECODE_SECONDS - 1 else ""),
        cover=cover,
        tags=_tags(conn, track_id),
        cues=_cues(conn, track_id, source, seconds) if with_cues else (),
    )


def _cues(conn: sqlite3.Connection, track_id: int, source: Path, seconds: float) -> list[anlz.Cue]:
    found = cues_of(conn, track_id)
    if not found:
        return []
    try:
        late = round(grid.mp3_offset_s(source) * 1000)  # as for the beats
    except OSError:
        return []  # the file isn't there: the export says so
    return [
        anlz.Cue(
            time_ms=c["time_ms"] + late, slot=c["slot"],
            end_ms=None if c["end_ms"] is None else c["end_ms"] + late, beats=c["beats"],
            name=c["name"], color=(0, 0, 0, 0) if c["slot"] is None else CUE_COLORS[c["color"]],
        )
        for c in found
        if not seconds or c["time_ms"] < seconds * 1000
    ]  # fmt: skip


def tag_columns(conn: sqlite3.Connection) -> list[str]:
    """Genre and the label lists: the four columns a player has. None is left for own tags."""
    names = [
        r[0]
        for r in conn.execute("SELECT name FROM label_sets WHERE key != 'own' ORDER BY id LIMIT 3")
    ]
    return ["Genre", *names]


# Above nearly every song here, so as a tag it would find everything.
TOO_BROAD = "electronic"


def _tags(conn: sqlite3.Connection, track_id: int) -> list[tuple[str, str]]:
    """With each genre also the wider ones above it: "House" finds Deep House and Tech House."""
    return [
        *(("Genre", r[0]) for r in conn.execute(
            "SELECT DISTINCT g.name FROM track_genres tg"
            " JOIN genre_closure c ON c.descendant_id = tg.genre_id"
            " JOIN genres g ON g.id = c.ancestor_id"
            " WHERE tg.track_id = ? AND tg.shown = 1 AND (c.depth = 0 OR g.name_norm != ?)"
            " ORDER BY g.name", (track_id, TOO_BROAD))),
        *((r[0], r[1]) for r in conn.execute(
            "SELECT s.name, l.name FROM track_labels tl JOIN labels l ON l.id = tl.label_id"
            " JOIN label_sets s ON s.id = l.set_id WHERE tl.track_id = ? AND tl.shown = 1"
            " AND s.key != 'own'", (track_id,))),
    ]  # fmt: skip


def _make_analyser(
    library: rekordbox.Library,
) -> Analyser:
    def for_track(
        t: sqlite3.Row, by_hand: Sequence[grids.Section] | None
    ) -> Callable[[], Analysis]:
        def analyse() -> Analysis:
            from cratewise.core.audio import decode

            path = Path(t["path"])
            audio = decode(long_path(path), WHOLE_SECONDS)
            x, rate = audio.samples, audio.sample_rate
            offset = grid.mp3_offset_s(path)
            late = np.concatenate([np.zeros(round(offset * rate), np.float32), x])
            if by_hand:
                end = len(late) / rate
                if audio.capped:
                    end = max(end, float(t["duration_s"] or 0.0) + offset)
                source = "hand" if t["grid_source"] == "user" else "rekordbox"
                tempo = grids.main_bpm(by_hand, float(t["duration_s"] or 0.0))
                return Analysis(late, rate, grids.beats(by_hand, end, offset), tempo, source)
            if beats := library.beats(path.name, x, rate):
                return Analysis(late, rate, beats, beats[0].bpm, "rekordbox")
            bpm = float(t["bpm"] or t["tag_bpm"] or 0.0)
            g = grid.find(x[: MAX_DECODE_SECONDS * rate], rate, bpm)  # enough to find it
            if g is None or g.confidence < MIN_GRID_CONFIDENCE:
                return Analysis(late, rate, bpm=bpm)
            g = grid.shifted(g, offset)
            end = len(late) / rate
            if audio.capped:  # an even longer one: the beats go on to its end
                end = max(end, float(t["duration_s"] or 0.0) + offset)
            return Analysis(late, rate, g.beats(end), g.bpm, "own")

        return analyse

    return for_track


def preview(
    conn: sqlite3.Connection,
    data_dir: Path,
    playlist_ids: list[int],
    stick: str | None,
    uncertain: bool,
    leave_out: club.LeaveOut = "none",
) -> dict[str, Any]:
    sel = gather(conn, playlist_ids, uncertain, leave_out=leave_out)
    unplayable = [t.name for t in sel.tracks if not _playable(str(t.source))]
    good = [t for t in sel.tracks if _playable(str(t.source))]
    out: dict[str, Any] = {
        "tracks": len(good), "missing": sel.missing, "swapped": sel.swapped,
        "unplayable": unplayable, "without_bpm": [t.name for t in good if not t.bpm],
        "left_out": sel.left_out, "changes": None,
    }  # fmt: skip
    if stick:
        found = find_stick(conn, data_dir, stick)
        c = usb.changes(Path(found.path), sel.tracks)
        out["changes"] = {
            "copy_bytes": c.copy_bytes, "copy_tracks": c.copy_tracks,
            "remove_tracks": c.remove_tracks, "fits": c.need_bytes <= found.free_bytes,
        }  # fmt: skip
    return out


def run(
    conn: sqlite3.Connection,
    cfg: Config,
    data_dir: Path,
    params: dict[str, Any],
    *,
    checkpoint: Callable[[], None],
    progress: Callable[[int, int | None], None],
    phase: Callable[[str], None],
    error: Callable[..., None],
) -> dict[str, Any]:
    stick = find_stick(conn, data_dir, params["stick"], params["stick_id"])
    folder = None
    if cfg.usb.rekordbox_grids:
        own = cfg.usb.rekordbox_folder
        folder = Path(own) if own else rekordbox.default_folder()
    analyser = _make_analyser(rekordbox.read_library(folder))
    sel = gather(
        conn,
        params["playlists"],
        bool(params.get("uncertain")),
        analyser,
        data_dir / "artwork-cache",
        cues=bool(params.get("cues")),
        leave_out=params.get("leave_out") or "none",
    )
    usb.check_stick(Path(stick.path), protected_folders(conn, data_dir))
    kept = history.keep(conn, Path(stick.path), stick.id)  # the export replaces the list

    def step(done: int, total: int, name: str) -> None:
        if name:
            phase(f"Writing {name}")
        progress(done, total)

    r = usb.export(
        Path(stick.path), sel.tracks, sel.playlists,
        tag_columns=tag_columns(conn) if params.get("tags") else (),
        protected=protected_folders(conn, data_dir), progress=step, checkpoint=checkpoint,
    )  # fmt: skip
    for text in r.failed:
        error(text)
    return {
        "stick": stick.name, "playlists": len(sel.playlists), "tracks": r.tracks,
        "copied": r.copied, "already_there": r.skipped_same, "removed": r.removed,
        "with_cues": r.with_cues, "history": kept,
        "grids_rekordbox": r.grids_rekordbox, "grids_own": r.grids_own, "grids_hand": r.grids_hand,
        "without_grid": r.without_grid, "unplayable": r.unplayable, "too_big": r.too_big,
        "swapped": sel.swapped, "left_out": sel.left_out, "failed": len(r.failed),
        "missing": sel.missing,
    }  # fmt: skip
