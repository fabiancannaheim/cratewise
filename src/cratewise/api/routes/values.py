"""Track details by layer: own values, found values, the review list (M11, D-035).

Nothing here touches the music files; tags stay as they are (tag writing is version 4).
"""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import genres, identify, review, values

router = APIRouter(prefix="/api", tags=["values"])

Conn = Annotated[sqlite3.Connection, Depends(db)]


class SetValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=5000)
    field: str
    value: str | None  # None: remove the own value (back to the tag / found value)
    copies: bool = True  # also every other copy of the same song


class Decide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] = Field(min_length=1, max_length=5000)
    accept: bool


@router.get("/fields")
def fields_list() -> list[dict[str, str]]:
    return [{"field": f.name, "label": f.label, "kind": f.kind} for f in values.FIELDS.values()]


@router.get("/tracks/{track_id}/fields")
def track_fields(track_id: int, conn: Conn) -> dict[str, Any]:
    layers = values.track_layers(conn, track_id)
    if layers is None:
        raise HTTPException(404, f"No track {track_id}.")
    return layers


@router.put("/tracks/fields")
def set_fields(body: Annotated[SetValue, Body()], conn: Conn) -> dict[str, Any]:
    """Set (or remove) the user's own value of one field on these tracks."""
    if body.field not in values.FIELDS:
        raise HTTPException(400, f"{body.field!r} can't be edited.")
    ids = set(body.track_ids)
    if body.copies:
        for tid in body.track_ids:
            ids.update(values.copies_of(conn, tid))
    try:
        done = values.set_user_value(conn, ids, body.field, body.value)
    except values.BadValue as e:
        raise HTTPException(400, str(e)) from e
    if not done:
        raise HTTPException(404, "None of these tracks exist.")
    return {"tracks": len(done), "copies": len(done) - len(set(body.track_ids) & set(done))}


@router.get("/review")
def review_list(
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    field: str | None = None,
) -> dict[str, Any]:
    return values.review_items(conn, limit, offset, field)


@router.get("/review/count")
def review_count(conn: Conn) -> dict[str, int]:
    return {
        "tracks": values.review_count(conn),
        "genres": genres.suggestion_count(conn),
        "identify": identify.review_count(conn),
        "questions": len(review.questions(conn)),  # what the menu shows
    }


@router.post("/review/decide")
def review_decide(body: Annotated[Decide, Body()], conn: Conn) -> dict[str, int]:
    return {"decided": values.decide(conn, body.ids, body.accept)}


@router.get("/value-sources")
def value_sources(conn: Conn) -> list[dict[str, Any]]:
    return values.source_counts(conn)


@router.delete("/value-sources/{source}")
def forget_source(source: str, conn: Conn) -> dict[str, int]:
    """Forget every value from one source (R11). Own values: only with source 'user'."""
    return {"removed": values.forget_source(conn, source)}
