"""Mood, time of day and set role."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import labels

router = APIRouter(prefix="/api", tags=["labels"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except labels.LabelError as e:
        raise HTTPException(400, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


class NewLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    list: str
    name: str = Field(max_length=80)


class LabelChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=80)
    move: Literal[-1, 1] | None = None


class TrackLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=5000)
    label_id: int
    verdict: Literal["accepted", "rejected"] | None = None


@router.get("/labels")
def all_labels(conn: Conn) -> list[dict[str, Any]]:
    return labels.lists(conn)


@router.post("/labels", status_code=201)
def add_label(body: Annotated[NewLabel, Body()], conn: Conn) -> list[dict[str, Any]]:
    with _errors():
        labels.add(conn, body.list, body.name)
    return labels.lists(conn)


@router.patch("/labels/{label_id}")
def change_label(
    label_id: int, body: Annotated[LabelChange, Body()], conn: Conn
) -> list[dict[str, Any]]:
    with _errors():
        if body.name is not None:
            labels.rename(conn, label_id, body.name)
        if body.move is not None:
            labels.move(conn, label_id, body.move)
    return labels.lists(conn)


@router.delete("/labels/{label_id}")
def delete_label(label_id: int, conn: Conn) -> list[dict[str, Any]]:
    with _errors():
        labels.delete(conn, label_id)
    return labels.lists(conn)


@router.get("/tracks/{track_id}/labels")
def of_track(track_id: int, conn: Conn) -> list[dict[str, Any]]:
    if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is None:
        raise HTTPException(404, "Track not found.")
    return labels.track_labels(conn, track_id)


@router.put("/tracks/labels")
def set_track_labels(body: Annotated[TrackLabel, Body()], conn: Conn) -> dict[str, Any]:
    """`before`: what the user had said about these tracks, to be able to take it back."""
    with _errors():
        before = labels.said(conn, body.track_ids, body.label_id)
        n = labels.set_label(conn, body.track_ids, body.label_id, body.verdict)
        return {"tracks": n, "before": before}
