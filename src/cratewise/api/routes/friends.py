"""Friends' libraries and sharing the own one (M35, docs/PLAN_SHARE.md).

A friend's song has no id of the library: nothing here can play, edit, move or export one.
"""

from __future__ import annotations

import re
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from cratewise.api.deps import app_paths, db, runner
from cratewise.config import AppPaths
from cratewise.core import friends, share, share_folder
from cratewise.core.jobs import JobRunner
from cratewise.core.matching import fold
from cratewise.core.tracks import QueryError

router = APIRouter(prefix="/api/friends", tags=["friends"])
share_router = APIRouter(prefix="/api/share", tags=["friends"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Runner = Annotated[JobRunner, Depends(runner)]

INBOX = "friend-inbox"  # in the data folder: files on their way in


# ---------------------------------------------------------------------- friends


@router.get("")
def friends_list(conn: Conn) -> list[dict[str, Any]]:
    return friends.overview(conn)


@router.post("/open", status_code=202)
async def friends_open(request: Request, paths: Paths, jobs: Runner) -> dict[str, int]:
    """The bytes of a friend's file. Read and checked by a job."""
    folder = paths.data_dir / INBOX
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{uuid.uuid4().hex}{share.SUFFIX}"
    size = 0
    try:
        with file.open("wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > share.MAX_PACKED:
                    raise HTTPException(413, "The file is too large to be a Cratewise library.")
                f.write(part)
        job = await run_in_threadpool(
            jobs.submit, "friend_file", {"file": str(file), "remove": True}
        )
    except BaseException:
        file.unlink(missing_ok=True)
        raise
    return {"job_id": job}


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)


@router.patch("/{friend_id}")
def friends_rename(friend_id: int, body: Rename, conn: Conn) -> list[dict[str, Any]]:
    if not friends.rename(conn, friend_id, body.name):
        raise HTTPException(404, "This friend isn't in the list any more.")
    return friends.overview(conn)


@router.delete("/{friend_id}")
def friends_remove(friend_id: int, conn: Conn) -> list[dict[str, Any]]:
    if not friends.remove(conn, friend_id):
        raise HTTPException(404, "This friend isn't in the list any more.")
    return friends.overview(conn)


@router.get("/{friend_id}/tracks")
def friends_tracks(
    friend_id: int,
    conn: Conn,
    q: str = "",
    genre: str = "",
    playlist: int | None = None,
    sort: str = "artist",
    desc: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    try:
        items, total = friends.search(
            conn, friend_id, q, genre, sort, desc, limit, offset, playlist
        )
    except QueryError as e:
        raise HTTPException(400, str(e)) from e
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{friend_id}/about")
def friends_about(friend_id: int, conn: Conn) -> dict[str, Any]:
    """Their playlists and genres, to choose from."""
    return {
        "playlists": friends.playlists(conn, friend_id),
        "genres": friends.genres(conn, friend_id),
    }


# ---------------------------------------------------------------------- sharing


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    genres: bool = True
    playlists: list[int] = Field(default=[], max_length=share.MAX_PLAYLISTS)


class Export(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview: str
    name: str = Field(min_length=1, max_length=80)


# The last preview. The file is made from it, so it holds exactly what was shown.
_lock = threading.Lock()
_last: dict[str, tuple[share.Shared, Choice]] = {}


def _shown(token: str) -> tuple[share.Shared, Choice]:
    with _lock:
        found = _last.get(token)
    if found is None:
        raise HTTPException(410, "This preview is out of date. Open it again.")
    return found


@share_router.get("")
def share_state(conn: Conn) -> dict[str, Any]:
    return {"name": friends.my_name(conn), **share_folder.status(conn)}


class Folder(Export):
    folder: str = Field(min_length=1, max_length=2000)


@share_router.post("/folder")
def share_in_folder(body: Folder, conn: Conn, paths: Paths) -> dict[str, Any]:
    """From now on keep my file in this folder, first with exactly what the preview showed."""
    got, choice = _shown(body.preview)
    name = _name(body.name)
    try:
        share_folder.start(
            conn, Path(body.folder.strip()), paths.data_dir, got, name, file_name(name),
            choice.genres, choice.playlists,
        )  # fmt: skip
    except share.ShareError as e:
        raise HTTPException(400, str(e)) from e
    return share_state(conn)


@share_router.delete("/folder")
def share_stop(conn: Conn) -> dict[str, Any]:
    """`file`: removed, later (the folder can't be reached) or kept (it isn't mine)."""
    return {"was": share_folder.stop(conn), **share_state(conn)}


@share_router.post("/look")
def share_look(conn: Conn) -> dict[str, Any]:
    share_folder.look(conn)
    return share_state(conn)


class Found(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: str = Field(max_length=500)


@share_router.post("/add")
def share_add(body: Found, conn: Conn) -> dict[str, Any]:
    """Take a friend whose file was found in the folder."""
    try:
        return {"friend": share_folder.add(conn, body.file)["friend"]}
    except share.ShareError as e:
        raise HTTPException(400, str(e)) from e


@share_router.post("/preview")
def share_preview(body: Choice, conn: Conn) -> dict[str, Any]:
    """What would be in the file now. Nothing is written or sent."""
    try:
        got = share.collect(conn, body.genres, body.playlists)
    except share.ShareError as e:
        raise HTTPException(400, str(e)) from e
    token = uuid.uuid4().hex
    with _lock:
        _last.clear()
        _last[token] = (got, body)
    return {
        "preview": token,
        "songs": len(got.songs),
        "left_out": len(got.left_out),
        "playlists": [{"name": p["name"], "songs": len(p["songs"])} for p in got.playlists],
    }


@share_router.get("/preview/{token}")
def share_preview_songs(
    token: str,
    q: str = "",
    left_out: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """The songs of the preview, every field as it would be in the file; or those left out."""
    got, _choice = _shown(token)
    rows = got.left_out if left_out else got.songs
    if words := fold(q).split():
        rows = [r for r in rows if _has(r, words)]
    return {"items": rows[offset : offset + limit], "total": len(rows)}


def _has(row: dict[str, Any], words: list[str]) -> bool:
    # Not in numbers: "1" would find every tempo above 100.
    values = (" ".join(v) if isinstance(v, list) else v for v in row.values())
    line = fold(" ".join(v for v in values if isinstance(v, str)))
    return all(w in line for w in words)


@share_router.post("/file")
def share_file(body: Export, conn: Conn) -> Response:
    """The file itself, made from the preview."""
    got, _choice = _shown(body.preview)
    name = _name(body.name)
    try:
        data = share.pack(got, friends.next_header(conn, name))
    except share.ShareError as e:
        raise HTTPException(400, str(e)) from e
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{file_name(name)}"'},
    )


def _name(typed: str) -> str:
    name = share.text(typed, 80)
    if not name:
        raise HTTPException(400, "Choose a name your friends will know you by.")
    return name


def file_name(name: str) -> str:
    """Letters every file system and every header takes."""
    plain = re.sub(r"[^A-Za-z0-9 _-]+", "", fold(name)).strip()[:60]
    return str(Path(plain or "library").with_suffix("")) + share.SUFFIX
