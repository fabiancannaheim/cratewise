"""/api/new-releases: new from the user's artists and labels (D-132)."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import new_releases

router = APIRouter(prefix="/api/new-releases", tags=["new-releases"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


class Hidden(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hidden: bool


class Songs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    songs: list[int] = Field(min_length=1, max_length=500)


@router.get("")
def listing(conn: Conn, hidden: bool = False) -> dict[str, Any]:
    return new_releases.listing(conn, hidden)


@router.put("/{release}")
def hide(release: int, body: Hidden, conn: Conn) -> dict[str, bool]:
    new_releases.hide(conn, release, body.hidden)
    return {"hidden": body.hidden}


@router.post("/{release}/want")
def want(release: int, body: Songs, conn: Conn) -> dict[str, list[int]]:
    """The new numbers on the shopping list, for Undo."""
    added = new_releases.want(conn, release, body.songs)
    if added is None:
        raise HTTPException(404, "This release isn't in the list any more. Reload the page.")
    return {"added": added}
