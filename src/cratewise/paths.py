"""Path helpers. All path comparison and long-path handling goes through here.

Rules (docs/ARCHITECTURE.md -> Cross-platform):
- Paths are stored exactly as the OS returns them.
- `path_key()` is only for comparing/looking up paths: NFC-normalized, and
  case-folded on Windows and macOS (case-insensitive file systems).
- Never use a key to open a file.
"""

from __future__ import annotations

import ntpath
import os
import sys
import unicodedata
from pathlib import Path
from typing import Any

# Windows: paths at or above this length get the \\?\ prefix before file access.
LONG_PATH_THRESHOLD = 240

_EXT_PREFIX = "\\\\?\\"
_EXT_UNC_PREFIX = "\\\\?\\UNC\\"

# Windows file attributes that mark cloud "online-only" placeholders
# (OneDrive, kDrive Lite Sync, Dropbox ... via the Cloud Files API) or offline files.
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
_WIN_PLACEHOLDER_MASK = (
    FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
)
# macOS: "dataless" files whose content lives in a File Provider (iCloud, kDrive ...).
SF_DATALESS = 0x40000000


def _is_windows(platform: str) -> bool:
    return platform == "win32"


def is_case_insensitive(platform: str = sys.platform) -> bool:
    return platform in ("win32", "darwin")


def strip_extended_prefix(path: str) -> str:
    r"""Turn \\?\C:\x into C:\x and \\?\UNC\srv\share into \\srv\share."""
    if path.startswith(_EXT_UNC_PREFIX):
        return "\\\\" + path[len(_EXT_UNC_PREFIX) :]
    if path.startswith(_EXT_PREFIX):
        return path[len(_EXT_PREFIX) :]
    return path


def path_key(path: str | os.PathLike[str], platform: str = sys.platform) -> str:
    """Comparison key for a path. Never use it for file access."""
    s = os.fspath(path)
    if _is_windows(platform):
        s = strip_extended_prefix(s.replace("/", "\\"))
        sep = "\\"
    else:
        sep = "/"
    # Drop trailing separators, but keep a bare root such as "/" or "C:\".
    while len(s) > 1 and s.endswith(sep) and not (_is_windows(platform) and s.endswith(":\\")):
        s = s[:-1]
    s = unicodedata.normalize("NFC", s)
    if is_case_insensitive(platform):
        s = s.casefold()
    return s


def is_under(child_key: str, root_key: str, platform: str = sys.platform) -> bool:
    """True if `child_key` is `root_key` itself or inside it (both from `path_key`)."""
    sep = "\\" if _is_windows(platform) else "/"
    if child_key == root_key:
        return True
    return child_key.startswith(root_key.rstrip(sep) + sep)


def to_extended(path: str) -> str:
    r"""Windows extended-length form of an absolute path (pure string function).

    C:\a\b      -> \\?\C:\a\b
    \\srv\sh\x  -> \\?\UNC\srv\sh\x
    Already-extended paths are returned unchanged.
    """
    if path.startswith(_EXT_PREFIX):
        return path
    norm = ntpath.normpath(path)  # the \\?\ form disables .. and / handling
    if norm.startswith("\\\\"):
        return _EXT_UNC_PREFIX + norm[2:]
    return _EXT_PREFIX + norm


def long_path(path: Path, platform: str = sys.platform) -> Path:
    """Path safe to open on Windows even beyond 260 characters; unchanged elsewhere."""
    if not _is_windows(platform):
        return path
    s = os.fspath(path)
    if s.startswith(_EXT_PREFIX) or len(s) < LONG_PATH_THRESHOLD:
        return path
    # abspath, not resolve(): keep mapped drives and junctions as given.
    return Path(to_extended(os.path.abspath(s)))  # noqa: PTH100


def is_cloud_placeholder(st: Any, platform: str = sys.platform) -> bool:
    """True if a stat result describes an online-only cloud file.

    Takes a stat result (e.g. from `os.DirEntry.stat()`) so checking never opens the
    file, which would make the sync client download it.
    """
    if _is_windows(platform):
        attrs: int = getattr(st, "st_file_attributes", 0)
        return bool(attrs & _WIN_PLACEHOLDER_MASK)
    if platform == "darwin":
        flags: int = getattr(st, "st_flags", 0)
        return bool(flags & SF_DATALESS)
    return False
