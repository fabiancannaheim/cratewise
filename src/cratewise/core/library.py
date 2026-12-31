"""Library roots (the music folders Cratewise manages) and library-wide counts.

Adding a root only records the folder; nothing inside it is read or changed.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from cratewise.db import transaction, utc_now
from cratewise.paths import is_under, long_path, path_key


class RootError(ValueError):
    """A library folder can't be added/removed; the message is shown to the user."""

    user_facing = True


@dataclass(frozen=True)
class Root:
    id: int
    path: str
    path_key: str
    added_at: str
    enabled: bool
    track_count: int


def normalize_root_path(path: str | os.PathLike[str]) -> str:
    """Absolute path, kept as the user typed it otherwise.

    Deliberately not `resolve()`: that would turn a mapped NAS drive (Z:\\) into its
    UNC path and follow junctions, which would surprise the user.
    """
    expanded = Path(os.fspath(path)).expanduser()
    return os.path.abspath(expanded)  # noqa: PTH100 - see docstring


def _row_to_root(row: sqlite3.Row) -> Root:
    return Root(
        id=row["id"],
        path=row["path"],
        path_key=row["path_key"],
        added_at=row["added_at"],
        enabled=bool(row["enabled"]),
        track_count=row["track_count"],
    )


def list_roots(conn: sqlite3.Connection) -> list[Root]:
    rows = conn.execute(
        """
        SELECT r.*, COUNT(t.id) AS track_count
        FROM library_roots r LEFT JOIN tracks t ON t.root_id = r.id
        GROUP BY r.id ORDER BY r.id
        """
    ).fetchall()
    return [_row_to_root(r) for r in rows]


def get_root(conn: sqlite3.Connection, root_id: int) -> Root | None:
    return next((r for r in list_roots(conn) if r.id == root_id), None)


def find_root(conn: sqlite3.Connection, ref: str) -> Root | None:
    """Find a root by its number (as shown in `roots list`) or by its path."""
    if ref.isdigit():
        return get_root(conn, int(ref))
    key = path_key(normalize_root_path(ref))
    return next((r for r in list_roots(conn) if r.path_key == key), None)


def add_root(conn: sqlite3.Connection, path: str | os.PathLike[str]) -> Root:
    abs_path = normalize_root_path(path)
    if not long_path(Path(abs_path)).is_dir():
        raise RootError(f"Folder not found (or not a folder): {abs_path}")
    key = path_key(abs_path)
    with transaction(conn):
        for root in list_roots(conn):
            if root.path_key == key:
                raise RootError(f"Already a library folder: {root.path}")
            if is_under(key, root.path_key):
                raise RootError(f"{abs_path} is inside the library folder {root.path} already.")
            if is_under(root.path_key, key):
                raise RootError(
                    f"{abs_path} contains the library folder {root.path}. "
                    "Remove that one first, then add this one."
                )
        cur = conn.execute(
            "INSERT INTO library_roots (path, path_key, added_at) VALUES (?, ?, ?)",
            (abs_path, key, utc_now()),
        )
    added = get_root(conn, int(cur.lastrowid or 0))
    assert added is not None
    return added


def check_switch(
    conn: sqlite3.Connection, old_id: int, paths: Sequence[str | os.PathLike[str]]
) -> list[str]:
    """Can the music folder `old_id` be replaced by these folders? Returns their full paths,
    or raises RootError with the reason."""
    roots = list_roots(conn)
    old = next((r for r in roots if r.id == old_id), None)
    if old is None:
        raise RootError(f"No library folder with number {old_id}.")
    if not old.enabled:
        raise RootError(f"{old.path} is switched off, so there is nothing to switch from.")
    wanted: dict[str, str] = {}
    for p in paths:
        full = normalize_root_path(p)
        wanted[path_key(full)] = full
    if not wanted:
        raise RootError("Choose the new music folder first.")
    for key, full in wanted.items():
        if not long_path(Path(full)).is_dir():
            raise RootError(f"Folder not found (or not a folder): {full}")
        for other_key, other in wanted.items():
            if other_key != key and is_under(other_key, key):
                raise RootError(f"{other} is inside {full}. Choose only one of them.")
        for r in roots:
            if r.path_key == key:
                # A folder that was switched off, or never read, may be used (again).
                if r.id == old_id or (r.enabled and r.track_count):
                    raise RootError(f"Already a library folder: {r.path}")
            elif is_under(key, r.path_key):
                raise RootError(f"{full} is inside the library folder {r.path}.")
            elif is_under(r.path_key, key):
                if r.id != old_id:
                    raise RootError(
                        f"{full} contains the library folder {r.path}. Forget that one first."
                    )
                if long_path(Path(r.path)).exists():
                    raise RootError(
                        f"The old folder {r.path} is inside {full}, so its files would show up"
                        " twice. Move the old folder somewhere else in Explorer or Finder first,"
                        " or choose the folders beside it one by one. Your answers are kept."
                    )
    return list(wanted.values())


def prepare_switch(
    conn: sqlite3.Connection, old_id: int, paths: Sequence[str | os.PathLike[str]]
) -> list[int]:
    """Record the new folders, switched off until their scan is written. Returns their ids."""
    full_paths = check_switch(conn, old_id, paths)
    ids = []
    with transaction(conn):
        for full in full_paths:
            key = path_key(full)
            conn.execute(
                "INSERT INTO library_roots (path, path_key, added_at, enabled) VALUES (?, ?, ?, 0)"
                " ON CONFLICT (path_key) DO NOTHING",
                (full, key, utc_now()),
            )
            ids.append(
                conn.execute("SELECT id FROM library_roots WHERE path_key = ?", (key,)).fetchone()[
                    0
                ]
            )
    return ids


def drop_unused_roots(conn: sqlite3.Connection, root_ids: Sequence[int]) -> None:
    """After a switch that didn't happen: forget the folders it recorded."""
    with transaction(conn):
        conn.executemany(
            "DELETE FROM library_roots WHERE id = ? AND enabled = 0"
            " AND NOT EXISTS (SELECT 1 FROM tracks WHERE root_id = library_roots.id)",
            [(i,) for i in root_ids],
        )


def remove_root(conn: sqlite3.Connection, root_id: int) -> int:
    """Forget a root and what Cratewise found out about its tracks. What the user said about
    them is kept for the day the songs are back (core/answers.py).

    Only database rows are removed; no file is touched. Returns the number of tracks
    forgotten.
    """
    root = get_root(conn, root_id)
    if root is None:
        raise RootError(f"No library folder with number {root_id}.")
    from cratewise.core import answers

    with transaction(conn):
        answers.put_aside(conn, root_id)
        conn.execute("DELETE FROM library_roots WHERE id = ?", (root_id,))
    return root.track_count


def set_root_enabled(conn: sqlite3.Connection, root_id: int, enabled: bool) -> Root:
    """Disabled folders are skipped by scans; their tracks stay in the database."""
    with transaction(conn):
        cur = conn.execute(
            "UPDATE library_roots SET enabled = ? WHERE id = ?", (int(enabled), root_id)
        )
    root = get_root(conn, root_id)
    if cur.rowcount == 0 or root is None:
        raise RootError(f"No library folder with number {root_id}.")
    return root


@dataclass(frozen=True)
class LibraryStatus:
    roots: int
    tracks: int
    tracks_by_status: dict[str, int]


def library_status(conn: sqlite3.Connection) -> LibraryStatus:
    (roots,) = conn.execute("SELECT COUNT(*) FROM library_roots").fetchone()
    by_status = {
        row["status"]: row["n"]
        for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM tracks GROUP BY status ORDER BY status"
        )
    }
    return LibraryStatus(roots=roots, tracks=sum(by_status.values()), tracks_by_status=by_status)
