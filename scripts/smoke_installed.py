"""Start the installed desktop app once and check it: `… smoke_installed.py <program>`.

Works on every OS without looking inside the window: the backend's log shows whether the
page was loaded and asked for the music folders, so the web view really ran it. Then the window is
killed, and nothing may be left running. Uses a throw-away data folder.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

LOADED = ('"GET /?start=', '"GET /api/roots')


def wait_for(what: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.2)
    return False


def answers() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/api/health", timeout=2) as resp:
            return bool(json.loads(resp.read())["app"] == "cratewise")
    except OSError:
        return False


def kill_window(app: subprocess.Popen[bytes]) -> None:
    """End only the window, like a crash. An AppImage starts it as a process of its own."""
    if sys.platform != "win32":
        subprocess.run(["pkill", "-KILL", "-x", "Cratewise"], check=False)
    app.kill()


def main() -> int:
    program = sys.argv[1:]
    if not program:
        print(__doc__)
        return 1
    if answers():
        print("Cratewise already runs here; close it first.")
        return 1
    with tempfile.TemporaryDirectory(prefix="cratewise-smoke-", ignore_cleanup_errors=True) as tmp:
        home = Path(tmp)
        env = {
            **os.environ,
            "CRATEWISE_HOME": str(home),
            "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        }
        log = home / "logs" / "cratewise.log"

        def text() -> str:
            return log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""

        begun = time.monotonic()
        app = subprocess.Popen(program, env=env)
        try:
            up = wait_for(answers, 90)
            print(f"backend answers: {up} after {time.monotonic() - begun:.1f} s")
            loaded = up and wait_for(lambda: all(part in text() for part in LOADED), 60)
            print(f"the window loaded the page: {loaded}")
        finally:
            kill_window(app)
        gone = wait_for(lambda: not answers(), 20)
        print(f"nothing left running: {gone}")
        if not (loaded and gone):
            print(text()[-4000:])
        return 0 if loaded and gone else 1


if __name__ == "__main__":
    raise SystemExit(main())
