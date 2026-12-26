"""Online services API (M12): switches, keys, the request log, identification results
and the user's yes / no. Starting an identification is a job (`identify`)."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths, ConfigError, load_config
from cratewise.core import discogs, gapfill, identify, keystore, online, sound_models

router = APIRouter(prefix="/api", tags=["online"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]


def _config(paths: AppPaths) -> Any:
    try:
        return load_config(paths.config_file)
    except ConfigError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/online")
def online_status(conn: Conn, paths: Paths) -> dict[str, Any]:
    cfg = _config(paths)
    return {
        "services": [
            {"name": s.name, "label": s.label, "enabled": online.enabled(cfg.online, s.name)}
            for s in online.SERVICES.values()
        ],
        "keys": {
            name: {"label": label, "set": keystore.key_source(name)}
            for name, label in keystore.KEYS.items()
            if name.startswith("acoustid")
        },
        "identify": identify.status_counts(conn),
        "requests": online.request_counts(conn),
        "user_agent": online.USER_AGENT,
    }


@router.get("/sound-models")
def sound_models_status(conn: Conn, paths: Paths) -> dict[str, Any]:
    """Are the optional sound models here, what do they cost, whose are they (M13)."""
    return sound_models.status(conn, paths.data_dir)


@router.delete("/sound-models")
def sound_models_remove(conn: Conn, paths: Paths) -> dict[str, Any]:
    """Delete the downloaded model files; what they heard stays in the library."""
    busy = conn.execute(
        "SELECT 1 FROM jobs WHERE kind IN ('analyze', 'sound_models')"
        " AND status IN ('queued', 'running', 'paused')"
    ).fetchone()
    if busy:
        raise HTTPException(409, "The models are in use. Wait for the job to finish, or cancel it.")
    try:
        sound_models.remove(paths.data_dir)
    except OSError as e:
        raise HTTPException(409, f"The models are in use: {e.strerror}") from e
    return sound_models.status(conn, paths.data_dir)


@router.get("/discogs")
def discogs_status(conn: Conn) -> dict[str, Any]:
    """Which month of Discogs' free data was read, and how many tracks it knew (M14)."""
    return discogs.status(conn)


@router.delete("/discogs")
def discogs_forget(conn: Conn) -> dict[str, Any]:
    if conn.execute(
        "SELECT 1 FROM jobs WHERE kind = 'discogs' AND status IN ('queued', 'running', 'paused')"
    ).fetchone():
        raise HTTPException(409, "Cratewise is still reading Discogs. Cancel that in Jobs first.")
    discogs.forget(conn)
    return discogs.status(conn)


@router.get("/ai")
def ai_status(conn: Conn, paths: Paths) -> dict[str, Any]:
    """The AI fact search (M16): on or off, key there or not, what it has cost."""
    return gapfill.status(conn, _config(paths).online)


class AiTracks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=gapfill.MAX_TRACKS)


@router.post("/ai/estimate")
def ai_estimate(body: Annotated[AiTracks, Body()], conn: Conn, paths: Paths) -> dict[str, Any]:
    """How many tracks would be asked about and what that costs. Sends nothing."""
    return gapfill.estimate(conn, _config(paths).online, body.track_ids)


@router.post("/ai/check")
def ai_check(conn: Conn, paths: Paths) -> dict[str, Any]:
    """Does Anthropic accept the saved key? Costs nothing."""
    if not _config(paths).online.anthropic:
        raise HTTPException(400, "Switch on the AI first.")
    try:
        gapfill.filler().check_key()
    except online.OnlineError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "message": "Anthropic accepts the key."}


@router.delete("/ai")
def ai_forget(conn: Conn, paths: Paths) -> dict[str, Any]:
    if conn.execute(
        "SELECT 1 FROM jobs WHERE kind = 'ai_facts' AND status IN ('queued', 'running', 'paused')"
    ).fetchone():
        raise HTTPException(409, "The AI is still being asked. Cancel that in Jobs first.")
    gapfill.forget(conn)
    return ai_status(conn, paths)


class KeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(max_length=500)


@router.put("/online/keys/{name}")
def key_set(name: str, body: KeyBody) -> dict[str, Any]:
    if name not in keystore.KEYS:
        raise HTTPException(404, f"Unknown key {name!r}.")
    try:
        keystore.set_key(name, body.value)
    except keystore.KeyStoreError as e:
        raise HTTPException(400, str(e)) from e
    return {"name": name, "set": keystore.key_source(name)}


@router.post("/online/keys/check")
def key_check(conn: Conn, paths: Paths) -> dict[str, Any]:
    """Ask AcoustID whether it accepts the saved application key (one request)."""
    cfg = _config(paths)
    try:
        identify.check_acoustid_key(online.Client(conn, cfg.online))
    except online.OnlineError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "message": "AcoustID accepts both keys."}


@router.delete("/online/keys/{name}")
def key_delete(name: str) -> dict[str, Any]:
    if name not in keystore.KEYS:
        raise HTTPException(404, f"Unknown key {name!r}.")
    keystore.delete_key(name)
    return {"name": name, "set": keystore.key_source(name)}


@router.get("/online/requests")
def requests_log(
    conn: Conn, limit: Annotated[int, Query(ge=1, le=1000)] = 200
) -> list[dict[str, Any]]:
    return online.recent_requests(conn, limit)


# ---------------------------------------------------------------------- identification


@router.get("/identify/review")
def identify_review(conn: Conn, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict[str, Any]:
    return identify.review_items(conn, limit)


class IdentifyDecide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=5000)
    recording_mbid: str | None = Field(default=None, max_length=64)  # None = "no"


@router.post("/identify/decide")
def identify_decide(
    body: Annotated[IdentifyDecide, Body()], conn: Conn, paths: Paths
) -> dict[str, int]:
    if body.recording_mbid is None:
        return {"decided": identify.reject(conn, body.track_ids)}
    client = online.Client(conn, _config(paths).online)
    try:
        n = identify.accept(client, paths.data_dir, body.track_ids, body.recording_mbid)
    except online.OnlineError as e:
        raise HTTPException(502, str(e)) from e
    return {"decided": n}


class TrackIds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=100_000)


@router.post("/identify/forget")
def identify_forget(body: Annotated[TrackIds, Body()], conn: Conn) -> dict[str, int]:
    """Back to "not looked up" (the next identify run looks these files up again)."""
    return {"forgotten": identify.forget(conn, body.track_ids)}


@router.get("/tracks/{track_id}/identity")
def track_identity(track_id: int, conn: Conn) -> dict[str, Any] | None:
    return identify.track_identity(conn, track_id)
