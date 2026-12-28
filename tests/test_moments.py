"""Songs with a similar moment (S5). The sound model is replaced; its use is checked by hand
(docs/DECISIONS.md, D-095)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers import moments as analyzer
from cratewise.analyzers.sound import OPTION
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import moments, sound
from cratewise.core.library import add_root
from cratewise.core.pipeline import run_analysis
from cratewise.core.scanner import scan
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track

RNG = np.random.default_rng(3)
KINDS = {k: RNG.normal(size=moments.SIZE) for k in ("intro", "groove", "break", "drop")}
STEP = round(moments.PIECE_S * 1000)


def add(conn: sqlite3.Connection, root: Path, name: str, plan: str, **kw: Any) -> int:
    """A song whose pieces are named by their first letters: "iggbbd"."""
    by = {k[0]: v for k, v in KINDS.items()}
    own = RNG.normal(0, 0.3, moments.SIZE)
    pieces = np.array([by[c] + own + RNG.normal(0, 0.1, moments.SIZE) for c in plan], np.float32)
    row = {"artist": name, "title": name, "bpm": 124.0, "key_camelot": "8A", **kw}
    tid = insert_track(conn, 1, root / f"{name}{conn.total_changes}.mp3", root, **row)
    conn.execute("INSERT INTO track_blobs VALUES (?, 'moments', ?)", (tid, moments.pack(pieces)))
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at)"
        " VALUES (?, 'moments', ?, 'ok', 'x')",
        (tid, moments.VERSION),
    )
    return tid


@pytest.fixture
def music(tmp_path: Path) -> Path:
    (tmp_path / "Music").mkdir()
    return tmp_path / "Music"


@pytest.fixture
def conn(tmp_path: Path, music: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "a.sqlite3")
    add_root(c, music)
    return c


def test_a_break_finds_breaks_and_says_where(conn: sqlite3.Connection, music: Path) -> None:
    me = add(conn, music, "me", "iggbbd")
    late = add(conn, music, "late", "iggggbbd")
    early = add(conn, music, "early", "ibbddd")
    add(conn, music, "none", "iggggg")
    found = moments.find(conn, me, 3 * STEP, 5 * STEP)
    assert found is not None
    assert {f["id"]: f["at_ms"] for f in found[:2]} == {
        late: pytest.approx(5 * STEP, abs=9), early: pytest.approx(STEP, abs=9)
    }  # fmt: skip
    assert me not in [f["id"] for f in found]


def test_only_what_mixes_with_it(conn: sqlite3.Connection, music: Path) -> None:
    me = add(conn, music, "me", "iggb")
    fits = add(conn, music, "fits", "ggb", bpm=62.5, key_camelot="9A")  # half the tempo is fine
    fast = add(conn, music, "fast", "ggb", bpm=140.0)
    other = add(conn, music, "other", "ggb", key_camelot="2B")
    unknown = add(conn, music, "unknown", "ggb", bpm=None, key_camelot=None)

    def ids(**kw: bool) -> set[int]:
        return {f["id"] for f in moments.find(conn, me, 3 * STEP, 4 * STEP, **kw) or []}

    assert ids() == {fits, fast, other, unknown}
    assert ids(tempo=True) == {fits, other}
    assert ids(key=True) == {fits, fast}
    assert ids(tempo=True, key=True) == {fits}


def test_each_song_once_and_never_itself(conn: sqlite3.Connection, music: Path) -> None:
    me = add(conn, music, "me", "gbd")
    add(conn, music, "me", "gbd")  # another copy of it
    a = add(conn, music, "two", "gbd")
    b = add(conn, music, "two", "gbd")
    gone = add(conn, music, "gone", "gbd")
    conn.execute("UPDATE tracks SET status = 'missing' WHERE id = ?", (gone,))
    found = [f["id"] for f in moments.find(conn, me, STEP, 2 * STEP) or []]
    assert len(found) == 1 and found[0] in (a, b)


def test_the_part_is_named_and_played_from_its_start(conn: sqlite3.Connection, music: Path) -> None:
    me = add(conn, music, "me", "gbd")
    other = add(conn, music, "other", "gbd")
    start = STEP + 2500
    parts = [
        {"kind": "groove", "start_ms": 0, "end_ms": start},
        {"kind": "break", "start_ms": start, "end_ms": 9 * STEP},
    ]
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at, extra)"
        " VALUES (?, 'parts', 1, 'ok', 'x', ?)",
        (other, json.dumps({"parts": parts})),
    )
    assert moments.find(conn, me, STEP, 2 * STEP) == [
        {"id": other, "at_ms": start, "part": "break"}
    ]


@pytest.mark.parametrize(("start", "end"), [(0, 40), (10**6, 10**6 + 5000), (0, 10**6)])
def test_any_stretch_is_answered(
    conn: sqlite3.Connection, music: Path, start: int, end: int
) -> None:
    """Shorter than a piece, after the end, longer than the song; and songs shorter than it."""
    me = add(conn, music, "me", "gbdgbd")
    add(conn, music, "short", "b")
    long = add(conn, music, "long", "gbdgbd")
    assert long in [f["id"] for f in moments.find(conn, me, start, end) or []]


def test_a_song_that_was_not_read(conn: sqlite3.Connection, music: Path) -> None:
    other = insert_track(conn, 1, music / "x.mp3", music)
    assert moments.find(conn, other, 0, 5000) is None
    me = add(conn, music, "me", "gb")
    assert moments.find(conn, me, 0, 5000) == []  # nothing to compare with
    assert moments.known(conn) == {"songs": 2, "done": 1}


def test_blobs() -> None:
    pieces = RNG.normal(size=(5, moments.SIZE)).astype(np.float32)
    back = moments.unpack(moments.pack(pieces))
    assert back is not None and np.abs(back - pieces).max() < 0.03
    empty = moments.unpack(moments.pack(np.empty((0, moments.SIZE), np.float32)))
    assert empty is not None and len(empty) == 0
    assert moments.unpack(b"CWS1") is None and moments.unpack(moments.pack(pieces)[:-1]) is None


class Model:
    def get_inputs(self) -> list[Any]:
        return [type("I", (), {"name": "x"})]

    def run(self, _: Any, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        loud = feed["x"].mean(axis=(1, 2))
        return [np.tile(loud[:, None], (1, 1280)).astype(np.float32)]


def test_listening_gives_a_row_per_piece() -> None:
    rate = 44100
    x = RNG.normal(0, 0.1, int(rate * (3 * moments.PIECE_S + 1))).astype(np.float32)
    x[: int(rate * moments.PIECE_S)] = 0
    rows = moments.listen(Model(), x, rate)
    size = np.linalg.norm(rows, axis=1)
    assert rows.shape == (3, moments.SIZE) and size[0] < size[1] / 5
    assert len(moments.listen(Model(), x[: rate * 2], rate)) == 0


def test_the_analyzer_only_reads_finished_songs_again_when_asked(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fixtures_dir: Path
) -> None:
    monkeypatch.setattr(sound, "session", lambda file: Model())
    analyzer._model.cache_clear()
    add_root(conn, fixtures_dir)
    scan(conn)
    ids = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present' LIMIT 4")]
    options = {OPTION: str(tmp_path)}

    def runs() -> int:
        return int(conn.execute("SELECT count(*) FROM analysis_runs").fetchone()[0])

    run_analysis(conn, [analyzer.Moments()], track_ids=ids, workers=1, options=options)
    assert runs() == 0
    run_analysis(
        conn, [analyzer.Moments()], track_ids=ids, workers=1, options=options, also=["moments"]
    )
    assert runs() == len(ids)
    analyzer._model.cache_clear()


def test_api(isolated_app_home: Path, tmp_path: Path, music: Path) -> None:
    paths = AppPaths.default()
    conn = open_database(paths.db_file)
    add_root(conn, music)
    me, other = add(conn, music, "me", "ggb"), add(conn, music, "other", "gbg")
    unread = insert_track(conn, 1, music / "x.mp3", music)
    conn.close()
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1:8765") as client:
        known = client.get("/api/tracks/moments").json()
        assert known == {"songs": 3, "done": 2, "models": False}
        ask = {"start_ms": 2 * STEP, "end_ms": 3 * STEP}
        got = client.get(f"/api/tracks/{me}/moments", params=ask).json()
        [item] = got["items"]
        assert got["read"] and (item["id"], item["title"]) == (other, "other")
        assert item["at_ms"] == pytest.approx(STEP, abs=9)
        got = client.get(f"/api/tracks/{unread}/moments", params=ask).json()
        assert got == {"read": False, "items": []}
        bad = client.get(f"/api/tracks/{me}/moments", params={"start_ms": 9, "end_ms": 9})
        assert bad.status_code == 400
