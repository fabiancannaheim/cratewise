# PyInstaller spec for the downloadable app (one-folder build). Run via:
#   uv run --group build scripts/build_app.py
# ruff: noqa
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
PKG = ROOT / "src" / "cratewise"
EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""

binaries = [(str(PKG / "bin" / f"{tool}{EXE_SUFFIX}"), "cratewise/bin") for tool in ("ffmpeg", "fpcalc")]
datas = [
    (str(PKG / "static"), "cratewise/static"),
    (str(PKG / "db" / "migrations" / "*.sql"), "cratewise/db/migrations"),
    (str(PKG / "resources"), "cratewise/resources"),
    (str(PKG / "bin" / "versions.json"), "cratewise/bin"),
    *copy_metadata("cratewise"),  # cratewise.__version__ reads it
]
hiddenimports = (
    collect_submodules("cratewise")
    + collect_submodules("uvicorn")
    + ["tkinter", "tkinter.ttk", "tkinter.messagebox"]
)

a = Analysis(
    [str(ROOT / "packaging" / "cratewise_app.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "mypy", "ruff", "IPython", "matplotlib", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Cratewise",
    console=False,  # no black console window; logs go to the log folder
    icon=str(ROOT / "packaging" / ("icon.icns" if sys.platform == "darwin" else "icon.ico")),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Cratewise", upx=False)

if sys.platform == "darwin":
    from cratewise import __version__

    app = BUNDLE(
        coll,
        name="Cratewise.app",
        icon=str(ROOT / "packaging" / "icon.icns"),
        bundle_identifier="io.github.cratewise",
        version=__version__,
        info_plist={"NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0"},
    )
