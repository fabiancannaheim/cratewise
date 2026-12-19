"""Sanity checks on the generated audio fixtures themselves."""

from __future__ import annotations

import unicodedata
import wave
from pathlib import Path
from typing import Any

import numpy as np

from tests.conftest import long_path


def _files(manifest: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [f for f in manifest["files"] if f["kind"] == kind]


def test_all_manifest_files_exist(fixtures_dir: Path, fixture_manifest: dict[str, Any]) -> None:
    for entry in fixture_manifest["files"]:
        assert long_path(fixtures_dir / entry["path"]).is_file(), entry["path"]


def test_broken_files(fixtures_dir: Path, fixture_manifest: dict[str, Any]) -> None:
    broken = _files(fixture_manifest, "broken")
    by_problem = {f["problem"]: fixtures_dir / f["path"] for f in broken}
    assert by_problem["empty"].stat().st_size == 0
    assert by_problem["truncated"].stat().st_size > 0
    assert by_problem["unreadable"].stat().st_size > 0


def test_unicode_names_are_listed_by_the_os(
    fixtures_dir: Path, fixture_manifest: dict[str, Any]
) -> None:
    # macOS may hand names back in NFD; compare in NFC as the app will.
    on_disk = {unicodedata.normalize("NFC", p.name) for p in (fixtures_dir / "unicode").iterdir()}
    for entry in _files(fixture_manifest, "unicode"):
        name = unicodedata.normalize("NFC", Path(entry["path"]).name)
        assert name in on_disk


def test_long_path_exceeds_windows_limit(
    fixtures_dir: Path, fixture_manifest: dict[str, Any]
) -> None:
    (entry,) = _files(fixture_manifest, "long_path")
    full = fixtures_dir / entry["path"]
    assert len(str(full)) > 260
    assert long_path(full).stat().st_size > 0


def _high_band_ratio(path: Path) -> float:
    """Energy above 19 kHz relative to the 2-10 kHz band, in dB."""
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
        channels = w.getnchannels()
    x = np.frombuffer(raw, dtype="<i2").astype(np.float64).reshape(-1, channels).mean(axis=1)
    spec = np.abs(np.fft.rfft(x[: sr * 10])) ** 2
    freqs = np.fft.rfftfreq(min(len(x), sr * 10), 1 / sr)
    mid = spec[(freqs > 2000) & (freqs < 10000)].mean()
    high = spec[(freqs > 19000) & (freqs < 21000)].mean()
    return float(10 * np.log10(high / mid))


def test_fake_lossless_lacks_high_frequencies(fixtures_dir: Path) -> None:
    real = _high_band_ratio(fixtures_dir / "formats" / "same_song.wav")
    fake = _high_band_ratio(fixtures_dir / "formats" / "same_song_fake_lossless.wav")
    assert real - fake > 30, (real, fake)
