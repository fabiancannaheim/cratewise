"""Proof you can see and hear (M19): how sure, the excerpt as WAV, the picture, the cache."""

from __future__ import annotations

import io
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.quality import band_spectrum, find_cliff
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import proof
from cratewise.core.binaries import find_tool
from cratewise.core.library import add_root
from cratewise.db import open_database

RATE = 44100
BASE = "http://127.0.0.1:8765"
needs_ffmpeg = pytest.mark.skipif(find_tool("ffmpeg") is None, reason="ffmpeg not available")


def noise(seconds: float = 24, cut: int | None = None) -> np.ndarray:
    x = np.random.default_rng(1).normal(0, 0.1, int(seconds * RATE))
    if cut:
        spec = np.fft.rfft(x)
        spec[np.fft.rfftfreq(len(x), 1 / RATE) > cut] *= 1e-4
        x = np.fft.irfft(spec, len(x))
    return x.astype(np.float32)


def sure(x: np.ndarray, verdict: str, kbps: int = 1411) -> int | None:
    return proof.confidence(x, RATE, verdict, find_cliff(*band_spectrum(x, RATE)), kbps)


def test_a_hard_ceiling_through_the_whole_track_is_clear() -> None:
    assert proof.word(sure(noise(cut=16000), "fake_lossless")) == "clear"
    assert proof.word(sure(noise(), "ok")) == "clear"


def test_a_ceiling_in_only_part_of_the_track_is_not_clear() -> None:
    mixed = np.concatenate([noise(8, cut=16000), noise(16)])
    x = noise(24, cut=16000)
    whole = proof.confidence(x, RATE, "fake_lossless", 16000, 1411)
    part = proof.confidence(mixed, RATE, "fake_lossless", 16000, 1411)
    assert whole is not None and part is not None and part < whole
    assert proof.word(part) == "unsure"


def test_a_dark_track_cant_prove_that_nothing_is_missing() -> None:
    x = noise()
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / RATE)
    spec *= 10 ** (-np.clip(freqs - 6000, 0, None) / 13000 * 47 / 20)  # -47 dB at 19 kHz
    dark = np.fft.irfft(spec, len(x)).astype(np.float32)
    assert proof.word(proof.confidence(dark, RATE, "ok", None, 1411)) != "clear"


def test_what_the_file_says_itself_needs_no_proof_and_silence_proves_nothing() -> None:
    assert proof.confidence(noise(), RATE, "low_bitrate", 16000, 128) == 100
    assert proof.confidence(noise(), RATE, "unknown", None, 1411) is None
    assert proof.confidence(noise(), RATE, None, None, None) is None
    silent = np.zeros(RATE * 24, dtype=np.float32)
    assert proof.confidence(silent, RATE, "fake_lossless", 16000, 1411) == 0


def test_the_loudest_part_is_found() -> None:
    x = noise(90) * 0.1
    x[40 * RATE : 60 * RATE] *= 8
    assert proof.loudest(x, RATE) == pytest.approx(40, abs=1)
    assert proof.loudest(noise(5), RATE) == 0


def test_listening_starts_just_below_the_cutoff() -> None:
    assert [proof.above_hz(c) for c in (None, 12000, 16000, 19000)] == [16000, 16000, 16000, 18000]


@pytest.mark.parametrize("cutoff", [None, *range(8000, 24001, 250)])
def test_every_place_to_listen_can_be_heard_and_is_allowed(cutoff: int | None) -> None:
    """A copy with sound up to 22 kHz asked for more than the API allows: "can't be played"."""
    assert 16000 <= proof.above_hz(cutoff) <= 19500


def _samples(data: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getframerate(), w.getsampwidth()) == (RATE, 2)
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        return np.asarray(raw.reshape(-1, w.getnchannels())[:, 0] / 32768)


def _write(path: Path, x: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


@needs_ffmpeg
def test_only_the_highs_are_left_and_never_too_loud(tmp_path: Path) -> None:
    real = _samples(proof.excerpt_wav(_write(tmp_path / "réal ♪.wav", noise(30)), 5, 16000))
    fake = _samples(proof.excerpt_wav(_write(tmp_path / "f.wav", noise(30, 15000)), 5, 16000))
    assert len(real) == 20 * RATE
    centres, level = band_spectrum(real.astype(np.float32), RATE)
    high = level[(centres > 17000) & (centres < 21000)].mean()
    assert high - level[(centres > 1000) & (centres < 15500)].mean() > 40
    assert np.abs(real).max() <= 0.81
    assert np.sqrt((real**2).mean()) > 20 * np.sqrt((fake**2).mean())
    loud = _samples(proof.excerpt_wav(_write(tmp_path / "l.wav", noise(30) * 5), 0, 16000))
    assert np.abs(loud).max() <= 0.81


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def client(paths: AppPaths) -> Iterator[TestClient]:
    with TestClient(create_app(paths=paths, start_jobs=False), base_url=BASE) as c:
        yield c


def _add(paths: AppPaths, src: Path, verdict: str = "fake_lossless", cutoff: int = 16000) -> int:
    conn = open_database(paths.db_file)
    try:
        root = add_root(conn, src.parent).id
        cur = conn.execute(
            "INSERT INTO tracks (root_id, path, path_key, filename, ext, status, size_bytes,"
            " mtime_ns, bitrate_kbps, is_lossless, quality_verdict, cutoff_hz)"
            " VALUES (?, ?, ?, ?, 'wav', 'present', 1, 7, 1411, 1, ?, ?)",
            (root, str(src), str(src).lower(), src.name, verdict, cutoff),
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


@needs_ffmpeg
def test_api_measures_once_and_never_touches_the_file(
    client: TestClient, paths: AppPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _write(tmp_path / "a.wav", noise(30, 16000))
    before = (src.read_bytes(), src.stat().st_mtime_ns)
    t = _add(paths, src)
    data = client.get(f"/api/tracks/{t}/proof").json()
    assert (data["word"], data["above_hz"], data["verdict"]) == ("clear", 16000, "fake_lossless")

    def no_more(*_: object) -> None:
        raise AssertionError("measured twice")

    monkeypatch.setattr(proof, "decode", no_more)
    png = client.get(f"/api/tracks/{t}/spectrogram.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    wav = client.get(f"/api/tracks/{t}/proof.wav", params={"start": 3, "above": 16000})
    assert wav.headers["content-type"] == "audio/wav" and wav.content[:4] == b"RIFF"
    assert client.get(f"/api/tracks/{t}/proof.wav").status_code == 200
    assert (src.read_bytes(), src.stat().st_mtime_ns) == before
    assert len(list((paths.data_dir / "proof-cache").iterdir())) == 2


@needs_ffmpeg
def test_api_says_what_is_wrong(client: TestClient, paths: AppPaths, tmp_path: Path) -> None:
    gone = _add(paths, tmp_path / "gone.wav")
    assert client.get(f"/api/tracks/{gone}/proof").status_code == 422
    assert client.get(f"/api/tracks/{gone}/proof.wav").status_code == 422
    for path in ("proof", "proof.wav", "spectrogram.png"):
        assert client.get(f"/api/tracks/9999/{path}").status_code == 404
    assert client.get(f"/api/tracks/{gone}/proof.wav", params={"above": 5}).status_code == 422


def test_the_cache_stays_small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proof, "CACHE_FILES", 2)
    for i in range(4):
        (tmp_path / f"{i}-1-v1.json").write_text("{}", encoding="utf-8")
        (tmp_path / f"{i}-1-v1.png").write_bytes(b"x")
    proof._prune(tmp_path)
    assert len(list(tmp_path.iterdir())) == 4
