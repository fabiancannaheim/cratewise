"""AI assistants (G7, D-124): the switch, how to connect one, and its playlist drafts."""

from __future__ import annotations

import os
import sqlite3
import sys
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from cratewise.api.deps import db
from cratewise.config import HOME_ENV
from cratewise.core import assistant

router = APIRouter(prefix="/api/assistants", tags=["assistants"])
Conn = Annotated[sqlite3.Connection, Depends(db)]


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


class Take(BaseModel):
    model_config = ConfigDict(extra="forbid")
    take: bool


def _entry() -> dict[str, Any]:
    """What an assistant's settings file needs to start Cratewise's door."""
    frozen = getattr(sys, "frozen", False)
    entry: dict[str, Any] = {
        "command": sys.executable,
        "args": ["--assistant"] if frozen else ["-m", "cratewise", "assistant"],
    }
    if home := os.environ.get(HOME_ENV):
        entry["env"] = {HOME_ENV: home}
    return entry


@router.get("")
def state(conn: Conn) -> dict[str, Any]:
    return {"on": assistant.is_on(conn), "setup": {"mcpServers": {"cratewise": _entry()}}}


@router.put("")
def switch(body: Annotated[Switch, Body()], conn: Conn) -> dict[str, bool]:
    assistant.switch(conn, body.on)
    return {"on": body.on}


@router.get("/drafts")
def drafts(conn: Conn) -> list[dict[str, Any]]:
    return assistant.drafts(conn)


@router.post("/drafts/{number}")
def settle(number: int, body: Annotated[Take, Body()], conn: Conn) -> dict[str, int | None]:
    try:
        return {"playlist": assistant.settle(conn, number, body.take)}
    except assistant.AssistantError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/drafts/{number}/undo")
def undo(number: int, conn: Conn) -> dict[str, bool]:
    try:
        assistant.ask_again(conn, number)
    except assistant.AssistantError as e:
        raise HTTPException(409, str(e)) from e
    return {"ok": True}
