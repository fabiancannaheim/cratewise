"""The update lists that installed desktop apps read."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "update_list.py"


@pytest.fixture
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("update_list", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_signed_files_are_offered(script: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "Cratewise_0.2.0_x64-setup.exe").write_bytes(b"x")
    (tmp_path / "Cratewise_0.2.0_x64-setup.exe.sig").write_text("abc\n", encoding="utf-8")
    (tmp_path / "Cratewise_0.2.0_amd64.AppImage").write_bytes(b"unsigned")
    data = script.update_list(tmp_path, "0.2.0", "https://example.com/v0.2.0/", "News")
    assert data["platforms"] == {
        "windows-x86_64": {
            "signature": "abc",
            "url": "https://example.com/v0.2.0/Cratewise_0.2.0_x64-setup.exe",
        }
    }


def test_an_unsigned_release_makes_no_list(script: ModuleType, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        script.update_list(tmp_path, "0.2.0", "https://example.com", "")


def test_notes_come_from_the_changelog(script: ModuleType) -> None:
    log = "# Log\n\n## Unreleased (0.2.0)\n\n- **New** window\n\n## 0.1.0\n\nOld\n"
    assert script.notes_for("0.2.0-beta.1", log) == "- New window"
    assert script.notes_for("0.1.0", log) == "Old"
