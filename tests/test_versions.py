"""S4: versions of an own track."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import versions
from tests.test_reference import RATE, file

Floats = np.ndarray[Any, Any]


def song(seconds: int = 60, seed: int = 3) -> Floats:
    """Kick on every beat at 120 BPM, a bass and hits that are never the same twice."""
    rng = np.random.default_rng(seed)
    t = np.arange(seconds * RATE) / RATE
    x = 0.004 * rng.normal(0, 1, len(t))
    for beat in range(seconds * 2):
        i = beat * RATE // 2
        n = RATE // 5
        x[i : i + n] += 0.12 * np.sin(2 * np.pi * 55 * t[:n]) * np.exp(-t[:n] * 18)
    for _ in range(seconds * 9):
        i = int(rng.integers(0, len(t) - RATE))
        n, hz = int(rng.integers(2000, 20000)), rng.uniform(200, 6000)
        x[i : i + n] += (
            rng.uniform(0.03, 0.15) * np.sin(2 * np.pi * hz * t[:n]) * np.exp(-t[:n] * 9)
        )
    return x


def compared(tmp_path: Path, new: Floats, old: Floats | None) -> dict[str, Any]:
    a = versions.measure(file(tmp_path / "new.wav", new, new), tmp_path / "keep")
    if old is None:
        return versions.compare(a, None)
    b = versions.measure(file(tmp_path / "old.wav", old, old), tmp_path / "keep")
    return versions.compare(a, b)


@pytest.mark.parametrize(
    ("name", "short"),
    [
        ("Night Bus v12.wav", "Night Bus"),
        ("night_bus_v3.2_final.wav", "night bus"),
        ("Night Bus (3).wav", "Night Bus"),
        ("Night Bus 2024-11-02.wav", "Night Bus"),
        ("Night Bus 7.wav", "Night Bus"),
        ("Night Bus premaster 24bit.wav", "Night Bus"),
        ("Night Bus mixdown 4.wav", "Night Bus"),
        ("Idea 12.wav", "Idea 12"),  # a number that names it
        ("Night Bus Extended Mix.wav", "Night Bus Extended Mix"),
        ("final 2.wav", "Projects"),  # says nothing: the folder does
        ("夜のバス v2.wav", "夜のバス"),
    ],
)
def test_names(name: str, short: str) -> None:
    assert versions.name_of(Path("D:/") / "Projects" / name) == short


def test_versions_are_found_together(tmp_path: Path) -> None:
    names = ["Ünder v1.wav", "Ünder v2.wav", "old/ünder final.mp3", "Other.wav", "Ünder.als"]
    names += ["Samples/kick.wav", ".hidden.wav", "Backup/Ünder v0.wav"]
    for i, name in enumerate(names):
        p = tmp_path / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(b"")
        os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
    found = versions.find(tmp_path)
    assert not found["more"]
    assert [(s["title"], [v["name"] for v in s["versions"]]) for s in found["songs"]] == [
        ("Other", ["Other.wav"]),
        ("ünder", ["ünder final.mp3", "Ünder v2.wav", "Ünder v1.wav"]),
    ]
    assert found["songs"][1]["versions"][0]["folder"] == "old"
    assert found["songs"][0]["versions"][0]["at"] == "2023-11-14T22:13:23Z"


def test_the_same_but_quieter(tmp_path: Path) -> None:
    x = song()
    c = compared(tmp_path, x / 2, x)
    assert c["same"]
    assert c["pieces"] == [{"from": 0, "to": 60, "shift": 0}]
    assert (c["moved"], c["changes"]) == ([], [])
    assert c["sound"]["whole"]["lufs"]["off"] == pytest.approx(-6, abs=0.2)
    assert len(c["new"]["drawn"]) == 120


def test_bars_added_and_bass_changed(tmp_path: Path) -> None:
    old = song()
    bass = 0.05 * np.sin(2 * np.pi * 70 * np.arange(len(old)) / RATE)
    louder = bass.copy()
    louder[40 * RATE : 52 * RATE] *= 2  # 6 dB
    cut = 20 * RATE
    new = np.concatenate(
        [(old + louder)[:cut], song(8, seed=9) + bass[: 8 * RATE], (old + louder)[cut:]]
    )
    c = compared(tmp_path, new, old + bass)
    assert [(m["kind"], m["seconds"]) for m in c["moved"]] == [("added", 8.0)]
    # The same kick goes on through both, so the seam isn't sharp.
    assert c["moved"][0]["at"] == pytest.approx(20, abs=4)
    assert c["pieces"][-1]["shift"] == pytest.approx(8, abs=0.02)
    [change] = c["changes"]
    assert (change["band"], change["whole"]) == ("bass", False)
    assert change["from"] == pytest.approx(48, abs=1)
    assert change["to"] == pytest.approx(60, abs=1)
    assert 3 < change["db"] < 7


def test_taken_out_and_later(tmp_path: Path) -> None:
    old = song()
    cut = np.concatenate([old[: 30 * RATE], old[37 * RATE :]])
    new = np.concatenate([np.zeros(int(0.4 * RATE)), cut])
    c = compared(tmp_path, new, old)
    assert [(m["kind"], m["seconds"], m["where"]) for m in c["moved"]] == [
        ("added", pytest.approx(0.4, abs=0.02), "start"),
        ("removed", pytest.approx(7, abs=0.03), ""),
    ]
    assert c["changes"] == []


def test_another_song_and_only_one(tmp_path: Path) -> None:
    c = compared(tmp_path, song(seed=5), song(seed=6)[: 41 * RATE])
    assert (c["same"], c["pieces"], c["moved"], c["changes"]) == (False, [], [], [])
    one = compared(tmp_path, song(12), None)
    assert (one["old"], one["sound"], one["same"]) == (None, None, True)


def test_api(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    folder = tmp_path / "Bounces é"
    folder.mkdir()
    x = song(12)
    one, two = file(folder / "Ü v1.wav", x, x), file(folder / "Ü v2.wav", x / 2, x / 2)
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (one, two)]
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        web.headers["X-Cratewise"] = "1"

        def listed() -> dict[str, Any]:
            r = web.get("/api/versions", params={"folder": str(folder)})
            assert r.status_code == 200, r.text
            [s] = r.json()["songs"]
            return dict(s)

        assert (listed()["key"], len(listed()["versions"]), listed()["notes"]) == ("ü", 2, 0)
        assert web.get("/api/versions", params={"folder": "gone"}).status_code == 404
        assert web.post("/api/versions/measure", json={"new": str(two)}).json() == {"ok": True}
        r = web.post("/api/versions/compare", json={"new": str(two), "old": str(one)})
        assert r.status_code == 200, r.text
        assert "trace" not in r.json()["new"]
        assert r.json()["same"]
        for bad, code in ((str(folder / "x.als"), 400), (str(folder / "x.wav"), 404)):
            assert web.post("/api/versions/compare", json={"new": bad}).status_code == code

        note = {"song": "ü", "version": "Ü v2.wav", "at_ms": 4000, "text": "Kick too loud 夜"}
        [got] = web.post("/api/versions/notes", json=note).json()
        assert {k: got[k] for k in note} == note
        assert listed()["notes"] == 1
        url = f"/api/versions/notes/{got['id']}"
        assert web.patch(url, json={"done": True}).json() == {"done": True}
        assert listed()["notes"] == 0
        assert web.delete(url).json() == {"dropped": True}
        assert web.patch(url, json={"done": True}).status_code == 404
        [back] = web.post("/api/versions/notes", json={**note, "done": True}).json()
        assert back["done"] is True
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in (one, two)] == before


@pytest.mark.parametrize("seconds", [0.6, 1.5, 2.2, 3.1])
def test_very_short_files(tmp_path: Path, seconds: float) -> None:
    whole = song()
    short = whole[: int(seconds * RATE)]
    for new, old in ((short, whole), (whole, short), (short, short)):
        c = compared(tmp_path, new, old)
        assert c["new"]["seconds"] == pytest.approx(len(new) / RATE, abs=0.1)
    if seconds > 1:
        assert c["same"] and [p["shift"] for p in c["pieces"]] == [0]
