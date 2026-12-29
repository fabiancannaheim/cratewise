"""The landscape as one page for others (D-109). It is only handed to the user, never sent."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import db
from cratewise.core import picture

router = APIRouter(prefix="/api/picture", tags=["picture"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


class Family(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    color: int = Field(ge=0, le=8)


class Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=500)
    views: list[str] | None = None
    families: list[Family] = Field(default=[], max_length=picture.MOST_GENRES)
    numbers: bool = True
    light: bool = False

    def wish(self) -> picture.Wish:
        return picture.Wish(
            title=self.title,
            views=None if self.views is None else tuple(self.views),
            families=tuple((f.id, f.color) for f in self.families),
            numbers=self.numbers,
            light=self.light,
        )


@router.post("")
def show(body: Wanted, conn: Conn) -> dict[str, Any]:
    """Exactly what would be in the page."""
    return picture.collect(conn, body.wish())


@router.post("/file")
def file(body: Wanted, conn: Conn, request: Request) -> Response:
    data = picture.collect(conn, body.wish())
    try:
        made = picture.page(data, request.app.state.static_dir)
    except picture.PictureError as e:
        raise HTTPException(400, str(e)) from e
    name = picture.file_name(data["title"])
    return Response(
        made,
        media_type="application/octet-stream",  # to keep, never to open inside the app
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
