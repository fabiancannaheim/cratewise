"""Build the downloadable app for this OS and pack it into one archive.

Needs the built UI (`npm run build` in ui/) and the binaries
(`uv run scripts/fetch_binaries.py`). Then:

    uv run --group build scripts/build_app.py

Result: dist/Cratewise-<version>-<os>-<arch>.zip (.tar.gz on Linux), containing the app,
a "Read me first" file and the licenses of everything inside. Before packing, the built
app runs a self-test (starts its server, loads the UI, finds ffmpeg and fpcalc).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PKG = REPO / "src" / "cratewise"
PACKAGING = REPO / "packaging"
DIST = REPO / "dist"
WORK = REPO / "build"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_binaries import ASSETS, platform_key  # noqa: E402


def app_version() -> str:
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    if not m:
        raise SystemExit("version not found in pyproject.toml")
    return m.group(1)


def check_inputs() -> None:
    problems = []
    if not (PKG / "static" / "index.html").is_file():
        problems.append("UI not built: run `npm run build` in the ui folder")
    exe = ".exe" if sys.platform == "win32" else ""
    for tool in ("ffmpeg", "fpcalc"):
        if not (PKG / "bin" / f"{tool}{exe}").is_file():
            problems.append(f"{tool} missing: run `uv run scripts/fetch_binaries.py`")
    if problems:
        raise SystemExit("Can't build:\n  " + "\n  ".join(problems))


# --- licenses -----------------------------------------------------------------------


def runtime_distributions() -> list[metadata.Distribution]:
    """Cratewise's installed runtime dependencies, recursively (not dev/build tools)."""
    seen: dict[str, metadata.Distribution] = {}
    todo = ["cratewise"]
    while todo:
        name = todo.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        seen[key] = dist
        for spec in dist.requires or []:
            # Optional extras are skipped, except uvicorn[standard] which we use. Platform
            # markers need no check: packages for other platforms aren't installed.
            marker = spec.partition(";")[2]
            if "extra ==" in marker and "standard" not in marker:
                continue
            m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
            if m:
                todo.append(m.group(1))
    return sorted(seen.values(), key=lambda d: d.metadata["Name"].lower())


def license_of(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return str(expr)
    lic = md.get("License") or ""
    if lic and len(lic) < 80 and "\n" not in lic:
        return str(lic)
    classifiers = [c.split(" :: ")[-1] for c in md.get_all("Classifier") or [] if "License" in c]
    return ", ".join(classifiers) or "see license file"


def license_files(dist: metadata.Distribution) -> list[Path]:
    found = []
    for f in dist.files or []:
        in_dist_info = any(part.endswith(".dist-info") for part in f.parts)
        named = f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))
        if in_dist_info and ("licenses" in f.parts or named):
            path = Path(str(dist.locate_file(f)))
            if path.is_file():
                found.append(path)
    return found


def tool_versions() -> dict[str, str]:
    os_name, arch = platform_key()
    return {a.tool: a.version for a in ASSETS.get((os_name, arch), [])}


def write_licenses(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO / "LICENSE", target / "Cratewise-LICENSE.txt")
    for f in (PACKAGING / "licenses").iterdir():
        shutil.copy2(f, target / f.name)
    py_license = Path(sys.base_prefix) / "LICENSE.txt"
    if py_license.is_file():
        shutil.copy2(py_license, target / "Python-LICENSE.txt")

    tools = tool_versions()
    lines = [
        "# Third-party software in Cratewise",
        "",
        "Cratewise itself is MIT-licensed (Cratewise-LICENSE.txt). It ships with:",
        "",
        f"- **FFmpeg {tools.get('ffmpeg', '')}** (`ffmpeg` program, used to read audio): "
        "GPL version 3 (GPL-3.0.txt). It runs as a separate program; Cratewise does not "
        "link to it. Source code: https://ffmpeg.org/download.html and "
        "https://github.com/FFmpeg/FFmpeg (builds from https://www.gyan.dev/ffmpeg/builds/ "
        "on Windows, https://ffmpeg.martin-riedl.de on macOS and Linux).",
        f"- **Chromaprint fpcalc {tools.get('fpcalc', '')}** (`fpcalc` program, audio "
        "fingerprints): MIT, with parts of FFmpeg under LGPL 2.1 (Chromaprint-LICENSE.md, "
        "LGPL-2.1.txt). Source code: https://github.com/acoustid/chromaprint",
        "- **Python** (Python-LICENSE.txt) and **Tcl/Tk** (BSD-style license, "
        "https://www.tcl-lang.org/software/tcltk/license.html) for the small control window.",
        "",
        "One included Python package, **mutagen** (reads tags), is licensed GPL-2.0-or-later. "
        "So this packaged app as a whole is distributed under the terms of the GNU GPL "
        "(GPL-3.0.txt; mutagen's license: python-packages/mutagen-COPYING). The complete "
        "source code is at https://github.com/fabiancannaheim/cratewise; Cratewise's own "
        "code stays MIT-licensed.",
        "",
        "Python packages:",
        "",
        "| Package | Version | License |",
        "|---|---|---|",
    ]
    pkg_dir = target / "python-packages"
    for dist in runtime_distributions():
        name = dist.metadata["Name"]
        if name.lower() == "cratewise":
            continue
        lines.append(f"| {name} | {dist.version} | {license_of(dist)} |")
        for i, f in enumerate(license_files(dist)):
            out = pkg_dir / f"{name}-{f.name}" if i == 0 else pkg_dir / f"{name}-{i}-{f.name}"
            out.parent.mkdir(exist_ok=True)
            shutil.copy2(f, out)
    lines += ["", "License texts of the Python packages are in python-packages/.", ""]
    (target / "THIRD-PARTY-NOTICES.md").write_text("\n".join(lines), encoding="utf-8")


README_FIRST = """Cratewise {version}
==================

Start: {start}

Cratewise opens in your web browser. A small "Cratewise is running" window
stays open; closing it (or clicking Quit) stops Cratewise.

{first_start}
Your data (database, settings, logs) is NOT stored in this folder, so you can
replace this folder with a newer version anytime. Where it is: Settings page
in the app.

Cratewise never deletes music. Files you remove go to a quarantine folder and
can be put back from the History page.

Guide: https://github.com/fabiancannaheim/cratewise#using-cratewise
Licenses of included software: the LICENSES folder.
"""

FIRST_START = {
    "windows": (
        'First start: Windows may show "Windows protected your PC" (SmartScreen),\n'
        "because this free app isn't signed with a paid certificate. Click\n"
        '"More info", then "Run anyway". Windows remembers this.\n'
    ),
    "macos": (
        "First start: macOS blocks apps from unidentified developers. Right-click\n"
        '(or Control-click) Cratewise.app, choose "Open", then "Open" again.\n'
        "On newer macOS: try to open it once, then go to System Settings > Privacy &\n"
        'Security and click "Open Anyway" next to the Cratewise message.\n'
        "Tip: move Cratewise.app into your Applications folder first.\n"
    ),
    "linux": (
        "First start: run ./Cratewise/Cratewise from this folder (or double-click it\n"
        "in your file manager).\n"
    ),
}


# --- build steps -------------------------------------------------------------------


def run_pyinstaller() -> None:
    import PyInstaller.__main__  # type: ignore[import-not-found,import-untyped,unused-ignore]

    PyInstaller.__main__.run(
        [
            str(PACKAGING / "cratewise.spec"),
            "--noconfirm",
            "--clean",
            "--distpath",
            str(DIST / "pyinstaller"),
            "--workpath",
            str(WORK),
        ]
    )


def built_app(os_name: str) -> tuple[Path, Path]:
    """(what goes into the archive, the executable inside it)."""
    base = DIST / "pyinstaller"
    if os_name == "macos":
        app = base / "Cratewise.app"
        return app, app / "Contents" / "MacOS" / "Cratewise"
    folder = base / "Cratewise"
    return folder, folder / ("Cratewise.exe" if os_name == "windows" else "Cratewise")


def self_test(exe: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="cratewise-build-") as tmp:
        report_file = Path(tmp) / "self-test.json"
        proc = subprocess.run([str(exe), "--self-test", str(report_file)], timeout=180)
        report = report_file.read_text(encoding="utf-8") if report_file.is_file() else "{}"
    print(report)
    if proc.returncode != 0 or not json.loads(report).get("ok"):
        raise SystemExit(f"Self-test of the built app failed (exit code {proc.returncode}).")


def make_archive(stage: Path, os_name: str) -> Path:
    if os_name == "macos":
        # ditto keeps the app bundle's symlinks and signatures intact.
        out = stage.with_suffix(".zip")
        out.unlink(missing_ok=True)
        subprocess.run(
            ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(stage), str(out)],
            check=True,
        )
        return out
    if os_name == "linux":
        out = stage.parent / f"{stage.name}.tar.gz"
        with tarfile.open(out, "w:gz") as tf:
            tf.add(stage, arcname=stage.name)
        return out
    return Path(shutil.make_archive(str(stage), "zip", stage.parent, stage.name))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-build", action="store_true", help="reuse the last PyInstaller run")
    parser.add_argument("--skip-self-test", action="store_true")
    args = parser.parse_args(argv)

    check_inputs()
    version = app_version()
    os_name, arch = platform_key()
    if not args.skip_build:
        run_pyinstaller()
    app, exe = built_app(os_name)
    if not args.skip_self_test:
        self_test(exe)

    stage = DIST / f"Cratewise-{version}-{os_name}-{arch}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(app, stage / app.name, symlinks=True)
    write_licenses(stage / "LICENSES")
    start = {
        "windows": r"double-click Cratewise\Cratewise.exe",
        "macos": "double-click Cratewise.app",
        "linux": "run Cratewise/Cratewise",
    }[os_name]
    readme = README_FIRST.format(version=version, start=start, first_start=FIRST_START[os_name])
    (stage / "Read me first.txt").write_text(readme, encoding="utf-8", newline="\r\n")
    archive = make_archive(stage, os_name)
    size_mb = archive.stat().st_size / 1e6
    print(f"Built {archive} ({size_mb:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
