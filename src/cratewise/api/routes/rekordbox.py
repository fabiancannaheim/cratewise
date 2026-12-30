"""/api/rekordbox: playlists, cues and beat grids from Rekordbox's own export file (M40, D-148)."""

from __future__ import annotations

import sqlite3
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from cratewise.api.deps import app_paths, db, runner
from cratewise.config import AppPaths
from cratewise.core import rekordbox_import as rb
from cratewise.core.jobs import JobRunner

router = APIRouter(prefix="/api/rekordbox", tags=["rekordbox"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Runner = Annotated[JobRunner, Depends(runner)]

INBOX = "rekordbox-inbox"  # in the data folder: our copy of the file, until it is imported


@router.get("/last")
def rekordbox_last(conn: Conn) -> dict[str, Any] | None:
    return rb.last(conn)


@router.post("/open", status_code=202)
async def rekordbox_open(request: Request, paths: Paths, jobs: Runner) -> dict[str, int]:
    """The bytes of the export file. A job says what is in it; nothing is changed yet."""
    folder = paths.data_dir / INBOX
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.xml"):  # one that was looked at and not imported
        old.unlink(missing_ok=True)
    file = folder / f"{uuid.uuid4().hex}.xml"
    size = 0
    try:
        with file.open("wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > rb.MAX_BYTES:
                    raise HTTPException(413, "The file is too large to be a Rekordbox collection.")
                f.write(part)
        job = await run_in_threadpool(jobs.submit, "rekordbox_read", {"file": str(file)})
    except BaseException:
        file.unlink(missing_ok=True)
        raise
    return {"job_id": job}


class Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[0-9a-f]{32}$")
    playlists: list[int] = Field(default=[], max_length=100_000)
    cues: bool = False
    grids: bool = False
    replace: list[int] = Field(default=[], max_length=1_000_000)  # songs whose own cues go


@router.post("/import", status_code=202)
def rekordbox_import(body: Wanted, paths: Paths, jobs: Runner) -> dict[str, int]:
    file = paths.data_dir / INBOX / f"{body.token}.xml"
    if not file.is_file():
        raise HTTPException(404, "The file isn't here any more. Choose it again.")
    params = {**body.model_dump(exclude={"token"}), "file": str(file)}
    return {"job_id": jobs.submit("rekordbox_import", params)}


@router.post("/undo/{number}")
def rekordbox_undo(number: int, conn: Conn) -> dict[str, int]:
    try:
        return rb.undo(conn, number)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
