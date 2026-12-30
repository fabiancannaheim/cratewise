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
import threading
import time
from collections import deque
from collections.abc import Callable, Collection, Iterable, Sequence
from concurrent.futures import (
    FIRST_COMPLETED,
    Executor,
    Future,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from multiprocessing import connection, get_context, parent_process
from typing import Any, Protocol

from cratewise.core import genres, grids, values
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    TrackInfo,
)
from cratewise.db import transaction, utc_now

_TAG_LAYER = {f"tag_{f}" for f in values.FIELDS}
_GENRE_INPUT = {"genre_tag", "bpm", "arousal"}  # arousal: the sound models' styles are new

ANALYZABLE_STATUSES = ("present", "unreadable")
WRITE_BATCH = 50


def end_with_parent() -> None:
    """Runs in each worker process: end when Cratewise ends, even if it crashed."""
    parent = parent_process()
    if parent is None:
        return

    def watch() -> None:
        connection.wait([parent.sentinel])
        os._exit(1)

    threading.Thread(target=watch, name="cw-parent-watch", daemon=True).start()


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
    options: dict[str, Any] = field(default_factory=dict)


def _track_columns(conn: sqlite3.Connection) -> set[str]:
    return {r[1] for r in conn.execute("PRAGMA table_info(tracks)")}


def plan(
    conn: sqlite3.Connection,
    analyzers: Sequence[Analyzer],
    *,
    retry_failed: bool = False,
    track_ids: Iterable[int] | None = None,
    force: bool = False,
    also: Collection[str] = (),
) -> tuple[list[_Work], int]:
    """(work items, number of analyzable tracks). `force` re-runs every analyzer, even
    up-to-date ones (the UI's "Re-analyze" on selected tracks). `also`: names of
    `on_request` analyzers to run even where nothing else is due."""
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

    by_hand = grids.of_all(conn)
    work: list[_Work] = []
    for row in rows:
        fields = dict(row)
        if row["id"] in by_hand:
            fields["beat_grid"] = by_hand[row["id"]]
        track = TrackInfo(
            id=row["id"],
            path=row["path"],
            ext=row["ext"] or "",
            size_bytes=row["size_bytes"],
            mtime_ns=row["mtime_ns"],
            filename=row["filename"] or "",
            fields=fields,
        )
        deps_ok = {
            d
            for d in all_deps
            if (r := runs.get((track.id, d))) is not None
            and r.status == "ok"
            and r.file_mtime_ns == track.mtime_ns
        }
        due: list[Analyzer] = []
        due_names: set[str] = set()
        for a in analyzers:
            if not a.applies_to(track):
                continue
            run = runs.get((track.id, a.name))
            if (
                force
                or run is None
                or run.version != a.version
                or run.file_mtime_ns != track.mtime_ns
                or (retry_failed and run.status != "ok")
                # Skipped because a dependency had failed, and that one works now.
                or (run.status == "skipped" and all(d in deps_ok for d in a.depends_on))
                or (a.rerun_with_deps and any(d in due_names for d in a.depends_on))
            ):
                due.append(a)
                due_names.add(a.name)
        if any(not a.on_request or a.name in also for a in due):
            work.append(_Work(track, row["status"], due, deps_ok))
    return work, len(rows)


def analyze_track(item: _Work) -> list[_Outcome]:
    """Run the due analyzers for one track (in a worker thread or process).

    Top-level and picklable on purpose: Windows starts worker processes fresh
    ("spawn"), so everything a worker needs must be importable. Never raises.
    """
    ctx = AnalysisContext(item.track, item.options)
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
            tagged: list[int] = []
            genre_input: list[int] = []
            for item, outcomes in self.pending:
                self._write(item, outcomes, now)
                if any(o.status == "ok" and _TAG_LAYER & set(o.analyzer.columns) for o in outcomes):
                    tagged.append(item.track.id)
                if any(
                    o.status == "ok" and _GENRE_INPUT & set(o.analyzer.columns) for o in outcomes
                ):
                    genre_input.append(item.track.id)
            # New tags -> recompute the shown values (user values stay on top, D-035).
            values.refresh_shown(self.conn, tagged)
            # A tempo set by hand stays (M39).
            grids.keep_bpm(
                self.conn,
                [
                    item.track.id
                    for item, outcomes in self.pending
                    if any(o.status == "ok" and "bpm" in o.analyzer.columns for o in outcomes)
                ],
            )
            # New genre tags or BPM -> the track's own genres (M15).
            genres.recompute(self.conn, genre_input)
        self.pending = []

    def _write(self, item: _Work, outcomes: list[_Outcome], now: str) -> None:
        t = item.track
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
                for name in o.analyzer.blobs:
                    blob = o.result.blobs.get(name)
                    if blob is None:
                        self.conn.execute(
                            "DELETE FROM track_blobs WHERE track_id = ? AND name = ?",
                            (t.id, name),
                        )
                    else:
                        self.conn.execute(
                            "INSERT OR REPLACE INTO track_blobs (track_id, name, data) "
                            "VALUES (?, ?, ?)",
                            (t.id, name, blob),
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
            # Only if nothing else changed it meanwhile (e.g. moved to quarantine while
            # this track was being analyzed).
            self.conn.execute(
                "UPDATE tracks SET status = ? WHERE id = ? AND status = ?",
                (new_status, t.id, item.status),
            )


def default_workers(cost: str) -> int:
    cores = os.cpu_count() or 2
    if cost == "cheap":
        return min(8, cores)  # mostly waiting for the disk: a few threads are plenty
    # CPU- and memory-heavy (~70-250 MB per worker): half the cores keeps the PC usable
    # while a big library is analyzed (D-018). Raise [analysis] workers for more speed.
    return max(1, cores // 2)


def _threads(n: int) -> Executor:
    return ThreadPoolExecutor(max_workers=n, thread_name_prefix="cw-analyze")


def _processes(n: int) -> Executor:
    return ProcessPoolExecutor(
        max_workers=n, mp_context=get_context("spawn"), initializer=end_with_parent
    )


PHASE_LABELS = {"cheap": "Reading file info and tags", "audio": "Analyzing audio"}


CRASHED = "The analysis crashed on this file, so it was left out."
# So many crashes without a single track that works: it isn't the files.
HOPELESS = 10


def _all_failed(item: _Work, error: str) -> list[_Outcome]:
    return [_Outcome(a, "failed", error=error) for a in item.analyzers]


def _execute(
    conn: sqlite3.Connection,
    work: list[_Work],
    writer: _ResultWriter,
    hooks: Hooks,
    make_executor: Callable[[int], Executor],
    n_workers: int,
) -> None:
    """A file that kills its worker process takes the whole pool with it. The tracks that were
    under way are then tried again one at a time, so only the culprit is left out."""
    total = len(work)
    hooks.progress(0, total)
    pending: dict[Future[list[_Outcome]], _Work] = {}
    queue = deque(work)
    suspects: deque[_Work] = deque()
    done = crashes = 0
    executor = make_executor(n_workers)
    alone = False  # the pool has one worker and one track at a time

    def finish(item: _Work, outcomes: list[_Outcome]) -> None:
        nonlocal done
        writer.add(item, outcomes)
        done += 1

    def renew(workers: int) -> None:
        nonlocal executor
        executor.shutdown(wait=True, cancel_futures=True)
        executor = make_executor(workers)

    try:
        while pending or suspects or queue:
            if alone and not suspects and not pending:
                alone = False
                renew(n_workers)
            source, room = (suspects, 1) if alone else (queue, n_workers * 2)
            broken = False
            while source and len(pending) < room and not broken:
                try:
                    pending[executor.submit(analyze_track, source[0])] = source[0]
                    source.popleft()
                except BrokenProcessPool:  # noticed before a result said so
                    broken = True
            finished = wait(pending, return_when=FIRST_COMPLETED).done
            lost: list[_Work] = []
            for fut in finished:
                item = pending.pop(fut)
                try:
                    finish(item, fut.result())
                except BrokenProcessPool:
                    broken = True
                    lost.append(item)
                except Exception as e:  # a bug in an analyzer, or an answer that can't travel
                    finish(item, _all_failed(item, f"worker crashed: {type(e).__name__}: {e}"))
            if broken:
                for fut in wait(pending).done:  # a broken pool ends them all at once
                    item = pending.pop(fut)
                    if fut.exception() is None:
                        finish(item, fut.result())
                    else:
                        lost.append(item)
                if alone and lost:
                    crashes += 1
                    finish(lost[0], _all_failed(lost[0], CRASHED))
                    if crashes >= HOPELESS and crashes == done:
                        raise RuntimeError(
                            "The analysis crashes on every file, so it was stopped. "
                            "Restart the computer and try again."
                        )
                else:
                    suspects.extend(lost)
                alone = True
                renew(1)
            hooks.progress(done, total)
            hooks.checkpoint()  # pause blocks here; cancel raises
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
        # Whatever finished is valid: keep it, even when the job was cancelled.
        writer.flush()


def run_analysis(
    conn: sqlite3.Connection,
    analyzers: Sequence[Analyzer],
    *,
    hooks: Hooks | None = None,
    retry_failed: bool = False,
    track_ids: Iterable[int] | None = None,
    force: bool = False,
    workers: int = 0,
    options: dict[str, Any] | None = None,
    also: Collection[str] = (),
) -> AnalyzeResult:
    """Run `analyzers` where needed. Cheap ones first over all tracks (threads), then the
    audio analyzers (separate processes, one per core), so file info and tags are
    available within minutes even for a big library."""
    hooks = hooks or NullHooks()
    started = time.monotonic()
    unknown = {c for a in analyzers for c in a.columns} - _track_columns(conn)
    if unknown:
        raise ValueError(f"analyzers write unknown track columns: {sorted(unknown)}")
    ids = None if track_ids is None else list(track_ids)
    result = AnalyzeResult()
    writer = _ResultWriter(conn, hooks, result)
    analyzed: set[int] = set()

    phases = [
        ("cheap", [a for a in analyzers if a.cost == "cheap" and not a.requires_audio]),
        ("audio", [a for a in analyzers if a.cost != "cheap" or a.requires_audio]),
    ]
    for phase, selected in phases:
        if not selected:
            continue
        # Planned per phase: the audio phase needs the file info just written.
        work, result.tracks_total = plan(
            conn, selected, retry_failed=retry_failed, track_ids=ids, force=force, also=also
        )
        if not work:
            continue
        for item in work:
            item.options = dict(options or {})
        analyzed.update(item.track.id for item in work)
        set_phase = getattr(hooks, "phase", None)
        if set_phase is not None:
            set_phase(PHASE_LABELS[phase])
        n = workers or default_workers(phase)
        in_threads = phase == "cheap" or n == 1
        _execute(conn, work, writer, hooks, _threads if in_threads else _processes, n)

    result.tracks_analyzed = len(analyzed)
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
