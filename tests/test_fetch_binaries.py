import importlib.util
import io
import sys
import tarfile
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "fetch_binaries.py"


@pytest.fixture(scope="module")
def fb() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_binaries", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Windows", "AMD64", ("windows", "x86_64")),
        ("Windows", "ARM64", ("windows", "x86_64")),
        ("Darwin", "arm64", ("macos", "arm64")),
        ("Darwin", "x86_64", ("macos", "x86_64")),
        ("Linux", "x86_64", ("linux", "x86_64")),
        ("Linux", "aarch64", ("linux", "arm64")),
    ],
)
def test_platform_key(fb: ModuleType, system: str, machine: str, expected: tuple[str, str]) -> None:
    assert fb.platform_key(system, machine) == expected
    assert expected in fb.ASSETS


def test_every_platform_has_both_tools_and_valid_checksums(fb: ModuleType) -> None:
    for assets in fb.ASSETS.values():
        assert sorted(a.tool for a in assets) == ["ffmpeg", "fpcalc"]
        for a in assets:
            assert len(a.sha256) == 64
            int(a.sha256, 16)
            assert a.url.startswith("https://")


def test_extract_from_zip(fb: ModuleType, tmp_path: Path) -> None:
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("pkg/bin/tool.exe", b"binary")
    target = tmp_path / "tool.exe"
    fb.extract_member(archive, "pkg/bin/tool.exe", target)
    assert target.read_bytes() == b"binary"


def test_extract_from_tar_gz(fb: ModuleType, tmp_path: Path) -> None:
    archive = tmp_path / "a.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        info = tarfile.TarInfo("pkg/fpcalc")
        info.size = 6
        tf.addfile(info, io.BytesIO(b"binary"))
    target = tmp_path / "fpcalc"
    fb.extract_member(archive, "pkg/fpcalc", target)
    assert target.read_bytes() == b"binary"


def test_checksum_mismatch_installs_nothing(
    fb: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_download(url: str, target: Path) -> None:
        target.write_bytes(b"tampered")

    monkeypatch.setattr(fb, "download", fake_download)
    asset = fb.Asset("ffmpeg", "1", "https://example.invalid/x.zip", "0" * 64, "ffmpeg")
    dest = tmp_path / "bin"
    dest.mkdir()
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        fb.install(asset, "linux", dest, tmp_path)
    assert list(dest.iterdir()) == []
