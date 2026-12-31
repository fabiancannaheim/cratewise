"""Wander: doubtful songs, one after another (D-141). Only generated data."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from cratewise.core import games, genre_history, genre_wander, genres
from tests.test_genre_split import two  # noqa: F401 (fixture)
from tests.test_genres import client, conn, gid, music  # noqa: F401 (fixtures)


@pytest.fixture
def strays(conn: sqlite3.Connection, two: dict[int, int]) -> set[int]:  # noqa: F811
    """One half of the songs becomes House, except three that stay behind in Techno."""
    half = [i for i, side in two.items() if side == two[next(iter(two))]]
    left = set(half[:3])
    conn.executemany(
        "UPDATE track_genres SET genre_id = ? WHERE track_id = ?",
        [(gid(conn, "House"), i) for i in half[3:]],
    )
    conn.commit()
    return left


def test_the_strays_come_first(conn: sqlite3.Connection, strays: set[int]) -> None:  # noqa: F811
    d = genre_wander.doubtful(conn, games._sounds(conn), None)
    assert {i for _, i, _ in d[:3]} == strays
    assert d[2][0] > 0 > d[3][0]


def test_from_feeling_to_undo(conn: sqlite3.Connection, strays: set[int]) -> None:  # noqa: F811
    techno = gid(conn, "Techno")
    game = games.begin(conn, "wander", techno)
    heard: list[int] = []
    while r := games.state(conn, game)["round"]:
        assert r["in"] == {"id": techno, "name": "Techno"}
        song = r["songs"][0]["id"]
        heard.append(song)
        what = "off" if song in strays else "fits"
        games.answer(conn, game, r["place"], {"what": what})
    assert strays <= set(heard) and len(heard) == genre_wander.ROUNDS
    p = games.proposal(conn, game)
    assert {x["song"]["id"] for x in p["off"]} == strays
    assert all(x["close"][0]["name"] == "House" for x in p["off"])
    assert p["often"] == [{"id": techno, "name": "Techno", "songs": 3}]
    fits = [x["song"]["id"] for x in p["fits"]]
    assert all(x["moved"] is None for x in p["off"])

    # One of them is sorted out elsewhere: it goes to the end and says where it is.
    solved = p["off"][0]["song"]["id"]
    house = gid(conn, "House")
    genres.set_track_genre(conn, [solved], techno, "rejected")
    genres.set_track_genre(conn, [solved], house, "accepted")
    conn.commit()
    p = games.proposal(conn, game)
    assert [x["moved"] for x in p["off"]] == [None, None, ["House"]]
    assert p["off"][2]["song"]["id"] == solved and p["often"][0]["songs"] == 2

    # A song that was "off" is never confirmed, even if asked for.
    step = games.settle_wander(conn, game, [*fits, *strays])
    sql = "SELECT track_id FROM track_genres WHERE source = 'user' AND status = 'accepted'"
    assert {r[0] for r in conn.execute(sql)} == {*fits, solved}
    asked = {i for _, i, _ in genre_wander.doubtful(conn, games._sounds(conn), None)}
    assert not asked & set(fits), "what the user confirmed is no longer doubtful"
    genre_history.undo(conn, step)
    assert {r[0] for r in conn.execute(sql)} == {solved}


def test_only_its_own_answers(conn: sqlite3.Connection, strays: set[int]) -> None:  # noqa: F811
    game = games.begin(conn, "wander", None)
    assert games.state(conn, game)["name"] == "The whole library"
    with pytest.raises(games.GameError, match="fit the question"):
        games.answer(conn, game, 0, {"what": "all"})
    games.answer(conn, game, 0, {"what": "unsure"})
    games.take_back(conn, game)
    assert games.state(conn, game)["done"] == 0
    assert games.settle_wander(conn, game, []) == 0
    with pytest.raises(games.GameError, match="already decided"):
        games.settle_wander(conn, game, [])


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    web, _ = client
    head = {"X-Cratewise": "1"}
    r = web.post("/api/games", json={"kind": "wander"}, headers=head)
    assert r.status_code == 400 and "no doubtful songs" in r.json()["detail"]
    assert web.post("/api/games/99/keep", json={"songs": []}, headers=head).status_code == 404


def test_a_big_library_is_looked_at_in_part(
    conn: sqlite3.Connection,  # noqa: F811
    strays: set[int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = games._sounds(conn)
    whole, part = genre_wander.look(conn, s, None)
    assert part == 1
    # In small portions it says the same.
    monkeypatch.setattr(games, "AT_ONCE", 5)
    assert [i for _, i, _ in genre_wander.look(conn, s, None)[0]] == [i for _, i, _ in whole]
    # Every so many-th song only, and it says which share that is.
    monkeypatch.setattr(genre_wander, "MOST", 10)
    some, part = genre_wander.look(conn, s, None)
    assert 0 < len(some) <= 10 and 0 < part < 1
