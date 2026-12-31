"""The backend of the desktop app: `Cratewise-server --shell` (D-045).

The window (desktop/, Tauri) starts this process and talks to it over stdin / stdout,
one message per line:

    window -> backend   "quit?"    is something running?
                        "update?"  may the program be replaced now? Copies the database first
                        "stop"     finish and exit
    backend -> window   {"event": "ready", "url": ...}
                        {"event": "error", "message": ..., "log_dir": ...}
                        {"event": "busy", "question": text or null}
                        {"event": "update", "problem": text or null}

When the window goes away for any reason, stdin closes and the backend stops by itself.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import sys
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any, TextIO

from cratewise.db import connect
from cratewise.db.migrate import copy_database

UPDATE_BACKUP = "cratewise.db.before-update"

log = logging.getLogger("cratewise.shell")


def take_pipes() -> tuple[TextIO, TextIO]:
    """Our own copies of stdin / stdout; the standard ones then lead nowhere.

    Programs we start (ffmpeg, fpcalc, workers) inherit the standard ones. On Windows they
    would hang on a pipe that we are reading from, and could write into our messages.
    """
    commands = os.fdopen(os.dup(0), "r", encoding="utf-8")
    messages = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.dup2(null, 1)
    os.close(null)
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        # A program without a console: Windows keeps its own list of standard handles.
        kernel32 = ctypes.windll.kernel32
        kernel32.SetStdHandle.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        for fd, which in ((0, -10), (1, -11)):
            kernel32.SetStdHandle(which & 0xFFFFFFFF, msvcrt.get_osfhandle(fd))
    return commands, messages


class Messenger:
    def __init__(self, stream: TextIO) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def send(self, event: str, **data: Any) -> None:
        with self._lock:
            try:
                self._stream.write(json.dumps({"event": event, **data}) + "\n")
                self._stream.flush()
            except (OSError, ValueError):
                log.info("The window is gone")


def prepare_update(server: Any) -> str | None:
    """Copy the database for the case that a new version misbehaves. Why not, or None."""
    if server.busy_jobs():
        return "Cratewise is still working. Update when the job is done, or pause it first."
    try:
        conn = connect(server.paths.db_file)
        try:
            log.info("Copying the database before an update")
            copy_database(conn, server.paths.db_file.with_name(UPDATE_BACKUP))
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as e:
        log.exception("No copy of the database")
        return f"The database couldn't be copied, so nothing was updated: {e}"
    return None


def serve_commands(commands: Iterable[str], server: Any, out: Messenger) -> None:
    """Answer the window until it says stop or disappears."""
    from cratewise.launcher import quit_question

    for line in commands:
        command = line.strip()
        if command == "quit?":
            out.send("busy", question=quit_question(server.busy_jobs()))
        elif command == "update?":
            out.send("update", problem=prepare_update(server))
        elif command == "stop":
            return
        elif command:
            log.warning("Unknown command from the window: %r", command)
    log.info("The window closed the connection")


def run() -> int:
    from cratewise.config import AppPaths, ConfigError, load_config

    commands, messages = take_pipes()
    out = Messenger(messages)
    log_dir: Path | None = None
    try:
        from cratewise import __version__, launcher

        paths = AppPaths.default()
        log_dir = paths.log_dir
        launcher.setup_logging(log_dir, to_console=False)
        log.info("Cratewise %s starting for the desktop window", __version__)
        cfg = load_config(paths.config_file)
        port, already = launcher.choose_port(cfg.server.port)
        if already:
            # Two servers on one database would run jobs twice.
            raise RuntimeError(
                "Cratewise is already running in another window or terminal. "
                "Close it there first, then try again."
            )
        server = launcher.Server(port, paths, desktop=True)
        server.start()
        if not server.wait_started(120):
            raise RuntimeError(f"The server didn't start. {server.error or ''}".strip())
    except Exception as e:
        log.exception("Start failed")
        message = f"config.toml: {e}" if isinstance(e, ConfigError) else str(e)
        out.send("error", message=message, log_dir=str(log_dir or ""))
        return 1
    out.send("ready", url=server.url, log_dir=str(log_dir))
    serve_commands(commands, server, out)
    log.info("Stopping")
    server.stop()
    # Not waiting for leftover threads: the database is closed and jobs are paused.
    logging.shutdown()
    os._exit(0)
