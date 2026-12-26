"""Tidy folders: gather the music in one main folder, one folder per year (M23, D-053).

Only plans. The moves run through core/actions.py like the quarantine: every one is written
down before it happens, nothing is ever overwritten, and the whole batch can be undone.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from cratewise.core import actions
from cratewise.core.actions import ActionError, Move, Plan
from cratewise.core.library import RootError, add_root, normalize_root_path
from cratewise.core.scanner import ExcludeMatcher
from cratewise.paths import is_under, long_path, path_key

LAYOUTS = ("year", "single")
COMPANIONS = (".cue", ".lrc")
FIRST_YEAR = 1995  # before that no MP3 existed: a broken clock or an unpacked archive


def year_got(st: os.stat_result) -> int:
    """The year the file came to the user: the older of "created" and "changed", because
    copying renews the first and editing tags the second."""
    times = [st.st_mtime, getattr(st, "st_birthtime", st.st_mtime)]
    years = [datetime.fromtimestamp(t).year for t in times if t > 0]
    return min((y for y in years if y >= FIRST_YEAR), default=datetime.now().year)


def check_target(
    conn: sqlite3.Connection, target: str, quarantine: Path, excludes: ExcludeMatcher
) -> Path:
    """The main folder: a music folder, a folder inside one, or a new one beside them."""
    if not target.strip() or not Path(target.strip()).expanduser().is_absolute():
        raise ActionError("Please choose the main folder (a full path).")
    folder = Path(normalize_root_path(target.strip()))
    key = path_key(folder)
    if folder.parent == folder:
        raise ActionError(f"Please choose a folder on {folder}, not the whole drive.")
    real = _real(folder)
    if is_under(key, path_key(quarantine)) or is_under(real, _real(quarantine)):
        raise ActionError("The quarantine folder can't be the main folder.")
    if os.path.lexists(long_path(folder)) and not long_path(folder).is_dir():
        raise ActionError(f"{folder} is a file, not a folder.")
    home = folder  # the music folder it is in, or becomes
    for r in conn.execute("SELECT path, path_key, enabled FROM library_roots"):
        root_real = _real(Path(r["path"]))
        if is_under(real, root_real) != is_under(key, r["path_key"]) or (
            is_under(root_real, real) != is_under(r["path_key"], key)
        ):
            raise ActionError(
                f"{folder} is a link to another place in {r['path']}. Choose the real folder."
            )
        if is_under(key, r["path_key"]):
            if not r["enabled"]:
                raise ActionError(f"The music folder {r['path']} is switched off in Settings.")
            home = Path(r["path"])
        elif is_under(r["path_key"], key):
            raise ActionError(
                f"{folder} contains your music folder {r['path']}. Choose that folder, or a "
                f"new one such as {folder / 'Library'}."
            )
    # A scan must find the files again, or it would call them all missing.
    parts = [*folder.parts[len(home.parts) :], str(datetime.now().year)]
    for n in range(1, len(parts) + 1):
        if excludes.excludes_dir("/".join(parts[:n]), str(home.joinpath(*parts[:n]))):
            raise ActionError(f"Scans skip {folder} (exclude_globs in config.toml).")
    return folder


def _real(p: Path) -> str:
    return path_key(os.path.realpath(p))


def plan_tidy(
    conn: sqlite3.Connection,
    target: str,
    layout: str = "year",
    root_ids: Sequence[int] | None = None,
    configured_quarantine: str = "",
    exclude_globs: Sequence[str] = (),
) -> Plan:
    """What would move where. Changes nothing."""
    if layout not in LAYOUTS:
        raise ActionError(f"Unknown layout: {layout}")
    quarantine = actions.quarantine_dir(conn, configured_quarantine)
    folder = check_target(conn, target, quarantine, ExcludeMatcher(exclude_globs))
    plan = Plan(
        batch_id=actions._new_batch_id(conn, folder, "tidy"),
        label=f"Tidied into {folder.name or folder}",
        folder=str(folder),
        action="tidy",
    )
    rows = conn.execute(
        """SELECT t.id, t.path, t.status FROM tracks t JOIN library_roots r ON r.id = t.root_id
           WHERE r.enabled = 1 AND t.status NOT IN ('missing', 'quarantined')
             AND (?1 IS NULL OR r.id IN (SELECT value FROM json_each(?1)))
           ORDER BY t.path""",
        (None if root_ids is None else json.dumps(list(root_ids)),),
    ).fetchall()
    # Every place a track is listed at stays reserved, also those of files in quarantine:
    # undoing that must find its spot free.
    taken = {r[0] for r in conn.execute("SELECT path_key FROM tracks")}
    needed = companions = 0
    for r in rows:
        src = Path(r["path"])
        if r["status"] == "cloud_only":
            plan.skipped.append(
                {"track_id": r["id"], "path": r["path"], "reason": "Only in the cloud."}
            )
            continue
        try:
            st = long_path(src).stat()
        except OSError:
            plan.skipped.append(
                {
                    "track_id": r["id"],
                    "path": r["path"],
                    "reason": "The file isn't there any more (run a scan).",
                }
            )
            continue
        if _in_place(src, folder, layout):
            continue
        if long_path(src).is_symlink():
            plan.skipped.append(
                {"track_id": r["id"], "path": r["path"], "reason": "A link, not a file."}
            )
            continue
        companions += any(long_path(src.with_suffix(s)).exists() for s in COMPANIONS)
        wanted = (folder / str(year_got(st)) if layout == "year" else folder) / src.name
        dst = actions._unique(wanted, taken)
        cross = not actions.same_volume(src, folder)
        needed += st.st_size if cross else 0
        plan.moves.append(
            Move(
                track_id=r["id"],
                src=str(src),
                dst=str(dst),
                size_bytes=st.st_size,
                cross_volume=cross,
                note=None if dst == wanted else f"renamed to {dst.name}",
            )
        )
    if companions:
        plan.notes.append(
            f"{companions} file(s) have a cue sheet or lyrics file beside them. Those stay behind."
        )
    if needed:
        free = shutil.disk_usage(long_path(actions._existing_ancestor(folder))).free
        if needed > free:
            raise ActionError(
                f"Not enough room on the drive of {folder}: {needed / 1e9:.1f} GB needed, "
                f"{free / 1e9:.1f} GB free."
            )
    return plan


def _in_place(src: Path, folder: Path, layout: str) -> bool:
    """Already tidy. Any year counts, so a second run never moves a file again."""
    parent, home = src.parent, path_key(folder)
    if layout == "single":
        return path_key(parent) == home
    year = parent.name
    return path_key(parent.parent) == home and len(year) == 4 and year.isdecimal()


def prepare(conn: sqlite3.Connection, plan: Plan) -> None:
    """After the user's yes: create the main folder and make it a music folder, so that the
    tracks stay in the library."""
    folder = Path(plan.folder)
    if actions._root_of(conn, folder) is not None:
        return
    try:
        long_path(folder).mkdir(parents=True, exist_ok=True)
        add_root(conn, folder)
    except OSError as e:
        raise ActionError(f"Can't create {folder}: {e.strerror or e}") from e
    except RootError as e:
        raise ActionError(str(e)) from e
