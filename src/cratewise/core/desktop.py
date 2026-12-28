"""Talking to the user's desktop: show a file in Explorer/Finder, and list folders for
the folder picker (browsers can't hand out absolute paths). Nothing here changes files."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from cratewise.core.binaries import no_window
from cratewise.core.scanner import AUDIO_EXTENSIONS


def reveal_command(path: Path, platform: str = sys.platform) -> list[str] | str:
    """Command that opens the file's folder with the file selected (Linux: just the folder)."""
    if platform == "win32":
        # Explorer only understands `/select,"C:\path"` with the quotes after the comma,
        # which an argument list can't express, so this one is a command line. Windows
        # paths can't contain quotes, so the path can't break out of them.
        return f'explorer /select,"{path}"'
    if platform == "darwin":
        return ["open", "-R", str(path)]
    return ["xdg-open", str(path.parent)]


def reveal(path: Path) -> None:
    if not path.exists() and not path.parent.is_dir():
        raise FileNotFoundError(f"{path.parent} doesn't exist (any more).")
    cmd = reveal_command(path if path.exists() else path.parent)
    # Explorer returns exit code 1 even on success; fire and forget.
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **no_window())


def open_folder_command(path: Path, platform: str = sys.platform) -> list[str]:
    if platform == "win32":
        return ["explorer", str(path)]
    if platform == "darwin":
        return ["open", str(path)]
    return ["xdg-open", str(path)]


def open_folder(path: Path) -> None:
    if not path.is_dir():
        raise FileNotFoundError(f"{path} doesn't exist yet.")
    subprocess.Popen(
        open_folder_command(path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        **no_window(),
    )  # fmt: skip


def _drives() -> list[str]:
    listdrives = getattr(os, "listdrives", None)  # Python 3.12+, Windows only
    if listdrives is not None:
        return list(listdrives())
    return [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{c}:\\").exists()]


_HIDDEN_OR_SYSTEM = 0x2 | 0x4  # Windows FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM


def _hidden(entry: os.DirEntry[str]) -> bool:
    if entry.name.startswith((".", "$")):
        return True
    attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attrs & _HIDDEN_OR_SYSTEM)


def list_folders(
    path: str | None, platform: str = sys.platform, audio: bool = False
) -> dict[str, Any]:
    """Subfolders of `path` for the folder picker. Without a path: the starting points
    (drives on Windows; home and / elsewhere). `audio`: the audio files too, newest first."""
    if not path:
        if platform == "win32":
            places = [{"name": d, "path": d} for d in _drives()]
        else:
            places = [{"name": "/", "path": "/"}]
            for extra in ("/Volumes", "/mnt", "/media"):
                if Path(extra).is_dir():
                    places.append({"name": extra, "path": extra})
        home = Path.home()
        music = home / "Music"
        shortcuts = [{"name": "Home", "path": str(home)}]
        if music.is_dir():
            shortcuts.append({"name": "Music", "path": str(music)})
        return {"path": None, "parent": None, "folders": shortcuts + places, "files": []}
    p = Path(path).expanduser()
    if not p.is_absolute():
        raise ValueError("Please give a full path, starting at a drive or /.")
    if not p.is_dir():
        raise FileNotFoundError(f"{p} is not a folder.")
    folders = []
    files: list[tuple[float, dict[str, str]]] = []
    try:
        with os.scandir(p) as it:
            for entry in it:
                try:
                    if entry.is_dir() and not _hidden(entry):
                        folders.append({"name": entry.name, "path": entry.path})
                    elif (
                        audio and Path(entry.name).suffix[1:].lower() in AUDIO_EXTENSIONS
                        and entry.is_file() and not _hidden(entry)
                    ):  # fmt: skip
                        song = {"name": entry.name, "path": entry.path}
                        files.append((entry.stat().st_mtime, song))
                except OSError:
                    continue
    except PermissionError as e:
        raise PermissionError(f"No permission to look inside {p}.") from e
    folders.sort(key=lambda f: f["name"].casefold())
    songs = [song for _, song in sorted(files, key=lambda f: -f[0])]
    parent = str(p.parent) if p.parent != p else None
    return {"path": str(p), "parent": parent, "folders": folders, "files": songs}
