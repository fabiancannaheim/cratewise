"""Results that take seconds to work out, kept as small files until the music file changes."""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cratewise.paths import long_path

_one = threading.Lock()  # one at a time: a decoded song takes a few hundred megabytes


def kept(
    folder: Path, path: Path, what: str, most: int, work: Callable[[], dict[str, Any]]
) -> dict[str, Any]:
    """What `work` gave for this file the last time, or now. `what` names the kind of result
    with its version; the newest `most` files stay in `folder`."""
    st = long_path(path).stat()
    key = f"{what}|{path}|{st.st_mtime_ns}|{st.st_size}"
    file = folder / f"{hashlib.sha256(key.encode('utf-8', 'surrogatepass')).hexdigest()[:32]}.json"
    with _one:
        try:
            found: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
            return found
        except (OSError, ValueError):
            pass
        found = work()
        folder.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(found), encoding="utf-8")
        tmp.replace(file)
        files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[most:]:
            old.unlink(missing_ok=True)
        return found
