"""Download ffmpeg and fpcalc for the current OS/CPU into src/cratewise/bin/.

Every download is pinned to an exact version and verified against a SHA-256
checksum recorded below. A mismatch aborts without installing anything.
Sources and versions are documented in docs/DECISIONS.md (D-011).

Usage:
    uv run scripts/fetch_binaries.py            # skip binaries that are already current
    uv run scripts/fetch_binaries.py --force    # re-download everything
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEST = REPO_ROOT / "src" / "cratewise" / "bin"
STAMP_FILE = "versions.json"

_MR = "https://ffmpeg.martin-riedl.de/download"
_GYAN = "https://github.com/GyanD/codexffmpeg/releases/download/9.1"
_CP = "https://github.com/acoustid/chromaprint/releases/download/v1.6.2"


@dataclass(frozen=True)
class Asset:
    tool: str  # "ffmpeg" or "fpcalc"
    version: str
    url: str
    sha256: str
    member: str  # path of the executable inside the archive


# Keys are (os, arch) as returned by platform_key().
ASSETS: dict[tuple[str, str], list[Asset]] = {
    ("windows", "x86_64"): [
        Asset(
            "ffmpeg",
            "9.1",
            f"{_GYAN}/ffmpeg-9.1-essentials_build.zip",
            "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
            "ffmpeg-9.1-essentials_build/bin/ffmpeg.exe",
        ),
        Asset(
            "fpcalc",
            "1.6.2",
            f"{_CP}/chromaprint-fpcalc-1.6.2-windows-x86_64.zip",
            "b74369726676670af3ab0eadff45f960cf969fdf4a87a971ba37eaf8d530e874",
            "chromaprint-fpcalc-1.6.2-windows-x86_64/fpcalc.exe",
        ),
    ],
    ("macos", "arm64"): [
        Asset(
            "ffmpeg",
            "9.1",
            f"{_MR}/macos/arm64/1795207104_9.1/ffmpeg.zip",
            "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1",
            "ffmpeg",
        ),
        Asset(
            "fpcalc",
            "1.6.2",
            f"{_CP}/chromaprint-fpcalc-1.6.2-macos-arm64.tar.gz",
            "f3bc56cb42d89a01237bb3f3629329e4ec75f7c1b0217acf6e9bf952ac47979b",
            "chromaprint-fpcalc-1.6.2-macos-arm64/fpcalc",
        ),
    ],
    ("macos", "x86_64"): [
        Asset(
            "ffmpeg",
            "9.1",
            f"{_MR}/macos/amd64/1795212433_9.1/ffmpeg.zip",
            "35b3d82cccc2c1d644d49d15f5e57eb913a08ef68f798042c90eecec62c51f1e",
            "ffmpeg",
        ),
        Asset(
            "fpcalc",
            "1.6.2",
            f"{_CP}/chromaprint-fpcalc-1.6.2-macos-x86_64.tar.gz",
            "5f7b21964163e9e1719ca76d89e71873e2bdba87e9c01d1bcb06da67132da2bb",
            "chromaprint-fpcalc-1.6.2-macos-x86_64/fpcalc",
        ),
    ],
    ("linux", "x86_64"): [
        Asset(
            "ffmpeg",
            "9.1",
            f"{_MR}/linux/amd64/1795205506_9.1/ffmpeg.zip",
            "707d4fa675932cc310e39e1506ac9224049786119689e345fed1c453a8a0896e",
            "ffmpeg",
        ),
        Asset(
            "fpcalc",
            "1.6.2",
            f"{_CP}/chromaprint-fpcalc-1.6.2-linux-x86_64.tar.gz",
            "c968ad4a0821592a79b158fb2e1f46cbe0a22a0a1dbc0743c67d68e75d15d2bb",
            "chromaprint-fpcalc-1.6.2-linux-x86_64/fpcalc",
        ),
    ],
    ("linux", "arm64"): [
        Asset(
            "ffmpeg",
            "9.1",
            f"{_MR}/linux/arm64/1795204341_9.1/ffmpeg.zip",
            "e42242dd20b01cf9fe6cff1902b6e5e72be07c2b551d95abc8f332cdb0ff7d86",
            "ffmpeg",
        ),
        Asset(
            "fpcalc",
            "1.6.2",
            f"{_CP}/chromaprint-fpcalc-1.6.2-linux-arm64.tar.gz",
            "3aa1498126ed272d805bc9d081c77965c9e1e1a0891bb112c13b56ef2ad47bad",
            "chromaprint-fpcalc-1.6.2-linux-arm64/fpcalc",
        ),
    ],
}


def platform_key(system: str | None = None, machine: str | None = None) -> tuple[str, str]:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    os_name = {"windows": "windows", "darwin": "macos", "linux": "linux"}.get(system, system)
    arch = {
        "amd64": "x86_64",
        "x86_64": "x86_64",
        "x64": "x86_64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }.get(machine, machine)
    if os_name == "windows" and arch == "arm64":
        arch = "x86_64"  # no native builds; Windows on ARM runs x64 binaries via emulation
    return os_name, arch


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, target: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "cratewise-fetch-binaries"})
    with urllib.request.urlopen(req, timeout=120) as resp, target.open("wb") as out:
        shutil.copyfileobj(resp, out)


def extract_member(archive: Path, member: str, target: Path) -> None:
    """Copy one file out of a .zip or .tar.gz archive to `target`."""
    if archive.name.endswith(".zip") or zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as zf, zf.open(member) as src, target.open("wb") as out:
            shutil.copyfileobj(src, out)
    else:
        with tarfile.open(archive, "r:gz") as tf:
            src_f = tf.extractfile(member)
            if src_f is None:
                raise FileNotFoundError(f"{member} not found in {archive.name}")
            with src_f, target.open("wb") as out:
                shutil.copyfileobj(src_f, out)
    if sys.platform != "win32":
        target.chmod(0o755)


def exe_name(tool: str, os_name: str) -> str:
    return f"{tool}.exe" if os_name == "windows" else tool


def install(asset: Asset, os_name: str, dest: Path, workdir: Path) -> Path:
    archive = workdir / Path(asset.url).name
    print(f"  downloading {asset.tool} {asset.version} ...", flush=True)
    download(asset.url, archive)
    actual = sha256_of(archive)
    if actual != asset.sha256:
        raise RuntimeError(
            f"checksum mismatch for {asset.url}\n  expected {asset.sha256}\n  got      {actual}"
        )
    target = dest / exe_name(asset.tool, os_name)
    tmp_target = target.with_name(target.name + ".part")
    extract_member(archive, asset.member, tmp_target)
    tmp_target.replace(target)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--force", action="store_true", help="re-download even if current")
    args = parser.parse_args(argv)

    os_name, arch = platform_key()
    assets = ASSETS.get((os_name, arch))
    if assets is None:
        print(f"No pinned binaries for {os_name}/{arch}; install ffmpeg and fpcalc yourself.")
        return 1

    dest: Path = args.dest
    dest.mkdir(parents=True, exist_ok=True)
    stamp_path = dest / STAMP_FILE
    try:
        stamp: dict[str, str] = json.loads(stamp_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        stamp = {}

    print(f"Fetching binaries for {os_name}/{arch} into {dest}")
    with tempfile.TemporaryDirectory(prefix="cratewise-bin-") as tmp:
        for asset in assets:
            target = dest / exe_name(asset.tool, os_name)
            if not args.force and target.is_file() and stamp.get(asset.tool) == asset.sha256:
                print(f"  {asset.tool} {asset.version} already present")
                continue
            install(asset, os_name, dest, Path(tmp))
            stamp[asset.tool] = asset.sha256
            stamp_path.write_text(json.dumps(stamp, indent=2), encoding="utf-8")
            print(f"  installed {target.name}")
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
