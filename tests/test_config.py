from pathlib import Path

import pytest

from cratewise.config import (
    AppPaths,
    Config,
    ConfigError,
    config_from_dict,
    load_config,
    save_config,
)


def test_missing_file_gives_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg == Config()
    assert cfg.server.port == 8766  # a run from source; the installed app has 8765
    assert cfg.analysis.workers == 0
    assert "**/_cratewise_quarantine/**" in cfg.library.exclude_globs


def test_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "config.toml"
    cfg = Config()
    cfg.server.port = 9000
    cfg.library.quarantine_dir = "D:\\Quarantäne ☃"
    save_config(cfg, path)
    assert load_config(path) == cfg
    assert not path.with_name("config.toml.tmp").exists()


def test_partial_file_keeps_other_defaults(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[server]\nport = 9100\n", encoding="utf-8")
    cfg = load_config(path)
    assert cfg.server.port == 9100
    assert cfg.server.open_browser is True
    assert cfg.analysis.analyze_seconds == 90


def test_roots_are_not_a_config_setting() -> None:
    # D-013: roots live in the database only.
    with pytest.raises(ConfigError, match="unknown setting 'roots'"):
        config_from_dict({"library": {"roots": ["D:\\Music"]}})


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"server": {"prot": 1}}, "unknown setting 'prot'"),
        ({"sever": {}}, "unknown section"),
        ({"server": {"port": "8765"}}, "whole number"),
        ({"server": {"port": True}}, "whole number"),
        ({"server": {"open_browser": 1}}, "true or false"),
        ({"server": {"port": 70000}}, "1-65535"),
        ({"analysis": {"workers": -1}}, "workers"),
        ({"library": {"exclude_globs": "x"}}, "list of texts"),
    ],
)
def test_invalid_values_explain_the_problem(data: dict[str, object], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        config_from_dict(data)


def test_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[server\nport=", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(path)


def test_app_home_override(isolated_app_home: Path) -> None:
    paths = AppPaths.default()
    assert paths.config_file == isolated_app_home / "config" / "config.toml"
    assert paths.db_file == isolated_app_home / "data" / "cratewise.sqlite3"


def test_platform_default_locations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CRATEWISE_HOME")
    monkeypatch.setenv("CRATEWISE_REAL_DATA", "1")
    paths = AppPaths.default()
    assert "cratewise" in str(paths.config_dir).lower()
    assert paths.db_file.name == "cratewise.sqlite3"
