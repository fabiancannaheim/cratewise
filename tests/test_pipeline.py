import json
import random
import sqlite3
import threading
from pathlib import Path
from typing import Any, ClassVar

import pytest

from cratewise.config import Config
from cratewise.core import jobs
from cratewise.core.library import add_root
from cratewise.core.pipeline import run_analysis
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    PluginRegistry,
    load_builtin_plugins,
)
from cratewise.core.scanner import scan
from cratewise.db import open_database


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return open_database(tmp_path / "app" / "db.sqlite3")


@pytest.fixture
def library(conn: sqlite3.Connection, tmp_path: Path) -> Path:
    music = tmp_path / "Music"
    music.mkdir()
    rng = random.Random(3)
    for name in ("a.mp3", "b.mp3", "bad.mp3", "c.flac"):
        (music / name).write_bytes(rng.randbytes(1000))
    add_root(conn, music)
    scan(conn)
    return music


class Recorder:
    """Hooks that remember errors and can cancel after n tracks."""

    def __init__(self, cancel_after: int | None = None) -> None:
        self.errors: list[tuple[str, str | None]] = []
        self.cancel_after = cancel_after
        self.done = 0

    def progress(self, done: int, total: int) -> None:
        self.done = done

    def error(
        self, message: str, *, path: str | None, track_id: int | None, analyzer: str | None
    ) -> None:
        self.errors.append((message, analyzer))

    def checkpoint(self) -> None:
        if self.cancel_after is not None and self.done >= self.cancel_after:
            raise jobs.JobCancelled


class Info(Analyzer):
    name = "info"
    version = 1
    columns = ("codec", "duration_s")
    marks_unreadable = True
    calls: ClassVar[list[str]] = []
    lock = threading.Lock()

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        with self.lock:
            self.calls.append(ctx.track.filename)
        if ctx.track.filename == "bad.mp3":
            raise AnalyzerError("not a readable audio file")
        return AnalyzerResult(fields={"codec": ctx.track.ext}, extra={"seen": ctx.track.filename})


class Words(Analyzer):
    name = "words"
    version = 1
    depends_on = ("info",)
    columns = ("title",)
    calls: ClassVar[list[str]] = []

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        self.calls.append(ctx.track.filename)
        return AnalyzerResult(fields={"title": ctx.track.filename.upper()})


@pytest.fixture(autouse=True)
def reset_calls() -> None:
    Info.calls.clear()
    Words.calls.clear()


def tracks(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {r["filename"]: dict(r) for r in conn.execute("SELECT * FROM tracks")}


def runs(conn: sqlite3.Connection) -> dict[tuple[str, str], dict[str, Any]]:
    rows = conn.execute(
        "SELECT t.filename, r.* FROM analysis_runs r JOIN tracks t ON t.id = r.track_id"
    )
    return {(r["filename"], r["analyzer"]): dict(r) for r in rows}


def test_registry_orders_by_dependency() -> None:
    reg = PluginRegistry()
    reg.register(Words())
    reg.register(Info())
    assert [a.name for a in reg.analyzers()] == ["info", "words"]
    with pytest.raises(ValueError, match="already registered"):
        reg.register(Info())


def test_builtin_plugins() -> None:
    reg = load_builtin_plugins()
    assert [a.name for a in reg.analyzers({"cheap"})] == ["fileinfo", "tags"]
    names = [a.name for a in reg.analyzers()]
    assert names.index("fileinfo") < names.index("tempo_key")
    assert set(names) == {
        "fileinfo",
        "tags",
        "loudness",
        "tempo_key",
        "quality",
        "fingerprint",
        "waveform",
        "club",
        "parts",
        "kick",
        "character",
    }


def test_runs_everything_once(conn: sqlite3.Connection, library: Path) -> None:
    hooks = Recorder()
    res = run_analysis(conn, [Info(), Words()], hooks=hooks)
    assert res.tracks_total == 4
    assert res.tracks_analyzed == 4
    assert vars(res.by_analyzer["info"]) == {"ok": 3, "failed": 1, "skipped": 0}
    assert vars(res.by_analyzer["words"]) == {"ok": 3, "failed": 0, "skipped": 1}
    assert hooks.errors == [("not a readable audio file", "info")]
    t = tracks(conn)
    assert (t["a.mp3"]["codec"], t["a.mp3"]["title"]) == ("mp3", "A.MP3")
    assert t["bad.mp3"]["status"] == "unreadable"
    assert res.unreadable == 1
    r = runs(conn)
    assert json.loads(r[("a.mp3", "info")]["extra"]) == {"seen": "a.mp3"}
    assert r[("bad.mp3", "words")]["status"] == "skipped"
    assert r[("a.mp3", "info")]["file_mtime_ns"] == t["a.mp3"]["mtime_ns"]

    # Nothing to do the second time, failures are not retried by default.
    Info.calls.clear()
    res = run_analysis(conn, [Info(), Words()])
    assert res.tracks_analyzed == 0
    assert Info.calls == []


def test_on_request_runs_along_or_when_asked(conn: sqlite3.Connection, library: Path) -> None:
    class Later(Words):
        name = "later"
        on_request = True

        def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
            return AnalyzerResult()

    run_analysis(conn, [Info(), Words()])
    both = [Info(), Words(), Later()]
    assert run_analysis(conn, both).tracks_analyzed == 0  # finished tracks stay finished
    one = conn.execute("SELECT id FROM tracks WHERE filename = 'a.mp3'").fetchone()[0]
    asked = run_analysis(conn, both, track_ids=[one], also=["later"])
    assert list(asked.by_analyzer) == ["later"]
    conn.execute("UPDATE tracks SET mtime_ns = mtime_ns + 1 WHERE filename != 'a.mp3'")
    again = run_analysis(conn, both)  # changed files are read anyway
    assert again.by_analyzer["later"].ok == 2
    assert run_analysis(conn, both, also=["later"]).tracks_analyzed == 0


def test_version_bump_reruns_only_that_analyzer(conn: sqlite3.Connection, library: Path) -> None:
    run_analysis(conn, [Info(), Words()])
    Info.calls.clear()
    Words.calls.clear()

    class Words2(Words):
        version = 2

    run_analysis(conn, [Info(), Words2()])
    assert Info.calls == []
    assert sorted(Words.calls) == ["a.mp3", "b.mp3", "c.flac"]  # bad.mp3: still blocked
    assert runs(conn)[("a.mp3", "words")]["version"] == 2


def test_dependency_rerun_triggers_only_opted_in_dependents(
    conn: sqlite3.Connection, library: Path
) -> None:
    run_analysis(conn, [Info(), Words()])
    Words.calls.clear()

    class Info2(Info):
        version = 2

    # By default a dependency re-running doesn't re-run its dependents (a tags fix must
    # not trigger hours of audio analysis) ...
    run_analysis(conn, [Info2(), Words()])
    assert Words.calls == []

    # ... unless the dependent says it uses the dependency's output.
    class Info3(Info):
        version = 3

    class EagerWords(Words):
        rerun_with_deps = True

    run_analysis(conn, [Info3(), EagerWords()])
    assert sorted(Words.calls) == ["a.mp3", "b.mp3", "c.flac"]


def test_skipped_runs_resume_when_dependency_recovers(
    conn: sqlite3.Connection, library: Path
) -> None:
    run_analysis(conn, [Info(), Words()])

    class Fixed(Info):
        def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
            return AnalyzerResult(fields={"codec": "mp3"})

    run_analysis(conn, [Fixed()], retry_failed=True)
    Words.calls.clear()
    run_analysis(conn, [Words()])  # without retry_failed
    assert Words.calls == ["bad.mp3"]


class AudioLike(Analyzer):
    """Runs in the audio phase, i.e. in worker processes."""

    name = "audio_like"
    version = 1
    cost = "expensive"
    columns = ("lufs",)

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        import os

        return AnalyzerResult(
            fields={"lufs": -float(ctx.track.size_bytes or 0)},
            extra={"pid": os.getpid(), "seconds": ctx.options.get("analyze_seconds")},
        )


def test_audio_phase_runs_in_worker_processes(conn: sqlite3.Connection, library: Path) -> None:
    import os

    res = run_analysis(conn, [AudioLike()], workers=2, options={"analyze_seconds": 42})
    assert res.by_analyzer["audio_like"].ok == 4
    extras = [json.loads(r["extra"]) for r in runs(conn).values()]
    assert {e["seconds"] for e in extras} == {42}
    assert os.getpid() not in {e["pid"] for e in extras}
    assert tracks(conn)["a.mp3"]["lufs"] == -1000.0


def test_changed_file_is_reanalyzed(conn: sqlite3.Connection, library: Path) -> None:
    run_analysis(conn, [Info(), Words()])
    Info.calls.clear()
    conn.execute("UPDATE tracks SET mtime_ns = mtime_ns + 1 WHERE filename = 'b.mp3'")
    run_analysis(conn, [Info(), Words()])
    assert Info.calls == ["b.mp3"]


def test_force_reruns_selected_tracks(conn: sqlite3.Connection, library: Path) -> None:
    run_analysis(conn, [Info(), Words()])
    Info.calls.clear()
    b = conn.execute("SELECT id FROM tracks WHERE filename = 'b.mp3'").fetchone()[0]
    run_analysis(conn, [Info(), Words()], track_ids=[b])
    assert Info.calls == []  # up to date
    run_analysis(conn, [Info(), Words()], track_ids=[b], force=True)
    assert Info.calls == ["b.mp3"]


def test_retry_failed_and_recovery(conn: sqlite3.Connection, library: Path) -> None:
    run_analysis(conn, [Info(), Words()])

    class Fixed(Info):
        def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
            return AnalyzerResult(fields={"codec": "mp3"})

    res = run_analysis(conn, [Fixed(), Words()], retry_failed=True)
    assert res.tracks_analyzed == 1
    t = tracks(conn)["bad.mp3"]
    assert (t["status"], t["title"]) == ("present", "BAD.MP3")


def test_bug_in_analyzer_does_not_stop_the_job(conn: sqlite3.Connection, library: Path) -> None:
    class Buggy(Analyzer):
        name = "buggy"
        version = 1

        def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
            raise ZeroDivisionError("oops")

    hooks = Recorder()
    res = run_analysis(conn, [Buggy()], hooks=hooks)
    assert res.by_analyzer["buggy"].failed == 4
    assert hooks.errors[0] == ("ZeroDivisionError: oops", "buggy")
    # Not a "file is unreadable" analyzer: statuses unchanged.
    assert {t["status"] for t in tracks(conn).values()} == {"present"}


def test_rerun_clears_columns_not_returned(conn: sqlite3.Connection, library: Path) -> None:
    conn.execute("UPDATE tracks SET duration_s = 99")
    run_analysis(conn, [Info()])
    assert tracks(conn)["a.mp3"]["duration_s"] is None


def test_unknown_column_is_refused(conn: sqlite3.Connection, library: Path) -> None:
    class Bad(Analyzer):
        name = "bad"
        version = 1
        columns = ("no_such_column",)

    with pytest.raises(ValueError, match="no_such_column"):
        run_analysis(conn, [Bad()])


def test_missing_and_cloud_tracks_are_skipped(conn: sqlite3.Connection, library: Path) -> None:
    conn.execute("UPDATE tracks SET status = 'missing' WHERE filename = 'a.mp3'")
    conn.execute("UPDATE tracks SET status = 'cloud_only' WHERE filename = 'b.mp3'")
    res = run_analysis(conn, [Words()])
    assert res.tracks_total == 2


def test_cancel_keeps_finished_work(conn: sqlite3.Connection, library: Path) -> None:
    with pytest.raises(jobs.JobCancelled):
        run_analysis(conn, [Info()], hooks=Recorder(cancel_after=1), workers=1)
    done = conn.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0]
    assert 1 <= done < 4
    res = run_analysis(conn, [Info()])
    assert res.tracks_analyzed == 4 - done


# ---------------------------------------------------------------------- with real files


def test_scan_and_cheap_analysis_of_fixtures(
    conn: sqlite3.Connection, fixtures_dir: Path, fixture_manifest: dict[str, Any]
) -> None:
    """M3 "done when": fixtures fill the DB, corrupt files become unreadable with a job
    error but the job completes, a version bump re-runs exactly that analyzer."""
    add_root(conn, fixtures_dir)
    scan_id = jobs.create_job(conn, "scan")
    assert jobs.run_job(conn, scan_id, Config()) == "completed"

    job_id = jobs.create_job(conn, "analyze", {"cheap_only": True})
    assert jobs.run_job(conn, job_id, Config()) == "completed"
    job = jobs.get_job(conn, job_id)
    assert job is not None
    n = len(fixture_manifest["files"])
    assert job["result"]["tracks_total"] == n
    assert job["result"]["by_analyzer"]["fileinfo"] == {"ok": n - 2, "failed": 2, "skipped": 0}
    errors, total = jobs.list_job_errors(conn, job_id)
    assert total == job["errors"] == 2
    assert {Path(e["path"]).name for e in errors} == {"corrupt.mp3", "empty.flac"}

    t = tracks(conn)
    assert t["corrupt.mp3"]["status"] == t["empty.flac"]["status"] == "unreadable"
    assert t["same_song_320.mp3"]["bitrate_kbps"] == 320
    assert t["same_song.flac"]["is_lossless"] == 1
    assert (t["same_song.flac"]["artist"], t["same_song.flac"]["mix"]) == (
        "Fixture Artist",
        "Extended Mix",
    )
    unicode_track = next(v for k, v in t.items() if k.startswith("Bj"))
    assert unicode_track["mix"] == "Ø Remix"

    # Rescanning keeps corrupt files unreadable (they open fine, they just aren't audio).
    jobs.run_job(conn, jobs.create_job(conn, "scan"), Config())
    assert tracks(conn)["corrupt.mp3"]["status"] == "unreadable"

    # Bump the tags analyzer version: only tags re-runs, on every readable file.
    tags = load_builtin_plugins().get("tags")
    assert tags is not None
    original = type(tags).version
    try:
        type(tags).version = original + 1
        job_id = jobs.create_job(conn, "analyze", {"cheap_only": True})
        jobs.run_job(conn, job_id, Config())
        job = jobs.get_job(conn, job_id)
        assert job is not None
        assert set(job["result"]["by_analyzer"]) == {"tags"}
        assert job["result"]["by_analyzer"]["tags"]["ok"] == n - 2
    finally:
        type(tags).version = original
