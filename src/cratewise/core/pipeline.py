"""Analysis pipeline: decides which analyzers must run on which tracks, runs them, and
writes the results (analyzers themselves never touch the database).

An analyzer runs on a track if:
- it never ran on it,
- it ran with a different version (bump `version` -> re-run everywhere),
- the file changed since (different modification time),
- one of its dependencies runs again, or
- it failed/was skipped before and `retry_failed` is set.

Failures never stop the job: the run is stored as `failed` with the message, reported
as a job error, and the next track continues.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any, Protocol

from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    TrackInfo,
)
from cratewise.db import transaction, utc_now

ANALYZABLE_STATUSES = ("present", "unreadable")
WRITE_BATCH = 50


class Hooks(Protocol):
    """How the pipeline talks to whoever runs it (the job system, a test, …)."""

    def progress(self, done: int, total: int) -> None: ...
    def error(self, message: str, *, path: str | None, track_id: int | None,
              analyzer: str | None) -> None: ...  # fmt: skip
    def checkpoint(self) -> None:
        """Called between tracks: may block (pause) or raise (cancel)."""


class NullHooks:
    def progress(self, done: int, total: int) -> None:
        pass

    def error(
        self, message: str, *, path: str | None, track_id: int | None, analyzer: str | None
    ) -> None:
        pass

    def checkpoint(self) -> None:
        pass


@dataclass
class AnalyzerCounts:
    ok: int = 0
    failed: int = 0
    skipped: int = 0


@dataclass
class AnalyzeResult:
    tracks_total: int = 0  # tracks that could be analyzed
    tracks_analyzed: int = 0  # tracks where at least one analyzer ran
    unreadable: int = 0  # tracks newly marked unreadable
    by_analyzer: dict[str, AnalyzerCounts] = field(default_factory=dict)
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "tracks_total": self.tracks_total,
            "tracks_analyzed": self.tracks_analyzed,
            "unreadable": self.unreadable,
            "by_analyzer": {k: vars(v) for k, v in self.by_analyzer.items()},
            "seconds": round(self.seconds, 2),
        }


@dataclass(frozen=True)
class _Run:
    version: int
    status: str
    file_mtime_ns: int | None


@dataclass
class _Outcome:
    analyzer: Analyzer
    status: str  # ok / failed / skipped
    result: AnalyzerResult | None = None
    error: str | None = None
    duration_ms: int = 0


@dataclass
class _Work:
    track: TrackInfo
    status: str
    analyzers: list[Analyzer]
    deps_ok_before: set[str]  # dependencies that already succeeded in earlier jobs


def _track_columns(conn: sqlite3.Connection) -> set[str]:
    return {r[1] for r in conn.execute("PRAGMA table_info(tracks)")}


def plan(
    conn: sqlite3.Connection,
    analyzers: Sequence[Analyzer],
    *,
    retry_failed: bool = False,
    track_ids: Iterable[int] | None = None,
) -> tuple[list[_Work], int]:
    """(work items, number of analyzable tracks)."""
    names = [a.name for a in analyzers]
    marks = ",".join("?" * len(ANALYZABLE_STATUSES))
    sql = f"SELECT * FROM tracks WHERE status IN ({marks})"
    params: list[Any] = list(ANALYZABLE_STATUSES)
    if track_ids is not None:
        ids = list(track_ids)
        sql += f" AND id IN ({','.join('?' * len(ids))})" if ids else " AND 0"
        params += ids
    rows = conn.execute(sql + " ORDER BY id", params).fetchall()

    all_deps = {d for a in analyzers for d in a.depends_on}
    wanted = set(names) | all_deps
    runs: dict[tuple[int, str], _Run] = {}
    for r in conn.execute(
        "SELECT track_id, analyzer, version, status, file_mtime_ns FROM analysis_runs"
    ):
        if r["analyzer"] in wanted:
            runs[(r["track_id"], r["analyzer"])] = _Run(
                r["version"], r["status"], r["file_mtime_ns"]
            )

    work: list[_Work] = []
    for row in rows:
        fields = dict(row)
        track = TrackInfo(
            id=row["id"],
            path=row["path"],
            ext=row["ext"] or "",
            size_bytes=row["size_bytes"],
            mtime_ns=row["mtime_ns"],
            filename=row["filename"] or "",
            fields=fields,
        )
        due: list[Analyzer] = []
        for a in analyzers:
            if not a.applies_to(track):
                continue
            run = runs.get((track.id, a.name))
            if (
                run is None
                or run.version != a.version
                or run.file_mtime_ns != track.mtime_ns
                or (retry_failed and run.status != "ok")
                or any(d in {x.name for x in due} for d in a.depends_on)
            ):
                due.append(a)
        if due:
            deps_ok = {
                d
                for d in all_deps
                if (r := runs.get((track.id, d))) is not None
                and r.status == "ok"
                and r.file_mtime_ns == track.mtime_ns
            }
            work.append(_Work(track, row["status"], due, deps_ok))
    return work, len(rows)


def analyze_track(item: _Work) -> list[_Outcome]:
    """Run the due analyzers for one track (in a worker thread). Never raises."""
    ctx = AnalysisContext(item.track)
    outcomes: list[_Outcome] = []
    status_now: dict[str, str] = {}
    for a in item.analyzers:
        blocked = [
            d
            for d in a.depends_on
            if status_now.get(d, "ok" if d in item.deps_ok_before else "missing") != "ok"
        ]
        if blocked:
            outcomes.append(_Outcome(a, "skipped", error=f"needs {', '.join(blocked)}"))
            status_now[a.name] = "skipped"
            continue
        started = time.perf_counter()
        try:
            res = a.analyze(ctx)
            ctx.results[a.name] = res
            outcome = _Outcome(a, "ok", result=res)
        except AnalyzerError as e:
            outcome = _Outcome(a, "failed", error=str(e))
        except Exception as e:  # a bug in an analyzer must not stop the job
            outcome = _Outcome(a, "failed", error=f"{type(e).__name__}: {e}")
        outcome.duration_ms = round((time.perf_counter() - started) * 1000)
        outcomes.append(outcome)
        status_now[a.name] = outcome.status
    return outcomes


class _ResultWriter:
    def __init__(self, conn: sqlite3.Connection, hooks: Hooks, result: AnalyzeResult) -> None:
        self.conn = conn
        self.hooks = hooks
        self.result = result
        self.pending: list[tuple[_Work, list[_Outcome]]] = []

    def add(self, item: _Work, outcomes: list[_Outcome]) -> None:
        self.pending.append((item, outcomes))
        if len(self.pending) >= WRITE_BATCH:
            self.flush()

    def flush(self) -> None:
        if not self.pending:
            return
        now = utc_now()
        with transaction(self.conn):
            for item, outcomes in self.pending:
                self._write(item, outcomes, now)
        self.pending = []

    def _write(self, item: _Work, outcomes: list[_Outcome], now: str) -> None:
        t = item.track
        self.result.tracks_analyzed += 1
        new_status: str | None = None
        for o in outcomes:
            counts = self.result.by_analyzer.setdefault(o.analyzer.name, AnalyzerCounts())
            extra: dict[str, Any] = {}
            if o.status == "ok" and o.result is not None:
                counts.ok += 1
                cols = o.analyzer.columns
                if cols:
                    assignments = ", ".join(f"{c} = ?" for c in cols)
                    values = [o.result.fields.get(c) for c in cols]
                    self.conn.execute(
                        f"UPDATE tracks SET {assignments} WHERE id = ?", [*values, t.id]
                    )
                extra = dict(o.result.extra)
                if o.result.warnings:
                    extra["warnings"] = o.result.warnings
                if o.analyzer.marks_unreadable and item.status == "unreadable":
                    new_status = "present"
            elif o.status == "failed":
                counts.failed += 1
                self.hooks.error(
                    o.error or "failed", path=t.path, track_id=t.id, analyzer=o.analyzer.name
                )
                if o.analyzer.marks_unreadable:
                    new_status = "unreadable"
            else:
                counts.skipped += 1
            self.conn.execute(
                "INSERT OR REPLACE INTO analysis_runs (track_id, analyzer, version, status, "
                "error, file_mtime_ns, ran_at, duration_ms, extra) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    t.id,
                    o.analyzer.name,
                    o.analyzer.version,
                    o.status,
                    o.error,
                    t.mtime_ns,
                    now,
                    o.duration_ms,
                    json.dumps(extra, ensure_ascii=False) if extra else None,
                ),
            )
        if new_status and new_status != item.status:
            if new_status == "unreadable":
                self.result.unreadable += 1
            self.conn.execute("UPDATE tracks SET status = ? WHERE id = ?", (new_status, t.id))


def default_workers() -> int:
    """Cheap analyzers are mostly waiting for the disk: a few threads are plenty."""
    return min(8, (os.cpu_count() or 2))


def run_analysis(
    conn: sqlite3.Connection,
    analyzers: Sequence[Analyzer],
    *,
    hooks: Hooks | None = None,
    retry_failed: bool = False,
    track_ids: Iterable[int] | None = None,
    workers: int = 0,
) -> AnalyzeResult:
    hooks = hooks or NullHooks()
    started = time.monotonic()
    unknown = {c for a in analyzers for c in a.columns} - _track_columns(conn)
    if unknown:
        raise ValueError(f"analyzers write unknown track columns: {sorted(unknown)}")

    work, total_tracks = plan(conn, analyzers, retry_failed=retry_failed, track_ids=track_ids)
    result = AnalyzeResult(tracks_total=total_tracks)
    writer = _ResultWriter(conn, hooks, result)
    total = len(work)
    hooks.progress(0, total)

    n_workers = workers or default_workers()
    pool = ThreadPoolExecutor(max_workers=n_workers, thread_name_prefix="cw-analyze")
    pending: dict[Future[list[_Outcome]], _Work] = {}
    queue = iter(work)
    done = 0
    try:
        for item in queue:
            pending[pool.submit(analyze_track, item)] = item
            if len(pending) >= n_workers * 2:
                break
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for fut in finished:
                item = pending.pop(fut)
                writer.add(item, fut.result())
                done += 1
            hooks.progress(done, total)
            hooks.checkpoint()  # pause blocks here; cancel raises
            while len(pending) < n_workers * 2 and (nxt := next(queue, None)) is not None:
                pending[pool.submit(analyze_track, nxt)] = nxt
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        # Whatever finished is valid: keep it, even when the job was cancelled.
        writer.flush()

    # Files that came back from "missing" keep their old failed fileinfo run.
    unreadable_analyzers = [a.name for a in analyzers if a.marks_unreadable]
    if unreadable_analyzers:
        marks = ",".join("?" * len(unreadable_analyzers))
        conn.execute(
            f"""UPDATE tracks SET status = 'unreadable' WHERE status = 'present' AND id IN (
                SELECT r.track_id FROM analysis_runs r JOIN tracks t ON t.id = r.track_id
                WHERE r.analyzer IN ({marks}) AND r.status = 'failed'
                  AND r.file_mtime_ns IS t.mtime_ns)""",
            unreadable_analyzers,
        )
    result.seconds = time.monotonic() - started
    return result
