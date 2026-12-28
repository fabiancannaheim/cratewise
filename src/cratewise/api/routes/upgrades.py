"""Better copies (M21): what can be swapped in, what is still wanted. Swapping itself is a
quarantine plan, applied and undone like every other (routes/cleanup.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.routes.cleanup import (
    Conn,
    Paths,
    Plans,
    _configured_quarantine,
    _plan_response,
)
from cratewise.core import actions, duplicates, upgrades

router = APIRouter(prefix="/api/upgrades", tags=["upgrades"])


@router.get("")
def upgrades_list(conn: Conn) -> dict[str, Any]:
    return {"items": upgrades.find(conn), "done": upgrades.done(conn)}


class PlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_ids: list[int] = Field(min_length=1, max_length=20_000)


@router.post("/plan")
def upgrades_plan(body: PlanBody, conn: Conn, paths: Paths, store: Plans) -> dict[str, Any]:
    """Looked at again now: the page may be hours old."""
    found = [u for u in upgrades.find(conn, body.group_ids) if u["level"] != upgrades.NO]
    unsafe = actions.groups_without_keeper(conn, [u["group_id"] for u in found])
    found = [u for u in found if u["group_id"] not in unsafe]
    if not found:
        raise HTTPException(
            400,
            "None of these can be swapped right now: the better copy isn't there, or something "
            "changed since. Reload the page.",
        )
    groups, tracks = duplicates.files_to_resolve(conn, [u["group_id"] for u in found])
    n = len(found)
    label = f"Upgraded {n} song{'s' if n != 1 else ''}"
    try:
        plan = actions.plan_quarantine(
            conn, tracks, _configured_quarantine(paths), label, "upgrades", groups
        )
    except actions.ActionError as e:
        raise HTTPException(400, str(e)) from e
    plan.upgrades = upgrades.pairs(found)
    if left := len(set(body.group_ids)) - n:
        plan.notes.append(f"{left} song(s) are left out: something changed since you looked.")
    return _plan_response(plan, store)


@router.get("/wanted")
def wanted_list(conn: Conn) -> list[dict[str, Any]]:
    return upgrades.wanted(conn)


class WantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=50_000)
    wanted: bool = True


@router.put("/wanted")
def wanted_set(body: WantBody, conn: Conn) -> dict[str, list[int]]:
    """`changed`: only these are new on the list (or off it), for an exact undo."""
    return {"changed": upgrades.want(conn, body.track_ids, body.wanted)}
