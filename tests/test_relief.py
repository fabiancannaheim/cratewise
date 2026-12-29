"""D-104: the sound of a song as a relief."""

from __future__ import annotations

import base64
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import relief
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track
from tests.test_cues import write

RATE = 44100


def heights(found: dict[str, object]) -> np.ndarray:
    data = np.frombuffer(base64.b64decode(str(found["data"])), np.uint8)
    return data.reshape(-1, relief.BANDS)


def tone(hz: float, seconds: float = 4) -> np.ndarray:
    return np.asarray(0.5 * np.sin(2 * np.pi * hz * np.arange(int(seconds * RATE)) / RATE), "f4")


def test_a_tone_is_a_ridge_at_its_pitch() -> None:
    for hz in (50, 440, 5000):
        h = heights(relief.of_sound(tone(hz), RATE))
        band = np.log(hz / relief.LOW_HZ) / np.log(relief.HIGH_HZ / relief.LOW_HZ) * relief.BANDS
        assert abs(int(np.median(h.argmax(axis=1))) + 0.5 - band) <= 1.5


def test_time_and_loudness() -> None:
    x = np.concatenate([tone(440, 2), 0.01 * tone(440, 2), np.zeros(2 * RATE, "f4")])
    found = relief.of_sound(x, RATE)
    top = heights(found).max(axis=1)

    def at(s: float) -> int:
        return int(top[round((s - float(found["start"])) / float(found["step"]))])

    assert at(1) == 255 and at(5) == 0
    assert abs((at(1) - at(3)) / 255 * relief.RANGE_DB - 40) < 1  # 0.01 is 40 dB less


def test_silence_and_next_to_nothing() -> None:
    assert heights(relief.of_sound(np.zeros(RATE, "f4"), RATE)).max() == 0
    assert len(heights(relief.of_sound(np.zeros(5, "f4"), RATE))) == 1


def test_over_the_api(isolated_app_home: Path, tmp_path: Path) -> None:
    paths = AppPaths.default()
    song = write(tmp_path / "ü.wav", tone(440))
    conn = open_database(paths.db_file)
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('m', 'm', 'x')")
    track, gone = insert_track(conn, 1, song), insert_track(conn, 1, tmp_path / "gone.wav")
    conn.commit()
    conn.close()
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        got = web.get(f"/api/tracks/{track}/relief")
        assert got.status_code == 200 and len(heights(got.json())) > 40
        assert web.get(f"/api/tracks/{gone}/relief").status_code == 404
        assert web.get("/api/tracks/999/relief").status_code == 404
