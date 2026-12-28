"""A folder that friends share, synced by kDrive, Dropbox or similar (M35, docs/PLAN_SHARE.md 5).

My file there is kept up to date, and newer files of friends I have added are read. Only files
with our ending directly in that folder are ever opened; only my own is ever written or removed.
Off until the user has chosen a folder and seen what is shared.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import stat
import threading
import time
from pathlib import Path
from typing import Any

from cratewise.core import friends, share
from cratewise.db import connect, transaction, utc_now

log = logging.getLogger(__name__)

KEY = "share.folder"  # in `settings`, as JSON
EMPTY: dict[str, Any] = {
    "folder": None, "genres": True, "playlists": [],
    "file": None, "digest": None, "written_at": None,  # my file there
    "error": None,  # why the last round didn't work out
    "seen": {},  # file name -> what was in it
    "met": [],  # ids of friends whose file was here
    "remove": [],  # my files in folders that couldn't be reached when sharing ended
}  # fmt: skip
MAX_FILES = 500
LOOK_S = 300.0  # cloud and network folders don't tell about changes, so we look
WRITE_S = 600.0
AWAY = "The folder can't be reached. What is already here still works."
_lock = threading.RLock()  # the background round and the user's clicks


def _load(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
    return {**EMPTY, "seen": {}, "met": [], "remove": [], **(json.loads(row[0]) if row else {})}


def _save(conn: sqlite3.Connection, state: dict[str, Any]) -> None:
    with transaction(conn):
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (KEY, json.dumps(state))
        )


# ---------------------------------------------------------------------- my file


def check(conn: sqlite3.Connection, folder: Path, data_dir: Path) -> Path:
    """The folder to use, or ShareError with the reason."""
    if not folder.is_absolute() or not folder.is_dir():
        raise share.ShareError("This folder can't be found.")
    real = folder.resolve()
    if real.is_relative_to(data_dir.resolve()):
        raise share.ShareError("This is Cratewise's own folder. Choose one that you share.")
    for (root,) in conn.execute("SELECT path FROM library_roots"):
        if real.is_relative_to(Path(root).resolve()):
            raise share.ShareError(
                "This folder is part of your music. Cratewise never writes there: choose another."
            )
    return folder


def _owner(file: Path) -> str | None:
    """Whose file it is; None if it isn't one of ours. OSError if it can't be read now."""
    try:
        return share.read(file)[0].id
    except share.ShareError:
        return None


def _put(
    conn: sqlite3.Connection, state: dict[str, Any], shared: share.Shared, name: str, file_name: str
) -> None:
    """Write my file, unless it already says the same."""
    folder, me = Path(state["folder"]), friends.my_id(conn)
    same = share.Header(me, name, "2000-01-01T00:00:00Z", 0)
    digest = hashlib.sha256(share.pack(shared, same)).hexdigest()
    if digest == state["digest"] and state["file"] and (folder / state["file"]).is_file():
        return
    target = folder / (state["file"] or file_name)
    if not state["file"] and target.exists() and _owner(target) != me:
        # A friend with the same name, or something else: never written over.
        target = folder / f"{file_name.removesuffix(share.SUFFIX)} {me[:8]}{share.SUFFIX}"
        if target.exists() and _owner(target) != me:
            raise share.ShareError(f"{target.name} is already in this folder and isn't yours.")
    share.write(target, share.pack(shared, friends.next_header(conn, name)))
    state.update(file=target.name, digest=digest, written_at=utc_now())


def start(
    conn: sqlite3.Connection, folder: Path, data_dir: Path, shared: share.Shared,
    name: str, file_name: str, genres: bool, playlists: list[int],
) -> None:  # fmt: skip
    """Share in this folder from now on, beginning with exactly what the preview showed."""
    with _lock:
        folder = check(conn, folder, data_dir)
        state = _load(conn)
        if state["folder"] and Path(state["folder"]) != folder:
            stop(conn)
            state = _load(conn)
        state.update(folder=str(folder), genres=genres, playlists=playlists, error=None)
        # Shared here again: what waited to be removed is my file now.
        state["remove"] = [f for f in state["remove"] if Path(f).parent != folder]
        try:
            _put(conn, state, shared, name, file_name)
        except OSError as e:
            raise share.ShareError("Cratewise can't write in this folder.") from e
        _save(conn, state)
        look(conn)


def update(conn: sqlite3.Connection) -> bool:
    """Bring my file up to date with the library. False: it didn't work out, try again."""
    with _lock:
        state = _load(conn)
        if not state["folder"]:
            return True
        there = {r[0] for r in conn.execute("SELECT id FROM playlists")}
        lists = [p for p in state["playlists"] if p in there]
        name = friends.my_name(conn)
        try:
            shared = share.collect(conn, state["genres"], lists)
            _put(conn, state, shared, name, f"library{share.SUFFIX}")
            state["error"] = None
        except OSError:
            state["error"] = "The folder can't be reached or written to. Cratewise tries again."
        except share.ShareError as e:
            state["error"] = str(e)
        _save(conn, state)
        return state["error"] is None


def stop(conn: sqlite3.Connection) -> str:
    """No more sharing here, and my file goes. `removed`, `later` (the folder can't be reached)
    or `kept` (what lies there isn't a file of mine)."""
    with _lock:
        state = _load(conn)
        if not state["folder"] or not state["file"]:
            result = "removed"
        else:
            result = _take_away(Path(state["folder"]) / state["file"], friends.my_id(conn))
            if result == "later":
                state["remove"].append(str(Path(state["folder"]) / state["file"]))
        _save(conn, {**EMPTY, "seen": {}, "met": [], "remove": state["remove"]})
        return result


def _take_away(file: Path, me: str) -> str:
    try:
        if not file.parent.is_dir():
            return "later"
        if not file.exists():
            return "removed"
        if _owner(file) != me:
            return "kept"
        file.unlink()
        return "removed"
    except OSError:
        return "later"


# ---------------------------------------------------------------------- friends' files


def look(conn: sqlite3.Connection) -> None:
    """Read what is new in the folder. Friends I know are updated; new ones are only listed."""
    with _lock:
        state = _load(conn)
        me = friends.my_id(conn)
        if state["remove"]:
            left = [f for f in state["remove"] if _take_away(Path(f), me) == "later"]
            if left != state["remove"]:
                state["remove"] = left
                _save(conn, state)
        if not state["folder"]:
            return
        try:
            files = _files(Path(state["folder"]))
        except OSError:
            state["error"] = AWAY
            _save(conn, state)
            return
        if state["error"] == AWAY:
            state["error"] = None
        seen: dict[str, Any] = {}
        for file, mark in files:
            old = state["seen"].get(file.name)
            seen[file.name] = old if old and old["mark"] == mark else _peek(file, mark, old)
        state["seen"] = seen
        known = {r["share_id"]: r["serial"] for r in conn.execute("SELECT * FROM friends")}
        for ident, (name, about) in _newest(seen, me).items():
            if ident in known and ident not in state["met"]:
                state["met"].append(ident)
            if about["serial"] > known.get(ident, about["serial"]):
                try:
                    friends.load(conn, Path(state["folder"]) / name)
                except share.ShareError as e:  # changed since: looked at again next time
                    seen[name] = {**about, "mark": None, "problem": str(e), "since": utc_now()}
        _save(conn, state)


def _files(folder: Path) -> list[tuple[Path, list[int]]]:
    out = []
    for p in sorted(folder.iterdir()):
        if p.suffix == share.SUFFIX and not p.name.startswith("."):
            info = p.lstat()
            if stat.S_ISREG(info.st_mode):  # no links: they could lead anywhere
                out.append((p, [info.st_size, info.st_mtime_ns]))
    return out[:MAX_FILES]


def _peek(file: Path, mark: list[int] | None, old: dict[str, Any] | None) -> dict[str, Any]:
    try:
        head, shared = share.read(file)
    except (OSError, share.ShareError) as e:
        why = str(e) if isinstance(e, share.ShareError) else "The file can't be opened."
        since = old["since"] if old and old.get("problem") else utc_now()
        if isinstance(e, OSError):  # a sync program may have it: read again next time
            mark = None
        # Whose it was is kept, so that the message can be shown with the friend.
        return {"id": None, "name": None, **(old or {}),
                "mark": mark, "problem": why, "since": since}  # fmt: skip
    return {
        "mark": mark, "id": head.id, "name": head.name, "serial": head.serial,
        "updated": head.updated, "songs": len(shared.songs), "problem": None,
    }  # fmt: skip


def _newest(seen: dict[str, Any], me: str) -> dict[str, tuple[str, dict[str, Any]]]:
    """Per friend the file with the highest number: a sync program can leave a second copy."""
    out: dict[str, tuple[str, dict[str, Any]]] = {}
    for name, about in seen.items():
        ident = about["id"]
        if about["problem"] or ident == me:
            continue
        if ident not in out or about["serial"] > out[ident][1]["serial"]:
            out[ident] = (name, about)
    return out


def add(conn: sqlite3.Connection, file_name: str) -> dict[str, Any]:
    """Take a friend that was found in the folder."""
    with _lock:
        state = _load(conn)
        if not state["folder"] or file_name not in state["seen"]:
            raise share.ShareError("This file isn't in the folder any more.")
        got = friends.load(conn, Path(state["folder"]) / file_name)
    look(conn)
    return got


def status(conn: sqlite3.Connection) -> dict[str, Any]:
    """For the page."""
    state = _load(conn)
    me = friends.my_id(conn)
    known = {r["share_id"]: r["id"] for r in conn.execute("SELECT id, share_id FROM friends")}
    newest = _newest(state["seen"], me)
    problems = [
        {"file": name, "friend": known.get(a["id"]), "why": a["problem"], "since": a["since"]}
        for name, a in state["seen"].items()
        if a["problem"] and a["id"] not in newest and name != state["file"]
    ]
    here = set(newest) | {a["id"] for a in state["seen"].values()}
    return {
        **{k: state[k] for k in ("folder", "file", "written_at", "error", "genres", "playlists")},
        "found": [
            {"file": f, "name": a["name"], "songs": a["songs"], "updated": a["updated"]}
            for ident, (f, a) in newest.items()
            if ident not in known
        ],
        "problems": problems,
        "gone": [known[i] for i in state["met"] if i in known and i not in here],
        "remove_later": len(state["remove"]),
    }


# ---------------------------------------------------------------------- in the background


def _busy(conn: sqlite3.Connection) -> bool:
    """A scan or analysis is changing the library: my file waits for the result."""
    return bool(
        conn.execute(
            "SELECT EXISTS (SELECT 1 FROM jobs WHERE kind IN ('scan', 'switch', 'analyze')"
            " AND status IN ('queued', 'running', 'paused'))"
        ).fetchone()[0]
    )


def rounds(db_file: Path, stopping: threading.Event) -> None:
    """Runs while the app is open."""
    conn = connect(db_file)
    try:
        written, version = -WRITE_S, -1
        while True:
            try:
                look(conn)
                now = conn.execute("PRAGMA data_version").fetchone()[0]
                due = now != version and time.monotonic() - written >= WRITE_S and not _busy(conn)
                if due and update(conn):
                    written, version = time.monotonic(), now
            except Exception:  # never the end of the app: the next round tries again
                log.exception("Shared folder: this round failed")
            if stopping.wait(LOOK_S):
                return
    finally:
        conn.close()
