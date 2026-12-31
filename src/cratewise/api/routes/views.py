"""/api/views: "Did your view change?" (D-119)."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from cratewise.api.deps import db
from cratewise.core import ear, views

router = APIRouter(prefix="/api/views", tags=["views"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


class Said(BaseModel):
    model_config = ConfigDict(extra="forbid")
    genre_id: int
    yes: int
    no: int
    said: Literal["both", "newer", "older"]


@router.get("")
def questions(conn: Conn) -> dict[str, Any]:
    pairs = views.open_checks(conn)
    songs = {s["id"]: s for s in ear._described(conn, [p[k] for p in pairs for k in ("yes", "no")])}
    return {
        "questions": [
            {**p, "yes": songs[p["yes"]], "no": songs[p["no"]]}
            for p in pairs
            if p["yes"] in songs and p["no"] in songs
        ]
    }


@router.post("", status_code=201)
def settle(body: Said, conn: Conn) -> dict[str, int]:
    """`number`: what DELETE /api/views/{number} takes back."""
    try:
        return {"number": views.settle(conn, body.genre_id, body.yes, body.no, body.said)}
    except views.ViewError as e:
        raise HTTPException(409, str(e)) from e


@router.delete("/{number}")
def undo(number: int, conn: Conn) -> dict[str, bool]:
    try:
        views.undo(conn, number)
    except views.ViewError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}
