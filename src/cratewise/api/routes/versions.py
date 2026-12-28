"""Versions of an own track (S4). Audio files are only read; notes live in the database."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.api.routes.reference import audio_file
from cratewise.config import AppPaths
from cratewise.core import versions
from cratewise.core.audio import DecodeError
from cratewise.db.connection import utc_now
from cratewise.paths import long_path

router = APIRouter(prefix="/api/versions", tags=["versions"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new: str
    old: str | None = None


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    song: str = Field(min_length=1, max_length=500)
    version: str = Field(max_length=500)
    at_ms: int = Field(ge=0, le=86_400_000)
    text: str = Field(min_length=1, max_length=2000)
    done: bool = False


class Done(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done: bool


@router.get("")
def versions_list(folder: str, conn: Conn) -> dict[str, Any]:
    """The tracks in a folder of bounces, each with its versions."""
    path = Path(folder)
    if not path.is_absolute() or not long_path(path).is_dir():
        raise HTTPException(404, "This folder can't be found.")
    try:
        found = versions.find(path)
    except OSError as e:
        raise HTTPException(403, "This folder can't be opened.") from e
    waiting = versions.open_notes(conn)
    for song in found["songs"]:
        song["notes"] = waiting.get(song["key"], 0)
    return found


@router.post("/measure")
def versions_measure(body: Pair, paths: Paths) -> dict[str, bool]:
    """Reads one file, so that the page can say how far it is."""
    _measured(body.new, paths)
    return {"ok": True}


@router.post("/compare")
def versions_compare(body: Pair, paths: Paths) -> dict[str, Any]:
    new = _measured(body.new, paths)
    return versions.compare(new, _measured(body.old, paths) if body.old else None)


def _measured(name: str, paths: AppPaths) -> dict[str, Any]:
    path = audio_file(name)
    try:
        return versions.measure(path, paths.data_dir / "version-cache")
    except DecodeError as e:
        raise HTTPException(415, f"{path.name}: {e}") from e


@router.get("/notes")
def notes_list(song: str, conn: Conn) -> list[dict[str, Any]]:
    return versions.notes(conn, song)


@router.post("/notes")
def notes_add(body: Note, conn: Conn) -> list[dict[str, Any]]:
    """Also the undo of taking one away."""
    versions.add_note(conn, now=utc_now(), **body.model_dump())
    return versions.notes(conn, body.song)


@router.patch("/notes/{note}")
def notes_change(note: int, body: Done, conn: Conn) -> dict[str, bool]:
    if not versions.tick_note(conn, note, body.done):
        raise HTTPException(404, "This note isn't there any more.")
    return {"done": body.done}


@router.delete("/notes/{note}")
def notes_drop(note: int, conn: Conn) -> dict[str, bool]:
    return {"dropped": versions.drop_note(conn, note)}
