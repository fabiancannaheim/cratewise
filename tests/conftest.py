from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

# Never the developer's real keys: set before anything imports keyring, and passed on to
# the processes some tests start.
os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"

FIXTURES_GEN = Path(__file__).resolve().parent / "fixtures" / "gen"


def long_path(p: Path) -> Path:
    """Path usable beyond 260 characters on Windows."""
    if os.name == "nt":
        s = str(p.resolve())
        if not s.startswith("\\\\?\\"):
            return Path("\\\\?\\" + s)
    return p


@pytest.fixture(autouse=True)
def isolated_app_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Every test gets its own Cratewise config/data/log folders, never the real ones."""
    home = tmp_path_factory.mktemp("cratewise-home")
    monkeypatch.setenv("CRATEWISE_HOME", str(home))
    return home


@pytest.fixture(autouse=True)
def no_real_rekordbox(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never the Rekordbox data of the person who runs the tests."""
    from cratewise.core.usb import rekordbox

    monkeypatch.setattr(rekordbox, "default_folder", lambda: None)


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    if not (FIXTURES_GEN / "manifest.json").is_file():
        pytest.skip("audio fixtures missing: run `uv run scripts/make_fixtures.py`")
    return FIXTURES_GEN


@pytest.fixture(scope="session")
def fixture_manifest(fixtures_dir: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((fixtures_dir / "manifest.json").read_text(encoding="utf-8"))
    return data
