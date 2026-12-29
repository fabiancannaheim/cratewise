"""Settings API: config.toml values, music folders, UI preferences, folder picker."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from dataclasses import asdict
from functools import cache
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db, runner
from cratewise.config import AppPaths, ConfigError, config_from_dict, load_config, save_config
from cratewise.core import protection
from cratewise.core.binaries import find_tool, no_window
from cratewise.core.desktop import list_folders
from cratewise.core.jobs import JobRunner
from cratewise.core.library import (
    RootError,
    add_root,
    check_switch,
    list_roots,
    remove_root,
    set_root_enabled,
)
from cratewise.core.pipeline import default_workers
from cratewise.db import transaction

router = APIRouter(prefix="/api", tags=["settings"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Runner = Annotated[JobRunner, Depends(runner)]

UI_PREFIX = "ui."  # UI preferences live in the `settings` table under this prefix


@cache
def _tool_version(name: str) -> dict[str, str | None]:
    tool = find_tool(name)
    if tool is None:
        return {"path": None, "version": None}
    flag = "-version"
    try:
        proc = subprocess.run(
            [str(tool), flag], capture_output=True, timeout=10, check=False, **no_window()
        )
        first = proc.stdout.decode("utf-8", "replace").strip().splitlines()
        version = first[0] if first else None
    except (OSError, subprocess.TimeoutExpired):
        version = None
    return {"path": str(tool), "version": version}


@router.get("/settings")
def settings_get(paths: Paths) -> dict[str, Any]:
    try:
        cfg = load_config(paths.config_file)
        error = None
    except ConfigError as e:
        cfg, error = None, str(e)
    return {
        "config": asdict(cfg) if cfg else None,
        "config_error": error,
        "auto_workers": default_workers("expensive"),
        "paths": {
            "config_file": str(paths.config_file),
            "database": str(paths.db_file),
            "logs": str(paths.log_dir),
        },
        "binaries": {name: _tool_version(name) for name in ("ffmpeg", "fpcalc")},
    }


@router.put("/settings")
def settings_put(paths: Paths, changes: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    """Change some config.toml values, e.g. `{"analysis": {"workers": 2}}`."""
    try:
        current = asdict(load_config(paths.config_file))
        for section, values in changes.items():
            if not isinstance(values, dict):
                raise ConfigError(f"[{section}] must be a section")
            current.setdefault(section, {}).update(values)
        save_config(config_from_dict(current), paths.config_file)
    except ConfigError as e:
        raise HTTPException(400, str(e)) from e
    return settings_get(paths)


# ------------------------------------------------------------------ protect my files


class Protection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool


@router.get("/protection")
def protection_get(conn: Conn) -> dict[str, bool]:
    """Whether music files may be moved at all."""
    return {"on": protection.is_on(conn)}


@router.put("/protection")
def protection_put(body: Protection, conn: Conn) -> dict[str, bool]:
    protection.switch(conn, body.on)
    return {"on": protection.is_on(conn)}


# ------------------------------------------------------------------ music folders


class RootAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str


class RootPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.get("/roots")
def roots_list(conn: Conn) -> list[dict[str, Any]]:
    return [asdict(r) for r in list_roots(conn)]


@router.post("/roots", status_code=201)
def roots_add(body: RootAdd, conn: Conn) -> dict[str, Any]:
    try:
        return asdict(add_root(conn, body.path))
    except RootError as e:
        raise HTTPException(400, str(e)) from e


@router.patch("/roots/{root_id}")
def roots_patch(root_id: int, body: RootPatch, conn: Conn) -> dict[str, Any]:
    try:
        return asdict(set_root_enabled(conn, root_id, body.enabled))
    except RootError as e:
        raise HTTPException(404, str(e)) from e


class RootSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paths: list[str] = Field(min_length=1, max_length=50)
    analyze: bool = False


@router.post("/roots/{root_id}/switch", status_code=202)
def roots_switch(root_id: int, body: RootSwitch, conn: Conn, jobs: Runner) -> dict[str, Any]:
    """Other folders take the place of this one. Files found there again keep their answers
    and results. Music files are only read."""
    try:
        paths = check_switch(conn, root_id, body.paths)
    except RootError as e:
        raise HTTPException(400, str(e)) from e
    job_id = jobs.submit("switch", {"replace": root_id, "paths": paths})
    if body.analyze:
        jobs.submit("analyze", {})
    return {"job_id": job_id}


@router.delete("/roots/{root_id}")
def roots_delete(root_id: int, conn: Conn) -> dict[str, int]:
    """Forget a folder: removes database rows only; no file is touched."""
    try:
        return {"forgotten_tracks": remove_root(conn, root_id)}
    except RootError as e:
        raise HTTPException(404, str(e)) from e


# ------------------------------------------------------------------ UI preferences


@router.get("/ui-settings")
def ui_settings_get(conn: Conn) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT key, value FROM settings WHERE key LIKE ? ESCAPE '\\'",
        (UI_PREFIX.replace("_", "\\_") + "%",),
    ).fetchall()
    out: dict[str, Any] = {}
    for r in rows:
        try:
            out[r["key"][len(UI_PREFIX) :]] = json.loads(r["value"])
        except (TypeError, ValueError):
            continue
    return out


@router.put("/ui-settings/{name}")
def ui_settings_put(name: str, conn: Conn, value: Annotated[Any, Body()]) -> dict[str, Any]:
    """Store one UI preference (column layout, saved filters …) as JSON."""
    if not name or len(name) > 100:
        raise HTTPException(400, "Bad setting name.")
    text = json.dumps(value, ensure_ascii=False)
    if len(text) > 1_000_000:
        raise HTTPException(413, "Setting too large.")
    with transaction(conn):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (UI_PREFIX + name, text),
        )
    return {name: value}


# ------------------------------------------------------------------ folder picker


@router.get("/fs/folders")
def fs_folders(path: str | None = None, audio: bool = False) -> dict[str, Any]:
    """Subfolders of a folder, for picking a music folder (read-only). `audio`: songs too."""
    try:
        return list_folders(path, audio=audio)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
