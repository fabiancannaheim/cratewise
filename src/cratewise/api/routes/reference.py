"""An own track against references (S3). Songs come from the library or, like a fresh bounce, from
any folder. Files are only read; the numbers are kept in the app's cache."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from cratewise.api.deps import app_paths, db
from cratewise.api.routes.playlists import attachment
from cratewise.config import AppPaths
from cratewise.core import arrangement, live_set, reference
from cratewise.core.audio import DecodeError
from cratewise.core.preview import PreviewError, clip
from cratewise.core.scanner import AUDIO_EXTENSIONS
from cratewise.paths import long_path

router = APIRouter(prefix="/api/reference", tags=["reference"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_id: int | None = None
    path: str | None = None

    @model_validator(mode="after")
    def _one(self) -> Source:
        if (self.track_id is None) == (self.path is None):
            raise ValueError("give either a track or a file")
        return self


class Compare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mine: Source
    refs: list[Source] = Field(min_length=1, max_length=5)


def audio_file(name: str) -> Path:
    path = Path(name)
    if not path.is_absolute() or path.suffix[1:].lower() not in AUDIO_EXTENSIONS:
        raise HTTPException(400, "Choose an audio file.")
    if not long_path(path).is_file():
        raise HTTPException(404, f"The file isn't there any more: {path}")
    return path


def song_file(source: Source, conn: sqlite3.Connection) -> Path:
    if source.track_id is not None:
        row = conn.execute("SELECT path FROM tracks WHERE id = ?", (source.track_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"No track {source.track_id}.")
        path = Path(row["path"])
    else:
        return audio_file(source.path or "")
    if not long_path(path).is_file():
        raise HTTPException(404, f"The file isn't there any more: {path}")
    return path


def _measured(source: Source, conn: sqlite3.Connection, paths: AppPaths) -> dict[str, Any]:
    path = song_file(source, conn)
    try:
        return reference.measure(path, paths.data_dir / "reference-cache")
    except DecodeError as e:
        raise HTTPException(415, f"{path.name}: {e}") from e


@router.post("/measure")
def reference_measure(body: Source, conn: Conn, paths: Paths) -> dict[str, Any]:
    """The numbers of one song. A few seconds the first time."""
    return _measured(body, conn, paths)


@router.post("/compare")
def reference_compare(body: Compare, conn: Conn, paths: Paths) -> dict[str, Any]:
    mine = _measured(body.mine, conn, paths)
    refs = [_measured(r, conn, paths) for r in body.refs]
    return {"mine": mine, "refs": refs, **reference.compare(mine, refs)}


@router.post("/arrangement")
def reference_arrangement(body: Source, conn: Conn, paths: Paths) -> dict[str, Any]:
    """How a song is built, bar by bar (S2). A few seconds the first time."""
    path, bpm = song_file(body, conn), None
    if body.track_id is not None:
        bpm = conn.execute("SELECT bpm FROM tracks WHERE id = ?", (body.track_id,)).fetchone()[0]
    try:
        return arrangement.of_file(path, bpm, paths.data_dir / "arrangement-cache")
    except DecodeError as e:
        raise HTTPException(415, f"{path.name}: {e}") from e


@router.post("/live-set")
def reference_live_set(body: Source, conn: Conn, paths: Paths) -> Response:
    """A new, empty Ableton Live set with the song's tempo and a marker at each part."""
    built, title = reference_arrangement(body, conn, paths), Path(body.path or "").stem
    if body.track_id is not None:
        row = conn.execute(
            "SELECT title, filename FROM tracks WHERE id = ?", (body.track_id,)
        ).fetchone()
        title = row["title"] or Path(row["filename"]).stem
    try:
        name, data = live_set.of_song(built, title)
    except live_set.LiveSetError as e:
        raise HTTPException(409, str(e)) from e
    return attachment(data, name, "application/octet-stream")


@router.get("/clip")
def reference_clip(
    conn: Conn,
    start_s: Annotated[float, Query(ge=0, le=86_400)],
    seconds: Annotated[float, Query(gt=0, le=60)],
    track_id: int | None = None,
    path: str | None = None,
) -> Response:
    """A piece of a song as WAV, to switch between songs while they play."""
    if (track_id is None) == (path is None):
        raise HTTPException(400, "Give either a track or a file.")
    source = song_file(Source(track_id=track_id, path=path), conn)
    try:
        data = clip(source, start_s, seconds)
    except PreviewError as e:
        raise HTTPException(415, f"Can't play this file: {e}") from e
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-cache"})
