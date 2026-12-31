"""Copies of the database (D-059, D-149): the user's genres, corrections, playlists and decisions
exist nowhere else. One a day, made while the app runs; the music files aren't part of it.

Kept: the last seven days, then one a week for five weeks, then one a month for a year. A copy is
looked at before older ones go, so a damaged database never pushes out the good ones.

`restore` brings one back. What happened to music files since then is not turned back with it:
the list of moves always tells where the files are now, so every move can still be undone.
"""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from cratewise.core import protection
from cratewise.db import connect, current_version, migrate, transaction, utc_now
from cratewise.db.migrate import builtin_migrations, copy_database

log = logging.getLogger(__name__)

FOLDER = "backups"
DAYS, WEEKS, MONTHS = 7, 5, 12
UPDATES = 5  # copies made before an update
RETURNS = 5  # copies made before going back: trying several must not cost the way home
SPARE_BYTES = 1024**3  # never fill the drive for a copy
_NAME = re.compile(r"^cratewise-(\d{4}-\d{2}-\d{2})\.sqlite3$")
_BEFORE = re.compile(r"^cratewise-before-([a-z]+)(?:-[\d-]+)?\.sqlite3$")
_UPDATE = re.compile(r"^(.+)\.bak-\d+(-\w+)?$")  # db/migrate.py
_CORRUPT = {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}


class RestoreError(ValueError):
    """Worded for the user."""


class DamagedError(RuntimeError):
    """The database itself can't be read any more."""


def is_damage(e: BaseException | None) -> bool:
    """Was it the file, and not a lock or a full drive?"""
    while e is not None:
        if isinstance(e, sqlite3.Error):
            return (getattr(e, "sqlite_errorcode", None) or 0) & 0xFF in _CORRUPT
        e = e.__cause__
    return False


def _sound(file: Path) -> bool:
    try:
        with closing(
            sqlite3.connect(f"{file.absolute().as_uri()}?mode=ro&immutable=1", uri=True)
        ) as conn:
            return bool(conn.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok")
    except sqlite3.DatabaseError:
        return False


def _day(p: Path) -> date:
    m = _NAME.match(p.name)
    assert m
    return date.fromisoformat(m[1])


def spare(copies: list[Path]) -> list[Path]:
    """Those that may go (`copies` oldest first). The first one of a week or month stays for it,
    so a copy that was kept once isn't replaced by a newer one."""
    keep = set(copies[-DAYS:])
    weeks: dict[tuple[int, int], Path] = {}
    months: dict[tuple[int, int], Path] = {}
    for p in copies:
        d = _day(p)
        weeks.setdefault((d.isocalendar().year, d.isocalendar().week), p)
        months.setdefault((d.year, d.month), p)
    keep |= {*list(weeks.values())[-WEEKS:], *list(months.values())[-MONTHS:]}
    return [p for p in copies if p not in keep]


def _updates(db_file: Path) -> list[Path]:
    """Copies made before an update, oldest first."""
    found = [
        p for p in db_file.parent.iterdir() if (m := _UPDATE.match(p.name)) and m[1] == db_file.name
    ]
    return sorted(found, key=lambda p: p.stat().st_mtime)


def existing(data_dir: Path) -> list[Path]:
    """Our copies, oldest first."""
    folder = data_dir / FOLDER
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if _NAME.match(p.name))


def before(db_file: Path, what: str) -> Path:
    """A copy right before something big, replacing the last one of its kind; before going back
    the last few stay (D-153). Raises when it doesn't work out: then the big thing must not happen.
    """
    target = db_file.parent / FOLDER / f"cratewise-before-{what}.sqlite3"
    target.parent.mkdir(exist_ok=True)
    if what == "restore" and target.is_file():
        at = datetime.fromtimestamp(target.stat().st_mtime, UTC)
        target.replace(target.with_name(f"{target.stem}-{at:%Y%m%d-%H%M%S-%f}.sqlite3"))
    conn = connect(db_file)
    try:
        copy_database(conn, target)
    finally:
        conn.close()
    if what == "restore":  # the names sort by time
        for old in sorted(target.parent.glob(f"{target.stem}-*.sqlite3"))[: -(RETURNS - 1)]:
            old.unlink(missing_ok=True)
    return target


def daily(db_file: Path, today: date | None = None) -> Path | None:
    """Make today's copy unless there is one, and clear away old ones. A copy that doesn't work
    out must not stop the app; only DamagedError is raised, and then every old copy stays."""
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
        if not _sound(target):
            target.unlink(missing_ok=True)
            raise DamagedError
        for old in [*spare(existing(data_dir)), *_updates(db_file)[:-UPDATES]]:
            old.unlink(missing_ok=True)
        return target
    except (OSError, sqlite3.Error) as e:
        log.exception("No backup of the database")
        if is_damage(e):
            raise DamagedError from e
        return None


# ---------------------------------------------------------------------- bringing one back


def _named(db_file: Path) -> dict[str, tuple[Path, str]]:
    """Name -> file, and what it was made for: 'day', 'update', or 'answers', 'restore' ..."""
    out = {p.name: (p, "day") for p in existing(db_file.parent)}
    folder = db_file.parent / FOLDER
    for p in folder.iterdir() if folder.is_dir() else ():
        if m := _BEFORE.match(p.name):
            out[p.name] = (p, m[1])
    if db_file.parent.is_dir():
        out |= {p.name: (p, "update") for p in _updates(db_file)}
    return out


def listing(db_file: Path) -> list[dict[str, Any]]:
    """The copies there are, newest first, with a glance into each."""
    out = []
    named = _named(db_file).items()
    for name, (p, why) in sorted(named, key=lambda x: x[1][0].stat().st_mtime_ns, reverse=True):
        st = p.stat()
        at = datetime.fromtimestamp(st.st_mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        one = {"name": name, "why": why, "at": at, "bytes": st.st_size, "songs": None}
        try:
            uri = f"{p.absolute().as_uri()}?mode=ro&immutable=1"
            with closing(sqlite3.connect(uri, uri=True)) as conn:
                sql = "SELECT COUNT(*) FROM tracks WHERE status = 'present'"
                one["songs"] = conn.execute(sql).fetchone()[0]
        except sqlite3.Error:
            pass  # shown without a number; `restore` says what is wrong
        out.append(one)
    return out


def restore(db_file: Path, name: str) -> dict[str, bool]:
    """Make this copy the database. Nobody else may be working on it (api/work.py).

    First everything is prepared in a file beside it; today's database is only replaced at the
    end, after a copy of it was made ('before-restore', which can be restored too)."""
    found = _named(db_file).get(name)
    if found is None:
        raise RestoreError("This copy isn't there any more.")
    source = found[0]
    if not _sound(source):
        raise RestoreError("This copy is damaged itself. Choose another one.")
    folder = db_file.parent / FOLDER
    folder.mkdir(exist_ok=True)
    if shutil.disk_usage(folder).free < 3 * source.stat().st_size + SPARE_BYTES // 4:
        raise RestoreError("There is too little room on the drive for this. Free some first.")
    new = folder / "restoring.sqlite3"
    _drop(new)
    shutil.copyfile(source, new)
    try:
        with closing(connect(new)) as conn:
            version = current_version(conn)
            if version > builtin_migrations()[-1].version:
                raise RestoreError(
                    "This copy comes from a newer Cratewise. Update Cratewise first."
                )
            if not version:
                raise RestoreError("This file isn't a copy of a Cratewise library.")
            migrate(conn)
            _calm(conn)
            readable = True
            try:
                _keep_moves(conn, db_file)
            except sqlite3.DatabaseError as e:
                if not is_damage(e):
                    raise
                readable = False
            if not readable:
                protection.switch(conn, True)
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if readable:
            readable = _put_aside(db_file)
        if readable:
            with closing(connect(new)) as src, closing(connect(db_file)) as dst:
                src.backup(dst)
        else:
            _replace(db_file, new)
    finally:
        _drop(new)
    return {"moves_kept": readable}


def _put_aside(db_file: Path) -> bool:
    """Today's database as a copy. False: it is too damaged to be copied."""
    try:
        return _sound(before(db_file, "restore"))
    except sqlite3.DatabaseError as e:
        if is_damage(e):
            return False
        raise


def _drop(file: Path) -> None:
    for p in [file, *(file.with_name(file.name + end) for end in ("-wal", "-shm", "-journal"))]:
        p.unlink(missing_ok=True)
    for p in file.parent.glob(file.name + ".bak-*"):  # migrate() made one of our working file
        p.unlink(missing_ok=True)


def _replace(db_file: Path, new: Path) -> None:
    """The damaged file is kept, out of the way: somebody may still get something out of it."""
    stamp = utc_now().replace(":", "").replace("-", "")
    try:
        for end in ("-wal", "-shm", ""):
            old = db_file.with_name(db_file.name + end)
            if old.exists():
                old.replace(db_file.parent / FOLDER / f"damaged-{stamp}.sqlite3{end}")
        new.replace(db_file)
    except PermissionError as e:
        raise RestoreError(
            "Another program still has the library open. Close it, start Cratewise again and"
            " try once more."
        ) from e


def _calm(conn: sqlite3.Connection) -> None:
    """Nothing that was under way when the copy was made goes on now."""
    with transaction(conn):
        conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ?, message ="
            " 'Under way when this copy was made.'"
            " WHERE status IN ('queued', 'running', 'paused')",
            (utc_now(),),
        )
        conn.execute("DELETE FROM settings WHERE key = 'jobs.continue'")


_PLACE = ("status", "root_id", "path", "path_key", "rel_path", "filename")


def _keep_moves(conn: sqlite3.Connection, db_file: Path) -> None:
    """The list of moved files as it is today, and where those songs are. Also today's lock."""
    if not db_file.is_file():
        return
    conn.execute("ATTACH DATABASE ? AS today", (str(db_file),))
    try:
        with transaction(conn):
            if _todays_version(conn) != current_version(conn):
                raise RestoreError("Start Cratewise once more, then try again.")
            conn.execute("DELETE FROM action_log")
            conn.execute("DELETE FROM action_batches")
            conn.execute("INSERT INTO action_batches SELECT * FROM today.action_batches")
            conn.execute("INSERT INTO action_log SELECT * FROM today.action_log")
            # A number means the same song only if it came at the same time under it.
            conn.execute(
                "UPDATE action_log SET track_id = NULL WHERE track_id IS NOT NULL AND NOT EXISTS"
                " (SELECT 1 FROM tracks a JOIN today.tracks b ON b.id = a.id"
                "  WHERE a.id = action_log.track_id AND a.first_seen_at IS b.first_seen_at"
                "  AND a.size_bytes IS b.size_bytes)"
            )
            rows = conn.execute(
                f"SELECT {', '.join('b.' + c for c in _PLACE)}, b.id FROM today.tracks b"
                " WHERE b.id IN (SELECT track_id FROM action_log)"
                " AND b.root_id IN (SELECT id FROM library_roots)"
            ).fetchall()
            for r in rows:  # two songs that swapped their names keep the old ones; a scan sorts it
                conn.execute(
                    f"UPDATE OR IGNORE tracks SET {', '.join(c + ' = ?' for c in _PLACE)}"
                    " WHERE id = ?",
                    tuple(r),
                )
            key = protection.SETTING
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
            conn.execute("INSERT INTO settings SELECT * FROM today.settings WHERE key = ?", (key,))
    finally:
        conn.execute("DETACH DATABASE today")


def _todays_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT MAX(version) FROM today.schema_migrations").fetchone()[0])
