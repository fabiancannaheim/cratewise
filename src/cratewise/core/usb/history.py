"""What was played from a stick (M38, docs/PLAN_SETS.md): players note it in the stick's own list,
which an export replaces. So it is read and kept first. The stick is only read here."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from cratewise.core.usb import export, pdb
from cratewise.db import transaction, utc_now

log = logging.getLogger(__name__)


def read(root: Path) -> list[tuple[str, list[dict[str, Any]]]]:
    """(name, songs in the order played) for every history on the stick."""
    file = root / "PIONEER" / "rekordbox" / "export.pdb"
    if not file.is_file():
        return []
    return [
        (name, [{"path": s["file_path"], "title": s["title"]} for s in songs])
        for name, songs in pdb.read_history(file.read_bytes())
    ]


def keep(conn: sqlite3.Connection, root: Path, stick_id: str) -> int:
    """Save what is new; returns how many lists that were. A list that can't be read stops the
    export: it would be gone afterwards."""
    try:
        found = read(root)
    except Exception as e:
        log.exception("The history on the stick can't be read")
        raise export.ExportError(
            "The list of played songs on this stick can't be read, and an export would replace "
            "it. Nothing was changed. Format the stick, or use another one."
        ) from e
    if not found:
        return 0
    by_source = {
        export.source_id(Path(p)): int(i) for i, p in conn.execute("SELECT id, path FROM tracks")
    }
    ours = {e: by_source.get(s) for s, e in export.sources(root).items()}
    new = 0
    with transaction(conn):
        for name, songs in found:
            for s in songs:
                s["track_id"] = ours.get(s["path"])
            paths = [s["path"] for s in songs]
            last = conn.execute(
                "SELECT id, songs FROM played_lists WHERE stick_id = ? AND name = ?"
                " ORDER BY id DESC LIMIT 1",
                (stick_id, name),
            ).fetchone()
            before = [s["path"] for s in json.loads(last["songs"])] if last else None
            if before == paths:
                continue
            data = json.dumps(songs, ensure_ascii=False)
            if before and paths[: len(before)] == before:  # the same evening went on
                conn.execute(
                    "UPDATE played_lists SET songs = ?, found_at = ? WHERE id = ?",
                    (data, utc_now(), last["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO played_lists (stick_id, name, found_at, songs)"
                    " VALUES (?, ?, ?, ?)",
                    (stick_id, name, utc_now(), data),
                )
            new += 1
    return new
