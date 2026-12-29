"""A copy of the database once a day (D-059): the user's genres, corrections, playlists and
decisions exist nowhere else. Made while the app runs; the music files aren't part of it."""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
from datetime import date
from pathlib import Path

from cratewise.db import connect
from cratewise.db.migrate import copy_database

log = logging.getLogger(__name__)

FOLDER = "backups"
KEEP = 5
SPARE_BYTES = 1024**3  # never fill the drive for a copy
_NAME = re.compile(r"^cratewise-\d{4}-\d{2}-\d{2}\.sqlite3$")


def existing(data_dir: Path) -> list[Path]:
    """Our copies, oldest first."""
    folder = data_dir / FOLDER
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if _NAME.match(p.name))


def before(db_file: Path, what: str) -> Path:
    """A copy right before something big, replacing the last one of its kind. Raises when it
    doesn't work out: then the big thing must not happen."""
    target = db_file.parent / FOLDER / f"cratewise-before-{what}.sqlite3"
    target.parent.mkdir(exist_ok=True)
    conn = connect(db_file)
    try:
        copy_database(conn, target)
    finally:
        conn.close()
    return target


def daily(db_file: Path, today: date | None = None) -> Path | None:
    """Make today's copy unless there is one; keep the newest few. Never raises: a copy that
    doesn't work out must not stop the app."""
    data_dir = db_file.parent
    target = data_dir / FOLDER / f"cratewise-{(today or date.today()).isoformat()}.sqlite3"
    try:
        if target.exists():
            return None
        conn = connect(db_file)
        try:
            if not conn.execute("SELECT EXISTS (SELECT 1 FROM tracks)").fetchone()[0]:
                return None  # nothing to lose yet
            (pages,) = conn.execute("PRAGMA page_count").fetchone()
            (size,) = conn.execute("PRAGMA page_size").fetchone()
            if shutil.disk_usage(data_dir).free < pages * size + SPARE_BYTES:
                log.warning("No backup of the database: too little room on the drive")
                return None
            target.parent.mkdir(exist_ok=True)
            copy_database(conn, target)
        finally:
            conn.close()
        for old in existing(data_dir)[:-KEEP]:
            old.unlink(missing_ok=True)
        return target
    except (OSError, sqlite3.Error):
        log.exception("No backup of the database")
        return None
