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
