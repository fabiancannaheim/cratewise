"""Build the desktop app for this OS: the Python backend, then the window and installer.

Needs the built UI (`npm run build` in ui/), the binaries
(`uv run scripts/fetch_binaries.py`) and Rust (https://rustup.rs). Then:

    uv run --group build scripts/build_app.py

Result in dist/: an installer (.exe on Windows, .dmg on macOS, .AppImage and .deb on
Linux) with a checksum next to it. Before packing, the frozen backend runs a self-test
(starts its server, loads the UI, scans and analyzes a generated tone).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PKG = REPO / "src" / "cratewise"
PACKAGING = REPO / "packaging"
DIST = REPO / "dist"
WORK = REPO / "build"
DESKTOP = REPO / "desktop"
UI = REPO / "ui"
BACKEND = DIST / "pyinstaller" / "Cratewise-server"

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


LICENSE_NAMES = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "OFL")
Package = tuple[str, str, str, Path]  # name, version, license, folder


def cargo() -> str:
    found = shutil.which("cargo") or shutil.which("cargo", path=Path.home() / ".cargo" / "bin")
    if not found:
        raise SystemExit("Rust is missing: install it from https://rustup.rs")
    return found


def rust_packages() -> list[Package]:
    """Every crate that is built into the window on this OS."""
    host = subprocess.run(
        [cargo(), "-vV"], capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout
    triple = re.search(r"host: (\S+)", host)
    assert triple
    out = subprocess.run(
        [cargo(), "metadata", "--format-version", "1", "--filter-platform", triple.group(1)],
        cwd=DESKTOP,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return sorted(
        (
            p["name"],
            p["version"],
            p["license"] or "see license file",
            Path(p["manifest_path"]).parent,
        )
        for p in json.loads(out)["packages"]
        if p["source"]
    )


def ui_packages() -> list[Package]:
    """The packages whose code ends up in the built page. The lock file marks the rest "dev";
    ours are all build-time packages there, so the ones used at run time are named here."""
    found = []
    for name in ("svelte", "@lucide/svelte", "@fontsource-variable/archivo"):
        home = UI / "node_modules" / name
        info = json.loads((home / "package.json").read_text(encoding="utf-8"))
        found.append((name, info["version"], info.get("license", "see license file"), home))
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
        "- **Python** (Python-LICENSE.txt).",
        "- **Tauri** and the Rust packages below, for the window.",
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
    for title, folder, packages in (
        ("Rust packages (the window)", "rust-packages", rust_packages()),
        ("JavaScript packages (the user interface)", "ui-packages", ui_packages()),
    ):
        lines += ["", f"{title}:", "", "| Package | Version | License |", "|---|---|---|"]
        for name, version, lic, home in packages:
            lines.append(f"| {name} | {version} | {lic} |")
            for f in sorted(home.iterdir()):
                if f.is_file() and f.name.upper().startswith(LICENSE_NAMES):
                    (target / folder).mkdir(exist_ok=True)
                    shutil.copy2(f, target / folder / f"{name.replace('/', '-')}-{f.name}")
    lines += ["", "The license texts are in the folders next to this file.", ""]
    (target / "THIRD-PARTY-NOTICES.md").write_text("\n".join(lines), encoding="utf-8")


# --- build steps -------------------------------------------------------------------


def run_pyinstaller() -> None:
    import PyInstaller.__main__  # type: ignore[import-not-found,import-untyped,unused-ignore]

    PyInstaller.__main__.run(
        [
            str(PACKAGING / "cratewise.spec"),
            "--noconfirm",
            "--distpath",
            str(DIST / "pyinstaller"),
            "--workpath",
            str(WORK),
        ]
    )


def assistant_test(exe: Path) -> None:
    """Talk to the packaged app as an AI assistant's program does (D-124): it has no console,
    so its input and output have to be proven here."""
    import anyio
    from mcp import Client, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def talk(home: str) -> tuple[int, str]:
        env = {**os.environ, "CRATEWISE_HOME": home}
        params = StdioServerParameters(command=str(exe), args=["--assistant"], env=env)
        with anyio.fail_after(120):
            async with Client(stdio_client(params)) as c:
                tools = (await c.list_tools()).tools
                answer = await c.call_tool("list_genres", {})
                return len(tools), answer.model_dump_json()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tools, answer = anyio.run(talk, tmp)
    if not tools or "no library yet" not in answer:
        raise SystemExit(f"The door for assistants doesn't work: {tools} tools, {answer}")
    print(f"The door for assistants works: {tools} tools.")


def self_test(exe: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="cratewise-build-") as tmp:
        report_file = Path(tmp) / "self-test.json"
        proc = subprocess.run([str(exe), "--self-test", str(report_file)], timeout=180)
        report = report_file.read_text(encoding="utf-8") if report_file.is_file() else "{}"
    print(report)
    if proc.returncode != 0 or not json.loads(report).get("ok"):
        raise SystemExit(f"Self-test of the built app failed (exit code {proc.returncode}).")


BUNDLES = {"windows": ["nsis"], "macos": ["dmg"], "linux": ["appimage", "deb"]}


def build_installers(version: str, os_name: str) -> list[Path]:
    """The window with the backend inside, packed the way this OS expects."""
    tauri = UI / "node_modules" / "@tauri-apps" / "cli" / "tauri.js"
    node = shutil.which("node")
    if node is None or not tauri.is_file():
        raise SystemExit("Tauri's build tool is missing: run `npm ci` in the ui folder")
    output = DESKTOP / "target" / "release" / "bundle"
    if output.exists():
        shutil.rmtree(output)
    settings: dict[str, object] = {"version": version}
    bundles = list(BUNDLES[os_name])
    if os.environ.get("TAURI_SIGNING_PRIVATE_KEY"):
        # Signed update files for installed copies (docs/SIGNING.md).
        settings["bundle"] = {"createUpdaterArtifacts": True}
        key = os.environ.get("CRATEWISE_UPDATE_KEY", "").strip()
        if not key:
            raise SystemExit("CRATEWISE_UPDATE_KEY is missing, see docs/SIGNING.md")
        settings["plugins"] = {"updater": {"pubkey": key}}
        if os_name == "macos":
            bundles.append("app")
    path = os.pathsep.join([str(Path(cargo()).parent), os.environ.get("PATH", "")])
    subprocess.run(
        [
            node, str(tauri), "build",
            "--bundles", ",".join(bundles),
            "--config", "tauri.bundle.conf.json",
            "--config", json.dumps(settings),
        ],
        cwd=DESKTOP,
        env={**os.environ, "PATH": path},
        check=True,
    )  # fmt: skip
    suffixes = (".exe", ".dmg", ".AppImage", ".deb", ".gz", ".sig")
    built = [f for f in output.rglob("*") if f.is_file() and f.suffix in suffixes]
    if not built:
        raise SystemExit("The build made no installer")
    copies = []
    for f in built:
        target = DIST / f.name
        shutil.copy2(f, target)
        if f.suffix == ".sig":
            continue
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        checksum = target.with_name(target.name + ".sha256")
        checksum.write_text(f"{digest}  {target.name}\n", encoding="utf-8")
        copies.append(target)
    return copies


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-backend", action="store_true", help="reuse the last backend")
    parser.add_argument("--skip-self-test", action="store_true")
    parser.add_argument("--backend-only", action="store_true", help="no window, no installer")
    args = parser.parse_args(argv)

    check_inputs()
    os_name, _ = platform_key()
    if not args.skip_backend:
        run_pyinstaller()
    if not args.skip_self_test:
        exe = BACKEND / ("Cratewise-server.exe" if os_name == "windows" else BACKEND.name)
        self_test(exe)
        assistant_test(exe)
    if args.backend_only:
        return 0
    licenses = BACKEND / "LICENSES"
    if licenses.exists():
        shutil.rmtree(licenses)
    write_licenses(licenses)
    for f in build_installers(app_version(), os_name):
        print(f"Built {f} ({f.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
