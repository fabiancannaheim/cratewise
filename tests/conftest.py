from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

FIXTURES_GEN = Path(__file__).resolve().parent / "fixtures" / "gen"


def long_path(p: Path) -> Path:
    """Path usable beyond 260 characters on Windows."""
    if os.name == "nt":
        s = str(p.resolve())
        if not s.startswith("\\\\?\\"):
            return Path("\\\\?\\" + s)
    return p


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    if not (FIXTURES_GEN / "manifest.json").is_file():
        pytest.skip("audio fixtures missing: run `uv run scripts/make_fixtures.py`")
    return FIXTURES_GEN


@pytest.fixture(scope="session")
def fixture_manifest(fixtures_dir: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((fixtures_dir / "manifest.json").read_text(encoding="utf-8"))
    return data
