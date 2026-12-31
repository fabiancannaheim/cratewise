"""One version everywhere: the app, the window and the release name it the same way."""

from __future__ import annotations

import re
from pathlib import Path

from cratewise import __version__


def test_the_app_names_its_version_like_the_release() -> None:
    text = (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    assert m is not None
    assert __version__ == m[1]
