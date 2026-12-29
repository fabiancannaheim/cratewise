"""Cleanup API: duplicate groups, issues, quarantine plans/batches and undo.

Moving files always takes two calls: `.../plan` returns what would move where
(nothing changes), then `/api/actions/apply` with the plan id, after the user
confirmed in the UI. Plans live in memory for an hour.
"""

from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db, runner
from cratewise.config import AppPaths, ConfigError, LibraryConfig, load_config
from cratewise.core import actions, duplicates, issues, protection, tidy
from cratewise.core.desktop import open_folder
from cratewise.core.jobs import JobRunner, get_job

router = APIRouter(prefix="/api", tags=["cleanup"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Runner = Annotated[JobRunner, Depends(runner)]

PLAN_TTL_S = 3600


class PlanStore:
    """Plans waiting for the user's confirmation."""

    def __init__(self) -> None:
        self._plans: dict[str, tuple[float, actions.Plan]] = {}
        self._lock = threading.Lock()

    def add(self, plan: actions.Plan) -> str:
        plan_id = uuid.uuid4().hex
        now = time.monotonic()
        with self._lock:
            for k in [k for k, (t, _) in self._plans.items() if now - t > PLAN_TTL_S]:
                del self._plans[k]
            self._plans[plan_id] = (now, plan)
        return plan_id

    def take(self, plan_id: str) -> actions.Plan | None:
        with self._lock:
            item = self._plans.pop(plan_id, None)
        if item is None or time.monotonic() - item[0] > PLAN_TTL_S:
            return None
        return item[1]


def plans(request: Request) -> PlanStore:
    store: PlanStore | None = getattr(request.app.state, "plans", None)
    if store is None:
        store = request.app.state.plans = PlanStore()
    return store


Plans = Annotated[PlanStore, Depends(plans)]


def _library_config(paths: AppPaths) -> LibraryConfig:
    try:
        return load_config(paths.config_file).library
    except ConfigError as e:
        raise HTTPException(400, f"config.toml has an error: {e}") from e


def _configured_quarantine(paths: AppPaths) -> str:
    return _library_config(paths).quarantine_dir


def _plan_response(plan: actions.Plan, store: PlanStore) -> dict[str, Any]:
    return {"plan_id": store.add(plan) if plan.moves else None, **plan.to_dict()}


# ---------------------------------------------------------------------- duplicates


@router.get("/duplicates")
def duplicates_list(
    conn: Conn,
    status: Literal["open", "resolved", "ignored", "all"] = "open",
    kind: Literal["exact", "same_audio", "same_metadata"] | None = None,
    min_confidence: Annotated[float | None, Query(ge=0, le=1)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    items, total = duplicates.list_groups(
        conn, None if status == "all" else status, kind, min_confidence, limit, offset
    )
    return {"items": items, "total": total, "offset": offset}


@router.get("/duplicates/summary")
def duplicates_summary(conn: Conn) -> dict[str, Any]:
    return duplicates.group_summary(conn)


class KeeperBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_id: int


@router.put("/duplicates/{group_id}/keeper")
def duplicates_keeper(group_id: int, body: KeeperBody, conn: Conn) -> dict[str, str]:
    try:
        duplicates.set_keeper(conn, group_id, body.track_id)
    except duplicates.ReviewError as e:
        raise HTTPException(400, str(e)) from e
    return {"status": "ok"}


class GroupStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "ignored"]


@router.put("/duplicates/{group_id}/status")
def duplicates_status(group_id: int, body: GroupStatusBody, conn: Conn) -> dict[str, str]:
    try:
        duplicates.set_group_status(conn, group_id, body.status)
    except duplicates.ReviewError as e:
        raise HTTPException(400, str(e)) from e
    return {"status": "ok"}


class ResolveBody(BaseModel):
    """Which open groups to resolve: a list, or everything matching kind/confidence."""

    model_config = ConfigDict(extra="forbid")
    group_ids: list[int] | None = None
    kind: Literal["exact", "same_audio", "same_metadata"] | None = None
    min_confidence: float | None = Field(default=None, ge=0, le=1)


@router.post("/duplicates/plan")
def duplicates_plan(body: ResolveBody, conn: Conn, paths: Paths, store: Plans) -> dict[str, Any]:
    if body.group_ids is None and body.kind is None and body.min_confidence is None:
        raise HTTPException(400, "Say which groups: group_ids, kind or min_confidence.")
    groups, tracks = duplicates.files_to_resolve(
        conn, body.group_ids, body.kind, body.min_confidence
    )
    unsafe = actions.groups_without_keeper(conn, groups)
    if unsafe:
        groups = [g for g in groups if g not in unsafe]
        tracks = duplicates.files_to_resolve(conn, groups)[1]
        if not tracks:
            raise HTTPException(
                400,
                "The copy to keep isn't there right now (deleted, damaged, or its drive isn't "
                "connected), so the other copies stay. Connect the drive or run a scan, or "
                "choose another copy to keep.",
            )
    if not tracks:
        raise HTTPException(400, "Nothing to resolve: no other copies left in these groups.")
    n = len(groups)
    label = f"Resolved {n} duplicate group{'s' if n != 1 else ''}"
    try:
        plan = actions.plan_quarantine(
            conn, tracks, _configured_quarantine(paths), label, "duplicates", groups
        )
        if unsafe:
            plan.notes.append(
                f"{len(unsafe)} group(s) are left out: their copy to keep isn't there right now."
            )
    except actions.ActionError as e:
        raise HTTPException(400, str(e)) from e
    return _plan_response(plan, store)


# ---------------------------------------------------------------------- issues


@router.get("/issues")
def issues_list(
    conn: Conn,
    kind: str | None = None,
    status: Literal["open", "ignored"] = "open",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    try:
        items, total = issues.list_issues(conn, kind, status, limit, offset)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"items": items, "total": total, "offset": offset}


@router.get("/issues/summary")
def issues_summary(conn: Conn) -> list[dict[str, Any]]:
    counts = issues.issue_counts(conn)
    return [
        {"kind": k, "label": issues.LABELS[k], "severity": issues.SEVERITY[k], **counts[k]}
        for k in issues.KINDS
    ]


class IssueStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int]
    status: Literal["open", "ignored"]


@router.put("/issues/status")
def issues_status(body: IssueStatusBody, conn: Conn) -> dict[str, int]:
    return {"changed": issues.set_issue_status(conn, body.ids, body.status)}


# ---------------------------------------------------------------------- actions


class QuarantinePlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1)


@router.post("/actions/quarantine/plan")
def actions_plan(
    body: QuarantinePlanBody, conn: Conn, paths: Paths, store: Plans
) -> dict[str, Any]:
    n = len(body.track_ids)
    label = f"Moved {n} file{'s' if n != 1 else ''} to quarantine"
    try:
        plan = actions.plan_quarantine(
            conn, body.track_ids, _configured_quarantine(paths), label, "manual"
        )
    except actions.ActionError as e:
        raise HTTPException(400, str(e)) from e
    return _plan_response(plan, store)


class TidyPlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(max_length=2000)
    layout: Literal["year", "single"] = "year"
    root_ids: list[int] | None = None  # None = every music folder


@router.post("/actions/tidy/plan")
def tidy_plan(body: TidyPlanBody, conn: Conn, paths: Paths, store: Plans) -> dict[str, Any]:
    cfg = _library_config(paths)
    try:
        plan = tidy.plan_tidy(
            conn,
            body.target,
            body.layout,
            body.root_ids,
            cfg.quarantine_dir,
            cfg.exclude_globs,
        )
    except actions.ActionError as e:
        raise HTTPException(400, str(e)) from e
    return _plan_response(plan, store)


class ApplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: str


@router.post("/actions/apply", status_code=202)
def actions_apply(body: ApplyBody, conn: Conn, jobs: Runner, store: Plans) -> dict[str, Any]:
    plan = store.take(body.plan_id)
    if plan is None:
        raise HTTPException(404, "This plan expired or was already used. Please start again.")
    try:
        if plan.action == "tidy":
            tidy.prepare(conn, plan)
        actions.record_plan(conn, plan)
    except actions.ActionError as e:
        raise HTTPException(409, str(e)) from e
    job_id = jobs.submit("apply_actions", {"batch_id": plan.batch_id})
    return {"batch_id": plan.batch_id, "job": get_job(conn, job_id)}


@router.get("/actions/batches")
def actions_batches(conn: Conn) -> list[dict[str, Any]]:
    return actions.list_batches(conn)


def _batch_or_404(conn: sqlite3.Connection, batch_id: str) -> dict[str, Any]:
    for b in actions.list_batches(conn):
        if b["batch_id"] == batch_id:
            return b
    raise HTTPException(404, f"No batch {batch_id}.")


@router.get("/actions/batches/{batch_id}")
def actions_batch(batch_id: str, conn: Conn) -> dict[str, Any]:
    batch = _batch_or_404(conn, batch_id)
    return {**batch, "files": actions.batch_files(conn, batch_id)}


class UndoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_ids: list[int] | None = None  # None = the whole batch


@router.post("/actions/batches/{batch_id}/undo", status_code=202)
def actions_undo(batch_id: str, body: UndoBody, conn: Conn, jobs: Runner) -> dict[str, Any]:
    batch = _batch_or_404(conn, batch_id)
    if batch["busy"]:
        raise HTTPException(409, "This batch is still being worked on. Try again in a moment.")
    if not batch["applied"]:
        raise HTTPException(400, "There is nothing left to put back in this batch.")
    protection.permit(conn)
    params: dict[str, Any] = {"batch_id": batch_id, "undo": True}
    if body.action_ids is not None:
        params["action_ids"] = body.action_ids
    job_id = jobs.submit("undo_actions", params)
    return {"batch_id": batch_id, "job": get_job(conn, job_id)}


@router.get("/actions/quarantine")
def quarantine_info(conn: Conn, paths: Paths) -> dict[str, Any]:
    try:
        folder = actions.quarantine_dir(conn, _configured_quarantine(paths))
    except actions.ActionError:
        return {"folder": None, "exists": False}
    return {"folder": str(folder), "exists": folder.is_dir()}


@router.post("/actions/quarantine/open")
def quarantine_open(conn: Conn, paths: Paths) -> dict[str, str]:
    try:
        folder = actions.quarantine_dir(conn, _configured_quarantine(paths))
        open_folder(Path(folder))
    except actions.ActionError as e:
        raise HTTPException(400, str(e)) from e
    except FileNotFoundError as e:
        raise HTTPException(404, "The quarantine folder is empty: nothing was moved yet.") from e
    return {"status": "ok"}
