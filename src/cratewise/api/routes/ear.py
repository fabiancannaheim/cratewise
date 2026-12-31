"""Which of two songs is more ...? The user's answers, and what they teach (D-108, D-111)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import ear

router = APIRouter(prefix="/api/ear", tags=["ear"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except ear.EarError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    left: int
    right: int
    answer: Literal["left", "right", "same"]


class Use(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


class Own(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    low: str = Field(default="", max_length=200)
    high: str = Field(default="", max_length=200)


@router.get("")
def overview(conn: Conn) -> list[dict[str, Any]]:
    """Everything the ear can teach, and how far each is."""
    return ear.overview(conn)


@router.post("", status_code=201)
def add(body: Annotated[Own, Body()], conn: Conn) -> dict[str, str]:
    with _errors():
        return {"key": ear.add(conn, body.name, body.low, body.high)}


@router.delete("/{scale}")
def remove(scale: str, conn: Conn) -> dict[str, str]:
    with _errors():
        ear.remove(conn, scale)
    return {"key": scale}


@router.get("/{scale}")
def question(scale: str, conn: Conn) -> dict[str, Any]:
    with _errors():
        return ear.ask(conn, scale)


@router.post("/{scale}", status_code=201)
def answer(scale: str, body: Annotated[Answer, Body()], conn: Conn) -> dict[str, Any]:
    """Keeps the answer; the next question comes with it."""
    with _errors():
        done = ear.answer(conn, scale, body.left, body.right, body.answer)
        return {"id": done, **ear.ask(conn, scale)}


@router.put("/{scale}/examples/{track}")
def example(
    scale: str, track: int, body: Annotated[Use, Body()], conn: Conn
) -> list[dict[str, Any]]:
    """A song the user knows is "it" (D-154), or no longer."""
    with _errors():
        return ear.set_example(conn, scale, track, body.on)


@router.delete("/{scale}/{answer_id}")
def take_back(scale: str, answer_id: int, conn: Conn) -> dict[str, int]:
    with _errors():
        ear.take_back(conn, scale, answer_id)
    return {"id": answer_id}


@router.get("/{scale}/result")
def result(scale: str, conn: Conn) -> dict[str, Any]:
    with _errors():
        return ear.result(conn, scale)


@router.put("/{scale}/use")
def use(scale: str, body: Annotated[Use, Body()], conn: Conn) -> dict[str, bool]:
    with _errors():
        ear.use(conn, scale, body.on)
    return {"used": body.on}
