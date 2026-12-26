"""Issue finder (docs/CLEANUP.md -> Issue detection).

Turns what the scan and the analyzers found into a list of problems per track, each
with a sentence the UI can show as is. Recomputing replaces the open issues; issues the
user ignored stay ignored (and stay hidden) even if they still apply.

Only reads tracks/analysis_runs and writes the issues table. Never touches files.
"""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
from dataclasses import dataclass, field
from typing import Any

from cratewise.db import transaction, utc_now

SEVERITY = {
    "unreadable": "problem",
    "truncated": "problem",
    "missing_file": "warning",
    "dropouts": "warning",
    "mono_bass_loss": "warning",
    "fake_lossless": "problem",
    "suspicious_lossless": "info",
    "low_bitrate": "warning",
    "missing_tags": "warning",
    "quiet": "warning",
    "clipping": "info",
    "bpm_mismatch": "info",
    "tiny_file": "warning",
    "long_silence": "info",
}
KINDS = tuple(SEVERITY)

LABELS = {
    "unreadable": "Unreadable",
    "truncated": "Cut off",
    "missing_file": "Missing file",
    "dropouts": "Dropouts",
    "mono_bass_loss": "Bass gone in mono",
    "fake_lossless": "Fake lossless",
    "suspicious_lossless": "Possibly fake lossless",
    "low_bitrate": "Low bitrate",
    "missing_tags": "Missing tags",
    "quiet": "Quiet",
    "clipping": "Heavy clipping",
    "bpm_mismatch": "BPM differs from tag",
    "tiny_file": "Very short",
    "long_silence": "Long silence",
}

# Share of samples in clipped runs. Loud club masters clip a lot: on the user's test copy
# the median was 2.8 % and the top 1 % above 9 %, so only the extreme cases are flagged.
CLIPPING_RATIO = 0.10
TINY_FILE_S = 30.0
# Against the middle of the library. Of 200 tracks of the test copy the quietest was 5.4
# below it, so only real outliers are named. With few tracks the middle means nothing.
QUIET_LU = 6.0
QUIET_MIN_TRACKS = 20
# Left and right added up: 3 dB less is half the bass. Ten real tracks lost 0-0.2.
MONO_LOSS_DB = 3.0


def _guess_source(cutoff_hz: int | None) -> str:
    """Typical MP3 encoder low-pass frequencies -> the bitrate it probably came from."""
    if cutoff_hz is None:
        return ""
    if cutoff_hz < 15500:
        return " (typical of a 96-128 kbps MP3)"
    if cutoff_hz < 17000:
        return " (typical of a 128 kbps MP3)"
    if cutoff_hz < 19000:
        return " (typical of a 160-192 kbps MP3)"
    return " (typical of a 256-320 kbps MP3)"


def _khz(hz: int | None) -> str:
    return f"{hz / 1000:.1f} kHz" if hz else "?"


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


@dataclass(frozen=True)
class Found:
    track_id: int
    kind: str
    details: dict[str, Any]


def _rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT t.id, t.status, t.is_lossless, t.bitrate_kbps, t.cutoff_hz, t.quality_verdict,
               t.artist, t.title, t.clipping_ratio, t.duration_s, t.tag_bpm, t.bpm, t.lufs,
               fi.status AS fileinfo_status, fi.error AS fileinfo_error,
               tg.status AS tags_status,
               json_extract(tk.extra, '$.tag_bpm_agrees') AS tag_bpm_agrees,
               json_extract(q.extra, '$.truncated') AS truncated,
               c.extra AS club
        FROM tracks t
        JOIN library_roots r ON r.id = t.root_id AND r.enabled = 1
        LEFT JOIN analysis_runs fi ON fi.track_id = t.id AND fi.analyzer = 'fileinfo'
        LEFT JOIN analysis_runs tk ON tk.track_id = t.id AND tk.analyzer = 'tempo_key'
        LEFT JOIN analysis_runs tg ON tg.track_id = t.id AND tg.analyzer = 'tags'
        LEFT JOIN analysis_runs q ON q.track_id = t.id AND q.analyzer = 'quality'
        LEFT JOIN analysis_runs c ON c.track_id = t.id AND c.analyzer = 'club' AND c.status = 'ok'
        WHERE t.status IN ('present', 'missing', 'unreadable')
        """
    ).fetchall()


def usual_loudness(rows: list[sqlite3.Row]) -> float | None:
    """The middle loudness of the tracks that are there, or None for a small library."""
    heard = [r["lufs"] for r in rows if r["status"] == "present" and r["lufs"] is not None]
    return statistics.median(heard) if len(heard) >= QUIET_MIN_TRACKS else None


def detect(r: sqlite3.Row | dict[str, Any], usual_lufs: float | None = None) -> list[Found]:
    """All issues of one track (row from `_rows`)."""
    tid = r["id"]
    out: list[Found] = []

    def add(kind: str, text: str, **extra: Any) -> None:
        out.append(Found(tid, kind, {"text": text, **extra}))

    if r["status"] == "missing":
        add("missing_file", "Not found on the last scan (moved or deleted outside Cratewise).")
        return out
    if r["status"] == "unreadable" or r["fileinfo_status"] == "failed":
        add("unreadable", f"Can't be read: {r['fileinfo_error'] or 'not a valid audio file'}.")
        return out

    cutoff = r["cutoff_hz"]
    verdict = r["quality_verdict"]
    if verdict == "fake_lossless":
        add(
            "fake_lossless",
            f"Lossless file, but the sound stops at {_khz(cutoff)}{_guess_source(cutoff)}.",
            cutoff_hz=cutoff,
        )
    elif verdict == "suspicious":
        add(
            "suspicious_lossless",
            f"Lossless file whose sound stops at {_khz(cutoff)}: maybe made from a good MP3.",
            cutoff_hz=cutoff,
        )
    elif verdict == "low_bitrate":
        kbps = r["bitrate_kbps"]
        if kbps and kbps >= 256 and cutoff:
            text = (
                f"Says {kbps} kbps, but the sound stops at {_khz(cutoff)}{_guess_source(cutoff)}:"
                " probably re-encoded from a worse file."
            )
        elif cutoff:
            text = f"Low quality: {kbps or '?'} kbps, sound up to {_khz(cutoff)}."
        else:
            text = f"Low quality: {kbps or '?'} kbps."
        add("low_bitrate", text, bitrate_kbps=kbps, cutoff_hz=cutoff)

    # Only once the tags were read: right after a scan every track would look untagged.
    missing = [f for f in ("artist", "title") if not (r[f] or "").strip()]
    if missing and r["tags_status"] == "ok":
        add("missing_tags", f"No {' and no '.join(missing)} tag.", fields=missing)

    if r["truncated"]:
        add("truncated", "The sound stops early: the file claims to be longer than what plays.")

    club = json.loads(r["club"]) if r["club"] else {}
    if n := club.get("dropouts"):
        first = club["holes"][0][0]
        times = ", ".join(_clock(at) for at, _ in club["holes"][:3]) + (" …" if n > 3 else "")
        often = "once" if n == 1 else f"{n} times"
        add("dropouts", f"The sound drops out {often}: at {times}.", at=first, count=n)
    loss = club.get("mono_loss_db") or 0
    if loss >= MONO_LOSS_DB:
        lost = "Almost all" if loss >= 10 else f"{1 - 10 ** (-loss / 10):.0%}"
        add("mono_bass_loss", f"{lost} of the bass disappears on a mono system.", loss_db=loss)
    if club.get("silences"):
        at, length = club["silences"][0]
        add("long_silence", f"{length:.0f} seconds of silence at {_clock(at)}.", at=at)
    elif club.get("lead_s"):
        add("long_silence", f"Starts with {club['lead_s']:.0f} seconds of silence.", at=0)

    if usual_lufs is not None and r["lufs"] is not None and r["lufs"] <= usual_lufs - QUIET_LU:
        gain = round(usual_lufs - r["lufs"])
        add("quiet", f"Much quieter than your other tracks: needs about +{gain} dB.", gain_db=gain)

    ratio = r["clipping_ratio"]
    if ratio is not None and ratio >= CLIPPING_RATIO:
        add("clipping", f"{ratio:.0%} of the audio is clipped (distorted peaks).", ratio=ratio)

    if r["tag_bpm_agrees"] == 0 and r["tag_bpm"] and r["bpm"]:
        add(
            "bpm_mismatch",
            f"Tag says {r['tag_bpm']:g} BPM, detected {r['bpm']:.1f} BPM.",
            tag_bpm=r["tag_bpm"],
            bpm=r["bpm"],
        )

    dur = r["duration_s"]
    if dur is not None and dur < TINY_FILE_S:
        add(
            "tiny_file",
            f"Only {dur:.0f} seconds long: a preview clip or a broken file?",
            duration_s=dur,
        )
    return out


@dataclass
class IssueResult:
    open: int = 0
    added: int = 0
    removed: int = 0
    ignored: int = 0
    by_kind: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "open": self.open,
            "added": self.added,
            "removed": self.removed,
            "ignored": self.ignored,
            "by_kind": self.by_kind,
        }


def find_issues(conn: sqlite3.Connection) -> IssueResult:
    rows = _rows(conn)
    usual = usual_loudness(rows)
    found = {(f.track_id, f.kind): f for r in rows for f in detect(r, usual)}
    existing = {
        (r["track_id"], r["kind"]): r["status"]
        for r in conn.execute("SELECT track_id, kind, status FROM issues")
    }
    now = utc_now()
    res = IssueResult()
    with transaction(conn):
        stale = [k for k, status in existing.items() if status == "open" and k not in found]
        conn.executemany("DELETE FROM issues WHERE track_id=? AND kind=?", stale)
        res.removed = len(stale)
        for key, f in found.items():
            details = json.dumps(f.details)
            status = existing.get(key)
            if status is None:
                conn.execute(
                    "INSERT INTO issues (track_id, kind, severity, details, status, created_at)"
                    " VALUES (?, ?, ?, ?, 'open', ?)",
                    (f.track_id, f.kind, SEVERITY[f.kind], details, now),
                )
                res.added += 1
            else:
                conn.execute(
                    "UPDATE issues SET severity=?, details=? WHERE track_id=? AND kind=?",
                    (SEVERITY[f.kind], details, f.track_id, f.kind),
                )
                if status == "ignored":
                    res.ignored += 1
                    continue
                if status == "resolved":  # it came back
                    conn.execute("UPDATE issues SET status='open' WHERE track_id=? AND kind=?", key)
            res.by_kind[f.kind] = res.by_kind.get(f.kind, 0) + 1
            res.open += 1
    return res


def issue_counts(conn: sqlite3.Connection) -> dict[str, dict[str, int]]:
    """Open/ignored counts per kind, for the Issues tabs."""
    out = {k: {"open": 0, "ignored": 0} for k in KINDS}
    rows = conn.execute(
        """SELECT i.kind, i.status, COUNT(*) FROM issues i JOIN tracks t ON t.id = i.track_id
           WHERE t.status != 'quarantined' GROUP BY 1, 2"""
    )
    for kind, status, n in rows:
        if kind in out and status in out[kind]:
            out[kind][status] = n
    return out


def set_issue_status(conn: sqlite3.Connection, issue_ids: list[int], status: str) -> int:
    if status not in ("open", "ignored"):
        raise ValueError(f"unknown issue status {status!r}")
    if not issue_ids:
        return 0
    marks = ",".join("?" * len(issue_ids))
    with transaction(conn):
        cur = conn.execute(
            f"UPDATE issues SET status=? WHERE id IN ({marks})", [status, *issue_ids]
        )
    return cur.rowcount


ISSUE_TRACK_COLUMNS = (
    "path", "filename", "ext", "status", "artist", "title", "mix", "bitrate_kbps",
    "duration_s", "quality_verdict", "cutoff_hz", "bpm", "key_camelot", "size_bytes",
)  # fmt: skip


def list_issues(
    conn: sqlite3.Connection,
    kind: str | None = None,
    status: str = "open",
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    where = ["i.status = ?", "t.status != 'quarantined'"]
    params: list[Any] = [status]
    if kind:
        if kind not in SEVERITY:
            raise ValueError(f"Unknown issue kind {kind!r}.")
        where.append("i.kind = ?")
        params.append(kind)
    sql_where = " AND ".join(where)
    (total,) = conn.execute(
        f"SELECT COUNT(*) FROM issues i JOIN tracks t ON t.id = i.track_id WHERE {sql_where}",
        params,
    ).fetchone()
    cols = ", ".join(f"t.{c}" for c in ISSUE_TRACK_COLUMNS)
    rows = conn.execute(
        f"""SELECT i.id, i.track_id, i.kind, i.severity, i.details, i.status, i.created_at,
                   {cols}
            FROM issues i JOIN tracks t ON t.id = i.track_id
            WHERE {sql_where}
            ORDER BY CASE i.severity WHEN 'problem' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END,
                     t.artist COLLATE NOCASE, t.title COLLATE NOCASE, i.id
            LIMIT ? OFFSET ?""",
        [*params, limit, offset],
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["details"] = json.loads(d["details"] or "{}")
        out.append(d)
    _add_suggestions(conn, out)
    return out, int(total)


# Beatport downloads are named "<track id>_<Title>_(<Mix>).wav"; WAVs carry no tags.
_BEATPORT_NAME = re.compile(r"^(\d{5,10})_.+")


def _add_suggestions(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> None:
    """A suggested fix for "missing tags" (UI_PLAN 4.7): the tags of another copy of the
    same song (duplicate group), and the Beatport page for Beatport downloads. Shown
    only; writing tags comes later."""
    todo = [i for i in items if i["kind"] == "missing_tags"]
    if not todo:
        return
    ids = [i["track_id"] for i in todo]
    marks = ",".join("?" * len(ids))
    copies: dict[int, dict[str, Any]] = {}
    for tid, oid, artist, title, mix in conn.execute(
        f"""SELECT m.track_id, t.id, t.artist, t.title, t.mix
            FROM duplicate_members m
            JOIN duplicate_groups g ON g.id = m.group_id AND g.status != 'ignored'
            JOIN duplicate_members o ON o.group_id = m.group_id AND o.track_id != m.track_id
            JOIN tracks t ON t.id = o.track_id
            WHERE m.track_id IN ({marks})
              AND COALESCE(t.artist, '') != '' AND COALESCE(t.title, '') != ''
            ORDER BY t.id""",
        ids,
    ):
        copies.setdefault(tid, {"track_id": oid, "artist": artist, "title": title, "mix": mix})
    for i in todo:
        s: dict[str, Any] = {}
        if i["track_id"] in copies:
            s["from_copy"] = copies[i["track_id"]]
        m = _BEATPORT_NAME.match(i["filename"] or "")
        if m:
            s["beatport_id"] = m.group(1)
        if s:
            i["suggestion"] = s
