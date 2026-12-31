"""Jobs API: start scan/analyze, list, inspect, pause/resume/cancel, live progress."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from cratewise.api.deps import app_paths, db, runner
from cratewise.config import AppPaths, ConfigError, load_config
from cratewise.core import club, identify, online, sound_models
from cratewise.core.jobs import (
    ACTIVE_STATUSES,
    JobError,
    JobRunner,
    get_job,
    list_job_errors,
    list_jobs,
)
from cratewise.core.usb import library as usb
from cratewise.db import connect

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Runner = Annotated[JobRunner, Depends(runner)]


class ScanParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    root_ids: list[int] | None = None


class AnalyzeParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cheap_only: bool = False
    retry_failed: bool = False
    track_ids: list[int] | None = None
    club: bool = False  # also read finished tracks again for the club check (M20)
    parts: bool = False  # the same for the parts of the songs (S1)
    moments: bool = False  # and for similar moments (S5); needs the sound models
    force: bool = False  # re-run even up-to-date analyzers (only with track_ids)

    @model_validator(mode="after")
    def _force_needs_tracks(self) -> AnalyzeParams:
        if self.force and not self.track_ids:
            raise ValueError("force only works together with track_ids")
        return self


class ScanJobRequest(BaseModel):
    kind: Literal["scan"]
    params: ScanParams = Field(default_factory=ScanParams)


class AnalyzeJobRequest(BaseModel):
    kind: Literal["analyze"]
    params: AnalyzeParams = Field(default_factory=AnalyzeParams)


class EmptyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FindJobRequest(BaseModel):
    kind: Literal["find_duplicates", "find_issues", "discogs", "genre_hints", "samples"]
    params: EmptyParams = Field(default_factory=EmptyParams)


class SpotifyImportParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playlists: list[str] = Field(default_factory=list, max_length=500)
    liked: bool = False
    only_changed: bool = False  # refresh: skip playlists whose snapshot didn't change

    @model_validator(mode="after")
    def _something(self) -> SpotifyImportParams:
        if not self.playlists and not self.liked:
            raise ValueError("choose at least one playlist or Liked Songs")
        return self


class SpotifyImportJobRequest(BaseModel):
    kind: Literal["spotify_import"]
    params: SpotifyImportParams


class IdentifyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] | None = Field(default=None, max_length=100_000)
    again: bool = False  # also files already looked up (never the ones the user decided)


class IdentifyJobRequest(BaseModel):
    kind: Literal["identify"]
    params: IdentifyParams = Field(default_factory=IdentifyParams)


class UsbExportParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stick: str = Field(min_length=1, max_length=1000)
    stick_id: str = Field(max_length=1000)  # as listed by /api/usb/sticks
    playlists: list[int] = Field(min_length=1, max_length=1000)
    uncertain: bool = False
    cues: bool = False  # hot cues, loops, memory points (M34)
    tags: bool = False  # for the player's Track Filter (M33)
    leave_out: club.LeaveOut = "none"  # songs the club check found something in


class UsbExportJobRequest(BaseModel):
    kind: Literal["usb_export"]
    params: UsbExportParams


class SoundModelsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accept_licence: Literal[True]


class SoundModelsJobRequest(BaseModel):
    kind: Literal["sound_models"]
    params: SoundModelsParams


class AiFactsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=500)  # gapfill.MAX_TRACKS


class AiFactsJobRequest(BaseModel):
    kind: Literal["ai_facts"]
    params: AiFactsParams


JobRequest = Annotated[
    ScanJobRequest
    | AnalyzeJobRequest
    | FindJobRequest
    | SpotifyImportJobRequest
    | IdentifyJobRequest
    | UsbExportJobRequest
    | SoundModelsJobRequest
    | AiFactsJobRequest,
    Field(discriminator="kind"),
]


def _job_or_404(conn: sqlite3.Connection, job_id: int) -> dict[str, Any]:
    job = get_job(conn, job_id)
    if job is None:
        raise HTTPException(404, f"No job {job_id}.")
    return job


@router.post("", status_code=202)
def start_job(
    body: JobRequest,
    conn: Conn,
    jobs: Runner,
    paths: Annotated[AppPaths, Depends(app_paths)],
) -> dict[str, Any]:
    if body.kind == "identify":
        # Say what's missing right away, not as a failed job a moment later.
        try:
            identify.check_ready(load_config(paths.config_file).online)
        except (online.OnlineError, ConfigError) as e:
            raise HTTPException(400, str(e)) from e
    if body.kind == "sound_models":
        sound_models.accept(conn)
    if body.kind == "usb_export":
        try:
            usb.find_stick(conn, paths.data_dir, body.params.stick, body.params.stick_id)
        except usb.ExportError as e:
            raise HTTPException(400, str(e)) from e
    params = body.params.model_dump(exclude_none=True)
    job_id = jobs.submit(body.kind, params)
    return _job_or_404(conn, job_id)


@router.get("")
def jobs_list(
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    items, total = list_jobs(conn, limit, offset)
    return {"items": items, "total": total}


@router.get("/stream")
async def jobs_stream(
    request: Request,
    paths: Annotated[AppPaths, Depends(app_paths)],
    until_idle: bool = False,
    interval: Annotated[float, Query(ge=0.05, le=5)] = 0.5,
) -> StreamingResponse:
    """Server-Sent Events: a `jobs` event with the recent jobs whenever they change.

    Watches the database, so jobs started from the CLI show up too. With `until_idle`
    the stream ends once no job is queued, running or paused.
    """

    def snapshot() -> list[dict[str, Any]]:
        conn = connect(paths.db_file)
        try:
            return list_jobs(conn, 20, 0)[0]
        finally:
            conn.close()

    async def events() -> AsyncIterator[str]:
        last = None
        last_sent = time.monotonic()
        while not await request.is_disconnected():
            jobs = await asyncio.to_thread(snapshot)
            payload = json.dumps({"jobs": jobs}, ensure_ascii=False)
            if payload != last:
                last, last_sent = payload, time.monotonic()
                yield f"event: jobs\ndata: {payload}\n\n"
            elif time.monotonic() - last_sent > 15:
                last_sent = time.monotonic()
                yield ": keep-alive\n\n"
            if until_idle and not any(j["status"] in ACTIVE_STATUSES for j in jobs):
                return
            await asyncio.sleep(interval)

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@router.get("/{job_id}")
def job_detail(job_id: int, conn: Conn) -> dict[str, Any]:
    return _job_or_404(conn, job_id)


@router.get("/{job_id}/errors")
def job_errors(
    job_id: int,
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    _job_or_404(conn, job_id)
    items, total = list_job_errors(conn, job_id, limit, offset)
    return {"items": items, "total": total}


@router.post("/{job_id}/{action}")
def job_action(
    job_id: int, action: Literal["pause", "resume", "cancel"], conn: Conn, jobs: Runner
) -> dict[str, Any]:
    _job_or_404(conn, job_id)
    try:
        jobs.control(job_id, action)
    except JobError as e:
        raise HTTPException(409, str(e)) from e
    return _job_or_404(conn, job_id)
