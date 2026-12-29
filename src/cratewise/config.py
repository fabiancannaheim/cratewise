"""Application locations and the user's config.toml.

Library roots are deliberately NOT part of the config: they live in the database
(D-013).
"""

from __future__ import annotations

import hashlib
import os
import sys
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

import platformdirs
import tomli_w

APP_NAME = "cratewise"
HOME_ENV = "CRATEWISE_HOME"  # if set, all app folders live under this directory
REAL_ENV = "CRATEWISE_REAL_DATA"  # "1": a run from source may open the installed app's data
PORT, SOURCE_PORT = 8765, 8766
DB_FILENAME = "cratewise.sqlite3"


class ConfigError(ValueError):
    """config.toml is unreadable or contains an invalid setting."""


class RealDataError(ConfigError):
    """A run from source, about to open the data of the installed app."""

    user_facing = True

    def __init__(self) -> None:
        super().__init__(
            "This Cratewise runs from its source code, so it doesn't open the data of the "
            "installed app: an unfinished version could damage it.\n"
            "Give it a folder of its own first:\n"
            '    $env:CRATEWISE_HOME = "$HOME\\cratewise-dev"\n'
            f'To use the real data anyway: $env:{REAL_ENV} = "1"'
        )


def source_run() -> bool:
    """Started from a copy of the repository, not from an installed app."""
    root = Path(__file__).resolve().parents[2]
    return not getattr(sys, "frozen", False) and (root / "pyproject.toml").is_file()


def own_world() -> bool:
    """Not the installed app with its usual data: keys and port of its own (G0)."""
    return source_run() or bool(os.environ.get(HOME_ENV))


@dataclass(frozen=True)
class AppPaths:
    config_dir: Path
    data_dir: Path
    log_dir: Path

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.toml"

    @property
    def db_file(self) -> Path:
        return self.data_dir / DB_FILENAME

    @classmethod
    def default(cls) -> AppPaths:
        home = os.environ.get(HOME_ENV)
        if home:
            base = Path(home).expanduser()
            return cls(base / "config", base / "data", base / "logs")
        if source_run() and os.environ.get(REAL_ENV) != "1":
            raise RealDataError
        return cls(
            config_dir=Path(platformdirs.user_config_dir(APP_NAME, appauthor=False)),
            data_dir=Path(platformdirs.user_data_dir(APP_NAME, appauthor=False)),
            log_dir=Path(platformdirs.user_log_dir(APP_NAME, appauthor=False)),
        )


def library_id(paths: AppPaths) -> str:
    """Tells two data folders apart without saying where they are."""
    return hashlib.sha256(str(paths.data_dir).casefold().encode("utf-8")).hexdigest()[:16]


@dataclass
class LibraryConfig:
    quarantine_dir: str = ""  # "" = <first root>/_cratewise_quarantine
    exclude_globs: list[str] = field(
        default_factory=lambda: [
            "**/_cratewise_quarantine/**",
            "**/.Trash*/**",
            "**/$RECYCLE.BIN/**",
        ]
    )


@dataclass
class AnalysisConfig:
    workers: int = 0  # 0 = auto (half the CPU cores for audio analysis)
    analyze_seconds: int = 90


@dataclass
class CleanupConfig:
    # Keeper choice in duplicate groups (docs/CLEANUP.md -> Keeper scoring).
    preferred_formats: list[str] = field(default_factory=lambda: ["aiff", "flac", "wav", "mp3"])
    preferred_folders: list[str] = field(default_factory=list)  # e.g. the Beatport downloads


@dataclass
class SpotifyConfig:
    # Client ID of the user's own Spotify developer app (docs/PLAN_V2.md). Not a secret:
    # the login uses PKCE, so there is no client secret anywhere.
    client_id: str = ""


@dataclass
class OnlineConfig:
    # Each online service is off until the user switches it on (R1, PLAN_ENRICH.md 11).
    # The keys themselves live in the system's password store (core/keystore.py).
    acoustid: bool = False
    musicbrainz: bool = False
    coverart: bool = False
    anthropic: bool = False  # AI web search for missing facts (M16); costs money
    ai_monthly_usd: int = 2  # ... and the most it may cost per month, in US dollars


@dataclass
class UsbConfig:
    rekordbox_grids: bool = True  # use the grids of Rekordbox on this computer (read-only)
    rekordbox_folder: str = ""  # its USBANLZ folder; "" = the usual place


@dataclass
class UpdatesConfig:
    check: bool = True  # the desktop app looks for a new version once a day


@dataclass
class ServerConfig:
    port: int = field(default_factory=lambda: SOURCE_PORT if source_run() else PORT)
    open_browser: bool = True


@dataclass
class Config:
    library: LibraryConfig = field(default_factory=LibraryConfig)
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    cleanup: CleanupConfig = field(default_factory=CleanupConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    spotify: SpotifyConfig = field(default_factory=SpotifyConfig)
    online: OnlineConfig = field(default_factory=OnlineConfig)
    updates: UpdatesConfig = field(default_factory=UpdatesConfig)
    usb: UsbConfig = field(default_factory=UsbConfig)


_SECTIONS: dict[str, type[Any]] = {
    "library": LibraryConfig,
    "analysis": AnalysisConfig,
    "cleanup": CleanupConfig,
    "server": ServerConfig,
    "spotify": SpotifyConfig,
    "online": OnlineConfig,
    "updates": UpdatesConfig,
    "usb": UsbConfig,
}


def _check_type(section: str, key: str, value: Any, default: Any) -> None:
    where = f"[{section}] {key}"
    if isinstance(default, bool):
        ok = isinstance(value, bool)
        expected = "true or false"
    elif isinstance(default, int):
        ok = isinstance(value, int) and not isinstance(value, bool)
        expected = "a whole number"
    elif isinstance(default, str):
        ok = isinstance(value, str)
        expected = "text in quotes"
    elif isinstance(default, list):
        ok = isinstance(value, list) and all(isinstance(v, str) for v in value)
        expected = 'a list of texts, like ["a", "b"]'
    else:  # pragma: no cover - only reached if a new field type is added
        raise TypeError(f"unsupported config type for {where}")
    if not ok:
        raise ConfigError(f"{where} must be {expected}, got {value!r}")


def _validate(cfg: Config) -> None:
    if not 1 <= cfg.server.port <= 65535:
        raise ConfigError(f"[server] port must be 1-65535, got {cfg.server.port}")
    if cfg.analysis.workers < 0:
        raise ConfigError(
            f"[analysis] workers must be 0 (auto) or more, got {cfg.analysis.workers}"
        )
    if cfg.analysis.analyze_seconds <= 0:
        raise ConfigError(
            f"[analysis] analyze_seconds must be positive, got {cfg.analysis.analyze_seconds}"
        )
    if not 0 <= cfg.online.ai_monthly_usd <= 1000:
        raise ConfigError(
            f"[online] ai_monthly_usd must be 0-1000, got {cfg.online.ai_monthly_usd}"
        )


def config_from_dict(data: dict[str, Any]) -> Config:
    cfg = Config()
    for section, values in data.items():
        if section not in _SECTIONS:
            known = ", ".join(f"[{s}]" for s in _SECTIONS)
            raise ConfigError(f"unknown section [{section}] (known: {known})")
        if not isinstance(values, dict):
            raise ConfigError(f"[{section}] must be a section")
        target = getattr(cfg, section)
        names = {f.name for f in fields(target)}
        for key, value in values.items():
            if key not in names:
                raise ConfigError(
                    f"unknown setting '{key}' in [{section}] (known: {', '.join(sorted(names))})"
                )
            _check_type(section, key, value, getattr(target, key))
            setattr(target, key, value)
    _validate(cfg)
    return cfg


def load_config(path: Path) -> Config:
    """Load config.toml; a missing file means all defaults."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Config()
    try:
        data = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from e
    return config_from_dict(data)


def save_config(cfg: Config, path: Path) -> None:
    """Write config.toml atomically (never leaves a half-written file)."""
    _validate(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(tomli_w.dumps(asdict(cfg)), encoding="utf-8")
    tmp.replace(path)
