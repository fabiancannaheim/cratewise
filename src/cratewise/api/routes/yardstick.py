"""/api/yardstick: genres said by ear, only to measure with (D-115)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import yardstick

router = APIRouter(prefix="/api/yardstick", tags=["yardstick"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except yardstick.YardstickError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sure: Literal["clear", "borderline", "unknown"]
    genre: str | None = Field(default=None, max_length=200)
    second: str | None = Field(default=None, max_length=200)


@router.get("")
def state(conn: Conn) -> dict[str, Any]:
    return yardstick.ask(conn)


@router.post("/begin", status_code=201)
def begin(conn: Conn) -> dict[str, Any]:
    """Pressed in a second window, it goes on with the songs that are already drawn."""
    try:
        with _errors():
            yardstick.begin(conn)
    except HTTPException:
        if not yardstick.begun(conn):
            raise
    return yardstick.ask(conn)


@router.put("/{entry}")
def answer(entry: int, body: Answer, conn: Conn) -> dict[str, Any]:
    """Keeps the answer; the next song comes with it."""
    with _errors():
        yardstick.answer(conn, entry, body.sure, body.genre, body.second)
    return yardstick.ask(conn)


@router.delete("/{entry}")
def take_back(entry: int, conn: Conn) -> dict[str, Any]:
    with _errors():
        yardstick.take_back(conn, entry)
    return yardstick.ask(conn)
