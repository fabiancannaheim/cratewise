"""Hot cues, memory points and loops (M34)."""

from __future__ import annotations

import sqlite3
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, cues
from cratewise.core.audio import decode
from cratewise.db import open_database

from .cleanup_helpers import insert_track

RATE = 22050
HEADERS = {"X-Cratewise": "1"}


def hot(slot: int, ms: int, **more: Any) -> dict[str, Any]:
    return {"kind": "hot", "slot": slot, "time_ms": ms, "end_ms": None, "beats": None,
            "color": "green", "name": "", **more}  # fmt: skip


def memory(ms: int, **more: Any) -> dict[str, Any]:
    return {**hot(0, ms), "kind": "memory", "slot": None, **more}


def beat(seconds: float = 40, bpm: float = 125, seed: int = 1) -> np.ndarray[Any, Any]:
    """A kick on every beat, a hat between, and a melody that never repeats."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.01, int(seconds * RATE))
    t = np.arange(int(0.2 * RATE)) / RATE
    kick = np.sin(2 * np.pi * 55 * t) * np.exp(-t * 18)
    n = 0
    while (at := round(n * 60 / bpm * RATE)) + len(t) < len(x):
        x[at : at + len(t)] += kick
        x[at : at + len(t)] += 0.3 * np.sin(2 * np.pi * rng.uniform(200, 900) * t)
        n += 1
    return np.asarray(x / np.abs(x).max() * 0.8, dtype=np.float32)


def write(path: Path, x: np.ndarray[Any, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return path


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")


@pytest.fixture
def conn(paths: AppPaths, tmp_path: Path) -> sqlite3.Connection:
    c = open_database(paths.db_file)
    c.execute(
        "INSERT INTO library_roots (path, path_key, added_at) VALUES (?, ?, 'x')",
        (str(tmp_path / "music"), str(tmp_path / "music").casefold()),
    )
    c.commit()
    return c


def add(conn: sqlite3.Connection, path: Path, **fields: Any) -> int:
    if path.is_file():
        fields = {"mtime_ns": path.stat().st_mtime_ns, **fields}
    tid = insert_track(conn, 1, path, title="Song", artist="A", **fields)
    conn.commit()
    return tid


# ---------------------------------------------------------------------- saving


def test_save_and_order(conn: sqlite3.Connection, tmp_path: Path) -> None:
    tid = add(conn, tmp_path / "a.wav")
    want = [memory(9000), hot(3, 500, name="  Drop\n ", color="red"), memory(100), hot(0, 7000)]
    got = cues.save(conn, tid, want)
    assert [(c["kind"], c["slot"], c["time_ms"]) for c in got] == [
        ("hot", 0, 7000), ("hot", 3, 500), ("memory", None, 100), ("memory", None, 9000),
    ]  # fmt: skip
    assert got[1]["name"] == "Drop"
    assert cues.save(conn, tid, [], was=got) == []  # undo is the same call with another list
    assert cues.save(conn, tid, got, was=[]) == got


@pytest.mark.parametrize(
    "bad",
    [
        [hot(8, 0)],
        [hot(-1, 0)],
        [hot(0, -1)],
        [hot(0, 1), hot(0, 2)],
        [memory(5), memory(5)],
        [memory(i) for i in range(cues.MAX_MEMORY + 1)],
        [hot(0, 100, end_ms=100)],
        [hot(0, 100, end_ms=200, beats=float("nan"))],
        [hot(0, 1, color="beige")],
        [hot(0, 1, name="x" * 41)],
        [hot(0, 1, kind="other")],
    ],
)
def test_nonsense_changes_nothing(
    conn: sqlite3.Connection, tmp_path: Path, bad: list[dict[str, Any]]
) -> None:
    tid = add(conn, tmp_path / "a.wav")
    before = cues.save(conn, tid, [hot(1, 42)])
    with pytest.raises(cues.CueError):
        cues.save(conn, tid, bad)
    assert cues.of_track(conn, tid) == before


def test_two_windows_do_not_overwrite_each_other(conn: sqlite3.Connection, tmp_path: Path) -> None:
    tid = add(conn, tmp_path / "a.wav")
    cues.save(conn, tid, [hot(0, 1)])
    with pytest.raises(cues.CuesChanged):
        cues.save(conn, tid, [hot(1, 5)], was=[])
    assert [c["slot"] for c in cues.of_track(conn, tid)] == [0]


# ---------------------------------------------------------------------- duplicates


def test_shift_between_two_copies() -> None:
    x = beat()
    late = np.concatenate([np.zeros(round(0.026 * RATE), np.float32), x])
    noise = np.random.default_rng(5).normal(0, 0.01, len(late)).astype(np.float32)
    assert cues.shift_s(x, late + noise, RATE) == pytest.approx(0.026, abs=0.001)
    assert cues.shift_s(late, x, RATE) == pytest.approx(-0.026, abs=0.001)
    assert cues.shift_s(x, beat(seed=2), RATE) is None  # another song in the same tempo
    middle = len(x) // 2
    edit = np.concatenate([x[:middle], x[middle + 4 * RATE :]])  # four seconds cut out
    assert cues.shift_s(x, edit, RATE) is None
    assert cues.shift_s(np.zeros_like(x), np.zeros_like(x), RATE) is None


def _pair(conn: sqlite3.Connection, tmp_path: Path, other: np.ndarray[Any, Any]) -> tuple[int, int]:
    x = beat()
    keep = add(conn, write(tmp_path / "music" / "keep.wav", other), content_hash="k")
    gone = add(conn, write(tmp_path / "music" / "gone.wav", x), content_hash="g")
    conn.execute(
        "INSERT INTO duplicate_groups (id, kind, confidence, keeper_track_id, keeper_source,"
        " status, created_at, updated_at) VALUES (1, 'same_audio', 1, ?, 'auto', 'open', '', '')",
        (keep,),
    )
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id, score) VALUES (1, ?, 1)",
        [(keep,), (gone,)],
    )
    conn.commit()
    return keep, gone


def _quarantine(conn: sqlite3.Connection, tid: int) -> str:
    plan = actions.plan_quarantine(conn, [tid], groups=[1])
    actions.record_plan(conn, plan)
    actions.apply_batch(conn, plan.batch_id)
    status = conn.execute("SELECT status FROM tracks WHERE id = ?", (tid,)).fetchone()[0]
    assert status == "quarantined"
    return plan.batch_id


def test_the_kept_copy_takes_the_cues_over_and_undo_gives_them_back(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    late = np.concatenate([np.zeros(round(0.026 * RATE), np.float32), beat()])
    keep, gone = _pair(conn, tmp_path, late)
    mine = cues.save(conn, gone, [hot(0, 1000, name="Intro"), memory(4000, end_ms=8000, beats=8.0)])
    batch = _quarantine(conn, gone)
    got = cues.of_track(conn, keep)
    assert [c["name"] for c in got] == ["Intro", ""]
    assert got[0]["time_ms"] == pytest.approx(1026, abs=1)
    assert got[1]["end_ms"] == pytest.approx(8026, abs=1)
    actions.undo(conn, batch)
    assert cues.of_track(conn, keep) == []
    assert cues.of_track(conn, gone) == mine


def test_own_cues_and_other_recordings_are_left_alone(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    keep, gone = _pair(conn, tmp_path, beat(seed=2))
    cues.save(conn, gone, [hot(0, 1000)])
    batch = _quarantine(conn, gone)
    assert cues.of_track(conn, keep) == []  # it doesn't sound the same
    actions.undo(conn, batch)
    own = cues.save(conn, keep, [hot(5, 77)])
    _quarantine(conn, gone)
    assert cues.of_track(conn, keep) == own


def test_cues_late_in_a_very_long_song_are_taken_over(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the first minutes are read to compare the sound: that isn't where the song ends."""
    keep, gone = _pair(conn, tmp_path, beat())
    cues.save(conn, gone, [hot(0, 1000), hot(1, 38000)])
    monkeypatch.setattr(cues, "decode", lambda p: decode(p, 30))
    _quarantine(conn, gone)
    assert [c["time_ms"] for c in cues.of_track(conn, keep)] == [1000, 38000]


def test_beats_up_to_the_end_of_a_very_long_song(
    paths: AppPaths, conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tid = add(conn, write(tmp_path / "music" / "long.wav", beat()), bpm=125.0, duration_s=40.0)
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS) as web:
        url = f"/api/tracks/{tid}/beats"
        monkeypatch.setattr(cues, "WHOLE_SECONDS", 30)
        d = web.get(url).json()
        assert d["capped"] and d["seconds"] == 40
        assert 39_400 < d["beats"][-1][0] <= 40_000
        assert {(b[0] + 5) // 480 * 480 for b in d["beats"]} >= {38_400, 38_880}
        monkeypatch.setattr(cues, "WHOLE_SECONDS", 50)  # what was kept is from before
        d = web.get(url).json()
        assert not d["capped"] and d["points"] == pytest.approx(40 * d["per_second"], rel=0.01)


# ---------------------------------------------------------------------- the server


def test_api(paths: AppPaths, conn: sqlite3.Connection, tmp_path: Path) -> None:
    tid = add(conn, write(tmp_path / "music" / "ü 夜.wav", beat()), bpm=125.0)
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS) as web:
        url = f"/api/tracks/{tid}/cues"
        assert web.get(url).json() == {"cues": []}
        saved = web.put(url, json={"cues": [hot(2, 1920)], "was": []})
        assert saved.status_code == 200 and saved.json()["cues"][0]["time_ms"] == 1920
        assert web.put(url, json={"cues": [], "was": []}).status_code == 409
        assert web.put(url, json={"cues": [hot(9, 1)]}).status_code == 400
        assert web.put(url, json={"cues": [hot(1, 1, surprise=1)]}).status_code == 422
        assert web.put("/api/tracks/999/cues", json={"cues": []}).status_code == 404
        assert web.get("/api/tracks/999/beats").status_code == 404
        assert web.get(url).json() == saved.json()

        d = web.get(f"/api/tracks/{tid}/beats").json()
        assert d["grid"] == "own" and d["bpm"] == 125.0
        assert d["points"] == pytest.approx(40 * d["per_second"], rel=0.01)
        assert d["per_second"] == pytest.approx(150, rel=0.01)
        apart = np.diff([b[0] for b in d["beats"]])
        assert apart.min() >= 479 and apart.max() <= 481
        off = [min(b[0] % 480, 480 - b[0] % 480) for b in d["beats"]]
        assert max(off) <= 10  # on the kick
        assert [p["kind"] for p in d["parts"]] == ["groove"]  # the same from start to end
        assert web.get(f"/api/tracks/{tid}/beats").json() == d  # from the cache

        broken = add(conn, tmp_path / "music" / "nothing.wav")
        assert web.get(f"/api/tracks/{broken}/beats").status_code == 422


def test_cues_survive_a_rename_and_a_new_analysis(conn: sqlite3.Connection, tmp_path: Path) -> None:
    from cratewise.core.scanner import scan

    root = tmp_path / "music"
    old = write(root / "a.wav", beat(5))
    scan(conn)
    tid = conn.execute("SELECT id FROM tracks").fetchone()[0]
    mine = cues.save(conn, tid, [hot(0, 960)])
    old.rename(root / "b.wav")
    scan(conn)
    rows = conn.execute("SELECT id, filename FROM tracks WHERE status = 'present'").fetchall()
    assert [tuple(r) for r in rows] == [(tid, "b.wav")]
    assert cues.of_track(conn, tid) == mine
