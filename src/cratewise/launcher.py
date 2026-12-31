"""Desktop launcher: what double-clicking the packaged app runs (D-021).

Starts the server in a background thread, opens the browser and shows a small window
with "Open Cratewise" and "Quit". Without a screen (or without Tk) it just serves until
Ctrl+C. A second start while Cratewise already runs only opens the browser.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any, TextIO

from cratewise import __version__
from cratewise.config import HOME_ENV, AppPaths, ConfigError, library_id, load_config
from cratewise.core.jobs import CONTINUE_KINDS

HOST = "127.0.0.1"
# An open page keeps a connection for job progress; don't wait for it when stopping.
CLOSE_CONNECTIONS_AFTER_S = 1
APP_ID = "cratewise"
PORT_TRIES = 20
LOG_FILENAME = "cratewise.log"
ICON_FILE = Path(__file__).resolve().parent / "resources" / "icon.png"

log = logging.getLogger("cratewise.launcher")


def frozen() -> bool:
    """True inside the packaged app (PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


# --- logging ----------------------------------------------------------------------


def setup_logging(log_dir: Path, to_console: bool) -> Path:
    """Log to a rotating file (always) and to the console if there is one."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / LOG_FILENAME
    handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    )
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    handler.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if to_console:
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        root.addHandler(console)
    else:
        # A windowed app has no stdout/stderr: anything printed would be lost or crash.
        stream: TextIO = log_file.open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    return log_file


# --- finding a port ---------------------------------------------------------------


def running_cratewise(port: int, timeout: float = 5.0) -> bool:
    """Does a Cratewise server with the same data already answer on this port? One with other
    data, such as a run from source beside the installed app, is just another program. Patient:
    one that is busy with an analysis can take a moment."""
    url = f"http://{HOST}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return False
    if not isinstance(data, dict) or data.get("app") != APP_ID:
        return False
    # Older versions don't say which data they have.
    return data.get("library") in (None, library_id(AppPaths.default()))


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if sys.platform == "win32":
            # Windows otherwise lets a second program bind a port that is in use.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Right after quitting, the port counts as used for a minute; the server itself
            # doesn't mind. Another port would break the Spotify login address.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
        except OSError:
            return False
    return True


def choose_port(
    preferred: int,
    is_cratewise: Callable[[int], bool] = running_cratewise,
    is_free: Callable[[int], bool] = port_free,
    tries: int = PORT_TRIES,
) -> tuple[int, bool]:
    """(port, already_running). Prefers the configured port; skips ports other programs use."""
    for port in range(preferred, min(preferred + tries, 65536)):
        if is_free(port):
            return port, False
        if is_cratewise(port):
            return port, True
    raise RuntimeError(
        f"Ports {preferred}-{preferred + tries - 1} are all in use by other programs. "
        "Set another [server] port in config.toml."
    )


# --- the server -------------------------------------------------------------------


class Server:
    """uvicorn in a background thread, so the main thread can run the window."""

    def __init__(self, port: int, paths: AppPaths, desktop: bool = False) -> None:
        import uvicorn

        from cratewise.api.app import create_app

        self.port = port
        self.paths = paths
        self._app = create_app(paths=paths, desktop=desktop)
        config = uvicorn.Config(
            self._app,
            host=HOST,
            port=port,
            log_config=None,
            log_level="info",
            timeout_graceful_shutdown=CLOSE_CONNECTIONS_AFTER_S,
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._run, name="cw-server", daemon=True)
        self.error: str | None = None  # why the server ended, if it failed

    def _run(self) -> None:
        try:
            self._server.run()
        except (Exception, SystemExit) as e:
            log.exception("The server failed")
            self.error = str(e)
        self.error = self._app.state.problem or self.error

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"

    def start(self) -> None:
        self._thread.start()

    @property
    def started(self) -> bool:
        return bool(self._server.started)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def wait_started(self, timeout: float = 30.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.started:
                return True
            if not self.alive:
                return False
            time.sleep(0.05)
        return False

    def stop(self, timeout: float = 30.0) -> None:
        """Stops the server; running jobs are paused cooperatively (work done is kept)."""
        self._server.should_exit = True
        self._thread.join(timeout)

    def busy_jobs(self) -> list[str]:
        """Kinds of jobs currently running (asked before quitting)."""
        try:
            conn = sqlite3.connect(self.paths.db_file, timeout=2)
            try:
                rows = conn.execute(
                    "SELECT kind FROM jobs WHERE status IN ('running', 'queued')"
                ).fetchall()
            finally:
                conn.close()
        except sqlite3.Error:
            return []
        return [r[0] for r in rows]


JOB_WORDS = {
    "scan": "a scan",
    "switch": "switching the music folder",
    "analyze": "an analysis",
    "apply_actions": "moving files to quarantine",
    "undo_actions": "an undo",
}


def quit_question(kinds: list[str]) -> str | None:
    """The 'are you sure?' text for quitting, or None if nothing is running."""
    if not kinds:
        return None
    what = ", ".join(dict.fromkeys(JOB_WORDS.get(k, k.replace("_", " ")) for k in kinds))
    if any(k in ("apply_actions", "undo_actions") for k in kinds):
        detail = "Files already moved stay recorded in History and can still be undone."
    elif all(k in CONTINUE_KINDS for k in kinds):
        detail = "Work already done is kept; it goes on by itself next time."
    else:
        detail = "Work already done is kept. You can resume it on the Jobs page next time."
    return f"Cratewise is busy ({what}).\n\nQuit anyway? {detail}"


# --- the window -------------------------------------------------------------------


def run_window(server: Server, log_file: Path, open_browser: bool = True) -> None:
    """Small control window. Raises ImportError / tkinter.TclError if there's no screen."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    from cratewise.core.desktop import open_folder

    root = tk.Tk()
    root.title("Cratewise")
    root.resizable(False, False)
    if ICON_FILE.is_file():
        try:
            icon = tk.PhotoImage(file=str(ICON_FILE))
            root.iconphoto(True, icon)
        except tk.TclError:
            pass

    frame = ttk.Frame(root, padding=18)
    frame.grid()
    ttk.Label(frame, text="Cratewise is running", font=("TkDefaultFont", 12, "bold")).grid(
        column=0, row=0, columnspan=2, sticky="w"
    )
    status = ttk.Label(frame, text=f"Starting… ({server.url})", foreground="#666")
    status.grid(column=0, row=1, columnspan=2, sticky="w", pady=(2, 10))
    ttk.Label(
        frame,
        text="It runs in your browser. Keep this window open while you use it;\n"
        "closing it stops Cratewise.",
    ).grid(column=0, row=2, columnspan=2, sticky="w", pady=(0, 12))

    def open_ui() -> None:
        webbrowser.open(server.url)

    def quit_app() -> None:
        question = quit_question(server.busy_jobs())
        if question and not messagebox.askyesno("Quit Cratewise?", question, parent=root):
            return
        status.configure(text="Stopping…")
        root.update()
        server.stop()
        root.destroy()

    open_btn = ttk.Button(frame, text="Open Cratewise", command=open_ui, state="disabled")
    open_btn.grid(column=0, row=3, sticky="we", padx=(0, 6))
    ttk.Button(frame, text="Quit", command=quit_app).grid(column=1, row=3, sticky="we")
    logs = ttk.Label(frame, text="Show log files", foreground="#2a7f78", cursor="hand2")
    logs.grid(column=0, row=4, columnspan=2, sticky="w", pady=(12, 0))
    logs.bind("<Button-1>", lambda _e: open_folder(log_file.parent))
    logs.bind("<Return>", lambda _e: open_folder(log_file.parent))
    root.protocol("WM_DELETE_WINDOW", quit_app)

    opened = False

    def poll() -> None:
        nonlocal opened
        if server.started and not opened:
            opened = True
            status.configure(text=f"Version {__version__} · {server.url}")
            open_btn.configure(state="normal")
            open_btn.focus_set()
            if open_browser:
                open_ui()
        elif not server.alive:
            messagebox.showerror(
                "Cratewise stopped",
                server.error
                or f"The server stopped unexpectedly. Details are in the log file:\n{log_file}",
                parent=root,
            )
            root.destroy()
            return
        root.after(200, poll)

    root.bind("<Return>", lambda _e: open_ui() if opened else None)
    root.after(100, poll)
    root.mainloop()


def show_error(message: str) -> None:
    """Tell the user about a startup problem, with a window if possible."""
    log.error(message)
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Cratewise", message, parent=root)
        root.destroy()
    except Exception:
        print(f"Error: {message}", file=sys.stderr)


# --- self-test (used by the release build) -----------------------------------------


def write_test_tone(path: Path, seconds: float = 20.0, bpm: float = 124.0) -> None:
    """A short generated WAV (tone + clicks on the beat) for the self-test. No real music."""
    import wave

    import numpy as np

    sr = 22050
    t = np.arange(int(seconds * sr)) / sr
    audio = 0.3 * np.sin(2 * np.pi * 220.0 * t) + 0.2 * np.sin(2 * np.pi * 330.0 * t)
    beat = (t % (60.0 / bpm)) < 0.03
    audio = audio + 0.5 * beat * np.sin(2 * np.pi * 1000.0 * t)
    pcm = (np.clip(audio, -1, 1) * 32000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _api(server: Server, method: str, path: str, body: Any = None) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        server.url + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-Cratewise": "1"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw[:1] in (b"{", b"[") else raw


def _wait_job(server: Server, job_id: int, timeout: float = 240.0) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job: dict[str, Any] = _api(server, "GET", f"/api/jobs/{job_id}")
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.3)
    raise TimeoutError(f"job {job_id} didn't finish")


def self_test(out: Path | None = None) -> int:
    """Check the (packaged) app end to end in a throw-away data folder.

    Starts the server on a free port, loads the UI, then scans and fully analyzes one
    generated test tone (decoding, fingerprint, worker processes). Used by the release
    build, which has no console: the report goes to `out`.
    """
    from cratewise.core.binaries import find_tool

    report: dict[str, Any] = {"version": __version__, "frozen": frozen()}
    with tempfile.TemporaryDirectory(prefix="cratewise-selftest-") as tmp:
        os.environ[HOME_ENV] = str(Path(tmp) / "home")
        paths = AppPaths.default()
        # Two workers, so the analysis really starts worker processes (the part most
        # likely to break in a packaged app), even on a small machine.
        paths.config_dir.mkdir(parents=True)
        paths.config_file.write_text("[analysis]\nworkers = 2\n", encoding="utf-8")
        server: Server | None = None
        try:
            port, _ = choose_port(18765, is_cratewise=lambda _p: False)
            server = Server(port, paths)
            server.start()
            report["server_started"] = server.wait_started()
            report["version_api"] = _api(server, "GET", "/api/health")["version"]
            report["ui_built"] = b"<script" in _api(server, "GET", "/")
            report["tools"] = {t: str(find_tool(t) or "") for t in ("ffmpeg", "fpcalc")}

            music = Path(tmp) / "Music"
            music.mkdir()
            write_test_tone(music / "Self Test - Tone (Original Mix).wav")
            _api(server, "POST", "/api/roots", {"path": str(music)})
            scan = _wait_job(server, _api(server, "POST", "/api/jobs", {"kind": "scan"})["id"])
            report["scan"] = scan["status"]
            job = _api(server, "POST", "/api/jobs", {"kind": "analyze"})
            analyze = _wait_job(server, job["id"])
            report["analyze"] = analyze["status"]
            report["analyzers"] = (analyze.get("result") or {}).get("by_analyzer")
            tracks = _api(server, "GET", "/api/tracks")["items"]
            report["bpm"] = tracks[0].get("bpm") if tracks else None
        except Exception as e:
            report["error"] = f"{type(e).__name__}: {e}"
        finally:
            if server is not None:
                server.stop()
    analyzers = report.get("analyzers") or {}
    ok = (
        "error" not in report
        and report.get("server_started") is True
        and report.get("ui_built") is True
        and all(report.get("tools", {}).values())
        and report.get("scan") == "completed"
        and report.get("analyze") == "completed"
        and bool(analyzers)
        and all(c.get("ok") == 1 and c.get("failed") == 0 for c in analyzers.values())
        and report.get("bpm") is not None
    )
    report["ok"] = ok
    text = json.dumps(report, indent=2)
    if out is not None:
        out.write_text(text, encoding="utf-8")
    elif sys.stdout is not None:
        print(text)
    return 0 if ok else 1


# --- entry point --------------------------------------------------------------------


def assistant_door() -> int:
    """Talk to an AI assistant over input and output (assistant_server.py). Nothing else may be
    printed there, and nobody is there to click a message away."""
    from cratewise.assistant_server import run

    # The packaged app has no console and may start without these, although they are connected.
    if sys.stdin is None:
        sys.stdin = open(0, encoding="utf-8", closefd=False)  # noqa: SIM115
    if sys.stdout is None:
        sys.stdout = open(1, "w", encoding="utf-8", closefd=False)  # noqa: SIM115
    paths = AppPaths.default()
    setup_logging(paths.log_dir, to_console=False)
    run(paths.db_file)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["--self-test"]:
        return self_test(Path(args[1]) if len(args) > 1 else None)
    if args[:1] == ["--shell"]:
        from cratewise.desktop_backend import run

        return run()
    if args[:1] == ["--assistant"]:
        return assistant_door()
    headless = "--no-window" in args

    has_console = headless or (sys.stdout is not None and not frozen())
    try:
        paths = AppPaths.default()
    except ConfigError as e:
        show_error(f"Cratewise can't start.\n\n{e}")
        return 1
    log_file = setup_logging(paths.log_dir, to_console=has_console)
    log.info("Cratewise %s starting (frozen=%s)", __version__, frozen())

    try:
        cfg = load_config(paths.config_file)
        port, already = choose_port(cfg.server.port)
    except (ConfigError, RuntimeError) as e:
        where = f"{paths.config_file}: " if isinstance(e, ConfigError) else ""
        show_error(f"Cratewise can't start.\n\n{where}{e}")
        return 1
    if already:
        log.info("Already running on port %d; opening the browser", port)
        webbrowser.open(f"http://{HOST}:{port}")
        return 0

    server = Server(port, paths)
    server.start()
    if not headless:
        try:
            run_window(server, log_file, cfg.server.open_browser)
            return 0
        except Exception as e:  # no screen, or Tk missing
            log.info("No window (%s); running until Ctrl+C", e)
    if server.wait_started() and cfg.server.open_browser:
        webbrowser.open(server.url)
    print(f"Cratewise running at {server.url}  (Ctrl+C to stop)")
    try:
        while server.alive:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    server.stop()
    return 0
