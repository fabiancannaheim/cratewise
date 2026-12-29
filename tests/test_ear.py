"""Your ear (D-108): questions, answers, and what is learned from them. Made-up songs and ears."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import ear, traits
from cratewise.core.tracks import TrackQuery, search_tracks
from tests.test_labels import conn as conn  # the same library
from tests.test_labels import library


def songs(conn: sqlite3.Connection, n: int = 80) -> list[int]:
    ids = library(conn, n)
    conn.execute("UPDATE tracks SET duration_s = 360")
    conn.commit()
    traits.update(conn)
    return ids


def listen(conn: sqlite3.Connection, n: int, sure: float, sign: int = 1, seed: int = 1) -> None:
    """An ear that finds faster songs (or slower ones) more peak time, right `sure` of the time."""
    rng = random.Random(seed)
    bpm = dict(conn.execute("SELECT id, bpm FROM tracks").fetchall())
    for _ in range(n):
        a, b = (s["id"] for s in ear.ask(conn, "peak", rng)["pair"])
        left = (bpm[a] - bpm[b]) * sign > 0
        if rng.random() > sure:
            left = not left
        ear.answer(conn, "peak", a, b, "left" if left else "right")


def test_too_few_songs_no_question(conn: sqlite3.Connection) -> None:
    songs(conn, 10)
    assert ear.ask(conn, "peak")["pair"] is None
    with pytest.raises(LookupError):
        ear.ask(conn, "nonsense")


def test_questions_are_new_until_one_comes_back(conn: sqlite3.Connection) -> None:
    songs(conn)
    listen(conn, 29, 1)
    rows = conn.execute("SELECT left_id, right_id, again FROM comparisons ORDER BY id").fetchall()
    pairs = [frozenset(r[:2]) for r in rows]
    assert [r["again"] for r in rows].count(0) == len(set(pairs)) == 29
    asked = ear.ask(conn, "peak", random.Random(5))["pair"]
    came = [s["id"] for s in asked]
    assert came[::-1] in [list(r[:2]) for r in rows[:19]]  # an old one, with its sides changed
    ear.answer(conn, "peak", came[0], came[1], "same")
    assert conn.execute("SELECT SUM(again) FROM comparisons").fetchone()[0] == 1


def test_no_mixes_jingles_or_missing_files(conn: sqlite3.Connection) -> None:
    ids = songs(conn)
    conn.execute("UPDATE tracks SET duration_s = 4000 WHERE id % 3 = 0")
    conn.execute("UPDATE tracks SET status = 'missing' WHERE id % 3 = 1")
    conn.commit()
    for seed in range(20):
        pair = ear.ask(conn, "peak", random.Random(seed))["pair"]
        assert {s["id"] % 3 for s in pair} == {2} and pair[0]["id"] in ids


def test_listening_starts_at_the_first_drop() -> None:
    parts = '{"parts": [{"kind": "intro", "start_ms": 0}, {"kind": "drop", "start_ms": 61000}]}'
    assert ear._main_part(parts, 300) == 61
    for unknown in (None, "{}", '{"parts": null}', "[]", "x"):
        assert ear._main_part(unknown, 300) == 120
    assert ear._main_part(None, None) == 0


def test_learns_a_steady_ear_and_says_so(conn: sqlite3.Connection) -> None:
    songs(conn)
    listen(conn, 100, 0.95)
    r = ear.result(conn, "peak")
    assert r["ready"] and r["clear"] + r["same"] <= 100
    assert r["learned"]["right"] / r["learned"]["of"] > 0.8
    assert r["bpm"]["right"] / r["bpm"]["of"] > 0.85
    assert r["you"]["of"] >= 5
    assert r["because"][0]["r"] > 0.8 and "bpm" in [w["key"] for w in r["because"]]
    bpm = dict(conn.execute("SELECT id, bpm FROM tracks").fetchall())
    assert min(bpm[s["id"]] for s in r["high"]) > max(bpm[s["id"]] for s in r["low"])


def test_an_ear_against_the_guess_and_one_that_tosses_coins(conn: sqlite3.Connection) -> None:
    songs(conn)
    listen(conn, 100, 0.97, sign=-1)  # the slower, the more peak time: the built-in rule is wrong
    r = ear.result(conn, "peak")
    assert r["today"]["right"] / r["today"]["of"] < 0.2
    assert r["better"] == "yes"
    conn.execute("DELETE FROM comparisons")
    listen(conn, 150, 0.5, seed=4)
    r = ear.result(conn, "peak")
    # Nothing to learn: what was learned from other answers must not look good.
    assert 0.3 < r["learned"]["right"] / r["learned"]["of"] < 0.7


def test_an_answer_is_never_tested_on_what_it_taught() -> None:
    rng = np.random.default_rng(2)
    x = rng.normal(size=(40, 30))
    # Few songs, many features, answers by chance: fitted on themselves they'd be nearly all right.
    pairs = rng.integers(0, 40, (200, 2))
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    w = ear.fit(x[pairs[:, 0]], x[pairs[:, 1]], 0.1)
    assert (((x[pairs[:, 0]] - x[pairs[:, 1]]) @ w) > 0).mean() > 0.6
    assert (ear._unseen(x, pairs) > 0).mean() < 0.62


def test_too_few_answers_and_taking_back(conn: sqlite3.Connection) -> None:
    ids = songs(conn)
    done = ear.answer(conn, "peak", ids[0], ids[1], "left")
    assert ear.result(conn, "peak")["ready"] is False
    with pytest.raises(ear.EarError):
        ear.use(conn, "peak", True)
    ear.take_back(conn, "peak", done)
    assert ear.ask(conn, "peak")["answers"] == 0
    with pytest.raises(LookupError):
        ear.take_back(conn, "peak", done)
    with pytest.raises(ear.EarError):
        ear.answer(conn, "peak", ids[0], ids[0], "left")
    with pytest.raises(LookupError):
        ear.answer(conn, "peak", ids[0], 99999, "left")


def test_in_use_it_is_an_attribute_that_survives_an_analysis(conn: sqlite3.Connection) -> None:
    songs(conn)
    listen(conn, 60, 1)
    labels_before = conn.execute("SELECT COUNT(*) FROM track_labels").fetchone()[0]
    column = "SELECT peak_time FROM track_traits ORDER BY track_id"
    assert {r[0] for r in conn.execute(column)} == {None}
    ear.use(conn, "peak", True)
    places = [r[0] for r in conn.execute(column)]
    assert None not in places and np.mean(places[-20:]) > 0.7 > 0.3 > np.mean(places[:20])
    traits.update(conn)
    assert [r[0] for r in conn.execute(column)] == places
    _, total = search_tracks(conn, TrackQuery(dims=[("peak_time", 0.9, None)]))
    assert 6 <= total <= 10
    assert conn.execute("SELECT COUNT(*) FROM track_labels").fetchone()[0] == labels_before
    ear.use(conn, "peak", False)
    assert {r[0] for r in conn.execute(column)} == {None}
    assert conn.execute("SELECT COUNT(*) FROM comparisons").fetchone()[0] == 60


def test_works_without_sound_models(conn: sqlite3.Connection) -> None:
    songs(conn)
    conn.execute("DELETE FROM track_blobs")
    conn.commit()
    traits.update(conn)
    listen(conn, 50, 0.95)
    r = ear.result(conn, "peak")
    assert r["today"] is None and r["better"] == "unknown" and r["learned"]["of"] >= 40


def test_api(tmp_path: Path) -> None:
    app = create_app(paths=AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs"))
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as client:
        assert client.get("/api/ear/peak").json() == {"answers": 0, "enough": 30, "pair": None}
        assert client.get("/api/ear/other").status_code == 404
        assert client.get("/api/ear/peak/result").json()["ready"] is False
        body = {"left": 1, "right": 2, "answer": "left"}
        assert client.post("/api/ear/peak", json=body).status_code == 404
        assert client.post("/api/ear/peak", json={**body, "answer": "x"}).status_code == 422
        assert client.delete("/api/ear/peak/1").status_code == 404
        assert client.put("/api/ear/peak/use", json={"on": True}).status_code == 400
        assert client.put("/api/ear/peak/use", json={"on": False}).json() == {"used": False}
