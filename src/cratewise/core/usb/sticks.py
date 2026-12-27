"""Which USB sticks are plugged in, and can the player read them (M18)?

Only looks; nothing is written or formatted here.
"""

from __future__ import annotations

import contextlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

# Folders offered as sticks, separated like PATH: for the tests and the demo. Real drives are
# left out then, so a test can never write to a stick that happens to be plugged in.
STICKS_ENV = "CRATEWISE_STICKS"
READABLE = {"FAT32", "FAT", "HFS+"}  # what the XDJ-1000MK2 reads
MARKER = "cratewise-export.json"


@dataclass
class Stick:
    path: str
    name: str
    file_system: str
    free_bytes: int
    total_bytes: int
    made_by: str | None = None  # "cratewise", "rekordbox" or None (a plain stick)
    playlists: list[str] = field(default_factory=list)  # what Cratewise put there before
    id: str = ""  # tells sticks apart that get the same drive letter
    problem: str | None = None  # why it can't be used, in plain words


def same_or_inside(inner: Path, outer: Path) -> bool:
    a, b = (Path(os.path.normcase(os.path.realpath(p))) for p in (inner, outer))
    return a == b or b in a.parents


def library_problem(root: Path, protected: Iterable[Path]) -> str | None:
    """A drive with the music library (or Cratewise's own data) on it is never a stick."""
    for p in protected:
        if same_or_inside(p, root) or same_or_inside(root, p):
            return (
                "Your music library or Cratewise's own data is on this drive. "
                "Use an empty USB stick."
            )
    return None


def _file_system_problem(fs: str) -> str | None:
    if fs in READABLE:
        return None
    return (
        f"This stick is formatted as {fs or 'something unknown'}; the player only reads FAT32. "
        "Formatting it as FAT32 deletes everything on it, so copy away what you need first."
    )


def _describe(
    root: Path, name: str, fs: str, volume_id: str, protected: Sequence[Path]
) -> Stick | None:
    try:
        usage = shutil.disk_usage(root)
    except OSError:
        return None  # an empty card reader, or pulled out just now
    s = Stick(str(root), name or str(root), fs, usage.free, usage.total)
    s.id = f"{volume_id}-{usage.total}"
    pioneer = root / "PIONEER"
    if (pioneer / MARKER).is_file():
        s.made_by = "cratewise"
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
            data = json.loads((pioneer / MARKER).read_text(encoding="utf-8"))
            s.playlists = [str(n) for n in data.get("playlists", [])]
    elif (pioneer / "rekordbox").exists():
        s.made_by = "rekordbox"
    s.problem = library_problem(root, protected) or _file_system_problem(fs)
    if s.problem is None and s.made_by == "rekordbox":
        s.problem = (
            "Rekordbox already exported to this stick. Cratewise leaves it untouched: "
            "use another stick."
        )
    return s


# ---------------------------------------------------------------------- per system

Volume = tuple[Path, str, str, str]  # root, name, file system, serial number


def _windows() -> list[Volume]:
    if sys.platform != "win32":
        return []
    import ctypes

    removable, fixed = 2, 3
    k = ctypes.windll.kernel32
    old_mode = k.SetErrorMode(1)  # no "insert a disk" window for empty card readers
    out: list[Volume] = []
    try:
        drives = k.GetLogicalDrives()
        for i in range(26):
            if not drives >> i & 1:
                continue
            root = f"{chr(65 + i)}:\\"
            kind = k.GetDriveTypeW(root)
            if kind not in (removable, fixed):
                continue
            name, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
            serial = ctypes.c_ulong()
            if not k.GetVolumeInformationW(
                root, name, 261, ctypes.byref(serial), None, None, fs, 261
            ):
                continue
            # USB hard disks count as "fixed"; FAT32 tells them from the computer's own.
            if kind == removable or fs.value == "FAT32":
                out.append((Path(root), name.value, fs.value, f"{serial.value:08X}"))
    finally:
        k.SetErrorMode(old_mode)
    return out


_MAC_FS = {"msdos": "FAT32", "exfat": "exFAT", "hfs": "HFS+", "apfs": "APFS", "ntfs": "NTFS"}


def parse_diskutil(data: bytes) -> tuple[str, str, str] | None:
    """(name, file system, id) of an external volume, None for the Mac's own disks."""
    try:
        d = plistlib.loads(data)
    except Exception:  # not a plist
        return None
    if d.get("Internal", True) and not d.get("RemovableMediaOrExternalDevice", False):
        return None
    if d.get("BusProtocol") == "Disk Image":
        return None
    kind = str(d.get("FilesystemType", ""))
    return str(d.get("VolumeName", "")), _MAC_FS.get(kind, kind), str(d.get("VolumeUUID", ""))


def _mac() -> list[Volume]:
    out: list[Volume] = []
    for v in sorted(Path("/Volumes").iterdir()) if Path("/Volumes").is_dir() else []:
        try:
            args = ["/usr/sbin/diskutil", "info", "-plist", str(v)]
            p = subprocess.run(args, capture_output=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if found := parse_diskutil(p.stdout):
            out.append((v, *found))
    return out


_LINUX_FS = {"vfat": "FAT32", "msdos": "FAT", "exfat": "exFAT", "hfsplus": "HFS+",
             "ntfs": "NTFS", "ntfs3": "NTFS", "fuseblk": "NTFS"}  # fmt: skip


def parse_mounts(text: str) -> list[tuple[str, Path, str]]:
    """(device, folder, file system) of the disks mounted for the user."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3 or not parts[0].startswith("/dev/"):
            continue
        folder = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), parts[1])
        with contextlib.suppress(UnicodeError):  # single bytes of the UTF-8 name are escaped
            folder = folder.encode("latin-1").decode("utf-8")
        if folder.startswith(("/media/", "/run/media/", "/mnt/")):
            out.append((parts[0], Path(folder), _LINUX_FS.get(parts[2], parts[2])))
    return out


def _linux_id(device: str) -> str:
    try:
        for link in Path("/dev/disk/by-uuid").iterdir():
            if link.resolve() == Path(device):
                return link.name
    except OSError:
        pass
    return ""


def _linux() -> list[Volume]:
    try:
        text = Path("/proc/mounts").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out: list[Volume] = []
    for device, folder, fs in parse_mounts(text):
        block = Path("/sys/class/block") / Path(device).name
        try:
            real = block.resolve()
            disk = real if (real / "removable").exists() else real.parent
            removable = (disk / "removable").read_text(encoding="ascii").strip() == "1"
        except OSError:
            continue
        if removable or "/usb" in str(real):
            out.append((folder, folder.name, fs, _linux_id(device)))
    return out


def list_sticks(protected: Sequence[Path] = ()) -> list[Stick]:
    if only := os.environ.get(STICKS_ENV):
        folders = [Path(p) for p in only.split(os.pathsep) if p]
        volumes = [(p, p.name, "FAT32", str(p)) for p in folders if p.is_dir()]
    else:
        volumes = {"win32": _windows, "darwin": _mac}.get(sys.platform, _linux)()
    return [s for v in volumes if (s := _describe(*v, protected)) is not None]
