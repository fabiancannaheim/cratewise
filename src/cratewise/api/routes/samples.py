"""The user's samples (D-099). Files are only read."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.api.routes.reference import Source, song_file
from cratewise.config import AppPaths
from cratewise.core import samples
from cratewise.core.audio import DecodeError
from cratewise.core.desktop import reveal
from cratewise.core.keys import from_camelot, key_name
from cratewise.core.preview import PreviewError, clip
from cratewise.paths import long_path, path_key

router = APIRouter(prefix="/api/samples", tags=["samples"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
LONGEST_S = 30.0


class Folder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=4000)


class Kind(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] = Field(min_length=1, max_length=5000)
    kind: str | None = None


@router.get("")
def samples_list(conn: Conn) -> dict[str, Any]:
    return {"kinds": samples.KINDS, "items": samples.everything(conn)}


@router.get("/folders")
def samples_folders(conn: Conn) -> dict[str, Any]:
    """The chosen folders, and well-known places that aren't chosen yet."""
    chosen = samples.folders(conn)
    keys = {path_key(f["path"]) for f in chosen}
    more = [str(p) for p in samples.suggestions() if path_key(str(p)) not in keys]
    return {"folders": chosen, "suggested": more}


@router.post("/folders")
def samples_add(body: Folder, conn: Conn) -> dict[str, int]:
    try:
        return {"id": samples.add_folder(conn, body.path)}
    except samples.SampleError as e:
        raise HTTPException(400, str(e)) from e


@router.delete("/folders/{folder_id}")
def samples_remove(folder_id: int, conn: Conn) -> dict[str, bool]:
    samples.remove_folder(conn, folder_id)
    return {"ok": True}


@router.post("/kind")
def samples_kind(body: Kind, conn: Conn) -> dict[str, bool]:
    try:
        samples.set_kind(conn, body.ids, body.kind)
    except samples.SampleError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


@router.post("/kicks")
def samples_kicks(body: Source, conn: Conn, paths: Paths) -> dict[str, Any]:
    """The kick samples that sound most like the kick of a song. `clear`: it has one."""
    path, bpm = song_file(body, conn), None
    if body.track_id is not None:
        bpm = conn.execute("SELECT bpm FROM tracks WHERE id = ?", (body.track_id,)).fetchone()[0]
    try:
        found = samples.kick_of_song(path, bpm, paths.data_dir / "arrangement-cache")
    except DecodeError as e:
        raise HTTPException(415, f"{path.name}: {e}") from e
    return {
        "clear": found is not None,
        "items": samples.kicks_like(conn, found["shape"]) if found else [],
    }


@router.post("/fits")
def samples_fits(body: Source, conn: Conn, paths: Paths) -> dict[str, Any]:
    """Loops near a song's tempo and sounds in its key, with the reason for each."""
    path = song_file(body, conn)
    row = (
        body.track_id is not None
        and conn.execute(
            "SELECT bpm, key_camelot FROM tracks WHERE id = ?", (body.track_id,)
        ).fetchone()
    )
    if row and row["bpm"] and row["key_camelot"]:
        song = samples.SongFacts(row["bpm"], row["key_camelot"])
    else:
        try:
            song = samples.facts_of_song(path, paths.data_dir / "arrangement-cache")
        except DecodeError as e:
            raise HTTPException(415, f"{path.name}: {e}") from e
    key = key_name(*from_camelot(song.key)) if song.key else None
    return {"bpm": song.bpm, "key": key, "items": samples.fitting(conn, song)}


@router.get("/{sample_id}/alike")
def samples_alike(
    sample_id: int, conn: Conn, limit: Annotated[int, Query(ge=1, le=200)] = 30
) -> list[int]:
    try:
        return samples.alike(conn, sample_id, limit)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/{sample_id}/reveal")
def samples_reveal(sample_id: int, conn: Conn) -> dict[str, bool]:
    """Open its folder, with the file selected."""
    try:
        reveal(samples.path_of(conn, sample_id))
    except (LookupError, FileNotFoundError) as e:
        raise HTTPException(404, str(e)) from e
    return {"ok": True}


@router.get("/{sample_id}/file")
def samples_file(sample_id: int, conn: Conn) -> dict[str, str]:
    """Where it is, for the desktop app to drag it into another program."""
    try:
        path = samples.path_of(conn, sample_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    if not long_path(path).is_file():
        raise HTTPException(404, f"The file isn't there any more: {path}")
    return {"path": str(path)}


@router.get("/{sample_id}/audio")
def samples_audio(sample_id: int, conn: Conn) -> Response:
    """As WAV: browsers can't play every format that samples come in."""
    try:
        path = samples.path_of(conn, sample_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    if not long_path(path).is_file():
        raise HTTPException(404, f"The file isn't there any more: {path}")
    try:
        data = clip(path, 0, LONGEST_S)
    except PreviewError as e:
        raise HTTPException(415, f"Can't play this file: {e}") from e
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "private, max-age=600"})
