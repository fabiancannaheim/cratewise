"""Desktop launcher: port choice, single instance, quit question, logging, self-test."""

from __future__ import annotations

import json
import logging
import socket
import sys
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest

from cratewise import launcher
from cratewise.api.app import STATIC_DIR
from cratewise.config import AppPaths
from cratewise.core.binaries import find_tool


def test_choose_port_prefers_configured_port() -> None:
    assert launcher.choose_port(8765, lambda p: False, lambda p: True) == (8765, False)


def test_choose_port_skips_ports_used_by_other_programs() -> None:
    used = {8765, 8766}
    port = launcher.choose_port(8765, lambda p: False, lambda p: p not in used)
    assert port == (8767, False)


def test_choose_port_finds_running_cratewise() -> None:
    assert launcher.choose_port(8765, lambda p: p == 8766, lambda p: p > 8766) == (8766, True)


def test_choose_port_gives_up_with_a_hint() -> None:
    with pytest.raises(RuntimeError, match=r"config.toml"):
        launcher.choose_port(8765, lambda p: False, lambda p: False, tries=3)


def test_port_free_sees_a_listening_socket() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((launcher.HOST, 0))
        s.listen()
        port = s.getsockname()[1]
        assert not launcher.port_free(port)
        assert not launcher.running_cratewise(port, timeout=0.3)


def test_port_is_free_again_right_after_quitting() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        if sys.platform != "win32":  # as every web server does
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((launcher.HOST, 0))
        server.listen()
        port = server.getsockname()[1]
        client = socket.create_connection((launcher.HOST, port))
        conn, _ = server.accept()
        conn.close()  # the server's side closes first: its port stays "waiting"
        client.close()
    assert launcher.port_free(port)


def test_running_cratewise_false_when_nothing_listens() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((launcher.HOST, 0))
        port = s.getsockname()[1]
    assert not launcher.running_cratewise(port, timeout=0.3)


def test_quit_question() -> None:
    assert launcher.quit_question([]) is None
    q = launcher.quit_question(["analyze"])
    assert q is not None and "an analysis" in q and "continues where it stopped" in q
    q = launcher.quit_question(["apply_actions"])
    assert q is not None and "History" in q


@pytest.fixture
def clean_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    before = list(root.handlers)
    out, err = sys.stdout, sys.stderr
    yield
    for h in root.handlers:
        if h not in before:
            h.close()
    root.handlers = before
    sys.stdout, sys.stderr = out, err


@pytest.mark.usefixtures("clean_root_logger")
def test_setup_logging_without_console(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A windowed app has no stdout/stderr: they go to the log file instead.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    log_file = launcher.setup_logging(tmp_path / "logs", to_console=False)
    logging.getLogger("cratewise.test").info("hello ü")
    print("printed")
    for h in logging.getLogger().handlers:
        h.flush()
    text = log_file.read_text(encoding="utf-8")
    assert "hello ü" in text and "printed" in text


def test_server_serves_and_stops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATEWISE_HOME", str(tmp_path))
    port, already = launcher.choose_port(18900)
    assert not already
    server = launcher.Server(port, AppPaths.default())
    server.start()
    try:
        assert server.wait_started()
        assert launcher.running_cratewise(port)
        assert launcher.choose_port(port) == (port, True)  # second start: just open it
        assert server.busy_jobs() == []
    finally:
        server.stop()
    assert not server.alive


@pytest.mark.skipif(
    find_tool("ffmpeg") is None or find_tool("fpcalc") is None,
    reason="needs ffmpeg and fpcalc (uv run scripts/fetch_binaries.py)",
)
@pytest.mark.skipif(
    not (STATIC_DIR / "index.html").is_file(), reason="needs the built UI (npm run build)"
)
def test_self_test_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The same check the release build runs on the packaged app.
    monkeypatch.setenv("CRATEWISE_HOME", str(tmp_path / "unused"))  # restored afterwards
    monkeypatch.setattr(launcher, "write_test_tone", partial(launcher.write_test_tone, seconds=12))
    out = tmp_path / "report.json"
    code = launcher.self_test(out)
    report = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0, report
    assert report["bpm"] is not None
