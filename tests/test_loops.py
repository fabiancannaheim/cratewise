"""S6: a loop of a song as a new WAV."""

from __future__ import annotations

import sqlite3
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import loops
from cratewise.core.binaries import find_tool
from tests.test_cues import RATE, add, beat, conn, paths, write

__all__ = ["conn", "paths"]  # fixtures


def test_length_follows_the_tempo() -> None:
    # 4 beats at 128 BPM are 1.875 s; at 126 they are 1.9047... and cues only know milliseconds.
    assert loops.length(1000, 2905, 4, 126.0) == pytest.approx((240 / 126, 126.0))
    # The song runs slower here than its tempo says: the loop is right, not the number.
    seconds, bpm = loops.length(1000, 3000, 4, 126.0)
    assert (seconds, bpm) == (2.0, 120.0)
    assert loops.length(1000, 1700, None, 126.0) == (0.7, 126.0)


def test_names() -> None:
    assert loops.name("A - B", 96_400, 16, 124.0, "8A") == "A - B - 124 BPM 8A 4 bars at 1m36"
    assert loops.name("A - B", 0, 0.5, 124.25, None) == "A - B - 124.25 BPM 0.5 beat at 0m00"
    assert loops.name("A - B", 0, 4, 90.0, "1B") == "A - B - 90 BPM 1B 1 bar at 0m00"
    assert loops.name("A - B", 0, None, 90.0, "1B") == "A - B - 1B at 0m00"


def test_saved_to_the_sample_and_nothing_else_touched(
    paths: AppPaths, conn: sqlite3.Connection, tmp_path: Path
) -> None:
    song = write(tmp_path / "music" / "ü 夜.wav", beat())
    before = (song.read_bytes(), song.stat().st_mtime_ns)
    tid = add(conn, song, bpm=125.0, key_camelot="8A", is_lossless=1)
    out = tmp_path / "Samples é"
    out.mkdir()
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        web.headers["X-Cratewise"] = "1"
        # 4 beats at 125 BPM: 1.92 s
        body = {"time_ms": 1920, "end_ms": 3840, "beats": 4, "folder": str(out)}
        first = web.post(f"/api/tracks/{tid}/loop", json=body)
        assert first.status_code == 200, first.text
        assert first.json()["name"] == "A - Song - 125 BPM 8A 1 bar at 0m01.wav"
        with wave.open(first.json()["path"]) as w, wave.open(str(song)) as s:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 3)
            assert w.getnframes() == round(1.92 * RATE)
            raw = np.frombuffer(w.readframes(-1), "u1").reshape(-1, 3)
            s.setpos(round(1.92 * RATE))
            want = np.frombuffer(s.readframes(w.getnframes()), "<i2")
        assert (raw[:, 1:].copy().view("<i2").ravel() == want).all()

        # Again: a second file, the first stays.
        kept = Path(first.json()["path"]).read_bytes()
        again = web.post(f"/api/tracks/{tid}/loop", json=body).json()["name"]
        assert again == "A - Song - 125 BPM 8A 1 bar at 0m01 (2).wav"
        assert Path(first.json()["path"]).read_bytes() == kept

        def refused(**more: object) -> str:
            r = web.post(f"/api/tracks/{tid}/loop", json={**body, **more})
            assert r.status_code == 400
            return str(r.json()["detail"])

        assert "music library" in refused(folder=str(tmp_path / "music"))
        assert "doesn't exist" in refused(folder=str(tmp_path / "gone"))
        assert "doesn't exist" in refused(folder="relative")
        assert "before it starts" in refused(end_ms=100)
        assert "up to" in refused(end_ms=1920 + 130_000, beats=None)
        assert "no sound" in refused(time_ms=900_000, end_ms=901_920)
        assert web.post("/api/tracks/999/loop", json=body).status_code == 404
    assert (song.read_bytes(), song.stat().st_mtime_ns) == before
    assert [p.name for p in (tmp_path / "music").iterdir()] == [song.name]
    assert len(list(out.iterdir())) == 2


def test_an_mp3_is_cut_at_the_same_place(tmp_path: Path) -> None:
    ffmpeg = str(find_tool("ffmpeg"))
    song = write(tmp_path / "a.wav", beat())
    wav, mp3 = tmp_path / "b.wav", tmp_path / "b.mp3"
    for made, args in ((wav, ["-ar", "44100"]), (mp3, ["-ar", "44100", "-b:a", "192k"])):
        subprocess.run([ffmpeg, "-v", "error", "-i", str(song), *args, str(made)], check=True)

    def samples(p: Path) -> NDArray[np.float32]:
        cmd = [ffmpeg, "-v", "error", "-i", str(p), "-f", "f32le", "-"]
        raw = subprocess.run(cmd, capture_output=True, check=True).stdout
        return np.frombuffer(raw, "<f4")

    a = samples(loops.save(wav, tmp_path, "exact", 9600, 1.92, True))
    b = samples(loops.save(mp3, tmp_path, "lossy", 9600, 1.92, False))
    assert len(a) == len(b) == round(1.92 * 44100)
    assert np.corrcoef(a, b)[0, 1] > 0.95  # a millisecond off and the hits don't line up
