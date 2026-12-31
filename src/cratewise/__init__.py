"""Cratewise — local music library manager for DJs."""

import re
from importlib.metadata import PackageNotFoundError, version

_NAMES = {"a": "alpha", "b": "beta", "rc": "rc"}


def _named(m: re.Match[str]) -> str:
    return f"-{_NAMES[m[1]]}.{m[2]}"


try:
    # Python says 0.2.0b1; everywhere else (window, release, updates) it is 0.2.0-beta.1.
    __version__ = re.sub(r"(a|b|rc)(\d+)$", _named, version("cratewise"))
except PackageNotFoundError:  # running from a source tree without install metadata
    __version__ = "0.0.0"

__all__ = ["__version__"]
