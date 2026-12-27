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
from cratewise.core import cues
from cratewise.core.audio import DecodeError
from cratewise.core.plugins import AnalyzerError
from cratewise.core.usb import rekordbox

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
    path, mtime_ns, bpm = Path(row["path"]), int(row["mtime_ns"] or 0), float(row["bpm"])

    def run() -> dict[str, Any]:
        try:
            return cues.prepare(path, paths.data_dir / "cue-cache", track_id, mtime_ns, bpm, folder)
        except (DecodeError, AnalyzerError, OSError) as e:
            raise HTTPException(422, f"Can't read the audio: {e}") from e

    return run


@router.get("/beats")
def beats_get(track_id: int, conn: Conn, paths: Paths) -> dict[str, Any]:
    """The waveform in detail and the beat grid. A few seconds the first time."""
    prepare = beats_of(track_id, conn, paths)
    with cues.someone_waits():
        return prepare()
