import sqlite3
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from cratewise.config import Config
from cratewise.core import jobs
from cratewise.core.jobs import JobContext, JobRunner
from cratewise.db import open_database


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    path = tmp_path / "db.sqlite3"
    open_database(path).close()
    return path


@pytest.fixture
def conn(db_file: Path) -> sqlite3.Connection:
    return open_database(db_file)


def slow_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    steps = int(params.get("steps", 200))
    for i in range(steps):
        ctx.checkpoint()
        if i == 3:
            ctx.error("something odd", path="x.mp3")
        ctx.progress(i + 1, steps)
        time.sleep(0.01)
    return {"steps": steps}


def broken_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    raise RuntimeError("kaputt")


@pytest.fixture(autouse=True)
def fake_kinds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(jobs.JOB_KINDS, "slow", slow_job)
    monkeypatch.setitem(jobs.JOB_KINDS, "broken", broken_job)


def wait_for(fn: Callable[[], bool], timeout: float = 10) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached in time")


def status(conn: sqlite3.Connection, job_id: int) -> str:
    job = jobs.get_job(conn, job_id)
    assert job is not None
    return str(job["status"])


# ---------------------------------------------------------------------- run_job


def test_run_job_records_result_progress_and_errors(conn: sqlite3.Connection) -> None:
    job_id = jobs.create_job(conn, "slow", {"steps": 5})
    assert jobs.run_job(conn, job_id, Config()) == "completed"
    job = jobs.get_job(conn, job_id)
    assert job is not None
    assert (job["done"], job["total"], job["errors"]) == (5, 5, 1)
    assert job["result"] == {"steps": 5}
    assert job["params"] == {"steps": 5}
    assert job["started_at"] and job["finished_at"]
    errors, total = jobs.list_job_errors(conn, job_id)
    assert total == 1
    assert errors[0]["path"] == "x.mp3"


def test_failing_job(conn: sqlite3.Connection) -> None:
    job_id = jobs.create_job(conn, "broken")
    assert jobs.run_job(conn, job_id, Config()) == "failed"
    job = jobs.get_job(conn, job_id)
    assert job is not None
    assert job["message"] == "RuntimeError: kaputt"


def test_ctrl_c_cancels_and_reraises(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
        raise KeyboardInterrupt

    monkeypatch.setitem(jobs.JOB_KINDS, "slow", interrupted)
    job_id = jobs.create_job(conn, "slow")
    with pytest.raises(KeyboardInterrupt):
        jobs.run_job(conn, job_id, Config())
    assert status(conn, job_id) == "cancelled"


def test_unknown_kind(conn: sqlite3.Connection) -> None:
    with pytest.raises(jobs.JobError, match="unknown job kind"):
        jobs.create_job(conn, "dance")


def test_recover_interrupted(conn: sqlite3.Connection) -> None:
    a = jobs.create_job(conn, "slow")
    b = jobs.create_job(conn, "slow")
    c = jobs.create_job(conn, "slow")
    conn.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (a,))
    conn.execute("UPDATE jobs SET status = 'paused' WHERE id = ?", (b,))
    assert jobs.recover_interrupted(conn) == [a, b]
    assert [status(conn, i) for i in (a, b, c)] == ["interrupted", "interrupted", "queued"]


# ---------------------------------------------------------------------- runner


@pytest.fixture
def runner(db_file: Path) -> Iterator[JobRunner]:
    r = JobRunner(db_file, Config)
    r.start()
    yield r
    r.stop()


def test_runner_runs_jobs_in_order(runner: JobRunner, conn: sqlite3.Connection) -> None:
    first = runner.submit("slow", {"steps": 3})
    second = runner.submit("slow", {"steps": 3})
    wait_for(lambda: status(conn, second) == "completed")
    assert status(conn, first) == "completed"
    a, b = jobs.get_job(conn, first), jobs.get_job(conn, second)
    assert a and b
    assert a["finished_at"] <= b["started_at"]


def test_pause_resume_cancel(runner: JobRunner, conn: sqlite3.Connection) -> None:
    job_id = runner.submit("slow", {"steps": 500})
    wait_for(lambda: status(conn, job_id) == "running")
    runner.control(job_id, "pause")
    wait_for(lambda: status(conn, job_id) == "paused")
    done = jobs.get_job(conn, job_id)["done"]  # type: ignore[index]
    time.sleep(0.2)
    assert jobs.get_job(conn, job_id)["done"] == done  # type: ignore[index]
    runner.control(job_id, "resume")
    wait_for(lambda: status(conn, job_id) == "running")
    runner.control(job_id, "cancel")
    wait_for(lambda: status(conn, job_id) == "cancelled")
    with pytest.raises(jobs.JobError, match="can't cancel"):
        runner.control(job_id, "cancel")


def test_cancel_queued_job(runner: JobRunner, conn: sqlite3.Connection) -> None:
    blocker = runner.submit("slow", {"steps": 100})
    queued = runner.submit("slow", {"steps": 3})
    runner.control(queued, "cancel")
    assert status(conn, queued) == "cancelled"
    runner.control(blocker, "cancel")
    wait_for(lambda: status(conn, blocker) == "cancelled")
    time.sleep(0.1)
    assert status(conn, queued) == "cancelled"


def test_restart_marks_interrupted_and_resume_reruns(
    db_file: Path, conn: sqlite3.Connection
) -> None:
    job_id = jobs.create_job(conn, "slow", {"steps": 5})  # reports one error at step 4
    conn.execute("UPDATE jobs SET status = 'running', done = 2 WHERE id = ?", (job_id,))
    jobs.JobContext(conn, job_id, jobs.JobControl()).error("old error")
    r = JobRunner(db_file, Config)
    r.start()
    try:
        assert status(conn, job_id) == "interrupted"
        r.control(job_id, "resume")
        wait_for(lambda: status(conn, job_id) == "completed")
        job = jobs.get_job(conn, job_id)
        assert job is not None
        assert job["errors"] == 1  # old errors were cleared, the run added its own
        assert jobs.list_job_errors(conn, job_id)[1] == 1
    finally:
        r.stop()


def test_queued_jobs_survive_restart(db_file: Path, conn: sqlite3.Connection) -> None:
    job_id = jobs.create_job(conn, "slow", {"steps": 2})
    r = JobRunner(db_file, Config)
    r.start()
    try:
        wait_for(lambda: status(conn, job_id) == "completed")
    finally:
        r.stop()
