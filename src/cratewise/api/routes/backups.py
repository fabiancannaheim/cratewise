"""/api/backups: the copies of the database, and bringing one back (D-149)."""

from __future__ import annotations

from contextlib import closing
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths
from cratewise.api.work import Work
from cratewise.config import AppPaths
from cratewise.core import backup
from cratewise.core.jobs import ACTIVE_STATUSES
from cratewise.db import connect

router = APIRouter(prefix="/api/backups", tags=["backups"])
Paths = Annotated[AppPaths, Depends(app_paths)]


def work(request: Request) -> Work:
    w: Work = request.app.state.work
    return w


@router.get("")
def backups_list(paths: Paths, w: Annotated[Work, Depends(work)]) -> dict[str, Any]:
    return {
        "damaged": w.damaged,
        "closed": w.closed,
        "folder": str(paths.db_file.parent / backup.FOLDER),
        "today": date.today().isoformat(),
        "copies": backup.listing(paths.db_file),
    }


class Which(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)


@router.post("/restore")
def backups_restore(
    body: Which, paths: Paths, w: Annotated[Work, Depends(work)]
) -> dict[str, bool]:
    """Waits until it is done: the jobs, which would do it otherwise, rest meanwhile."""
    if not w.closed:
        marks = ",".join("?" * len(ACTIVE_STATUSES))
        with closing(connect(paths.db_file)) as conn:
            sql = f"SELECT EXISTS (SELECT 1 FROM jobs WHERE status IN ({marks}))"
            if conn.execute(sql, tuple(ACTIVE_STATUSES)).fetchone()[0]:
                raise HTTPException(409, "Something is still running. Let it finish first.")
    try:
        return w.restore(body.name)
    except backup.RestoreError as e:
        raise HTTPException(409, str(e)) from e
