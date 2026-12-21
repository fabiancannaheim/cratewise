"""Shared FastAPI dependencies."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from fastapi import Request

from cratewise.config import AppPaths
from cratewise.core.jobs import JobRunner
from cratewise.db import connect


def app_paths(request: Request) -> AppPaths:
    paths: AppPaths = request.app.state.paths
    return paths


def db(request: Request) -> Iterator[sqlite3.Connection]:
    """One connection per request (SQLite connections can't be shared across threads)."""
    conn = connect(app_paths(request).db_file)
    try:
        yield conn
    finally:
        conn.close()


def runner(request: Request) -> JobRunner:
    r: JobRunner = request.app.state.runner
    return r
