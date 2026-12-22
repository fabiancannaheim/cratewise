"""Numbers for the Overview dashboard. Read-only; only tracks that are present count."""

from __future__ import annotations

import sqlite3
from typing import Any

BPM_RANGE = (70, 180)


def _pairs(conn: sqlite3.Connection, sql: str) -> list[dict[str, Any]]:
    return [{"value": r[0], "n": r[1]} for r in conn.execute(sql)]


def library_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    # Whole-table counts: one straight pass over the table beats jumping through an
    # index and looking up every row's status (NOT INDEXED).
    present = "status = 'present'"
    t = conn.execute(
        f"""SELECT COUNT(*), COALESCE(SUM(size_bytes), 0), COALESCE(SUM(duration_s), 0),
                   COALESCE(SUM(is_lossless = 1), 0),
                   COALESCE(SUM(bpm IS NOT NULL), 0)
            FROM tracks NOT INDEXED WHERE {present}"""
    ).fetchone()
    tracks = int(t[0])
    lo, hi = BPM_RANGE
    bpm = {
        int(r[0]): int(r[1])
        for r in conn.execute(
            f"SELECT CAST(round(bpm) AS INTEGER), COUNT(*) FROM tracks NOT INDEXED"
            f" WHERE {present} AND bpm BETWEEN ? AND ? GROUP BY 1",
            (lo, hi),
        )
    }
    problems = conn.execute(
        f"""SELECT COALESCE(SUM(quality_verdict = 'fake_lossless'), 0),
                   COALESCE(SUM(quality_verdict = 'low_bitrate'), 0),
                   COALESCE(SUM(quality_verdict = 'suspicious'), 0),
                   COALESCE(SUM(COALESCE(artist, '') = '' OR COALESCE(title, '') = ''), 0)
            FROM tracks NOT INDEXED WHERE {present}"""
    ).fetchone()
    open_groups = "SELECT COUNT(*) FROM duplicate_groups WHERE status = 'open'"
    (groups,) = conn.execute(open_groups).fetchone()
    # Space freed if every open group kept only its keeper.
    reclaimable = conn.execute(
        """SELECT COALESCE(SUM(t.size_bytes), 0) FROM duplicate_members m
           JOIN duplicate_groups g ON g.id = m.group_id
           JOIN tracks t ON t.id = m.track_id
           WHERE g.status = 'open' AND t.status = 'present'
             AND m.track_id IS NOT g.keeper_track_id"""
    ).fetchone()[0]
    issues = conn.execute("SELECT COUNT(*) FROM issues WHERE status = 'open'").fetchone()[0]
    return {
        "totals": {
            "tracks": tracks,
            "size_bytes": int(t[1]),
            "duration_s": float(t[2]),
            "lossless": int(t[3]),
            "analyzed": int(t[4]),
        },
        "formats": _pairs(
            conn,
            f"SELECT lower(ext), COUNT(*) FROM tracks NOT INDEXED WHERE {present}"
            " GROUP BY lower(ext) ORDER BY 2 DESC",
        ),
        "quality": _pairs(
            conn,
            f"SELECT quality_verdict, COUNT(*) FROM tracks NOT INDEXED WHERE {present}"
            " AND quality_verdict IS NOT NULL GROUP BY 1 ORDER BY 2 DESC",
        ),
        "bpm": [{"value": b, "n": bpm.get(b, 0)} for b in range(lo, hi + 1)],
        "keys": _pairs(
            conn,
            f"SELECT key_camelot, COUNT(*) FROM tracks NOT INDEXED WHERE {present}"
            " AND key_camelot IS NOT NULL GROUP BY 1",
        ),
        "year_released": _pairs(
            conn,
            f"SELECT year, COUNT(*) FROM tracks NOT INDEXED WHERE {present}"
            " AND year BETWEEN 1900 AND 2100 GROUP BY 1 ORDER BY 1",
        ),
        # "Added" = the file's date on disk: the first scan sees every file at once, so
        # the scan date would put the whole library into one year.
        "year_added": _pairs(
            conn,
            "SELECT CAST(strftime('%Y', mtime_ns / 1000000000, 'unixepoch') AS INTEGER),"
            f" COUNT(*) FROM tracks NOT INDEXED WHERE {present} AND mtime_ns IS NOT NULL"
            " GROUP BY 1 ORDER BY 1",
        ),
        "problems": {
            "fake_lossless": int(problems[0]),
            "low_bitrate": int(problems[1]),
            "suspicious": int(problems[2]),
            "missing_tags": int(problems[3]),
            "duplicate_groups": int(groups),
            "reclaimable_bytes": int(reclaimable),
            "open_issues": int(issues),
        },
    }
