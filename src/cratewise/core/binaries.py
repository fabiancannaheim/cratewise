"""Find the external tools (ffmpeg, fpcalc): bundled `bin/` first, then the system PATH."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import Any

BUNDLED_DIR = Path(__file__).resolve().parent.parent / "bin"


@cache
def find_tool(name: str) -> Path | None:
    exe = f"{name}.exe" if sys.platform == "win32" else name
    bundled = BUNDLED_DIR / exe
    if bundled.is_file():
        return bundled
    found = shutil.which(name)
    return Path(found) if found else None


def no_window() -> dict[str, Any]:
    """subprocess kwargs so no console window flashes up on Windows."""
    if sys.platform == "win32":
        low = subprocess.IDLE_PRIORITY_CLASS if is_quiet() else 0
        return {"creationflags": subprocess.CREATE_NO_WINDOW | low}
    return {}


_quiet = threading.local()


def is_quiet() -> bool:
    """Inside `quietly`: this thread works ahead, nobody waits for it."""
    return getattr(_quiet, "on", False)


@contextmanager
def quietly() -> Iterator[None]:
    """Programs started by this thread get out of the way of everything else (Windows)."""
    _quiet.on = True
    try:
        yield
    finally:
        _quiet.on = False
