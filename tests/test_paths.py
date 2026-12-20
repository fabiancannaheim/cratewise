import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

from cratewise.paths import (
    FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
    SF_DATALESS,
    is_cloud_placeholder,
    is_under,
    long_path,
    path_key,
    strip_extended_prefix,
    to_extended,
)

NFC = unicodedata.normalize("NFC", "Björk – Jóga.mp3")
NFD = unicodedata.normalize("NFD", "Björk – Jóga.mp3")


# ------------------------------------------------------------------ path_key


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_nfc_and_nfd_are_the_same_file(platform: str) -> None:
    assert NFC != NFD
    assert path_key(f"/m/{NFC}", platform) == path_key(f"/m/{NFD}", platform)


@pytest.mark.parametrize(
    ("platform", "same"), [("win32", True), ("darwin", True), ("linux", False)]
)
def test_case_sensitivity_per_os(platform: str, same: bool) -> None:
    assert (path_key("/Music/ÄBC.mp3", platform) == path_key("/music/äbc.mp3", platform)) is same


def test_windows_slashes_trailing_separator_and_extended_prefix() -> None:
    key = path_key("D:\\Music\\Techno", "win32")
    assert path_key("d:/music/techno/", "win32") == key
    assert path_key("\\\\?\\D:\\Music\\Techno", "win32") == key
    assert path_key("D:\\", "win32") == "d:\\"


def test_windows_unc_paths() -> None:
    key = path_key("\\\\NAS\\Music\\Set.flac", "win32")
    assert key == "\\\\nas\\music\\set.flac"
    assert path_key("\\\\?\\UNC\\nas\\music\\set.flac", "win32") == key


def test_linux_root_and_trailing_slash() -> None:
    assert path_key("/", "linux") == "/"
    assert path_key("/home/dj/Music/", "linux") == "/home/dj/Music"


def test_path_key_does_not_change_the_stored_path() -> None:
    original = f"D:\\Music\\{NFD}"
    path_key(original, "win32")
    assert original == f"D:\\Music\\{NFD}"


# ------------------------------------------------------------------ is_under


def test_is_under() -> None:
    root = path_key("D:\\Music", "win32")
    assert is_under(path_key("D:\\Music", "win32"), root, "win32")
    assert is_under(path_key("D:\\music\\House\\a.mp3", "win32"), root, "win32")
    assert not is_under(path_key("D:\\Music2\\a.mp3", "win32"), root, "win32")
    assert is_under(path_key("D:\\x", "win32"), path_key("D:\\", "win32"), "win32")
    assert is_under("/home/dj/Music/a", "/home/dj/Music", "linux")
    assert not is_under("/home/dj/music/a", "/home/dj/Music", "linux")
    assert is_under("/anything", "/", "linux")


# ------------------------------------------------------------------ long paths


def test_to_extended_local_and_unc() -> None:
    assert to_extended("C:\\a\\b\\..\\c") == "\\\\?\\C:\\a\\c"
    assert to_extended("C:/a/b") == "\\\\?\\C:\\a\\b"
    assert to_extended("\\\\nas\\music\\x.mp3") == "\\\\?\\UNC\\nas\\music\\x.mp3"
    assert to_extended("\\\\?\\C:\\a") == "\\\\?\\C:\\a"


def test_strip_extended_prefix_roundtrip() -> None:
    for p in ["C:\\a\\b", "\\\\nas\\music\\x.mp3"]:
        assert strip_extended_prefix(to_extended(p)) == p


def test_long_path_only_changes_long_windows_paths() -> None:
    short = Path("C:\\Music\\a.mp3")
    assert long_path(short, "win32") == short
    deep = Path("C:\\" + "\\".join(["x" * 50] * 6) + "\\a.mp3")
    assert str(long_path(deep, "linux")) == str(deep)
    if sys.platform == "win32":
        assert str(long_path(deep, "win32")).startswith("\\\\?\\C:\\")


def test_real_file_beyond_260_characters(tmp_path: Path) -> None:
    deep = tmp_path.joinpath(*[f"level_{i}_{'ü' * 40}" for i in range(7)])
    target = deep / "Jóga 🎧.mp3"
    assert len(str(target)) > 260
    long_path(deep).mkdir(parents=True)
    long_path(target).write_bytes(b"abc")
    assert long_path(target).stat().st_size == 3
    assert target.name in [p.name for p in long_path(deep).iterdir()]


# ------------------------------------------------------------------ cloud placeholders


def test_cloud_placeholder_windows() -> None:
    online_only = SimpleNamespace(st_file_attributes=FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | 0x20)
    local = SimpleNamespace(st_file_attributes=0x20)  # ARCHIVE only
    assert is_cloud_placeholder(online_only, "win32")
    assert not is_cloud_placeholder(local, "win32")


def test_cloud_placeholder_macos_dataless() -> None:
    assert is_cloud_placeholder(SimpleNamespace(st_flags=SF_DATALESS), "darwin")
    assert not is_cloud_placeholder(SimpleNamespace(st_flags=0), "darwin")


def test_cloud_placeholder_linux_and_real_file(tmp_path: Path) -> None:
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x")
    assert not is_cloud_placeholder(SimpleNamespace(), "linux")
    assert not is_cloud_placeholder(f.stat())
