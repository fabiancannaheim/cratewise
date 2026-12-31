"""Your ear (D-108): questions, answers, and what is learned from them. Made-up songs and ears."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise import db
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import anatomy, dimensions, ear, traits
from cratewise.core.tracks import TrackQuery, dimension_sql, search_tracks
from tests.test_labels import conn as conn  # the same library
from tests.test_labels import library


def songs(conn: sqlite3.Connection, n: int = 80) -> list[int]:
    ids = library(conn, n)
    conn.execute("UPDATE tracks SET duration_s = 360")
    conn.commit()
    traits.update(conn)
    return ids


def listen(
    conn: sqlite3.Connection, n: int, sure: float, sign: int = 1, seed: int = 1, of: str = "peak"
) -> None:
    """An ear that finds faster songs (or slower ones) more peak time, right `sure` of the time."""
    rng = random.Random(seed)
    bpm = dict(conn.execute("SELECT id, bpm FROM tracks").fetchall())
    for _ in range(n):
        a, b = (s["id"] for s in ear.ask(conn, of, rng)["pair"])
        left = (bpm[a] - bpm[b]) * sign > 0
        if rng.random() > sure:
            left = not left
        ear.answer(conn, of, a, b, "left" if left else "right")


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


def test_the_way_that_understands_the_answers_is_chosen() -> None:
    rng = np.random.default_rng(6)
    sound, facts = rng.normal(size=(300, 8)), rng.normal(size=(300, 60))
    every = np.column_stack([facts, sound])
    pairs = rng.integers(0, 300, (120, 2))
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]

    def heard(scale: np.ndarray) -> np.ndarray:
        up = scale[pairs[:, 0]] > scale[pairs[:, 1]]
        return np.asarray(np.where(up[:, None], pairs, pairs[:, ::-1]))

    by_sound, by_facts = heard(sound @ rng.normal(size=8)), heard(facts[:, 0])
    ways = [ear._Way(every), ear._Way(sound)]
    assert ear._best(ways, by_sound) is ways[1]
    assert ear._best(ways, by_facts) is ways[0]
    assert (ear._unseen(ways, by_sound) > 0).mean() > 0.8
    # Chosen between many ways that know nothing, the result still doesn't flatter itself.
    nothing = [ear._Way(rng.normal(size=(300, 8)), one=k % 2 == 0) for k in range(8)]
    assert (ear._unseen(nothing, by_facts) > 0).mean() < 0.65


def test_few_answers_can_point_at_one_attribute() -> None:
    """Somebody who goes by a single thing, right four times in five, asked 34 times (D-144)."""
    rng = np.random.default_rng(11)
    facts = rng.uniform(-0.5, 0.5, (300, 60))
    old, new = [], []
    for k in range(12):
        pairs = rng.integers(0, 300, (34, 2))
        pairs = pairs[pairs[:, 0] != pairs[:, 1]]
        up = (facts[pairs[:, 0], k] < facts[pairs[:, 1], k]) ^ (rng.random(len(pairs)) > 0.8)
        heard = np.where(up[:, None], pairs, pairs[:, ::-1])
        every, one = ear._Way(facts), ear._Way(facts, one=True)
        old.append((ear._unseen([every], heard) > 0).mean())
        new.append((ear._unseen([every, one], heard) > 0).mean())
    assert np.mean(new) > np.mean(old) + 0.03


def test_songs_without_the_attribute_have_no_place() -> None:
    known = np.array([[0.1, 0.5], [0.9, 0.4], [np.nan, 0.5], [0.6, 0.5]])
    way = ear._Way(np.nan_to_num(known - 0.5), one=True)
    score = way.score(np.array([[1, 0], [3, 0], [1, 3]]), known)
    assert np.isnan(score[2]) and score[1] > score[3] > score[0]


def test_says_which_compared_songs_were_never_measured(conn: sqlite3.Connection) -> None:
    songs(conn)
    a, b = (s["id"] for s in ear.ask(conn, "groovy", random.Random(1))["pair"])
    ear.answer(conn, "groovy", a, b, "left")
    assert ear.result(conn, "groovy")["unmeasured"] == sorted((a, b))
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status)"
        " VALUES (?, 'character', 1, 'ok')",
        (a,),
    )
    assert ear.result(conn, "groovy")["unmeasured"] == [b]
    assert ear.result(conn, "peak")["unmeasured"] == []


def test_an_answer_is_never_tested_on_what_it_taught() -> None:
    rng = np.random.default_rng(2)
    x = rng.normal(size=(40, 30))
    # Few songs, many features, answers by chance: fitted on themselves they'd be nearly all right.
    pairs = rng.integers(0, 40, (200, 2))
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    w = ear.fit(x[pairs[:, 0]], x[pairs[:, 1]], 0.1)
    assert (((x[pairs[:, 0]] - x[pairs[:, 1]]) @ w) > 0).mean() > 0.6
    assert (ear._unseen([ear._Way(x)], pairs) > 0).mean() < 0.62


def test_small_kinds_of_songs_are_asked_about_too(conn: sqlite3.Connection) -> None:
    """Six slow songs of 206: by chance they'd be in one of 17 questions (D-154)."""
    ids = songs(conn, 206)
    conn.execute("UPDATE tracks SET bpm = 122, genre_names = 'Tech House'")
    slow = ids[:6]
    conn.executemany(
        "UPDATE tracks SET bpm = 102, genre_names = 'Slow House' WHERE id = ?", [(i,) for i in slow]
    )
    conn.commit()
    pairs = [ear.ask(conn, "groovy", random.Random(n))["pair"] for n in range(200)]
    with_one = sum(any(s["id"] in slow for s in p) for p in pairs)
    assert 40 < with_one < 80  # 1 - (1 - 0.15) ** 2 = 28 %


def test_own_examples_come_up_and_get_a_place(conn: sqlite3.Connection) -> None:
    ids = songs(conn)
    for i in ids[:3]:
        ear.set_example(conn, "peak", i, True)
    ear.set_example(conn, "peak", ids[0], False)
    assert [s["id"] for s in ear.ask(conn, "peak")["examples"]] == ids[1:3]
    assert ear.ask(conn, "groovy")["examples"] == []
    listen(conn, 60, 1)
    seen = [set(r) for r in conn.execute("SELECT left_id, right_id FROM comparisons")]
    assert 24 <= sum(bool(p & set(ids[1:3])) for p in seen) <= 40  # every second question
    assert abs(sum(ids[1] in p for p in seen) - sum(ids[2] in p for p in seen)) <= 6
    r = ear.result(conn, "peak")
    assert [s["id"] for s in r["examples"]] == ids[1:3] and r["silent"] == 0
    assert all(0 <= s["place"] <= 1 for s in r["examples"])
    conn.execute("UPDATE tracks SET duration_s = 4000 WHERE id = ?", (ids[5],))
    with pytest.raises(ear.EarError):
        ear.set_example(conn, "peak", ids[5], True)
    with pytest.raises(LookupError):
        ear.set_example(conn, "nonsense", ids[6], True)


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
    column = "SELECT place FROM track_ears WHERE scale = 'peak' ORDER BY track_id"
    assert conn.execute(column).fetchall() == []
    ear.use(conn, "peak", True)
    places = [r[0] for r in conn.execute(column)]
    assert len(places) == 80 and np.mean(places[-20:]) > 0.7 > 0.3 > np.mean(places[:20])
    traits.update(conn)
    assert [r[0] for r in conn.execute(column)] == places
    _, total = search_tracks(conn, TrackQuery(dims=[("peak_time", 0.9, None)]))
    assert 6 <= total <= 10
    assert conn.execute("SELECT COUNT(*) FROM track_labels").fetchone()[0] == labels_before
    ear.use(conn, "peak", False)
    assert conn.execute(column).fetchall() == []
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
        got = client.get("/api/ear/peak").json()
        assert (got["answers"], got["enough"], got["pair"]) == (0, 30, None)
        assert got["about"]["question"] == "Which one is more peak time?"
        assert client.get("/api/ear/other").status_code == 404
        assert client.get("/api/ear/peak/result").json()["ready"] is False
        body = {"left": 1, "right": 2, "answer": "left"}
        assert client.post("/api/ear/peak", json=body).status_code == 404
        assert client.post("/api/ear/peak", json={**body, "answer": "x"}).status_code == 422
        assert client.delete("/api/ear/peak/1").status_code == 404
        assert client.put("/api/ear/peak/use", json={"on": True}).status_code == 400
        assert client.put("/api/ear/peak/use", json={"on": False}).json() == {"used": False}
        assert client.post("/api/ear", json={"name": "Sunrise"}).json() == {"key": "own1"}
        assert client.post("/api/ear", json={"name": " sunrise"}).status_code == 400
        assert client.get("/api/ear").json()[0]["name"] == "Sunrise"
        assert client.delete("/api/ear/dark").status_code == 400
        assert client.delete("/api/ear/own1").json() == {"key": "own1"}
        assert client.delete("/api/ear/own1").status_code == 404


# ---------------------------------------------------------------- any attribute (D-111)


def test_every_guessed_attribute_can_be_taught(conn: sqlite3.Connection) -> None:
    songs(conn)
    assert set(ear.SCALES) == {"peak", *(t.key for t in traits.FEEL)}
    listen(conn, 60, 1, of="dark")
    r = ear.result(conn, "dark")
    assert r["learned"]["right"] / r["learned"]["of"] > 0.8
    assert r["today"]["of"] == r["learned"]["of"]  # compared with the guess of the sound models
    assert ear.result(conn, "peak")["ready"] is False  # each has answers of its own
    guess = "SELECT dark FROM track_traits ORDER BY track_id"
    before = conn.execute(guess).fetchall()
    ear.use(conn, "dark", True)
    assert conn.execute(guess).fetchall() == before  # the guess stays beside it
    rows, _ = search_tracks(
        conn, TrackQuery(sort="dim_ear_dark", desc=True, show=["ear_dark", "dark"])
    )
    own = [r["dims"]["ear_dark"] for r in rows]
    assert own == sorted(own, reverse=True) and own[0] > 0.9


def test_a_question_of_the_users_own(conn: sqlite3.Connection) -> None:
    songs(conn)
    key = ear.add(conn, "  Sunrise ", "not at all", "")
    about = ear.ask(conn, key)["about"]
    assert about["question"] == "Which one is more “Sunrise”?" and about["low"] == "not at all"
    listen(conn, 60, 1, sign=-1, of=key)
    r = ear.result(conn, key)
    assert r["today"] is None and r["better"] == "unknown"  # nobody guessed it before
    ear.use(conn, key, True)
    known = {d["key"]: d for d in dimensions.known(conn)}
    assert known[f"ear_{key}"]["name"] == "Sunrise" and known[f"ear_{key}"]["known"] == 80
    land = dimensions.land(conn, TrackQuery(), "bpm", f"ear_{key}")
    assert land["missing"] == 0
    assert anatomy.anatomy(conn, TrackQuery())["dims"][0]["key"] == f"ear_{key}"

    listen(conn, 5, 1)  # another question, which must stay
    ear.remove(conn, key)
    assert conn.execute("SELECT COUNT(*) FROM track_ears").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM comparisons").fetchone()[0] == 5
    assert f"ear_{key}" not in {d["key"] for d in dimensions.known(conn)}
    # A saved view may still ask for it: no song, and no error.
    assert search_tracks(conn, TrackQuery(dims=[(f"ear_{key}", 0.5, None)]))[1] == 0


def test_own_questions_need_a_new_name(conn: sqlite3.Connection) -> None:
    songs(conn)
    for bad in ("", "  \n", "Dark", "PEAK TIME"):
        with pytest.raises(ear.EarError):
            ear.add(conn, bad)
    for n in range(ear.MOST_OWN):
        ear.add(conn, f"Mine {n}")
    with pytest.raises(ear.EarError):
        ear.add(conn, "One more")
    with pytest.raises(ear.EarError):
        ear.remove(conn, "peak")


@pytest.mark.parametrize("bad", ["ear_", "ear_x' OR 1=1 --", "ear_a b", "ear_ä", "ear_dark\n"])
def test_no_sql_in_the_name_of_an_attribute(bad: str) -> None:
    assert dimension_sql(bad) is None


def test_the_places_move_into_the_new_table(tmp_path: Path) -> None:
    """Who already uses their peak time keeps it with the update."""
    c = sqlite3.connect(tmp_path / "old.sqlite3")
    c.executescript(
        "CREATE TABLE tracks (id INTEGER PRIMARY KEY);"
        "CREATE TABLE track_traits (track_id INTEGER PRIMARY KEY, dark REAL, peak_time REAL);"
        "INSERT INTO tracks VALUES (1), (2);"
        "INSERT INTO track_traits VALUES (1, 0.1, 0.7), (2, 0.2, NULL);"
    )
    c.executescript(
        (Path(db.__file__).parent / "migrations" / "0034_any_ear.sql").read_text("utf-8")
    )
    assert c.execute("SELECT * FROM track_ears").fetchall() == [("peak", 1, 0.7)]
    assert c.execute("SELECT * FROM track_traits").fetchall() == [(1, 0.1), (2, 0.2)]
    c.close()
