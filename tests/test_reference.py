"""S3: an own track against references."""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import reference
from cratewise.core.audio import DecodeError
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track

RATE = 44100


def noise(seconds: float = 12, seed: int = 1) -> np.ndarray[Any, Any]:
    return np.random.default_rng(seed).normal(0, 0.08, int(seconds * RATE))


def tone(hz: float, level: float, seconds: float = 12) -> np.ndarray[Any, Any]:
    return level * np.sin(2 * np.pi * hz * np.arange(int(seconds * RATE)) / RATE)


def file(path: Path, left: np.ndarray[Any, Any], right: np.ndarray[Any, Any]) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        both = np.clip(np.stack([left, right], axis=1), -1, 1)
        w.writeframes((both * 32767).astype("<i2").tobytes())
    return path


def measured(path: Path, left: Any, right: Any) -> dict[str, Any]:
    return reference.numbers(reference.read(file(path, left, right)))


def level(n: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(r for r in n["ranges"] if r["name"] == name)
    return found


def test_the_volume_alone_changes_no_balance(tmp_path: Path) -> None:
    x = noise() + tone(50, 0.1)
    loud = measured(tmp_path / "ü.wav", x, x)
    quiet = measured(tmp_path / "quiet.wav", x / 4, x / 4)
    assert loud["lufs"] - quiet["lufs"] == pytest.approx(12.0, abs=0.2)
    assert quiet["curve"] == pytest.approx(loud["curve"], abs=0.3)
    c = reference.compare(quiet, [loud])
    assert [r["level"]["off"] for r in c["ranges"]] == [0] * 6
    assert c["whole"]["lufs"]["off"] == pytest.approx(-12.0, abs=0.2)
    assert c["whole"]["punch"]["off"] == 0


def test_less_bass_is_said_where_it_is(tmp_path: Path) -> None:
    # The bass hardly counts for the loudness, so 6 dB less of it are 6 dB less here.
    full = measured(tmp_path / "a.wav", *[noise() + tone(45, 0.1)] * 2)
    thin = measured(tmp_path / "b.wav", *[noise() + tone(45, 0.05)] * 2)
    c = reference.compare(thin, [full])
    off = {r["name"]: r["level"]["off"] for r in c["ranges"]}
    assert off.pop("sub") == pytest.approx(-5.7, abs=0.5)
    assert set(off.values()) == {0}
    assert len(c["hz"]) == len(c["low"]) == len(thin["curve"])
    # Between two references nothing is said.
    fuller = measured(tmp_path / "c.wav", *[noise() + tone(45, 0.2)] * 2)
    assert {r["level"]["off"] for r in reference.compare(full, [thin, fuller])["ranges"]} == {0}


def test_a_narrow_dip_inside_an_even_range() -> None:
    def song(**at: float) -> dict[str, Any]:
        curve = [-15.0] * len(reference.CENTRES)
        for i, v in at.items():
            curve[int(i[1:])] = v
        whole = dict.fromkeys(("lufs", "loudest", "peak_db", "range_lu", "punch"), 0.0)
        ranges = [{"name": n, "level": -10.0, "width": 10} for n, *_ in reference.RANGES]
        return {**whole, "curve": curve, "ranges": ranges}

    # Bands 14 and 15 are 630 and 794 Hz.
    c = reference.compare(song(_14=-20.0, _15=-19.0), [song(), song(_3=-14.0)])
    assert c["narrow"] == [{"from": 630, "to": 794, "off": -5.0}]
    # One band alone, or up against down, is chance.
    assert reference.compare(song(_14=-20.0), [song()])["narrow"] == []
    assert reference.compare(song(_14=-20.0, _15=-10.0), [song()])["narrow"] == []


def test_width(tmp_path: Path) -> None:
    mono = measured(tmp_path / "m.wav", noise(), noise())
    wide = measured(tmp_path / "w.wav", noise(seed=1), noise(seed=2))
    against = measured(tmp_path / "x.wav", noise(), -noise())
    assert level(mono, "mids")["width"] == 0
    assert level(wide, "mids")["width"] == pytest.approx(50, abs=3)
    assert level(against, "bass")["width"] == 100


def test_levels_are_what_they_are(tmp_path: Path) -> None:
    # A 1 kHz tone of -20 dBFS on both sides measures -20 LUFS, all of it in one band.
    n = measured(tmp_path / "t.wav", *[tone(1000, 0.1)] * 2)
    assert n["lufs"] == pytest.approx(-20.0, abs=0.2)
    assert n["peak_db"] == pytest.approx(-20.0, abs=0.2)
    assert n["range_lu"] == pytest.approx(0, abs=0.2)
    at = int(np.argmax(n["curve"]))
    assert round(reference.CENTRES[at]) == 1000
    assert n["curve"][at] == pytest.approx(-3.0, abs=0.3)  # mean power of a sine
    assert len(n["loudness"]) >= 8


def test_silence_and_no_audio(tmp_path: Path) -> None:
    quiet = np.zeros(RATE * 5)
    with pytest.raises(DecodeError, match="silent"):
        reference.read(file(tmp_path / "s.wav", quiet, quiet))
    (tmp_path / "x.wav").write_bytes(b"no music")
    with pytest.raises(DecodeError, match="can't be read"):
        reference.read(tmp_path / "x.wav")
    with pytest.raises(ValueError):
        reference.compare({}, [])


def test_the_loudest_stretch_is_what_gets_played(tmp_path: Path) -> None:
    x = noise(70)
    x[: 30 * RATE] /= 4
    x[55 * RATE :] /= 4
    n = measured(tmp_path / "l.wav", x, x)
    assert 28 <= n["excerpt"]["start_s"] <= 36
    assert n["excerpt"]["lufs"] == pytest.approx(n["loudest"], abs=0.5)
    assert reference.loudest_stretch([]) == (0.0, -70.0)


def test_over_the_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    songs = tmp_path / "bounces"
    songs.mkdir()
    mine = file(songs / "Süß 夜 v3.wav", noise() / 2, noise() / 2)
    ref = file(songs / "ref.wav", noise() + tone(45, 0.1), noise() + tone(45, 0.1))
    (songs / "notes.txt").write_text("private", encoding="utf-8")
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in songs.iterdir()}
    conn = open_database(paths.db_file)
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('m', 'm', 'x')")
    track = insert_track(conn, 1, ref, title="ref")
    conn.commit()
    conn.close()
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        web.headers["X-Cratewise"] = "1"
        body = {"mine": {"path": str(mine)}, "refs": [{"track_id": track}]}
        first = web.post("/api/reference/compare", json=body)
        assert first.status_code == 200, first.text
        assert level(first.json(), "sub")["level"]["off"] < -5
        # The second time nothing is read again.
        monkeypatch.setattr(reference, "read", lambda *_: pytest.fail("read again"))
        assert web.post("/api/reference/compare", json=body).json() == first.json()
        one = web.post("/api/reference/measure", json={"path": str(mine)}).json()
        assert one == first.json()["mine"]

        built = web.post("/api/reference/arrangement", json={"path": str(mine)})
        assert built.status_code == 200 and built.json()["bars"] == []  # noise has no beat

        monkeypatch.setenv("CRATEWISE_LIVE_SET", "nowhere")
        no_live = web.post("/api/reference/live-set", json={"track_id": track})
        assert no_live.status_code == 409 and "Ableton" in no_live.json()["detail"]

        clip = web.get(
            "/api/reference/clip", params={"path": str(mine), "start_s": 2, "seconds": 3}
        )
        assert clip.status_code == 200 and clip.content[:4] == b"RIFF"

        # Only audio files, and only ones that are there.
        bad = [
            {"path": str(songs / "notes.txt")},
            {"path": "relative.wav"},
            {"path": "", "track_id": 1},
        ]
        status = [web.post("/api/reference/measure", json=b).status_code for b in bad]
        assert status == [400, 400, 422]
        for gone in ({"path": str(songs / "gone.wav")}, {"track_id": 999}):
            assert web.post("/api/reference/measure", json=gone).status_code == 404

        there = web.get("/api/fs/folders", params={"path": str(songs), "audio": True}).json()
        assert {f["name"] for f in there["files"]} == {mine.name, "ref.wav"}
        assert web.get("/api/fs/folders", params={"path": str(songs)}).json()["files"] == []
    assert {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in songs.iterdir()} == before
