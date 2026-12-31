"""The lists installed copies read to find updates (desktop/src/updates.rs).

    uv run --no-project python scripts/update_list.py <folder with a release's files> \
        <version> <download address of that release> <output folder>

Writes stable.json for normal versions and beta.json for every version, so people on a test
version also move on to the finished one. Needs the .sig files the signed build makes.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FILES = {
    "windows-x86_64": "*-setup.exe",
    "darwin-aarch64": "*.app.tar.gz",
    "linux-x86_64": "*.AppImage",
}


def notes_for(version: str, changelog: str) -> str:
    """The section of CHANGELOG.md for this version (a test version uses the unreleased one)."""
    wanted = re.escape(version.partition("-")[0])
    m = re.search(rf"^## [^\n]*\b{wanted}\b[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.S | re.M)
    text = m.group(1).strip() if m else ""
    return text.replace("**", "")


def update_list(folder: Path, version: str, address: str, notes: str) -> dict[str, object]:
    platforms = {}
    for platform, pattern in FILES.items():
        for file in folder.glob(pattern):
            signature = file.with_name(file.name + ".sig")
            if signature.is_file():
                platforms[platform] = {
                    "signature": signature.read_text(encoding="utf-8").strip(),
                    "url": f"{address.rstrip('/')}/{file.name}",
                }
    if not platforms:
        raise SystemExit("No signed files: is the update key set? (docs/SIGNING.md)")
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"version": version, "notes": notes, "pub_date": now, "platforms": platforms}


def main() -> int:
    if len(sys.argv) != 5:
        print(__doc__)
        return 1
    folder, version, address, output = sys.argv[1:]
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    data = update_list(Path(folder), version, address, notes_for(version, changelog))
    names = ["beta.json"] if "-" in version else ["beta.json", "stable.json"]
    for name in names:
        (Path(output) / name).write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"{name}: {version} for {', '.join(data['platforms'])}")  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
