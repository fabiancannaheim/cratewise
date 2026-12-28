"""Hearing how one song goes over into the next (M37)."""

from __future__ import annotations

import io
import sqlite3
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import cues, transitions
from cratewise.core.binaries import is_quiet
from cratewise.core.transitions import Side, plan
from cratewise.db import open_database
from tests.test_cues import add, beat, hot, write

HEADERS = {"X-Cratewise": "1"}


def side(bpm: float = 120, seconds: float = 300, **more: Any) -> Side:
    step = 60 / bpm
    beats = [(round(i * step * 1000), i % 4 + 1) for i in range(int(seconds / step))]
    fields: dict[str, Any] = {"beats": beats, "first_s": 0.0, "last_s": seconds, **more}
    return Side(seconds, bpm, **fields)


def test_blend_over_the_last_bars() -> None:
    p = plan(side(120), side(126), 16)  # a bar is two seconds
    assert (p["bars"], p["why"], p["blend_s"], p["lead_s"], p["after_s"]) == (16, None, 32, 8, 8)
    assert p["a"]["start_s"] == 300 - 32 - 8 and p["a"]["seconds"] == 40
    assert p["b"]["start_s"] == 0 and p["b"]["tempo"] == pytest.approx(120 / 126, abs=1e-4)
    assert p["b"]["seconds"] == pytest.approx(40 * 120 / 126, abs=0.01)


def test_silence_at_the_ends_does_not_count() -> None:
    p = plan(side(last_s=280.5), side(first_s=7.9), 8)
    assert p["a"]["at_s"] == 264 and p["b"]["at_s"] == 8


def test_cues_named_outro_and_intro_decide() -> None:
    p = plan(side(cue_s=200.01), side(cue_s=30.02), 16)
    assert (p["a"]["at_s"], p["b"]["at_s"]) == (200, 30)
    assert (p["a"]["by"], p["b"]["by"]) == ("cue", "cue")
    assert plan(side(cue_s=280), side(), 16)["bars"] == 8  # no more than what's left


def part(kind: str, start_s: float, bass: bool) -> dict[str, Any]:
    return {"kind": kind, "start_ms": round(start_s * 1000), "bass": bass}


def test_the_parts_of_the_songs_decide() -> None:
    # The first song's bass stops at 240 s, the second one's starts at 64 s: both fall on the
    # middle of the blend, where the bass changes over.
    out = transitions.turn_out([part("drop", 100, True), part("outro", 240, False)])
    into = transitions.turn_in([part("intro", 0, False), part("groove", 64, True)])
    p = plan(side(turn=out), side(126, turn=into), 16)
    assert p["a"]["by"] == p["b"]["by"] == "part"
    assert p["a"]["at_s"] == 240 - 16
    assert p["b"]["at_s"] == pytest.approx(64 - 16, abs=2)  # the nearest bar
    # Bass in the outro and in the intro: from where the outro starts, to where the intro ends.
    out = transitions.turn_out([part("drop", 100, True), part("outro", 240, True)])
    into = transitions.turn_in([part("intro", 0, True), part("groove", 64, True)])
    p = plan(side(turn=out), side(turn=into), 16)
    assert (p["a"]["at_s"], p["b"]["at_s"]) == (240, 64 - 32)
    # A cue of the user is stronger, and a short intro is played from its beginning.
    p = plan(side(turn=out, cue_s=200), side(turn=(8, 0.5)), 16)
    assert (p["a"]["at_s"], p["a"]["by"], p["b"]["at_s"], p["b"]["by"]) == (200, "cue", 0, "grid")
    assert transitions.turn_out([part("drop", 0, True)]) is None
    assert transitions.turn_in([part("groove", 0, True), part("break", 9, False)]) is None
    assert transitions.turn_in([]) is None and transitions.turn_out([]) is None


def test_shifts_stay_inside_the_song() -> None:
    p = plan(side(), side(), 16, shift_a=-8, shift_b=8)
    assert p["a"]["at_s"] == 300 - 32 - 16 and p["b"]["at_s"] == 16
    far = plan(side(), side(), 16, shift_a=-2000, shift_b=2000)
    assert far["a"]["shift"] == far["a"]["low"] and far["a"]["start_s"] >= 0
    assert far["b"]["at_s"] < 300 and far["after_s"] > 0
    late = plan(side(), side(), 16, shift_a=2000, shift_b=-2000)
    assert late["a"]["shift"] == 0 and late["b"]["at_s"] == 0


def test_half_time_and_too_far_apart() -> None:
    assert plan(side(87), side(174), 8)["b"]["tempo"] == 1
    p = plan(side(100), side(128), 16)
    assert (p["bars"], p["why"], p["b"]["tempo"], p["blend_s"]) == (0, "tempo", 1, 0)


def test_without_a_grid_a_straight_cut() -> None:
    p = plan(side(beats=[], last_s=290), side(first_s=1.5), 16)
    assert (p["bars"], p["why"], p["a"]["at_s"], p["b"]["at_s"]) == (0, "grid", 290, 2)
    assert (p["lead_s"], p["after_s"]) == (15, 15)
    assert plan(side(), side(), 0)["why"] is None  # wanted


def test_very_short_songs() -> None:
    for seconds in (1.0, 5.0, 20.0):
        for bars in (0, 8, 32):
            p = plan(side(seconds=seconds), side(seconds=seconds), bars)
            assert p["a"]["start_s"] >= 0 and p["b"]["start_s"] >= 0
            assert p["a"]["start_s"] + p["a"]["seconds"] <= seconds + 0.06
            assert p["b"]["seconds"] >= 0


def test_helpers() -> None:
    assert transitions.sounding(bytes([0, 5, 200, 100, 3, 0]), 2) == (1, 2)
    assert transitions.sounding(b"", 2) == (0, 0)
    more = transitions.go_on([(0, 1), (500, 2)], 120, 3)
    assert more == [(0, 1), (500, 2), (1000, 3), (1500, 4), (2000, 1), (2500, 2), (3000, 3)]


# ------------------------------------------------------------------------ audio


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")


@pytest.fixture
def conn(paths: AppPaths, tmp_path: Path) -> sqlite3.Connection:
    c = open_database(paths.db_file)
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('m', 'm', 'x')")
    c.commit()
    return c


def kicks(data: bytes) -> np.ndarray[Any, Any]:
    """How much bass sets in, 1000 values per second."""
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getframerate(), w.getnchannels()) == (44100, 2)
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2")[::2] / 32768
    size = 44
    low = np.convolve(x, np.ones(220) / 220, "same")  # under 200 Hz
    level = np.sqrt((low[: len(low) // size * size].reshape(-1, size) ** 2).mean(axis=1))
    return np.asarray(np.maximum(level[4:] - level[:-4], 0))


def test_the_beats_lie_on_each_other(
    conn: sqlite3.Connection, paths: AppPaths, tmp_path: Path
) -> None:
    first = add(conn, write(tmp_path / "a é.wav", beat(80, 125)), bpm=125, container="wav")
    second = add(conn, write(tmp_path / "b.wav", beat(80, 129, 2)), bpm=129, container="wav")
    before = [(p, p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.glob("*.wav")]
    with TestClient(
        create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS
    ) as client:
        p = client.get(f"/api/transitions/{first}/{second}", params={"bars": 16}).json()
        assert p["bars"] == 16 and p["why"] is None
        sound = [
            kicks(client.get(f"/api/tracks/{tid}/clip", params={
                k: p[s][k] for k in ("start_s", "seconds", "tempo")}).content)
            for tid, s in ((first, "a"), (second, "b"))
        ]  # fmt: skip
        ms = 44100 / 44 / 1000
        a = sound[0][round(p["lead_s"] * 1000 * ms) :]
        length = round(5000 * ms)
        for at in (0, 12_000, 24_000):  # at the start, in the middle and near the end
            i = round(at * ms)
            x, y = a[i + 100 : i + 100 + length], sound[1][i : i + 200 + length]
            fit = [float((x * y[k : k + length]).sum()) for k in range(200)]
            assert abs(int(np.argmax(fit)) - 100) <= 15, f"{np.argmax(fit) - 100} ms at {at}"

        cues.save(conn, first, [hot(0, 48_000, name="Outro")])
        q = client.get(f"/api/transitions/{first}/{second}", params={"bars": 8}).json()
        assert q["a"]["by"] == "cue" and q["a"]["at_s"] == pytest.approx(48, abs=0.3)

        # The same song twice, both read at the same time.
        assert client.get(f"/api/transitions/{second}/{second}").json()["bars"] == 16
        assert client.get(f"/api/transitions/{first}/999").status_code == 404
        assert client.get("/api/tracks/999/clip?start_s=0&seconds=1").status_code == 404
        past = client.get(f"/api/tracks/{first}/clip?start_s=500&seconds=5")
        assert past.status_code == 415
        bad = client.get(f"/api/tracks/{first}/clip?start_s=0&seconds=5&tempo=3")
        assert bad.status_code == 422
    assert before == [(p, p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.glob("*.wav")]


def test_songs_get_ready_in_the_background(
    conn: sqlite3.Connection, paths: AppPaths, tmp_path: Path
) -> None:
    good = add(conn, write(tmp_path / "a.wav", beat(20, 125)), bpm=125, container="wav")
    (tmp_path / "broken.wav").write_bytes(b"no music")
    broken = add(conn, tmp_path / "broken.wav", bpm=125, container="wav")
    last = add(conn, write(tmp_path / "c.wav", beat(20, 129)), bpm=129, container="wav")
    cache = paths.data_dir / "cue-cache"
    with TestClient(
        create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS
    ) as client:
        got = client.post("/api/transitions/ahead", json={"track_ids": [broken, good, 999, last]})
        assert got.json() == {"songs": 3}
        until = time.monotonic() + 30
        while len(list(cache.glob("*.json"))) < 2 and time.monotonic() < until:
            time.sleep(0.05)
        assert {f.name.split("-")[0] for f in cache.glob("*.json")} == {str(good), str(last)}


def test_the_background_waits_while_someone_is_asking() -> None:
    done = threading.Event()
    with cues.someone_waits():
        cues.prepare_ahead([done.set])
        assert not done.wait(0.4)
    assert done.wait(10)


def test_a_new_list_replaces_the_waiting_one() -> None:
    begun, go_on, done = threading.Event(), threading.Event(), threading.Event()
    heard: list[str] = []

    def first() -> None:
        begun.set()
        go_on.wait(10)
        heard.append("first")

    cues.prepare_ahead([first, lambda: heard.append("old")])
    assert begun.wait(10)
    cues.prepare_ahead([lambda: heard.append("new"), done.set])
    go_on.set()
    assert done.wait(10)
    assert heard == ["first", "new"]


@pytest.mark.parametrize(("patience", "by"), [(0.1, "asked"), (20.0, "helper")])
def test_nobody_waits_long_for_the_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, patience: float, by: str
) -> None:
    """What is prepared ahead has the lowest priority: on a busy computer it can take minutes.
    If it is done in time, its work is used."""
    song = tmp_path / "a.wav"
    song.write_bytes(b"x")
    started, go_on, ended = threading.Event(), threading.Event(), threading.Event()

    def work(*_: object) -> dict[str, str]:
        if not is_quiet():
            return {"by": "asked"}
        started.set()
        assert go_on.wait(20)
        return {"by": "helper"}

    monkeypatch.setattr(cues, "_prepare", work)
    monkeypatch.setattr(cues, "PATIENCE_S", patience)

    def prepared(track_id: int) -> dict[str, object]:
        return cues.prepare(song, tmp_path / "cache", track_id, 1, 120.0, None)

    cues.prepare_ahead([lambda: prepared(1), ended.set])
    assert started.wait(20)
    assert prepared(2) == {"by": "asked"}  # another song isn't held up at all
    if by == "helper":
        threading.Timer(0.2, go_on.set).start()
    assert prepared(1) == {"by": by}
    go_on.set()
    assert ended.wait(20)
