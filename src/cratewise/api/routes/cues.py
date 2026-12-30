"""Hot cues, memory points and loops (M34, docs/PLAN_CUES.md)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths, load_config
from cratewise.core import cues, grids, loops, relief, transitions
from cratewise.core.audio import DecodeError
from cratewise.core.playlist_export import song_label
from cratewise.core.plugins import AnalyzerError
from cratewise.core.usb import rekordbox
from cratewise.paths import long_path

router = APIRouter(prefix="/api/tracks/{track_id}", tags=["cues"])
all_router = APIRouter(prefix="/api/cues", tags=["cues"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Prepare = Callable[[], dict[str, Any]]


class Cue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["hot", "memory"]
    slot: int | None = None
    time_ms: int
    end_ms: int | None = None
    beats: float | None = None
    color: str
    name: str = Field(default="", max_length=200)


class Cues(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cues: list[Cue] = Field(max_length=cues.HOT_SLOTS + cues.MAX_MEMORY)
    was: list[Cue] | None = Field(default=None, max_length=100)


class Grid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # [first beat in ms, BPM, its place in the bar]; None: back to the grid that is found
    sections: list[list[float]] | None = Field(max_length=grids.MAX_SECTIONS)
    was: list[list[float]] | None = Field(default=None, max_length=grids.MAX_SECTIONS)


class Loop(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    beats: float | None = Field(default=None, gt=0, le=64)
    folder: str = Field(min_length=1)


def _track(conn: sqlite3.Connection, track_id: int) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT id, path, mtime_ns, coalesce(bpm, tag_bpm, 0) AS bpm FROM tracks WHERE id = ?",
        (track_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    return row


@all_router.get("/counts")
def cues_counts(conn: Conn) -> dict[int, int]:
    return cues.counts(conn)


@router.get("/cues")
def cues_get(track_id: int, conn: Conn) -> dict[str, Any]:
    _track(conn, track_id)
    return {"cues": cues.of_track(conn, track_id)}


@router.put("/cues")
def cues_put(track_id: int, body: Cues, conn: Conn) -> dict[str, Any]:
    """Replace the song's cues. Undo is the same call with the list from before."""
    try:
        saved = cues.save(
            conn, track_id, [c.model_dump() for c in body.cues],
            None if body.was is None else [c.model_dump() for c in body.was],
        )  # fmt: skip
    except cues.CuesChanged as e:
        raise HTTPException(409, str(e)) from e
    except cues.CueError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return {"cues": saved}


def beats_of(track_id: int, conn: sqlite3.Connection, paths: AppPaths) -> Prepare:
    """What prepares the song, free of the database: it may run in another thread."""
    row = _track(conn, track_id)
    usb = load_config(paths.config_file).usb
    folder = None
    if usb.rekordbox_grids:
        own = usb.rekordbox_folder
        folder = Path(own) if own else rekordbox.default_folder()
    by_hand = grids.of_track(conn, track_id)
    path, mtime_ns, bpm = Path(row["path"]), int(row["mtime_ns"] or 0), float(row["bpm"])

    def run() -> dict[str, Any]:
        try:
            return cues.prepare(
                path, paths.data_dir / "cue-cache", track_id, mtime_ns, bpm, folder, by_hand
            )
        except (DecodeError, AnalyzerError, OSError) as e:
            raise HTTPException(422, f"Can't read the audio: {e}") from e

    return run


@router.get("/beats")
def beats_get(track_id: int, conn: Conn, paths: Paths) -> dict[str, Any]:
    """The waveform in detail and the beat grid. A few seconds the first time."""
    prepare = beats_of(track_id, conn, paths)
    with cues.someone_waits():
        d = prepare()
    if source := grids.source_of(conn, track_id):  # `kept`: what a change has to know of
        d = {**d, "kept": True, "grid": "rekordbox" if source == "rekordbox" else "hand"}
    if d["capped"]:  # only the first minutes were read, but cues can be anywhere
        row = conn.execute("SELECT duration_s FROM tracks WHERE id = ?", (track_id,)).fetchone()
        seconds = max(float(row["duration_s"] or 0) if row else 0.0, d["seconds"])
        by_hand = grids.of_track(conn, track_id)
        beats = (
            grids.in_ms(by_hand, seconds) if by_hand
            else transitions.go_on(d["beats"], d["bpm"], seconds)
        )  # fmt: skip
        d = {**d, "seconds": seconds, "beats": beats}
    return d


@router.put("/grid")
def grid_put(track_id: int, body: Grid, conn: Conn) -> dict[str, Any]:
    """The song's beat grid, set by hand. Undo is the same call with the one from before."""
    try:
        saved = grids.save(conn, track_id, body.sections, body.was, check=True)
    except grids.GridChanged as e:
        raise HTTPException(409, str(e)) from e
    except grids.GridError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return {
        "sections": grids.as_lists(saved) if saved else None,
        "bpm": float(_track(conn, track_id)["bpm"]),
        "again": grids.to_measure(conn, track_id),
    }


@router.get("/relief")
def relief_get(track_id: int, conn: Conn, paths: Paths) -> dict[str, Any]:
    """How loud every pitch is at every moment, for the song as a landscape. Kept once made."""
    path = Path(_track(conn, track_id)["path"])
    if not long_path(path).is_file():
        raise HTTPException(404, "The file can't be found.")
    try:
        return relief.of_file(path, paths.data_dir / "relief-cache")
    except (DecodeError, OSError) as e:
        raise HTTPException(422, f"Can't read the audio: {e}") from e


@router.post("/loop")
def loop_save(track_id: int, body: Loop, conn: Conn, paths: Paths) -> dict[str, str]:
    """A piece of the song as a new WAV in a folder outside the library (S6)."""
    if body.end_ms <= body.time_ms:
        raise HTTPException(400, "The loop ends before it starts.")
    row = conn.execute(
        "SELECT path, filename, artist, title, mix, key_camelot, is_lossless FROM tracks"
        " WHERE id = ?", (track_id,),
    ).fetchone()  # fmt: skip
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    try:
        folder = loops.check_folder(conn, body.folder)
        with cues.someone_waits():
            bpm = float(beats_of(track_id, conn, paths)()["bpm"] or 0)
            seconds, tempo = loops.length(body.time_ms, body.end_ms, body.beats, bpm)
            song = song_label(row["artist"], row["title"], row["mix"]) if row["title"] else ""
            song = song.replace(" \N{EN DASH} ", " - ", 1) or Path(row["filename"]).stem
            title = loops.name(song, body.time_ms, body.beats, tempo, row["key_camelot"])
            file = loops.save(
                Path(row["path"]), folder, title, body.time_ms, seconds, bool(row["is_lossless"])
            )
    except loops.LoopError as e:
        raise HTTPException(400, str(e)) from e
    return {"name": file.name, "path": str(file)}
