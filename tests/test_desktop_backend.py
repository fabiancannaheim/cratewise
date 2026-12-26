"""The desktop app's backend process: messages, stopping with the window, no orphans."""

from __future__ import annotations

import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.db import open_database
from cratewise.desktop_backend import UPDATE_BACKUP, Messenger, prepare_update, serve_commands


class FakeServer:
    paths: AppPaths

    def __init__(self, jobs: list[str]) -> None:
        self.jobs = jobs

    def busy_jobs(self) -> list[str]:
        return self.jobs


def _answers(commands: list[str], jobs: list[str]) -> list[dict[str, Any]]:
    out = io.StringIO()
    serve_commands(commands, FakeServer(jobs), Messenger(out))
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_quit_is_asked_only_while_something_runs() -> None:
    assert _answers(["quit?\n"], []) == [{"event": "busy", "question": None}]
    (answer,) = _answers(["quit?\n"], ["analyze"])
    assert "an analysis" in answer["question"]


def test_update_waits_for_jobs_and_copies_the_database(tmp_path: Path) -> None:
    server = FakeServer(["scan"])
    server.paths = AppPaths(tmp_path, tmp_path, tmp_path)
    open_database(server.paths.db_file).close()
    copy = tmp_path / UPDATE_BACKUP
    problem = prepare_update(server)
    assert problem and "still working" in problem
    assert not copy.exists()
    server.jobs = []
    copy.write_bytes(b"an older copy")
    assert prepare_update(server) is None
    with closing(sqlite3.connect(copy)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0


def test_stop_ends_the_conversation() -> None:
    assert _answers(["stop\n", "quit?\n"], ["scan"]) == []


def _start(home: Path, **env: str) -> subprocess.Popen[str]:
    # Not the normal port: the developer's own Cratewise may be running there.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = AppPaths.default().config_file.relative_to(os.environ["CRATEWISE_HOME"])
    (home / config).parent.mkdir(parents=True, exist_ok=True)
    if not (home / config).exists():  # a test may bring its own
        (home / config).write_text(f"[server]\nport = {port}\n", encoding="utf-8")
    return subprocess.Popen(
        [sys.executable, "-c", "from cratewise.launcher import main; main(['--shell'])"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env={**os.environ, "CRATEWISE_HOME": str(home), **env},
    )


@pytest.mark.parametrize("how", ["stop", "window gone"])
def test_backend_starts_and_ends_with_the_window(tmp_path: Path, how: str) -> None:
    proc = _start(tmp_path)
    assert proc.stdin and proc.stdout
    try:
        ready = json.loads(proc.stdout.readline())
        assert ready["event"] == "ready"
        with urllib.request.urlopen(ready["url"] + "/api/health", timeout=10) as resp:
            assert json.loads(resp.read())["app"] == "cratewise"
        if how == "stop":
            proc.stdin.write("stop\n")
            proc.stdin.flush()
        else:
            proc.stdin.close()
        assert proc.wait(20) == 0
    finally:
        proc.kill()


def test_an_open_page_does_not_delay_quitting(tmp_path: Path) -> None:
    proc = _start(tmp_path)
    assert proc.stdin and proc.stdout
    try:
        url = json.loads(proc.stdout.readline())["url"]
        with urllib.request.urlopen(url + "/api/jobs/stream", timeout=10) as events:
            events.readline()
            begun = time.monotonic()
            proc.stdin.write("stop\n")
            proc.stdin.flush()
            assert proc.wait(20) == 0
        assert time.monotonic() - begun < 8
    finally:
        proc.kill()


def test_a_broken_config_is_reported(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "config.toml").write_text("not toml [", encoding="utf-8")
    proc = _start(tmp_path)
    assert proc.stdout
    try:
        message = json.loads(proc.stdout.readline())
        assert message["event"] == "error"
        assert "config.toml" in message["message"]
        assert Path(message["log_dir"]).is_dir()
    finally:
        proc.kill()


PARENT = """
import os, sys, time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from cratewise.core.pipeline import end_with_parent
if __name__ == "__main__":
    pool = ProcessPoolExecutor(1, mp_context=get_context("spawn"), initializer=end_with_parent)
    print(pool.submit(os.getpid).result(), flush=True)
    pool.submit(time.sleep, 60)
    time.sleep(0.5)
    os._exit(1)  # like a crash
"""


def _runs(pid: int) -> bool:
    if sys.platform == "win32":
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
        ).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_workers_end_when_cratewise_crashes(tmp_path: Path) -> None:
    script = tmp_path / "parent.py"
    script.write_text(PARENT, encoding="utf-8")
    # stderr is not captured: the worker would keep that pipe open.
    out = tmp_path / "out.txt"
    with out.open("w", encoding="utf-8") as f:
        subprocess.run([sys.executable, str(script)], stdout=f, timeout=60)
    pid = int(out.read_text(encoding="utf-8"))
    end = time.monotonic() + 10
    while _runs(pid) and time.monotonic() < end:
        time.sleep(0.1)
    assert not _runs(pid)


def test_page_may_only_load_itself(tmp_path: Path) -> None:
    app = create_app(paths=AppPaths(tmp_path, tmp_path, tmp_path), start_jobs=False)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        policy = client.get("/api/health").headers["content-security-policy"]
    assert "script-src 'self';" in policy
    assert "object-src 'none'" in policy


def test_spotify_login_ends_on_a_plain_page_in_the_desktop_app(tmp_path: Path) -> None:
    app = create_app(paths=AppPaths(tmp_path, tmp_path, tmp_path), start_jobs=False, desktop=True)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        resp = client.get("/api/spotify/callback?state=x", follow_redirects=False)
    assert resp.status_code == 200
    assert "go back to Cratewise" in resp.text
