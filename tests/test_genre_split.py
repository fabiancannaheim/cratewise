"""Split lab: two things in one genre (D-139). Only generated data."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.core import ear, games, genre_history, genre_split, genres
from cratewise.db import transaction
from tests.test_genres import add, client, conn, gid, music  # noqa: F401 (fixtures)


@pytest.fixture
def two(conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch) -> dict[int, int]:  # noqa: F811
    """60 songs that are all "Techno", of two kinds that sound different: song -> its kind."""
    kind = {add(conn, music, "Techno"): n % 2 for n in range(60)}
    with transaction(conn):
        conn.execute("UPDATE tracks SET duration_s = 300, match_key = 'song ' || id")
    ids = list(kind)
    v = np.eye(2, 16)[list(kind.values())] + 0.5
    v = v + np.random.default_rng(2).normal(0, 0.08, v.shape)
    v = (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)
    monkeypatch.setattr(games, "embeddings", lambda _c: (np.array(ids), v))
    monkeypatch.setattr(games, "_heard", lambda _c: set(ids))
    monkeypatch.setattr(ear, "_songs", lambda _c: list(ids))
    return kind


def play(c: sqlite3.Connection, game: int, kind: dict[int, int], ear_: Any) -> None:
    first = games.state(c, game)["round"]
    assert len(first["pairs"]) == genre_split.PAIRS
    n = next(n for n, (a, b) in enumerate(first["pairs"]) if kind[a["id"]] != kind[b["id"]])
    games.answer(c, game, 0, {"what": "pair", "pair": n})
    left = kind[first["pairs"][n][0]["id"]]
    while r := games.state(c, game)["round"]:
        assert [e["id"] for e in r["ends"]] == [x["id"] for x in first["pairs"][n]]
        games.answer(c, game, r["place"], ear_(r["songs"][0]["id"], left))


def test_two_things_are_found_named_and_taken_back(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],
) -> None:
    techno = gid(conn, "Techno")
    game = games.begin(conn, "split", techno, random.Random(1))
    assert games.state(conn, game)["total"] == genre_split.SONGS + 1
    play(conn, game, two, lambda i, left: {"what": "side", "side": int(two[i] != left)})
    p = games.proposal(conn, game)
    assert p["verdict"] == "heard" and p["right"] == p["answers"] == genre_split.SONGS + 2
    for side in p["sides"]:
        ids = [x["id"] for x in side["songs"] + side["more"]]
        assert side["more"] and len({two[i] for i in ids}) == 1
    assert "Techno" in {r[0] for r in conn.execute("SELECT name FROM genres")}

    one, other = ([x["id"] for x in side["songs"] + side["more"]] for side in p["sides"])
    step = games.settle_split(
        conn, game, [{"name": "Rolling", "songs": one}, {"name": None, "songs": other}]
    )
    tree = genres.load_tree(conn)
    rolling = gid(conn, "Rolling")
    assert tree.is_ancestor(techno, rolling)

    def at(g: int) -> set[int]:
        sql = "SELECT track_id FROM track_genres WHERE genre_id = ? AND shown = 1"
        return {r[0] for r in conn.execute(sql, (g,))}

    assert at(rolling) == set(one)
    assert at(techno) == set(two) - set(one)
    with pytest.raises(games.GameError, match="already decided"):
        games.settle_split(conn, game, [])
    genre_history.undo(conn, step)
    assert at(techno) == set(two)
    assert not conn.execute("SELECT 1 FROM genres WHERE name = 'Rolling'").fetchone()


def test_a_border_it_cannot_hear_suggests_nothing(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],
) -> None:
    game = games.begin(conn, "split", gid(conn, "Techno"), random.Random(1))
    turn = iter([0, 1] * genre_split.SONGS)
    by_kind: dict[int, int] = {}

    def contrary(i: int, _left: int) -> dict[str, Any]:
        # Of each kind every second song goes to the other side: nothing the sound could follow.
        by_kind[two[i]] = by_kind.get(two[i], 0) + 1
        return {"what": "side", "side": (by_kind[two[i]] + next(turn) * 0) % 2}

    play(conn, game, two, contrary)
    p = games.proposal(conn, game)
    assert p["verdict"] == "unheard"
    assert [side["more"] for side in p["sides"]] == [[], []]
    assert all(side["songs"] for side in p["sides"])  # what was sorted by ear still counts


def test_no_pair_differs_and_other_answers(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],
) -> None:
    techno = gid(conn, "Techno")
    game = games.begin(conn, "split", techno, random.Random(1))
    with pytest.raises(games.GameError, match="fit the question"):
        games.answer(conn, game, 0, {"what": "side", "side": 0})
    with pytest.raises(games.GameError, match="fit the question"):
        games.answer(conn, game, 0, {"what": "pair", "pair": 9})
    games.answer(conn, game, 0, {"what": "none"})
    assert games.state(conn, game)["round"] is None
    assert games.proposal(conn, game)["verdict"] == "same"
    games.take_back(conn, game)
    games.answer(conn, game, 0, {"what": "pair", "pair": 0})
    song = games.state(conn, game)["round"]["songs"][0]["id"]
    games.answer(conn, game, 1, {"what": "both"})
    p = games.proposal(conn, game)
    assert p["verdict"] == "few" and [x["id"] for x in p["both"]] == [song]
    assert "split" in {p["kind"] for p in games.places(conn)}
    with pytest.raises(games.GameError):  # too few songs
        games.begin(conn, "split", gid(conn, "Deep House"), random.Random(1))


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    cl, _ = client
    head = {"X-Cratewise": "1"}
    tree = cl.get("/api/genres").json()["nodes"]
    techno = next(n["id"] for n in tree if n["name"] == "Techno")
    r = cl.post("/api/games", json={"kind": "split", "genre_id": techno}, headers=head)
    assert r.status_code == 400 and "not enough" in r.json()["detail"]
    sides = [{"name": "A", "songs": []}, {"name": None, "songs": []}]
    assert cl.post("/api/games/99/split", json={"sides": sides}, headers=head).status_code == 404
    assert (
        cl.post("/api/games/99/split", json={"sides": sides[:1]}, headers=head).status_code == 422
    )
