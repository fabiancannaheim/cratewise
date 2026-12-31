"""Start the installed desktop app once and check it: `… smoke_installed.py <program>`.

Works on every OS without looking inside the window: the backend's log shows whether the
page was loaded and asked for the music folders, so the web view really ran it. Then the window is
killed, and nothing may be left running. Uses a throw-away data folder.

It also proves "Protect my files" on the finished program, with three invented songs: it is on from
the start, every way to move a file is refused, and with it off a move can be undone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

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


def _songs(folder: Path) -> None:
    folder.mkdir(parents=True)
    for name, loud in (("a ü.wav", 9), ("copy of a.wav", 9), ("b.wav", 5)):
        with wave.open(str(folder / name), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", ""))
            f.writeframes(b"".join(bytes([0, (n // 20 % 2) * loud]) for n in range(24_000)))


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


def protected(home: Path, base: str = "http://127.0.0.1:8765", from_start: bool = True) -> bool:
    """See above. False, with the reason printed, if one step isn't as it should be."""

    def ask(method: str, path: str, body: Any = None) -> tuple[int, Any]:
        req = urllib.request.Request(
            base + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"X-Cratewise": "1", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def done(answer: tuple[int, Any]) -> dict[str, Any]:
        """The job that was started, when it is over. Refused at once counts as failed."""
        code, got = answer
        if code >= 400:
            return {"status": "refused"}
        number = (got.get("job") or got).get("id") or got.get("job_id")
        for _ in range(300):
            job: dict[str, Any] = ask("GET", f"/api/jobs/{number}")[1]
            if job["status"] not in ("queued", "running"):
                return job
            time.sleep(0.2)
        return {"status": "endless"}

    def move(plan: tuple[int, Any]) -> None:
        if plan[0] < 400:
            done(ask("POST", "/api/actions/apply", {"plan_id": plan[1]["plan_id"]}))

    def is_so(what: str, ok: bool) -> bool:
        print(f"{what}: {ok}")
        return ok

    music = home / "music"
    _songs(music)
    before = _files(music)
    if not from_start:
        ask("PUT", "/api/protection", {"on": True})
    if not is_so("files are protected", ask("GET", "/api/protection")[1] == {"on": True}):
        return False
    ask("POST", "/api/roots", {"path": str(music)})
    done(ask("POST", "/api/jobs", {"kind": "scan"}))
    ids = [t["id"] for t in ask("GET", "/api/tracks?limit=10")[1]["items"]]
    if not is_so("the songs were found", len(ids) == 3):
        return False
    quarantine = ("POST", "/api/actions/quarantine/plan", {"track_ids": ids})
    tidy = ("POST", "/api/actions/tidy/plan", {"target": str(music / "tidy"), "layout": "single"})
    move(ask(*quarantine))
    move(ask(*tidy))
    if not is_so("protected files stay", _files(music) == before):
        return False
    ask("PUT", "/api/protection", {"on": False})
    move(ask(*quarantine))
    if not is_so("without it they move", not list(music.glob("*.wav"))):
        return False
    ask("PUT", "/api/protection", {"on": True})
    away = _files(music)
    batch = next(b for b in ask("GET", "/api/actions/batches")[1] if b["applied"])["batch_id"]
    undo: tuple[str, str, Any] = ("POST", f"/api/actions/batches/{batch}/undo", {})
    done(ask(*undo))
    if not is_so("protected, not even an undo", _files(music) == away):
        return False
    ask("PUT", "/api/protection", {"on": False})
    done(ask(*undo))
    return is_so("everything is back as it was", _files(music) == before)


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
            loaded = loaded and protected(home)
        finally:
            kill_window(app)
        gone = wait_for(lambda: not answers(), 20)
        print(f"nothing left running: {gone}")
        if not (loaded and gone):
            print(text()[-4000:])
        return 0 if loaded and gone else 1


if __name__ == "__main__":
    raise SystemExit(main())
