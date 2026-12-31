"""One version for everything: `uv run scripts/set_version.py 0.2.0`.

pyproject.toml is the source; the window (Cargo.toml, tauri.conf.json) and the UI
(package.json) follow. Without an argument: check that all four agree.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOML_LINE = re.compile(r'^version = "([^"]+)"', re.MULTILINE)
JSON_LINE = re.compile(r'^  "version": "([^"]+)"', re.MULTILINE)
FILES = {
    "pyproject.toml": TOML_LINE,
    "desktop/Cargo.toml": TOML_LINE,
    "desktop/tauri.conf.json": JSON_LINE,
    "ui/package.json": JSON_LINE,
}
SEMVER = re.compile(r"\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?")


def versions() -> dict[str, str]:
    found = {}
    for name, pattern in FILES.items():
        m = pattern.search((REPO / name).read_text(encoding="utf-8"))
        found[name] = m.group(1) if m else "missing"
    return found


def set_version(version: str) -> None:
    for name, pattern in FILES.items():
        path = REPO / name
        text = path.read_text(encoding="utf-8")
        new = pattern.sub(lambda m: m.group(0).replace(m.group(1), version), text, count=1)
        path.write_text(new, encoding="utf-8", newline="\n")
        if name.endswith(".json"):
            json.loads(new)


def main() -> int:
    if len(sys.argv) > 1:
        if not SEMVER.fullmatch(sys.argv[1]):
            print("Give a version like 0.2.0 or 0.2.0-beta.1")
            return 1
        set_version(sys.argv[1])
        print("Now run: uv lock; cargo check (in desktop); npm install (in ui)")
    found = versions()
    for name, version in found.items():
        print(f"{version:<14} {name}")
    return 0 if len(set(found.values())) == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
