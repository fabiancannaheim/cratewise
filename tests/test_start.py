"""What the app loads before its window can show anything."""

from __future__ import annotations

import subprocess
import sys

SLOW = ("scipy", "onnxruntime", "matplotlib", "pandas")


def test_slow_libraries_wait_until_they_are_needed() -> None:
    code = (
        "import sys, cratewise.api.app, cratewise.launcher;"
        f"print([m for m in {SLOW!r} if m in sys.modules])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
