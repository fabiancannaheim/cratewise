"""When things go wrong (D-059): a missing keeper, a crash, a second program, closing the app.
Only generated files in temporary folders."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, ClassVar

import pytest

from cratewise.config import Config
from cratewise.core import actions, backup, duplicates, jobs
from cratewise.core.instance import AlreadyRunning, InstanceLock
from cratewise.core.jobs import JobContext, JobControl, JobRunner
from cratewise.core.library import add_root
from cratewise.core.pipeline import CRASHED, plan, run_analysis
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult
from cratewise.core.scanner import scan
from cratewise.db import connect, open_database
from tests.cleanup_helpers import write_file


@pytest.fixture
def music(tmp_path: Path) -> Path:
    folder = tmp_path / "Music"
    folder.mkdir()
    return folder


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    return tmp_path / "db.sqlite3"


@pytest.fixture
def conn(db_file: Path, music: Path) -> sqlite3.Connection:
    c = open_database(db_file)
    add_root(c, music)
    return c


def wait_for(fn: Callable[[], bool], timeout: float = 15) -> None:
    end = time.monotonic() + timeout
    while not fn():
        assert time.monotonic() < end, "condition not reached in time"
        time.sleep(0.02)


def status(conn: sqlite3.Connection, job_id: int) -> str:
    job = jobs.get_job(conn, job_id)
    assert job is not None
    return str(job["status"])


# ---------------------------------------------------------------- the copy to keep


def three_copies(conn: sqlite3.Connection, music: Path) -> tuple[int, Path]:
    for n in "abc":
        write_file(music / f"{n}.mp3", b"same" * 50)
    scan(conn)
    duplicates.find_duplicates(conn)
    gid, path = conn.execute(
        "SELECT g.id, t.path FROM duplicate_groups g JOIN tracks t ON t.id = g.keeper_track_id"
    ).fetchone()
    return gid, Path(path)


@pytest.mark.parametrize("scanned", [True, False])
def test_group_without_its_keeper_is_not_safe(
    conn: sqlite3.Connection, music: Path, scanned: bool
) -> None:
    gid, keeper = three_copies(conn, music)
    assert actions.groups_without_keeper(conn, [gid]) == set()
    keeper.unlink()
    if scanned:
        scan(conn)
    assert actions.groups_without_keeper(conn, [gid]) == {gid}


def test_keeper_gone_after_the_plan_leaves_the_copies(
    conn: sqlite3.Connection, music: Path
) -> None:
    gid, keeper = three_copies(conn, music)
    groups, tracks = duplicates.files_to_resolve(conn, [gid])
    p = actions.plan_quarantine(conn, tracks, groups=groups)
    actions.record_plan(conn, p)
    keeper.unlink()
    res = actions.apply_batch(conn, p.batch_id)
    assert (res.done, res.failed) == (0, 2)
    assert len(list(music.glob("*.mp3"))) == 2
    assert conn.execute("SELECT status FROM duplicate_groups").fetchone()[0] == "open"


def test_history_lists_every_action(conn: sqlite3.Connection, music: Path) -> None:
    write_file(music / "a.mp3", b"a" * 50)
    scan(conn)
    for _ in range(205):
        p = actions.plan_quarantine(conn, [1])
        actions.record_plan(conn, p)
        actions.drop_planned(conn, p.batch_id)
    assert len(actions.list_batches(conn)) == 205


# ---------------------------------------------------------------- cancelled before it began


def test_cancel_while_waiting_frees_the_files(
    conn: sqlite3.Connection, music: Path, db_file: Path
) -> None:
    write_file(music / "a.mp3", b"a" * 50)
    scan(conn)
    r = JobRunner(db_file, Config)
    r.start()
    try:
        with jobs.LIBRARY_LOCK:  # "a scan is running"
            p = actions.plan_quarantine(conn, [1])
            actions.record_plan(conn, p)
            first = r.submit("apply_actions", {"batch_id": p.batch_id})
            wait_for(lambda: status(conn, first) == "running")
            r.control(first, "cancel")
            wait_for(lambda: status(conn, first) == "cancelled")
            again = actions.plan_quarantine(conn, [1])  # not "being moved meanwhile"
            actions.record_plan(conn, again)
    finally:
        r.stop()
    assert (music / "a.mp3").is_file()


def test_failing_in_the_middle_of_a_write_frees_the_files(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_file(music / "a.mp3", b"a" * 50)
    scan(conn)
    p = actions.plan_quarantine(conn, [1])
    actions.record_plan(conn, p)

    def breaks(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
        ctx.conn.execute("BEGIN IMMEDIATE")
        raise RuntimeError("kaputt")

    monkeypatch.setitem(jobs.JOB_KINDS, "apply_actions", breaks)
    job_id = jobs.create_job(conn, "apply_actions", {"batch_id": p.batch_id})
    jobs.run_job(conn, job_id, Config())
    assert status(conn, job_id) == "failed"
    actions.record_plan(conn, actions.plan_quarantine(conn, [1]))


# ---------------------------------------------------------------- closing the app


def endless(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    while True:
        ctx.checkpoint()
        time.sleep(0.02)


def test_analysis_goes_on_after_closing_but_only_once(
    conn: sqlite3.Connection, db_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(jobs.JOB_KINDS, "analyze", endless)
    r = JobRunner(db_file, Config)
    r.start()
    job_id = r.submit("analyze")
    wait_for(lambda: status(conn, job_id) == "running")
    r.stop()
    assert status(conn, job_id) == "interrupted"
    r = JobRunner(db_file, Config)
    r.start()
    wait_for(lambda: status(conn, job_id) == "running")
    # Now the app dies instead of being closed: the user decides.
    monkeypatch.setattr(r, "_remember", lambda ids: None)
    r.stop()
    r = JobRunner(db_file, Config)
    r.start()
    time.sleep(0.2)
    assert status(conn, job_id) == "interrupted"
    r.stop()


def test_paused_and_cancelled_jobs_stay_that_way(
    conn: sqlite3.Connection, db_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(jobs.JOB_KINDS, "analyze", endless)
    r = JobRunner(db_file, Config)
    r.start()
    job_id = r.submit("analyze")
    wait_for(lambda: status(conn, job_id) == "running")
    r.control(job_id, "pause")
    r.stop()
    r = JobRunner(db_file, Config)
    r.start()
    time.sleep(0.2)
    assert status(conn, job_id) == "interrupted"
    r.stop()


# ---------------------------------------------------------------- a crash in one file


class Crash(Analyzer):
    """Runs in worker processes; some files take the process down."""

    name: ClassVar[str] = "crash"
    version: ClassVar[int] = 1
    cost = "expensive"

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        if "bad" in ctx.track.filename:
            os._exit(3)
        return AnalyzerResult()


def test_a_crashing_file_is_left_out_and_the_rest_goes_on(
    conn: sqlite3.Connection, music: Path
) -> None:
    for i in range(10):
        write_file(music / f"{i}{'bad' if i in (2, 7) else ''}.mp3", bytes([i]) * 60)
    scan(conn)
    run_analysis(conn, [Crash()], workers=2)
    rows = conn.execute(
        "SELECT t.filename, r.status, r.error FROM analysis_runs r JOIN tracks t ON t.id=r.track_id"
    ).fetchall()
    assert len(rows) == 10
    assert {r[0] for r in rows if r[1] == "failed"} == {"2bad.mp3", "7bad.mp3"}
    assert {r[2] for r in rows if r[1] == "failed"} == {CRASHED}
    assert plan(conn, [Crash()])[0] == []  # not tried again and again


# ---------------------------------------------------------------- moved with another date


def test_moved_file_with_another_date_keeps_what_was_heard(
    conn: sqlite3.Connection, music: Path
) -> None:
    f = write_file(music / "x" / "a.mp3", b"q" * 90)
    scan(conn)
    old = conn.execute("SELECT mtime_ns FROM tracks").fetchone()[0]
    conn.executemany(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, file_mtime_ns)"
        " VALUES (1, ?, 1, 'ok', ?)",
        [("crash", old), ("tags", old)],
    )
    new = music / "y" / "a.mp3"
    new.parent.mkdir()
    f.rename(new)
    os.utime(new, ns=(old + 10**10, old + 10**10))
    assert scan(conn).moved == 1
    now = conn.execute("SELECT mtime_ns FROM tracks").fetchone()[0]
    seen = dict(conn.execute("SELECT analyzer, file_mtime_ns FROM analysis_runs").fetchall())
    assert seen == {"crash": now, "tags": old}  # tags are read again
    # A new date at the same place looks like an edit: everything is heard again.
    os.utime(new, ns=(old + 2 * 10**10, old + 2 * 10**10))
    scan(conn)
    assert len(plan(conn, [Crash()])[0]) == 1


# ---------------------------------------------------------------- two programs, long writes


HOLD = """
import sys
from pathlib import Path
from cratewise.core.instance import InstanceLock
lock = InstanceLock(Path(sys.argv[1]))
lock.acquire()
print("held", flush=True)
sys.stdin.read()
"""


def test_a_second_program_is_refused(conn: sqlite3.Connection, db_file: Path) -> None:
    job_id = jobs.create_job(conn, "analyze")
    conn.execute("UPDATE jobs SET status = 'running'")
    other = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(db_file.parent)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert other.stdout is not None
        assert other.stdout.readline().strip() == b"held"
        with pytest.raises(AlreadyRunning):
            JobRunner(db_file, Config).start()
        assert status(conn, job_id) == "running"  # not touched
    finally:
        other.kill()  # a crash frees the lock too
        other.communicate()
    lock = InstanceLock(db_file.parent)
    wait_for(lambda: _can_lock(lock))
    lock.release()


def _can_lock(lock: InstanceLock) -> bool:
    try:
        lock.acquire()
    except AlreadyRunning:
        return False
    return True


def test_progress_survives_a_long_write(conn: sqlite3.Connection, db_file: Path) -> None:
    ctx = JobContext(conn, jobs.create_job(conn, "analyze"), JobControl())
    conn.execute("PRAGMA busy_timeout = 50")
    other = connect(db_file)
    other.execute("BEGIN IMMEDIATE")
    ctx.progress(1, 2)
    other.execute("ROLLBACK")
    ctx.progress(2, 2)
    assert conn.execute("SELECT done FROM jobs").fetchone()[0] == 2


# ---------------------------------------------------------------- daily copies


def test_daily_copy_of_the_database(conn: sqlite3.Connection, music: Path, db_file: Path) -> None:
    assert backup.daily(db_file, date(2026, 1, 1)) is None  # an empty library
    write_file(music / "a.mp3", b"a" * 50)
    scan(conn)
    mine = db_file.parent / backup.FOLDER / "my own copy.sqlite3"
    made: Path | None = None
    for day in range(1, 9):
        made = backup.daily(db_file, date(2026, 1, day))
        assert made is not None
        assert backup.daily(db_file, date(2026, 1, day)) is None
        mine.touch()
    names = [p.name for p in backup.existing(db_file.parent)]
    # The last seven days, and 1 January for its week and month: D-149.
    assert names == [f"cratewise-2026-01-0{d}.sqlite3" for d in range(1, 9)]
    assert mine.exists()  # only our own copies are cleared away
    assert made is not None
    assert connect(made).execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 1
