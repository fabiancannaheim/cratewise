"""USB export for Pioneer players (M18, docs/PLAN_USB.md): which sticks are there, and
what an export would do. The export itself is a job (`usb_export`)."""

from __future__ import annotations

import sqlite3
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths
from cratewise.core import club
from cratewise.core.usb import library, sticks

router = APIRouter(prefix="/api/usb", tags=["usb"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]


class PreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playlists: list[int] = Field(max_length=1000)
    stick: str | None = Field(default=None, max_length=1000)
    uncertain: bool = False
    leave_out: club.LeaveOut = "none"


@router.get("/sticks")
def usb_sticks(conn: Conn, paths: Paths) -> list[dict[str, Any]]:
    return [asdict(s) for s in sticks.list_sticks(library.protected_folders(conn, paths.data_dir))]


@router.post("/preview")
def usb_preview(body: PreviewBody, conn: Conn, paths: Paths) -> dict[str, Any]:
    try:
        return library.preview(
            conn, paths.data_dir, body.playlists, body.stick, body.uncertain, body.leave_out
        )
    except library.ExportError as e:
        raise HTTPException(400, str(e)) from e
