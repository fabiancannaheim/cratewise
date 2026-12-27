"""Building a DJ set (M36). Drafts only: saving one makes an own playlist (routes/playlists.py)."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from cratewise.api.deps import db
from cratewise.core import set_order, sets
from cratewise.core.playlists import PlaylistError

router = APIRouter(prefix="/api/sets", tags=["sets"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Ids = Annotated[list[int], Field(max_length=500)]
PerSong = Annotated[float, Field(ge=1, le=20)]
Tempo = Annotated[float, Field(ge=20, le=400)]


class Keep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    place: int = Field(ge=0, lt=500)
    id: int


class Wish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: sets.Source
    source_id: int | None = None
    minutes: float = Field(default=90, ge=10, le=720)
    per_song: PerSong = 5
    bpm_min: Tempo | None = None
    bpm_max: Tempo | None = None
    shape: set_order.Shape = "peak"
    keep: list[Keep] = Field(default=[], max_length=500)
    must: Ids = []
    ban: Ids = []
    seed: int = Field(default=0, ge=0)
    places: int | None = Field(default=None, ge=1, le=500)
    unlike: list[int] = Field(default=[], max_length=500)

    @model_validator(mode="after")
    def _range(self) -> Wish:
        if self.bpm_min and self.bpm_max and self.bpm_min > self.bpm_max:
            raise ValueError("The slowest tempo is above the fastest one.")
        return self

    def plain(self) -> sets.Wish:
        d = self.model_dump()
        return sets.Wish(**{
            **d, "keep": {k["place"]: k["id"] for k in d["keep"]},
            "must": tuple(d["must"]), "ban": tuple(d["ban"]),
        })  # fmt: skip


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: Ids
    per_song: PerSong = 5


class Fits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wish: Wish
    track_ids: Ids
    place: int = Field(ge=0)
    bridge: bool = False


@router.post("/build")
def set_build(body: Wish, conn: Conn) -> dict[str, Any]:
    try:
        return sets.build(conn, body.plain())
    except PlaylistError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/describe")
def set_describe(body: Draft, conn: Conn) -> dict[str, Any]:
    """After a change by hand: start times and hard steps."""
    return sets.describe(conn, body.track_ids, body.per_song)


@router.post("/fits")
def set_fits(body: Fits, conn: Conn) -> list[dict[str, Any]]:
    """Other songs for one place, or a bridge before it."""
    try:
        return sets.fits(conn, body.wish.plain(), body.track_ids, body.place, body.bridge)
    except PlaylistError as e:
        raise HTTPException(409, str(e)) from e
