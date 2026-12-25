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


# Tracks that would be moved away if every open duplicate group kept only its keeper.
_EXTRA_COPIES = """
    SELECT m.track_id FROM duplicate_members m JOIN duplicate_groups g ON g.id = m.group_id
    WHERE g.status = 'open' AND m.track_id IS NOT g.keeper_track_id
"""


def library_insights(conn: sqlite3.Connection) -> dict[str, Any]:
    """The Overview's second layer (U4): library health, top genres and labels, and how
    the library grew. Separate from `library_stats` so the first numbers show at once."""
    present = "status = 'present'"
    h = conn.execute(
        f"""WITH extra AS ({_EXTRA_COPIES})
            SELECT COUNT(*),
                   COALESCE(SUM(bpm IS NOT NULL
                       AND COALESCE(quality_verdict, '') NOT IN
                           ('fake_lossless', 'low_bitrate', 'suspicious')
                       AND COALESCE(artist, '') != '' AND COALESCE(title, '') != ''
                       AND id NOT IN (SELECT track_id FROM extra)), 0),
                   COALESCE(SUM(id IN (SELECT track_id FROM extra)), 0),
                   COALESCE(SUM(bpm IS NULL), 0)
            FROM tracks NOT INDEXED WHERE {present}"""
    ).fetchone()
    return {
        # "Clean": analyzed, no quality problem, has artist + title, not an extra copy.
        "health": {
            "tracks": int(h[0]),
            "clean": int(h[1]),
            "extra_copies": int(h[2]),
            "not_analyzed": int(h[3]),
        },
        "genres": _pairs(
            conn,
            f"SELECT genre_tag, COUNT(*) FROM tracks NOT INDEXED WHERE {present}"
            " AND COALESCE(genre_tag, '') != '' GROUP BY genre_tag COLLATE NOCASE"
            " ORDER BY 2 DESC, 1 LIMIT 12",
        ),
        "labels": _pairs(
            conn,
            f"SELECT label, COUNT(*) FROM tracks NOT INDEXED WHERE {present}"
            " AND COALESCE(label, '') != '' GROUP BY label COLLATE NOCASE"
            " ORDER BY 2 DESC, 1 LIMIT 12",
        ),
        # Files per month of their date on disk (see year_added), for the growth chart.
        "added_by_month": _pairs(
            conn,
            "SELECT strftime('%Y-%m', mtime_ns / 1000000000, 'unixepoch'), COUNT(*)"
            f" FROM tracks NOT INDEXED WHERE {present} AND mtime_ns IS NOT NULL"
            " GROUP BY 1 ORDER BY 1",
        ),
    }
