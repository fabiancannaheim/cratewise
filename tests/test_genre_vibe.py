"""Collect the vibe: from one song to others with the same feeling (D-140). Only generated data."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from cratewise.core import games, genre_history, genre_vibe, genres
from tests.test_genre_split import two  # noqa: F401 (fixture)
from tests.test_genres import client, conn, gid, music  # noqa: F401 (fixtures)


def test_the_answers_steer_what_comes_next(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],  # noqa: F811
) -> None:
    seed = next(iter(two))
    game = games.begin(conn, "vibe", None, song=seed)
    seen: list[int] = [seed]
    while r := games.state(conn, game)["round"]:
        ids = [x["id"] for x in r["songs"]]
        assert len(ids) == genre_vibe.EACH and not set(ids) & set(seen)
        seen += ids
        took = [i for i in ids if two[i] == two[seed]]
        games.answer(conn, game, r["place"], {"what": "some", "songs": took})
    assert len(seen) == genre_vibe.ROUNDS * genre_vibe.EACH + 1
    p = games.proposal(conn, game)
    assert p["songs"][0]["id"] == seed and p["offered"] == genre_vibe.ROUNDS * genre_vibe.EACH
    assert {two[x["id"]] for x in p["songs"]} == {two[seed]}
    assert p["taken"] >= p["offered"] * 0.8
    assert not {x["id"] for x in p["more"]} & set(seen)
    assert p["live"] == [{"id": gid(conn, "Techno"), "name": "Techno", "songs": p["taken"] + 1}]

    songs = [x["id"] for x in p["songs"]]
    step = games.settle_vibe(conn, game, "Night Bus", gid(conn, "Techno"), songs)
    new = gid(conn, "Night Bus")
    assert genres.load_tree(conn).is_ancestor(gid(conn, "Techno"), new)
    sql = "SELECT track_id FROM track_genres WHERE genre_id = ? AND shown = 1"
    assert {r[0] for r in conn.execute(sql, (new,))} == set(songs)
    genre_history.undo(conn, step)
    assert not conn.execute("SELECT 1 FROM genres WHERE name = 'Night Bus'").fetchone()


def test_taking_back_changes_the_next_six(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],  # noqa: F811
) -> None:
    seed = next(iter(two))
    game = games.begin(conn, "vibe", None, song=seed)
    first = [x["id"] for x in games.state(conn, game)["round"]["songs"]]
    with pytest.raises(games.GameError, match="part of the round"):
        games.answer(conn, game, 0, {"what": "some", "songs": [seed]})
    games.answer(conn, game, 0, {"what": "some", "songs": first})
    liked = [x["id"] for x in games.state(conn, game)["round"]["songs"]]
    games.take_back(conn, game)
    assert [x["id"] for x in games.state(conn, game)["round"]["songs"]] == first
    games.answer(conn, game, 0, {"what": "some", "songs": []})
    assert [x["id"] for x in games.state(conn, game)["round"]["songs"]] != liked
    p = games.proposal(conn, game)
    assert (p["taken"], p["offered"], p["more"]) == (0, 6, [])  # one song is no feeling yet


def test_the_same_recording_is_not_offered_again(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids, v = vars(games)["embeddings"](conn)
    v = v.copy()
    v[2] = v[0]  # another file of the first song, with another title
    monkeypatch.setattr(games, "embeddings", lambda _c: (ids, v))
    game = games.begin(conn, "vibe", None, song=int(ids[0]))
    six = [x["id"] for x in games.state(conn, game)["round"]["songs"]]
    assert int(ids[2]) not in six and len(six) == genre_vibe.EACH


def test_an_existing_genre_takes_them_and_no_name_changes_nothing(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],  # noqa: F811
) -> None:
    seed = next(iter(two))
    game = games.begin(conn, "vibe", None, song=seed)
    assert games.settle_vibe(conn, game, "deep house", None, [seed]) > 0
    found = conn.execute(
        "SELECT genre_id FROM track_genres WHERE track_id = ? AND source = 'user'", (seed,)
    ).fetchall()
    assert [r[0] for r in found] == [gid(conn, "Deep House")]
    other = games.begin(conn, "vibe", None, song=seed)
    assert games.settle_vibe(conn, other, None, None, [seed]) == 0
    with pytest.raises(games.GameError, match="already decided"):
        games.settle_vibe(conn, other, "X", None, [seed])


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    cl, tid = client
    head = {"X-Cratewise": "1"}
    r = cl.post("/api/games", json={"kind": "vibe"}, headers=head)
    assert r.status_code == 400 and "Choose a song" in r.json()["detail"]
    r = cl.post("/api/games", json={"kind": "vibe", "song_id": tid}, headers=head)
    assert r.status_code == 400 and "not analyzed" in r.json()["detail"]
    assert cl.post("/api/games/9/collect", json={"songs": []}, headers=head).status_code == 404
