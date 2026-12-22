"""Library roots (the music folders Cratewise manages) and library-wide counts.

Adding a root only records the folder; nothing inside it is read or changed.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from cratewise.db import transaction, utc_now
from cratewise.paths import is_under, long_path, path_key


class RootError(ValueError):
    """A library folder can't be added/removed; the message is shown to the user."""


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


def remove_root(conn: sqlite3.Connection, root_id: int) -> int:
    """Forget a root and everything Cratewise knows about its tracks.

    Only database rows are removed; no file is touched. Returns the number of tracks
    forgotten.
    """
    root = get_root(conn, root_id)
    if root is None:
        raise RootError(f"No library folder with number {root_id}.")
    with transaction(conn):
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
