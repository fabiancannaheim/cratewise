"""Plugin interfaces and the registry (docs/ARCHITECTURE.md -> Plugin system).

Analyzers read one file and return values; they never touch the database or change a
file. The pipeline (core/pipeline.py) decides what runs and writes the results.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal

from cratewise.paths import long_path

Cost = Literal["cheap", "medium", "expensive"]


@dataclass(frozen=True)
class TrackInfo:
    """What an analyzer knows about a track before it runs (read-only)."""

    id: int
    path: str
    ext: str
    size_bytes: int | None
    mtime_ns: int | None
    filename: str
    fields: Mapping[str, Any] = field(default_factory=dict)  # other `tracks` columns


@dataclass
class AnalyzerResult:
    """Output of one analyzer for one track.

    `fields`: values for the analyzer's declared `columns` (a missing column is stored
    as NULL, so a re-run never leaves stale values). `extra`: anything without a column,
    stored as JSON in analysis_runs.extra. `blobs`: values for the analyzer's declared
    `blobs` (stored in `track_blobs`; a missing one is deleted).
    """

    fields: dict[str, Any] = field(default_factory=dict)
    blobs: dict[str, bytes] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class AnalysisContext:
    """Per-track context, shared by all analyzers that run on the track in one job.

    Expensive reads (the mutagen parse, the decoded audio) are cached here so they
    happen once per track. `options` carries settings such as `analyze_seconds`.
    """

    def __init__(self, track: TrackInfo, options: Mapping[str, Any] | None = None) -> None:
        self.track = track
        self.options: Mapping[str, Any] = options or {}
        self.results: dict[str, AnalyzerResult] = {}  # finished dependencies
        self._cache: dict[str, Any] = {}

    @property
    def path(self) -> Path:
        """Path to open the file with (long-path safe on Windows)."""
        return long_path(Path(self.track.path))

    def cached(self, key: str, make: Callable[[], Any]) -> Any:
        """Compute once per track. Exceptions are cached too, so a broken file
        fails the same way for every analyzer without being re-read."""
        if key not in self._cache:
            try:
                self._cache[key] = (True, make())
            except Exception as e:
                self._cache[key] = (False, e)
        ok, value = self._cache[key]
        if not ok:
            raise value
        return value

    def audio(self) -> Any:
        """Decoded audio (core.audio.DecodedAudio), decoded once per track."""
        from cratewise.core.audio import DecodeError, decode

        def make() -> Any:
            try:
                return decode(self.path)
            except DecodeError as e:
                raise AnalyzerError(str(e)) from e

        return self.cached("audio", make)


class AnalyzerError(Exception):
    """Expected failure with a message meant for the user (e.g. "not an audio file")."""


class Analyzer:
    """Base class for analyzer plugins. Subclass, set the class attributes, implement
    `analyze`, and register an instance with `registry.register`."""

    name: ClassVar[str]
    version: ClassVar[int]
    cost: ClassVar[Cost] = "cheap"
    requires_audio: ClassVar[bool] = False
    depends_on: ClassVar[tuple[str, ...]] = ()
    columns: ClassVar[tuple[str, ...]] = ()  # `tracks` columns this analyzer owns
    blobs: ClassVar[tuple[str, ...]] = ()  # `track_blobs` names this analyzer owns
    # If this analyzer fails, the file counts as unreadable (status `unreadable`).
    marks_unreadable: ClassVar[bool] = False
    # Added later: runs along when a track is decoded anyway. Tracks that are otherwise done
    # are only read again for it when the user asks (`also` in pipeline.run_analysis).
    on_request: ClassVar[bool] = False
    # Re-run whenever a dependency re-runs (only if this analyzer uses its output).
    rerun_with_deps: ClassVar[bool] = False

    def applies_to(self, track: TrackInfo) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        raise NotImplementedError


class PluginRegistry:
    def __init__(self) -> None:
        self._analyzers: dict[str, Analyzer] = {}
        self._lock = threading.Lock()

    def register(self, analyzer: Analyzer) -> Analyzer:
        with self._lock:
            if analyzer.name in self._analyzers:
                raise ValueError(f"analyzer '{analyzer.name}' is already registered")
            self._analyzers[analyzer.name] = analyzer
        return analyzer

    def unregister(self, name: str) -> None:
        with self._lock:
            self._analyzers.pop(name, None)

    def analyzers(self, costs: set[Cost] | None = None) -> list[Analyzer]:
        """Registered analyzers in dependency order, optionally filtered by cost."""
        selected = {a.name: a for a in self._analyzers.values() if costs is None or a.cost in costs}
        ordered: list[Analyzer] = []
        visiting: set[str] = set()

        def visit(a: Analyzer) -> None:
            if a in ordered:
                return
            if a.name in visiting:
                raise ValueError(f"analyzer dependency cycle at '{a.name}'")
            visiting.add(a.name)
            for dep in a.depends_on:
                if dep not in self._analyzers:
                    raise ValueError(f"'{a.name}' depends on unknown analyzer '{dep}'")
                if dep in selected:
                    visit(selected[dep])
            visiting.discard(a.name)
            ordered.append(a)

        for a in sorted(selected.values(), key=lambda a: a.name):
            visit(a)
        return ordered

    def get(self, name: str) -> Analyzer | None:
        return self._analyzers.get(name)


registry = PluginRegistry()


def load_builtin_plugins() -> PluginRegistry:
    """Import the built-in analyzers (they register themselves on import).

    Third-party plugins can later be loaded here from the `cratewise.plugins`
    entry-point group.
    """
    import cratewise.analyzers  # noqa: F401

    return registry
