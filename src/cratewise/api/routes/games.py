"""/api/games: "Odd one out", "Where does it live?" (D-120), "Can you tell them apart?" (D-131)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import games
from cratewise.core.genres import GenreError

router = APIRouter(prefix="/api/games", tags=["games"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except (games.GameError, GenreError) as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


class Begin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["odd", "home", "check", "split", "vibe", "wander"]
    genre_id: int | None = None
    song_id: int | None = None  # home: only this, wrong in that genre; vibe: the start


class Said(BaseModel):
    model_config = ConfigDict(extra="forbid")
    what: Literal[
        "odd", "all", "home", "none", "unsure", "pair", "side", "both", "some", "fits", "off"
    ]
    songs: list[int] = Field(default_factory=list, max_length=6)
    pair: int | None = None
    side: int | None = None
    song: int | None = None
    genres: list[int] = Field(default_factory=list, max_length=4)
    fit: Literal["borderline"] | None = None
    share: float | None = Field(default=None, gt=0, lt=1)  # of the first of two genres


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    song: int
    do: Literal["out", "borderline", "stay", "live"]
    genres: list[int] = Field(default_factory=list, max_length=4)
    share: float | None = Field(default=None, gt=0, lt=1)


class Side(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=100)  # empty: no new genre
    songs: list[int] = Field(max_length=100)


class Collected(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=100)
    parent_id: int | None = None
    songs: list[int] = Field(max_length=100)


class Kept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    songs: list[int] = Field(max_length=100)


class Split(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sides: list[Side] = Field(min_length=2, max_length=2)


class Decided(BaseModel):
    model_config = ConfigDict(extra="forbid")
    songs: list[Decision] = Field(max_length=100)


@router.get("")
def places(conn: Conn) -> dict[str, Any]:
    return {"places": games.places(conn)}


@router.get("/next")
def helps_most(conn: Conn) -> dict[str, Any]:
    """The one game that helps most right now, or null."""
    return {"next": games.helps_most(conn)}


@router.post("", status_code=201)
def begin(body: Begin, conn: Conn) -> dict[str, Any]:
    with _errors():
        return games.state(conn, games.begin(conn, body.kind, body.genre_id, song=body.song_id))


@router.get("/{game}")
def state(game: int, conn: Conn) -> dict[str, Any]:
    with _errors():
        return games.state(conn, game)


@router.put("/{game}/rounds/{place}")
def answer(game: int, place: int, body: Said, conn: Conn) -> dict[str, Any]:
    """Keeps the answer; the next round comes with it."""
    with _errors():
        games.answer(conn, game, place, body.model_dump())
        return games.state(conn, game)


@router.delete("/{game}/rounds/last")
def take_back(game: int, conn: Conn) -> dict[str, Any]:
    with _errors():
        games.take_back(conn, game)
        return games.state(conn, game)


@router.get("/{game}/proposal")
def proposal(game: int, conn: Conn) -> dict[str, Any]:
    with _errors():
        return games.proposal(conn, game)


@router.post("/{game}/settle")
def settle(game: int, body: Decided, conn: Conn) -> dict[str, Any]:
    """`step`: what /api/genres/history/{step}/undo takes back; 0 when nothing changed."""
    with _errors():
        return {"step": games.settle(conn, game, [d.model_dump() for d in body.songs])}


@router.post("/{game}/split")
def split(game: int, body: Split, conn: Conn) -> dict[str, Any]:
    """Two things in one genre: new genres inside it. `step` as in settle."""
    with _errors():
        return {"step": games.settle_split(conn, game, [x.model_dump() for x in body.sides])}


@router.post("/{game}/collect")
def collect(game: int, body: Collected, conn: Conn) -> dict[str, Any]:
    """Collect the vibe: the songs become a genre. `step` as in settle."""
    with _errors():
        step = games.settle_vibe(conn, game, body.name, body.parent_id, body.songs)
        return {"step": step}


@router.post("/{game}/keep")
def keep(game: int, body: Kept, conn: Conn) -> dict[str, Any]:
    """Wander: these songs fit where they are. `step` as in settle."""
    with _errors():
        return {"step": games.settle_wander(conn, game, body.songs)}
