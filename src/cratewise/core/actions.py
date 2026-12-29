"""File actions: move to quarantine, tidy into folders, undo. docs/CLEANUP.md.

This is the only code in Cratewise that changes files in the music folders (never while
they are protected, core/protection.py), and it only ever *moves* them (never deletes a
user's file):

- quarantine: music folder -> `<quarantine>/<batch>/<path inside the music folder>`
- tidy:       music folder -> another music folder (planned in core/tidy.py, D-053)
- restore:    back to where it was; if that spot is taken by now, next to it with a
  " (restored)" suffix, never overwriting anything.

Every move is written to `action_log` *before* it happens (status `moving` /
`restoring`), so after a crash `recover_actions()` can look where each file really is
and record the truth. Moves within one drive are a rename (instant, atomic). Between
drives the file is copied under a temporary name, checked (size + full hash), renamed,
and only then is the original removed.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from cratewise.core import cues, own_playlists, playlist_match, protection, values
from cratewise.core.protection import Permit
from cratewise.db import transaction, utc_now
from cratewise.paths import is_under, long_path, path_key

log = logging.getLogger(__name__)

QUARANTINE_DIRNAME = "_cratewise_quarantine"
PARTIAL_SUFFIX = ".cratewise-partial"
RESTORED_SUFFIX = " (restored)"
_HASH_CHUNK = 1024 * 1024
# Windows won't move a file that something is reading. Often that is over in a moment:
# Cratewise's own listening, a virus scanner, kDrive.
BUSY_WAIT_S = 6.0
BUSY_STEP_S = 0.2


class ActionError(ValueError):
    """An action can't be planned or started; the message is shown to the user."""


# ---------------------------------------------------------------------- helpers


def quarantine_dir(conn: sqlite3.Connection, configured: str = "") -> Path:
    """The configured folder, or `_cratewise_quarantine` in the first music folder."""
    if configured.strip():
        p = Path(configured.strip()).expanduser()
        if not p.is_absolute():
            raise ActionError("The quarantine folder in Settings must be a full path.")
        return p
    row = conn.execute(
        "SELECT path FROM library_roots ORDER BY enabled DESC, id LIMIT 1"
    ).fetchone()
    if row is None:
        raise ActionError("Add a music folder first.")
    return Path(row[0]) / QUARANTINE_DIRNAME


def _lp(p: Path) -> Path:
    return long_path(p)


def _exists(p: Path) -> bool:
    return os.path.lexists(_lp(p))


def _existing_ancestor(p: Path) -> Path:
    while not _exists(p) and p.parent != p:
        p = p.parent
    return p


def same_volume(a: Path, b: Path) -> bool:
    """True if `a` (a file) and `b` (a folder, maybe not created yet) are on one drive."""
    try:
        return _lp(a).stat().st_dev == _lp(_existing_ancestor(b)).stat().st_dev
    except OSError:
        return False


def file_hash(p: Path) -> str:
    h = hashlib.blake2b(digest_size=20)
    with _lp(p).open("rb") as f:
        while chunk := f.read(_HASH_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def same_content(a: Path, b: Path) -> bool:
    try:
        if _lp(a).stat().st_size != _lp(b).stat().st_size:
            return False
        return file_hash(a) == file_hash(b)
    except OSError:
        return False


def _busy(e: OSError) -> bool:
    """Opened by someone else right now (Windows errors 32 and 33), not forbidden."""
    return getattr(e, "winerror", None) in (32, 33)


def _when_free(step: Callable[[], None]) -> None:
    """Do it, and while the file is in use, try again for a few seconds."""
    end = time.monotonic() + BUSY_WAIT_S
    while True:
        try:
            step()
            return
        except OSError as e:
            if not _busy(e) or time.monotonic() >= end:
                raise
        time.sleep(BUSY_STEP_S)


def describe_error(e: OSError) -> str:
    """A sentence for the user. Windows reports a file opened elsewhere as error 32."""
    if _busy(e) or isinstance(e, PermissionError):
        return (
            "The file is in use or protected (maybe open in Rekordbox or a player). "
            "Close it and try again."
        )
    if isinstance(e, FileNotFoundError):
        return "The file isn't there any more."
    if e.errno == errno.ENOSPC:
        return "Not enough free space on the drive it should go to."
    return e.strerror or str(e)


def _rename_no_overwrite(src: Path, dst: Path) -> None:
    if _exists(dst):
        raise FileExistsError(errno.EEXIST, "target already exists", str(dst))
    # Windows' rename refuses to overwrite by itself. Elsewhere it would replace a file that
    # appeared since the check (a sync client), so there: a second name, then drop the first.
    if sys.platform != "win32" and not src.is_symlink():
        try:
            os.link(src, dst)
        except FileExistsError:
            raise
        except OSError:
            pass  # a drive without hard links (exFAT, some network drives), or another drive
        else:
            try:
                src.unlink()
            except OSError:
                dst.unlink()  # only the second name; the file stays where it was
                raise
            return
    _lp(src).rename(_lp(dst))


def _two_names(a: Path, b: Path) -> bool:
    """One file under both names: a move stopped between its two steps (see above)."""
    try:
        sa, sb = _lp(a).lstat(), _lp(b).lstat()
    except OSError:
        return False
    return (
        sys.platform != "win32"
        and (sa.st_dev, sa.st_ino) == (sb.st_dev, sb.st_ino)
        and sa.st_nlink > 1
        and os.path.realpath(a) != os.path.realpath(b)
    )


def move_file(permit: Permit, src: Path, dst: Path, cross_volume: bool | None = None) -> None:
    """Move without ever overwriting. Between drives: copy, verify, then remove `src`."""
    _lp(dst.parent).mkdir(parents=True, exist_ok=True)
    if cross_volume is None:
        cross_volume = not same_volume(src, dst.parent)
    if not cross_volume:
        try:
            _when_free(lambda: _rename_no_overwrite(src, dst))
            return
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
    _copy_verify_remove(src, dst)


def _copy_to_disk(src: Path, dst: Path) -> None:
    """Copy with dates, and wait until the drive really has it: the original goes next, and a
    power cut must not take both."""
    with _lp(src).open("rb") as a, _lp(dst).open("wb") as b:
        shutil.copyfileobj(a, b, 1024 * 1024)
        b.flush()
        os.fsync(b.fileno())
    shutil.copystat(_lp(src), _lp(dst))


def _copy_verify_remove(src: Path, dst: Path) -> None:
    if _exists(dst):
        raise FileExistsError(errno.EEXIST, "target already exists", str(dst))
    tmp = dst.with_name(dst.name + PARTIAL_SUFFIX)
    try:
        _copy_to_disk(src, tmp)
        if not same_content(src, tmp):
            raise OSError(errno.EIO, "the copy doesn't match the original")
        _when_free(lambda: _rename_no_overwrite(tmp, dst))
    except BaseException:
        _remove_quietly(tmp)
        raise
    try:
        _when_free(lambda: _lp(src).unlink())
    except OSError:
        # Couldn't remove the original: take back the copy, the file stays where it was.
        _remove_quietly(dst)
        raise


def _remove_quietly(p: Path) -> None:
    try:
        if _exists(p):
            _lp(p).unlink()
    except OSError:
        log.warning("couldn't remove temporary file %s", p)


def _unique(p: Path, taken: set[str]) -> Path:
    """`p`, or `name (2).ext`, `name (3).ext` ... if that path exists or is planned."""
    candidate, n = p, 1
    while path_key(candidate) in taken or _exists(candidate):
        n += 1
        candidate = p.with_name(f"{p.stem} ({n}){p.suffix}")
    taken.add(path_key(candidate))
    return candidate


def _known_to_other(conn: sqlite3.Connection, p: Path, track_id: int | None) -> bool:
    """Another track is listed at this place, even if its file isn't there right now
    (missing, or in quarantine and waiting to come back here)."""
    row = conn.execute("SELECT id FROM tracks WHERE path_key=?", (path_key(p),)).fetchone()
    return row is not None and row[0] != track_id


def _restore_target(conn: sqlite3.Connection, src: Path, track_id: int | None) -> Path:
    def taken(p: Path) -> bool:
        return _exists(p) or _known_to_other(conn, p, track_id)

    if not taken(src):
        return src
    n, candidate = 1, src.with_name(f"{src.stem}{RESTORED_SUFFIX}{src.suffix}")
    while taken(candidate):
        n += 1
        candidate = src.with_name(f"{src.stem}{RESTORED_SUFFIX[:-1]} {n}){src.suffix}")
    return candidate


def _remove_empty_dirs(top: Path, stop: Path) -> None:
    """Remove empty folders from `top` upwards, never `stop` or above. Only removes
    folders that are empty, so nothing can be lost."""
    p = top
    while path_key(p) != path_key(stop) and is_under(path_key(p), path_key(stop)):
        try:
            _lp(p).rmdir()
        except OSError:
            return
        p = p.parent


# ---------------------------------------------------------------------- planning


@dataclass
class Move:
    track_id: int
    src: str
    dst: str
    size_bytes: int
    cross_volume: bool
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "track_id": self.track_id,
            "src": self.src,
            "dst": self.dst,
            "size_bytes": self.size_bytes,
            "cross_volume": self.cross_volume,
            "note": self.note,
        }


@dataclass
class Plan:
    batch_id: str
    label: str
    folder: str
    moves: list[Move] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    groups: list[int] = field(default_factory=list)
    action: str = "quarantine"  # or "tidy"
    notes: list[str] = field(default_factory=list)
    upgrades: list[dict[str, Any]] = field(default_factory=list)  # core/upgrades.py: pairs()

    @property
    def total_bytes(self) -> int:
        return sum(m.size_bytes for m in self.moves)

    def warnings(self) -> list[str]:
        out = []
        cross = sum(m.cross_volume for m in self.moves)
        if cross:
            out.append(
                f"{cross} file(s) go to another drive: they are copied, checked, and only "
                "then removed from where they were (slower)."
            )
        renamed = sum(1 for m in self.moves if m.note)
        if renamed:
            out.append(f"{renamed} file(s) get a number added because the name was taken.")
        if self.skipped:
            out.append(f"{len(self.skipped)} file(s) can't be moved (see the list).")
        return out + self.notes

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "label": self.label,
            "folder": self.folder,
            "count": len(self.moves),
            "total_bytes": self.total_bytes,
            "moves": [m.to_dict() for m in self.moves],
            "skipped": self.skipped,
            "groups": self.groups,
            "warnings": self.warnings(),
        }


def _new_batch_id(conn: sqlite3.Connection, folder: Path, slug: str) -> str:
    base = f"{datetime.now():%Y-%m-%d_%H%M%S}_{slug}"
    batch, n = base, 1
    while conn.execute(
        "SELECT 1 FROM action_batches WHERE batch_id=?", (batch,)
    ).fetchone() or _exists(folder / batch):
        n += 1
        batch = f"{base}-{n}"
    return batch


def plan_quarantine(
    conn: sqlite3.Connection,
    track_ids: Sequence[int],
    configured_dir: str = "",
    label: str = "Moved to quarantine",
    slug: str = "manual",
    groups: Sequence[int] = (),
) -> Plan:
    """What would move where. Changes nothing (not even the database)."""
    if not track_ids:
        raise ActionError("No tracks selected.")
    folder = quarantine_dir(conn, configured_dir)
    batch = _new_batch_id(conn, folder, slug)
    plan = Plan(batch_id=batch, label=label, folder=str(folder), groups=list(groups))
    marks = ",".join("?" * len(track_ids))
    rows = conn.execute(
        f"""SELECT t.id, t.path, t.rel_path, t.filename, t.status, t.size_bytes,
                   r.path AS root_path
            FROM tracks t JOIN library_roots r ON r.id = t.root_id
            WHERE t.id IN ({marks}) ORDER BY t.path""",
        list(track_ids),
    ).fetchall()
    found = {r["id"] for r in rows}
    for tid in track_ids:
        if tid not in found:
            plan.skipped.append({"track_id": tid, "path": None, "reason": "Unknown track."})
    taken: set[str] = set()
    qkey = path_key(folder)
    for r in rows:
        src = Path(r["path"])
        reason = None
        if r["status"] == "quarantined":
            reason = "Already in quarantine."
        elif is_under(path_key(src), qkey):
            reason = "Already inside the quarantine folder."
        elif not _exists(src):
            reason = "The file isn't there any more (run a scan)."
        if reason:
            plan.skipped.append({"track_id": r["id"], "path": r["path"], "reason": reason})
            continue
        rel = Path(r["rel_path"]) if r["rel_path"] else Path(r["filename"] or src.name)
        wanted = folder / batch / rel
        dst = _unique(wanted, taken)
        try:
            size = _lp(src).stat().st_size
        except OSError:
            size = r["size_bytes"] or 0
        plan.moves.append(
            Move(
                track_id=r["id"],
                src=str(src),
                dst=str(dst),
                size_bytes=size,
                cross_volume=not same_volume(src, folder),
                note=None if dst == wanted else f"renamed to {dst.name}",
            )
        )
    return plan


def record_plan(conn: sqlite3.Connection, plan: Plan) -> None:
    """Write the batch and one `planned` row per file, all or nothing. After this the
    apply step (a job) moves them; nothing has moved yet."""
    protection.permit(conn)
    if not plan.moves:
        raise ActionError("Nothing to move.")
    now = utc_now()
    ids = [m.track_id for m in plan.moves]
    with transaction(conn):
        busy = conn.execute(
            """SELECT COUNT(*) FROM tracks WHERE id IN (SELECT value FROM json_each(?))
                AND (status = 'quarantined'
                OR id IN (SELECT track_id FROM action_log
                          WHERE status IN ('planned', 'moving', 'restoring')))""",
            (json.dumps(ids),),
        ).fetchone()[0]
        if busy:
            raise ActionError(
                f"{busy} of these files were moved or are being moved meanwhile. "
                "Please check again."
            )
        if conn.execute(
            "SELECT 1 FROM action_batches WHERE batch_id=?", (plan.batch_id,)
        ).fetchone():  # two plans made within one second
            raise ActionError("Something else was moved meanwhile. Please check again.")
        conn.execute(
            "INSERT INTO action_batches (batch_id, action, label, folder, groups, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (plan.batch_id, plan.action, plan.label, plan.folder, json.dumps(plan.groups), now),
        )
        conn.executemany(
            "INSERT INTO action_log (batch_id, action, track_id, src_path, dst_path, status,"
            " size_bytes, created_at) VALUES (?, ?, ?, ?, ?, 'planned', ?, ?)",
            [
                (plan.batch_id, plan.action, m.track_id, m.src, m.dst, m.size_bytes, now)
                for m in plan.moves
            ],
        )
        moved = set(ids)
        conn.executemany(
            "INSERT INTO upgrades (batch_id, old_track_id, new_track_id, before, after)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                (
                    plan.batch_id, u["old"], u["new"],
                    json.dumps(u["before"]), json.dumps(u["after"]),
                )
                for u in plan.upgrades
                if u["old"] in moved
            ],
        )  # fmt: skip


# ---------------------------------------------------------------------- applying


@dataclass
class ActionResult:
    batch_id: str
    done: int = 0
    failed: int = 0
    bytes: int = 0
    groups_resolved: int = 0
    cues_left: int = 0  # songs whose cues could not follow to the kept file
    errors: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "done": self.done,
            "failed": self.failed,
            "bytes": self.bytes,
            "groups_resolved": self.groups_resolved,
            "cues_left": self.cues_left,
            "errors": self.errors[:50],
        }


Progress = Callable[[int, int], None]


def _set(conn: sqlite3.Connection, row_id: int, **values: Any) -> None:
    cols = ", ".join(f"{k}=?" for k in values)
    conn.execute(f"UPDATE action_log SET {cols} WHERE id=?", [*values.values(), row_id])


def apply_batch(
    conn: sqlite3.Connection,
    batch_id: str,
    progress: Progress | None = None,
    checkpoint: Callable[[], None] | None = None,
) -> ActionResult:
    """Move every `planned` file of the batch. One failure doesn't stop the others."""
    res = ActionResult(batch_id)
    rows = conn.execute(
        "SELECT * FROM action_log WHERE batch_id=? AND status='planned' ORDER BY id", (batch_id,)
    ).fetchall()
    for n, r in enumerate(rows):
        if progress:
            progress(n, len(rows))
        if checkpoint:
            try:
                checkpoint()
            except BaseException:  # cancelled: the files not reached yet stay where they are
                drop_planned(conn, batch_id)
                _resolve_groups(conn, batch_id)
                raise
        src, dst = Path(r["src_path"]), Path(r["dst_path"])
        try:
            allowed = protection.permit(conn)  # may be switched on while this runs
        except protection.ProtectedError:
            drop_planned(conn, batch_id, "Your files are protected; nothing changed.")
            _resolve_groups(conn, batch_id)
            raise
        try:
            # Before "moving" is written down: recovery trusts that the place was free.
            _check_still_right(conn, r)
            with transaction(conn):
                _set(conn, r["id"], status="moving")
            move_file(allowed, src, dst)
        except OSError as e:
            msg = describe_error(e)
            with transaction(conn):
                _set(conn, r["id"], status="failed", error=msg)
            res.failed += 1
            res.errors.append({"path": str(src), "error": msg})
            continue
        with transaction(conn):
            _moved(conn, r)
        res.done += 1
        if r["action"] == "tidy":
            _leave_no_empty_dirs(conn, src)
        res.bytes += r["size_bytes"] or 0
    if progress:
        progress(len(rows), len(rows))
    res.groups_resolved = _resolve_groups(conn, batch_id)
    res.cues_left = cues.left_behind(conn, _batch_groups(conn, batch_id))
    return res


def drop_planned(
    conn: sqlite3.Connection,
    batch_id: str,
    why: str = "Cancelled before this file's turn; nothing changed.",
) -> int:
    """The batch was cancelled: its files not reached yet stay, and are free again."""
    with transaction(conn):
        cur = conn.execute(
            "UPDATE action_log SET status='failed', error=? WHERE batch_id=? AND status='planned'",
            (why, batch_id),
        )
    return cur.rowcount


def _check_still_right(conn: sqlite3.Connection, r: sqlite3.Row) -> None:
    """The plan may be some minutes old."""
    dst = Path(r["dst_path"])
    if _exists(dst):
        raise FileExistsError(errno.EEXIST, "There is another file at the new place now.")
    if r["action"] != "tidy":
        groups = _batch_groups(conn, r["batch_id"])
        known = False
        for gid in groups:
            keeper = conn.execute(
                "SELECT t.id, t.path, t.status, g.status AS said FROM duplicate_groups g"
                " JOIN duplicate_members m ON m.group_id = g.id AND m.track_id = ?"
                " LEFT JOIN tracks t ON t.id = g.keeper_track_id WHERE g.id = ?",
                (r["track_id"], gid),
            ).fetchone()
            if keeper is None:
                continue
            known = True
            if keeper["said"] == "ignored":
                raise OSError(errno.ESTALE, "You said these are not duplicates, so it stays.")
            if keeper["id"] == r["track_id"]:
                raise OSError(errno.ESTALE, "This is the copy to keep by now, so it stays.")
            if not _is_there(keeper["path"], keeper["status"]):
                raise OSError(errno.ESTALE, "The copy to keep isn't there, so this one stays.")
        if groups and not known:
            raise OSError(errno.ESTALE, "The duplicates were searched again since. Look again.")
        return
    if _known_to_other(conn, dst, r["track_id"]):
        raise FileExistsError(errno.EEXIST, "Another track is listed at the new place.")
    if not _is_at(conn, r["track_id"], Path(r["src_path"])):
        raise OSError(errno.ESTALE, "This track is somewhere else by now.")


def _is_there(path: str | None, status: str | None) -> bool:
    return path is not None and status == "present" and _lp(Path(path)).is_file()


def groups_without_keeper(conn: sqlite3.Connection, group_ids: Iterable[int]) -> set[int]:
    """Duplicate groups whose copy to keep isn't there now (deleted, damaged, or its drive
    isn't connected). Their other copies may be the last ones."""
    rows = conn.execute(
        "SELECT g.id, t.path, t.status FROM duplicate_groups g"
        " LEFT JOIN tracks t ON t.id = g.keeper_track_id"
        " WHERE g.id IN (SELECT value FROM json_each(?))",
        (json.dumps(list(group_ids)),),
    )
    return {r["id"] for r in rows if not _is_there(r["path"], r["status"])}


def _is_at(conn: sqlite3.Connection, track_id: int | None, p: Path) -> bool:
    row = conn.execute("SELECT path_key, status FROM tracks WHERE id=?", (track_id,)).fetchone()
    return row is not None and row[0] == path_key(p) and row[1] != "quarantined"


def _why_not_back(conn: sqlite3.Connection, r: sqlite3.Row) -> str | None:
    """A tidied file lives on in the library, so before moving it back: is it still that
    track, and is its old music folder still one?"""
    if r["action"] != "tidy":
        return None
    if not _is_at(conn, r["track_id"], Path(r["dst_path"])):
        return "This track is somewhere else by now. If a later move is listed, undo that first."
    root = _root_of(conn, Path(r["src_path"]))
    if root is None or not root["enabled"]:
        return (
            "Its old folder isn't a music folder any more (or is switched off). "
            "Add it again in Settings, then undo."
        )
    return None


def _moved(conn: sqlite3.Connection, r: sqlite3.Row) -> None:
    """The file is at its new place: write that down (inside the caller's transaction)."""
    _set(conn, r["id"], status="applied", applied_at=utc_now())
    if r["track_id"] is None:
        return
    if r["action"] == "tidy":
        _set_place(conn, r["track_id"], Path(r["dst_path"]))
    else:
        conn.execute("UPDATE tracks SET status='quarantined' WHERE id=?", (r["track_id"],))


def _root_of(conn: sqlite3.Connection, p: Path) -> sqlite3.Row | None:
    """The music folder `p` is in. They never contain each other (library.add_root)."""
    key = path_key(p)
    rows: list[sqlite3.Row] = conn.execute("SELECT * FROM library_roots").fetchall()
    return next((r for r in rows if is_under(key, r["path_key"])), None)


def _set_place(conn: sqlite3.Connection, track_id: int, p: Path) -> None:
    """The same track, somewhere else: everything known about it stays."""
    root = _root_of(conn, p)
    rel = str(Path(*p.parts[len(Path(root["path"]).parts) :])) if root else None
    conn.execute(
        "UPDATE tracks SET path=?, path_key=?, filename=?, rel_path=?,"
        " root_id=COALESCE(?, root_id) WHERE id=?",
        (str(p), path_key(p), p.name, rel, root["id"] if root else None, track_id),
    )


def _leave_no_empty_dirs(conn: sqlite3.Connection, src: Path) -> None:
    root = _root_of(conn, src)
    if root is not None:
        _remove_empty_dirs(src.parent, Path(root["path"]))


def _batch_groups(conn: sqlite3.Connection, batch_id: str) -> list[int]:
    row = conn.execute("SELECT groups FROM action_batches WHERE batch_id=?", (batch_id,)).fetchone()
    return [int(g) for g in json.loads(row[0] or "[]")] if row else []


def _carry_over(conn: sqlite3.Connection, group_id: int) -> None:
    """The user's edits, playlist places and answers on removed copies go to the keeper (D-035)."""
    g = conn.execute(
        "SELECT keeper_track_id FROM duplicate_groups WHERE id = ? AND status != 'ignored'"
        " AND keeper_track_id IS NOT NULL",
        (group_id,),
    ).fetchone()
    if g is None:
        return
    values.inherit_to_keeper(conn, group_id)
    own_playlists.swap_to_keeper(conn, group_id)
    playlist_match.inherit(conn, group_id, int(g[0]))


def _resolve_groups(conn: sqlite3.Connection, batch_id: str) -> int:
    """Groups whose files other than the keeper are all in quarantine -> resolved. What the user
    did with the removed copies follows, also if another copy is still there or is missing."""
    resolved = 0
    with transaction(conn):
        for gid in _batch_groups(conn, batch_id):
            left = conn.execute(
                """SELECT COUNT(*) FROM duplicate_members m
                   JOIN duplicate_groups g ON g.id = m.group_id
                   JOIN tracks t ON t.id = m.track_id
                   WHERE m.group_id=? AND m.track_id IS NOT g.keeper_track_id
                     AND t.status != 'quarantined'""",
                (gid,),
            ).fetchone()[0]
            if left == 0:
                cur = conn.execute(
                    "UPDATE duplicate_groups SET status='resolved', updated_at=?"
                    " WHERE id=? AND status='open'",
                    (utc_now(), gid),
                )
                resolved += cur.rowcount
            _carry_over(conn, gid)
    # Compares the sound of the files, so not inside the transaction.
    cues.take_over(conn, _batch_groups(conn, batch_id))
    return resolved


# ---------------------------------------------------------------------- undo


def undo(
    conn: sqlite3.Connection,
    batch_id: str,
    action_ids: Iterable[int] | None = None,
    progress: Progress | None = None,
    checkpoint: Callable[[], None] | None = None,
) -> ActionResult:
    """Move the files of the batch back (all, or only `action_ids`)."""
    res = ActionResult(batch_id)
    sql = "SELECT * FROM action_log WHERE batch_id=? AND status='applied'"
    params: list[Any] = [batch_id]
    if action_ids is not None:
        ids = list(action_ids)
        if not ids:
            return res
        sql += f" AND id IN ({','.join('?' * len(ids))})"
        params += ids
    rows = conn.execute(sql + " ORDER BY id", params).fetchall()
    folder_row = conn.execute(
        "SELECT folder FROM action_batches WHERE batch_id=?", (batch_id,)
    ).fetchone()
    batch_dir = Path(folder_row[0]) / batch_id if folder_row and folder_row[0] else None
    for n, r in enumerate(rows):
        if progress:
            progress(n, len(rows))
        if checkpoint:
            checkpoint()
        allowed = protection.permit(conn)
        src, dst = Path(r["src_path"]), Path(r["dst_path"])
        if not _exists(dst):
            msg = (
                "Not where Cratewise put it any more (moved again, or moved by hand)."
                if r["action"] == "tidy"
                else "Not in the quarantine folder any more (deleted or moved by hand)."
            )
            with transaction(conn):
                _set(conn, r["id"], error=msg)
            res.failed += 1
            res.errors.append({"path": str(dst), "error": msg})
            continue
        if why := _why_not_back(conn, r):
            with transaction(conn):
                _set(conn, r["id"], error=why)
            res.failed += 1
            res.errors.append({"path": str(dst), "error": why})
            continue
        target = _restore_target(conn, src, r["track_id"])
        with transaction(conn):
            _set(conn, r["id"], status="restoring", restored_path=str(target), error=None)
        try:
            move_file(allowed, dst, target)
        except OSError as e:
            msg = describe_error(e)
            with transaction(conn):
                _set(conn, r["id"], status="applied", error=f"Restore failed: {msg}")
            res.failed += 1
            res.errors.append({"path": str(dst), "error": msg})
            continue
        _finish_restore(conn, r, target)
        res.done += 1
        res.bytes += r["size_bytes"] or 0
        if batch_dir is not None:
            _remove_empty_dirs(dst.parent, batch_dir.parent)
    if progress:
        progress(len(rows), len(rows))
    return res


def _finish_restore(conn: sqlite3.Connection, r: sqlite3.Row, target: Path) -> None:
    with transaction(conn):
        _set(conn, r["id"], status="undone", undone_at=utc_now(), restored_path=str(target))
        tid = r["track_id"]
        if tid is None:
            return
        track = conn.execute("SELECT status, path FROM tracks WHERE id=?", (tid,)).fetchone()
        if r["action"] == "tidy":
            if track is not None and path_key(track["path"]) == path_key(r["dst_path"]):
                _set_place(conn, tid, target)
            return
        if track is None or track["status"] != "quarantined":
            return  # the row was reused meanwhile; the next scan finds the file
        if path_key(target) == path_key(track["path"]):
            conn.execute("UPDATE tracks SET status='present' WHERE id=?", (tid,))
        else:
            conn.execute(
                "UPDATE tracks SET status='present', path=?, path_key=?, filename=?,"
                " rel_path=NULL WHERE id=?",
                (str(target), path_key(target), target.name, tid),
            )
        # What its resolve copied to the keeper goes again; the group is open again.
        values.drop_inherited(conn, tid)
        cues.drop_inherited(conn, tid)
        playlist_match.drop_inherited(conn, tid)
        own_playlists.swap_back(conn, tid)
        conn.execute(
            """UPDATE duplicate_groups SET status='open', updated_at=? WHERE status='resolved'
               AND id IN (SELECT group_id FROM duplicate_members WHERE track_id=?)""",
            (utc_now(), tid),
        )


# ---------------------------------------------------------------------- crash recovery


def recover_actions(conn: sqlite3.Connection) -> dict[str, int]:
    """After a crash or a forced quit: make every unfinished row tell the truth.

    - `planned` (never started): failed, nothing changed.
    - `moving`: look where the file is: in quarantine -> applied; still in place ->
      failed; in both places (a checked copy whose original wasn't removed yet) ->
      finish the move.
    - `restoring`: the same, in the other direction.

    While the files are protected, unfinished moves wait: settling them can mean removing a
    second copy.
    """
    out = {"planned": 0, "moving": 0, "restoring": 0}
    rows = conn.execute(
        "SELECT * FROM action_log WHERE status IN ('planned', 'moving', 'restoring') ORDER BY id"
    ).fetchall()
    if protection.is_on(conn):
        rows = [r for r in rows if r["status"] == "planned"]
        allowed = None
    else:
        allowed = protection.permit(conn)
    for r in rows:
        out[r["status"]] += 1
        try:
            if r["status"] == "planned":
                with transaction(conn):
                    msg = "Not moved: Cratewise was closed before this file's turn."
                    _set(conn, r["id"], status="failed", error=msg)
            elif allowed and r["status"] == "moving":
                _recover_move(allowed, conn, r)
            elif allowed:
                _recover_restore(allowed, conn, r)
        except (OSError, sqlite3.Error) as e:
            log.exception("recovery of action %s failed", r["id"])
            why = describe_error(e) if isinstance(e, OSError) else "another track is listed there"
            with transaction(conn):
                _set(conn, r["id"], status="failed", error=f"Check by hand: {why}")
    groups = {r["batch_id"] for r in rows}
    for batch in groups:
        _resolve_groups(conn, batch)
    return out


def _is_our_copy(r: sqlite3.Row, original: Path, copy: Path) -> bool:
    """The file is in both places: is that a finished move whose original is still to be
    removed? Tidied files live among the user's own, where an equal file can be another
    one, and within one drive a move never makes a copy."""
    if _two_names(original, copy):
        return True
    if r["action"] == "tidy" and same_volume(original, copy.parent):
        return False
    return same_content(original, copy)


def _recover_move(permit: Permit, conn: sqlite3.Connection, r: sqlite3.Row) -> None:
    src, dst = Path(r["src_path"]), Path(r["dst_path"])
    _remove_quietly(dst.with_name(dst.name + PARTIAL_SUFFIX))  # unfinished copy (ours)
    at_src, at_dst = _exists(src), _exists(dst)
    if at_dst and at_src and _is_our_copy(r, src, dst):
        _lp(src).unlink()  # the checked copy is complete: finish the move
        at_src = False
    if at_dst and not at_src:
        with transaction(conn):
            _moved(conn, r)
        return
    error = (
        "Interrupted before the move; nothing changed."
        if at_src
        else "File not found in either place; check both folders."
    )
    with transaction(conn):
        _set(conn, r["id"], status="failed", error=error)


def _recover_restore(permit: Permit, conn: sqlite3.Connection, r: sqlite3.Row) -> None:
    dst = Path(r["dst_path"])
    target = Path(r["restored_path"] or r["src_path"])
    _remove_quietly(target.with_name(target.name + PARTIAL_SUFFIX))
    at_q, at_target = _exists(dst), _exists(target)
    if at_q and at_target and _is_our_copy(r, dst, target):
        _lp(dst).unlink()  # our own quarantine copy, already safely back in place
        at_q = False
    if at_target and not at_q:
        _finish_restore(conn, r, target)
        return
    with transaction(conn):
        _set(conn, r["id"], status="applied", restored_path=None,
             error="Putting it back was interrupted; the file didn't move.")  # fmt: skip


# ---------------------------------------------------------------------- history


def list_batches(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """All of them: what isn't listed can't be undone in the app."""
    rows = conn.execute(
        """SELECT b.*,
                  COUNT(a.id) AS files,
                  COALESCE(SUM(a.size_bytes), 0) AS bytes,
                  COALESCE(SUM(a.status = 'applied'), 0) AS applied,
                  COALESCE(SUM(a.status = 'failed'), 0) AS failed,
                  COALESCE(SUM(a.status = 'undone'), 0) AS undone,
                  COALESCE(SUM(a.status IN ('planned', 'moving', 'restoring')), 0) AS busy,
                  COALESCE(SUM(CASE WHEN a.status = 'applied' AND a.action = 'quarantine'
                                    THEN a.size_bytes END), 0)
                    AS bytes_in_quarantine
           FROM action_batches b LEFT JOIN action_log a ON a.batch_id = b.batch_id
           GROUP BY b.batch_id ORDER BY b.created_at DESC, b.batch_id DESC""",
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["groups"] = json.loads(d["groups"] or "[]")
        out.append(d)
    return out


def batch_files(conn: sqlite3.Connection, batch_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT a.id, a.track_id, a.src_path, a.dst_path, a.status, a.error, a.size_bytes,
                  a.applied_at, a.undone_at, a.restored_path, t.artist, t.title, t.mix
           FROM action_log a LEFT JOIN tracks t ON t.id = a.track_id
           WHERE a.batch_id=? ORDER BY a.id""",
        (batch_id,),
    ).fetchall()
    return [dict(r) for r in rows]
