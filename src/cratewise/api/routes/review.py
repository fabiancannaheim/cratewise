"""Review as questions, answers and undo (U9, D-063). Nothing here touches a music file."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths, ConfigError, load_config
from cratewise.core import genres, online, review

router = APIRouter(prefix="/api/review", tags=["review"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Ids = Annotated[list[int], Field(max_length=100_000)]


class Items(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(max_length=100)
    ids: list[int] = Field(min_length=1, max_length=500)
    field: str | None = None


class Answer(BaseModel):
    """Yes and no for the songs of one question. Single details (`accept`, `reject`: ids of
    found values) and recordings (`recording_mbid`, null = none of them) have their own."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["genre", "detail", "values", "recording"]
    key: str | None = Field(default=None, max_length=100)
    field: str | None = None
    genre_id: int | None = None
    yes: Ids = []
    no: Ids = []
    instead: Ids = []
    accept: Ids = []
    reject: Ids = []
    recording_mbid: str | None = None


class Undo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: int


@router.get("/questions")
def questions(conn: Conn, field: str | None = None) -> dict[str, Any]:
    return {"questions": review.questions(conn, field), "last": review.last_answer(conn)}


@router.post("/items")
def items(body: Annotated[Items, Body()], conn: Conn) -> list[dict[str, Any]]:
    """The songs of a question (a portion of its ids) with what is suggested for each."""
    return review.items(conn, body.key, body.ids, body.field)


@router.post("/answer")
def answer(body: Annotated[Answer, Body()], conn: Conn, paths: Paths) -> dict[str, int | None]:
    """`answer`: the number to undo it with; null when nothing changed."""
    if body.kind == "genre":
        if body.genre_id is None:
            raise HTTPException(400, "Which genre?")
        try:
            number = review.answer_genre(conn, body.genre_id, body.yes, body.no, body.instead)
            return {"answer": number}
        except (genres.GenreError, LookupError) as e:
            raise HTTPException(400, str(e)) from e
    if body.kind == "detail":
        if body.key is None:
            raise HTTPException(400, "Which question?")
        return {"answer": review.answer_details(conn, body.key, body.yes, body.no, body.field)}
    if body.kind == "values":
        return {"answer": review.answer_values(conn, body.accept, body.reject)}

    def client() -> online.Client:
        try:
            return online.Client(conn, load_config(paths.config_file).online)
        except ConfigError as e:
            raise HTTPException(400, str(e)) from e

    mbid = body.recording_mbid
    try:
        number = review.answer_recording(conn, paths.data_dir, client, body.yes or body.no, mbid)
    except online.OnlineError as e:
        raise HTTPException(502, str(e)) from e
    return {"answer": number}


@router.post("/undo")
def undo(body: Annotated[Undo, Body()], conn: Conn) -> dict[str, Any]:
    try:
        return review.undo(conn, body.answer)
    except review.ReviewError as e:
        raise HTTPException(409, str(e)) from e
