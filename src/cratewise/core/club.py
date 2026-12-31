"""Club check of a list of tracks (M20): ready, have a look, or a problem, with the reasons.

Built from the issues that are open anyway, so ignoring one on the Issues page counts here too.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal

PROBLEMS = ("unreadable", "missing_file", "truncated")
LOOK = (
    "dropouts", "mono_bass_loss", "long_silence", "fake_lossless", "low_bitrate", "quiet",
    "clipping", "tiny_file",
)  # fmt: skip
_BATCH = 500

LeaveOut = Literal["none", "problems", "all"]


def flagged(conn: sqlite3.Connection, which: LeaveOut) -> set[int]:
    """Songs to leave out of an export: those with a problem, or all with something to say."""
    if which == "none":
        return set()
    kinds = PROBLEMS if which == "problems" else PROBLEMS + LOOK
    marks = ",".join("?" * len(kinds))
    sql = f"SELECT track_id FROM issues WHERE status = 'open' AND kind IN ({marks})"
    return {r[0] for r in conn.execute(sql, kinds)}


def check(conn: sqlite3.Connection, track_ids: list[int]) -> dict[str, Any]:
    """Keeps the order of `track_ids`; only tracks with something to say are listed."""
    ids = list(dict.fromkeys(track_ids))
    tracks: dict[int, sqlite3.Row] = {}
    reasons: dict[int, list[dict[str, Any]]] = {}
    for i in range(0, len(ids), _BATCH):
        part = ids[i : i + _BATCH]
        marks = ",".join("?" * len(part))
        for r in conn.execute(
            f"""SELECT t.id, t.artist, t.title, t.mix, t.filename, t.duration_s,
                       EXISTS (SELECT 1 FROM analysis_runs a WHERE a.track_id = t.id
                               AND a.analyzer = 'club' AND a.status = 'ok') AS checked
                FROM tracks t WHERE t.id IN ({marks})""",
            part,
        ):
            tracks[r["id"]] = r
        kinds = ",".join("?" * len(PROBLEMS + LOOK))
        for r in conn.execute(
            f"""SELECT track_id, kind, details FROM issues
                WHERE status = 'open' AND track_id IN ({marks}) AND kind IN ({kinds})
                ORDER BY kind""",
            [*part, *PROBLEMS, *LOOK],
        ):
            d = json.loads(r["details"] or "{}")
            reasons.setdefault(r["track_id"], []).append(
                {"kind": r["kind"], "text": d.get("text", ""), "at": d.get("at")}
            )
    found = []
    unchecked: list[int] = []
    for tid in ids:
        t = tracks.get(tid)
        if t is None:
            continue
        why = reasons.get(tid, [])
        bad = any(w["kind"] in PROBLEMS for w in why)
        if not t["checked"] and not bad:
            unchecked.append(tid)
        if why:
            found.append(
                {
                    "id": tid, "artist": t["artist"], "title": t["title"] or t["filename"],
                    "mix": t["mix"], "duration_s": t["duration_s"],
                    "level": "problem" if bad else "look",
                    "reasons": sorted(why, key=lambda w: w["kind"] not in PROBLEMS),
                }
            )  # fmt: skip
    found.sort(key=lambda f: f["level"] != "problem")
    listed = {f["id"] for f in found}
    ready = sum(1 for tid, t in tracks.items() if tid not in listed and t["checked"])
    return {"tracks": len(tracks), "ready": ready, "unchecked": unchecked, "found": found}
