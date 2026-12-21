from pathlib import Path

from typer.testing import CliRunner

from cratewise import __version__
from cratewise.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("serve", "status", "roots"):
        assert cmd in result.output


def test_status_on_empty_library(isolated_app_home: Path) -> None:
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0, result.output
    assert "Music folders: 0" in result.output
    assert "roots add" in result.output
    assert (isolated_app_home / "data" / "cratewise.sqlite3").is_file()


def test_roots_add_list_remove(tmp_path: Path) -> None:
    music = tmp_path / "Mùsik"
    music.mkdir()
    (music / "keep.mp3").write_bytes(b"x")

    result = runner.invoke(app, ["roots", "add", str(music)])
    assert result.exit_code == 0, result.output
    assert "Added music folder #1" in result.output

    result = runner.invoke(app, ["roots", "list"])
    assert result.exit_code == 0
    # Long paths wrap across lines in the table; join the cells back together.
    flat = "".join(result.output.split()).replace("│", "")
    assert "".join(str(music).split()) in flat

    result = runner.invoke(app, ["status"])
    assert "Music folders: 1" in result.output

    result = runner.invoke(app, ["roots", "remove", "1"])
    assert result.exit_code == 0, result.output
    assert "no files were touched" in result.output
    assert (music / "keep.mp3").read_bytes() == b"x"
    assert "No music folders" in runner.invoke(app, ["roots", "list"]).output


def test_roots_add_error_is_friendly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["roots", "add", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "Error:" in result.output
    assert "Traceback" not in result.output


def test_roots_remove_unknown() -> None:
    result = runner.invoke(app, ["roots", "remove", "7"])
    assert result.exit_code == 1
    assert "No music folder matches" in result.output


def test_broken_config_is_reported(isolated_app_home: Path) -> None:
    cfg = isolated_app_home / "config" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("[server]\nprot = 1\n", encoding="utf-8")
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "unknown setting 'prot'" in result.output


def test_scan_without_folders_explains_what_to_do() -> None:
    result = runner.invoke(app, ["scan"])
    assert result.exit_code == 1
    assert "roots add" in result.output


def test_scan_reports_counts_and_offline_folders(tmp_path: Path) -> None:
    music = tmp_path / "Music"
    (music / "House").mkdir(parents=True)
    (music / "House" / "a.mp3").write_bytes(b"a" * 100)
    (music / "b.flac").write_bytes(b"b" * 100)
    nas = tmp_path / "NAS"
    nas.mkdir()
    runner.invoke(app, ["roots", "add", str(music)])
    runner.invoke(app, ["roots", "add", str(nas)])
    nas.rmdir()

    result = runner.invoke(app, ["scan"])
    assert result.exit_code == 0, result.output
    assert "Scanned 1 music folder " in result.output
    assert "New" in result.output
    assert "Offline:" in result.output
    assert "No files were changed." in result.output
    assert "Tracks       : 2" in runner.invoke(app, ["status"]).output

    result = runner.invoke(app, ["scan", "1"])
    assert result.exit_code == 0, result.output
    assert "Unchanged" in result.output
    assert "Offline:" not in result.output


def test_scan_unknown_folder() -> None:
    result = runner.invoke(app, ["scan", "9"])
    assert result.exit_code == 1
    assert "No music folder matches" in result.output


def test_analyze_needs_tracks() -> None:
    result = runner.invoke(app, ["analyze"])
    assert result.exit_code == 1
    assert "cratewise scan" in result.output


def test_analyze_reports_counts_and_problems(tmp_path: Path) -> None:
    music = tmp_path / "Music [Promos]"
    music.mkdir()
    (music / "broken [VIP].mp3").write_bytes(b"not audio" * 50)
    runner.invoke(app, ["roots", "add", str(music)])
    runner.invoke(app, ["scan"])

    result = runner.invoke(app, ["analyze", "--cheap-only"])
    assert result.exit_code == 0, result.output
    assert "Analyzed 1 of 1 tracks" in result.output
    assert "fileinfo" in result.output
    flat = "".join(result.output.split())
    assert "broken[VIP].mp3(fileinfo)" in flat  # square brackets survive in output
    assert "can't be read" in result.output

    result = runner.invoke(app, ["analyze", "--cheap-only"])
    assert "everything was up to date" in result.output
