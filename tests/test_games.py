"""The genre games (D-120). Only generated data."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.core import ear, games, genre_history, genres, yardstick
from cratewise.db import transaction
from tests.test_genres import add, client, conn, gid, music  # noqa: F401 (fixtures)

Songs = dict[str, list[int]]


@pytest.fixture
def lib(conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch) -> Songs:  # noqa: F811
    """20 Deep House, 20 Techno, 4 "Deep House" that sound like Techno, 12 only "Electronic" of
    which 6 sound like each."""
    kinds = [("deep", "Deep House", 0, 20), ("techno", "Techno", 1, 20),
             ("wrong", "Deep House", 1, 4), ("bare_deep", "Electronic", 0, 6),
             ("bare_techno", "Electronic", 1, 6)]  # fmt: skip
    out: Songs = {}
    where: list[int] = []
    for key, tag, side, n in kinds:
        out[key] = [add(conn, music, tag) for _ in range(n)]
        where += [side] * n
    ids = [i for songs in out.values() for i in songs]
    with transaction(conn):
        conn.execute("UPDATE tracks SET duration_s = 300, match_key = 'song ' || id")
    rng = np.random.default_rng(2)
    v = np.eye(2, 16)[where] + 0.5 + rng.normal(0, 0.05, (len(ids), 16))
    v = (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)
    monkeypatch.setattr(games, "embeddings", lambda _c: (np.array(ids), v))
    monkeypatch.setattr(games, "_heard", lambda _c: set(ids))
    monkeypatch.setattr(ear, "_songs", lambda _c: list(ids))
    return out


def play(c: sqlite3.Connection, game: int, say: Any) -> list[dict[str, Any]]:
    asked = []
    while r := games.state(c, game)["round"]:
        asked.append(r)
        games.answer(c, game, r["place"], say(r))
    return asked


def shown(c: sqlite3.Connection, song: int) -> set[str]:
    return {
        r[0]
        for r in c.execute(
            "SELECT g.name FROM track_genres x JOIN genres g ON g.id = x.genre_id"
            " WHERE x.track_id = ? AND x.shown = 1",
            (song,),
        )
    }


def test_odd_one_out_finds_the_wrong_ones(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    game = games.begin(conn, "odd", gid(conn, "Deep House"), random.Random(1))
    wrong = set(lib["wrong"])

    def say(r: dict[str, Any]) -> dict[str, Any]:
        assert "doubt" not in r  # the page must not know
        odd = [s["id"] for s in r["songs"] if s["id"] in wrong]
        return {"what": "odd", "song": odd[0]} if odd else {"what": "all"}

    asked = play(conn, game, say)
    assert 0 < len(asked) <= games.ROUNDS["odd"]
    heard = [s["id"] for r in asked for s in r["songs"]]
    assert len(heard) == len(set(heard))
    assert wrong <= set(heard)
    items = games.proposal(conn, game)["items"]
    out = [i for i in items if i["do"] == "out" and i["heard"]]
    assert {i["song"]["id"] for i in out} == wrong
    assert all(i["genres"][0]["name"] == "Techno" for i in out)

    before = {i: shown(conn, i) for songs in lib.values() for i in songs}
    step = games.settle(
        conn,
        game,
        [{"song": i["song"]["id"], "do": "out", "genres": [i["genres"][0]["id"]]} for i in out],
    )
    assert step and all(shown(conn, i) == {"Techno"} for i in wrong)
    genre_history.undo(conn, step)
    assert {i: shown(conn, i) for songs in lib.values() for i in songs} == before


def test_a_genre_without_strangers_says_so(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    game = games.begin(conn, "odd", gid(conn, "Techno"), random.Random(1))
    play(conn, game, lambda _r: {"what": "all"})
    assert {i["do"] for i in games.proposal(conn, game)["items"]} == {"stay"}


def test_where_does_it_live(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    electronic = gid(conn, "Electronic")
    # One answer is enough to be offered the others that sound the same, ticked by nobody.
    game = games.begin(conn, "home", electronic, random.Random(1))
    first = games.state(conn, game)["round"]
    song = first["songs"][0]["id"]
    kind = "Deep House" if song in lib["bare_deep"] else "Techno"
    names = {h["name"]: h for h in first["homes"]}
    assert {"Deep House", "Techno"} <= set(names)
    assert all(h["song"]["id"] != song for h in first["homes"])
    games.answer(conn, game, first["place"], {"what": "home", "genres": [names[kind]["id"]]})
    items = games.proposal(conn, game)["items"]
    assert [i["song"]["id"] for i in items if i["heard"]] == [song]
    rest = {i["song"]["id"] for i in items if not i["heard"]}
    twins = lib["bare_deep"] if song in lib["bare_deep"] else lib["bare_techno"]
    assert rest and rest <= set(twins) - {song}
    assert shown(conn, song) == {"Electronic"}  # nothing changes before the decision
    games.settle(conn, game, [{"song": song, "do": "live", "genres": [names[kind]["id"]]}])
    assert shown(conn, song) == {kind}
    with pytest.raises(games.GameError, match="already decided"):
        games.answer(conn, game, first["place"], {"what": "none"})


def test_both_and_borderline(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    game = games.begin(conn, "home", gid(conn, "Electronic"), random.Random(1))
    r = games.state(conn, game)["round"]
    two = [gid(conn, "Deep House"), gid(conn, "Techno")]
    games.answer(conn, game, r["place"], {"what": "home", "genres": two, "fit": "borderline"})
    [item] = games.proposal(conn, game)["items"]  # unsure: nothing is concluded for other songs
    assert item["do"] == "borderline" and len(item["genres"]) == 2
    song = item["song"]["id"]
    games.settle(conn, game, [{"song": song, "do": "borderline", "genres": two}])
    assert shown(conn, song) == {"Deep House", "Techno"}
    fits = {
        f[0]
        for f in conn.execute(
            "SELECT fit FROM track_genres WHERE track_id = ? AND source = 'user'", (song,)
        )
    }
    assert fits == {"borderline"}


def test_between_two_genres(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    game = games.begin(conn, "home", gid(conn, "Electronic"), random.Random(1))
    r = games.state(conn, game)["round"]
    deep, techno = gid(conn, "Deep House"), gid(conn, "Techno")
    for bad in ({"genres": [deep], "share": 0.4}, {"genres": [deep, techno], "share": 1}):
        with pytest.raises(games.GameError, match="two genres"):
            games.answer(conn, game, r["place"], {"what": "home", **bad})
    said = {"what": "home", "genres": [deep, techno], "share": 0.27}
    games.answer(conn, game, r["place"], said)
    item = games.proposal(conn, game)["items"][0]
    assert [g["id"] for g in item["genres"]] == [techno, deep] and item["share"] == 0.73
    song = item["song"]["id"]
    step = games.settle(
        conn, game, [{"song": song, "do": "live", "genres": [techno, deep], "share": 0.73}]
    )
    names = "SELECT genre_names FROM tracks WHERE id = ?"
    # The one it is more of comes first, though the other is first in the alphabet.
    assert conn.execute(names, (song,)).fetchone()[0] == "Techno, Deep House"
    seen = genres.track_genres(conn, song)["genres"]
    assert [(g["name"], g["share"]) for g in seen] == [("Techno", 0.73), ("Deep House", 0.27)]
    genre_history.undo(conn, step)
    assert shown(conn, song) == {"Electronic"}


def test_a_no_is_never_offered_again(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    for i in lib["bare_techno"]:
        genres.set_track_genre(conn, [i], gid(conn, "Techno"), "rejected")
    s = games._sounds(conn)
    votes = s.homes(lib["bare_techno"])
    assert votes[:, s.real.index(gid(conn, "Techno"))].max() == 0


def test_the_yardstick_stays_out(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    measured = lib["wrong"][0]
    with transaction(conn):
        conn.execute(
            "INSERT INTO yardstick (song_id, place, why) VALUES (?, 0, 'random')",
            (yardstick._keep(conn, measured),),
        )
    for seed in range(5):
        game = games.begin(conn, "odd", gid(conn, "Deep House"), random.Random(seed))
        asked = play(conn, game, lambda r: {"what": "odd", "song": r["songs"][0]["id"]})
        assert measured not in {s["id"] for r in asked for s in r["songs"]}
        items = games.proposal(conn, game)["items"]
        assert measured not in {i["song"]["id"] for i in items}


def test_leaving_early_and_taking_back(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    game = games.begin(conn, "odd", gid(conn, "Deep House"), random.Random(1))
    with pytest.raises(games.GameError):
        games.take_back(conn, game)
    first = games.state(conn, game)["round"]
    games.answer(conn, game, first["place"], {"what": "unsure"})
    assert games.proposal(conn, game) == {"items": [], "answers": 1}
    games.take_back(conn, game)
    assert games.state(conn, game)["round"] == first
    for bad in ({"what": "odd", "song": lib["techno"][0]}, {"what": "none"}):
        with pytest.raises(games.GameError):
            games.answer(conn, game, first["place"], bad)
    assert games.settle(conn, game, []) == 0


def test_places_and_too_little(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    places = {(p["kind"], p["name"]): p for p in games.places(conn)}
    assert places["home", "Electronic"] == {
        "kind": "home", "genre_id": gid(conn, "Electronic"), "name": "Electronic", "songs": 12,
        "covers": [],
    }  # fmt: skip
    assert places["odd", "Deep House"]["songs"] == places["check", "Deep House"]["songs"] == 24
    assert ("odd", "Electronic") not in places and ("home", "Deep House") not in places
    for kind, name in (("odd", "Electronic"), ("odd", "Ambient"), ("home", "Ambient")):
        with pytest.raises(games.GameError):
            games.begin(conn, kind, gid(conn, name))  # type: ignore[arg-type]


def test_the_one_game_that_helps_most(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    def best() -> tuple[str, str, int]:
        p = games.helps_most(conn)
        assert p is not None
        return p["kind"], p["name"], p["songs"]

    electronic, deep = gid(conn, "Electronic"), gid(conn, "Deep House")
    # 12 songs only say "Electronic"; 4 in Deep House sound like Techno.
    assert best() == ("home", "Electronic", 12)
    # Only begun: that is no answer yet.
    game = games.begin(conn, "home", electronic, random.Random(1))
    assert best() == ("home", "Electronic", 12)
    # Played twice lately (12 / 4 = 3): now the 4 come first, in the genre itself, not in House.
    for n in range(2):
        game = games.begin(conn, "home", electronic, random.Random(n))
        r = games.state(conn, game)["round"]
        games.answer(conn, game, r["place"], {"what": "unsure"})
    assert best() == ("odd", "Deep House", 4)
    # Weeks later it counts in full again.
    conn.execute("UPDATE games SET created_at = '2020-01-01T00:00:00Z'")
    assert best() == ("home", "Electronic", 12)
    # What is sorted out is no longer a reason to play.
    genres.set_track_genre(conn, lib["bare_deep"], deep, "accepted")
    genres.set_track_genre(conn, lib["bare_techno"], gid(conn, "Techno"), "accepted")
    assert best() == ("odd", "Deep House", 4)
    genres.set_track_genre(conn, lib["wrong"], deep, "accepted")  # "they do belong here"
    assert games.helps_most(conn) is None


def test_no_song_no_suggestion(client: tuple[TestClient, int]) -> None:  # noqa: F811
    api, _ = client
    assert api.get("/api/games/next").json() == {"next": None}


def test_only_what_can_start_is_offered(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    """The yardstick keeps its songs for itself: without the techno ones there is no opponent."""
    offered = [(p["kind"], p["genre_id"]) for p in games.places(conn)]
    assert ("check", gid(conn, "Deep House")) in offered
    for kind, genre in offered:
        games.begin(conn, kind, genre)
    for n, i in enumerate(lib["techno"]):
        conn.execute("INSERT INTO yardstick (song_id, place, why) VALUES (?, ?, 'random')",
                     (yardstick._keep(conn, i), n))  # fmt: skip
    offered = [(p["kind"], p["genre_id"]) for p in games.places(conn)]
    assert ("odd", gid(conn, "Deep House")) in offered
    assert not any(kind == "check" for kind, _ in offered)
    for kind, genre in offered:
        games.begin(conn, kind, genre)


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    api, _ = client
    r = api.get("/api/games")
    assert r.status_code == 200 and "places" in r.json()
    r = api.post("/api/games", json={"kind": "home"}, headers={"X-Cratewise": "1"})
    assert r.status_code == 400 and "analyzed" in r.json()["detail"]
    assert api.get("/api/games/99").status_code == 404


def test_can_you_tell_them_apart(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    deep, techno = gid(conn, "Deep House"), gid(conn, "Techno")
    of = {i: g for k, g in (("deep", deep), ("wrong", deep), ("techno", techno)) for i in lib[k]}
    game = games.begin(conn, "check", deep, random.Random(1))

    def ear_of_gold(r: dict[str, Any]) -> dict[str, Any]:
        assert "from" not in r and {p["id"] for p in r["pair"]} == {deep, techno}
        song = r["songs"][0]
        assert song["title"].startswith("Song ") and not song["artist"]
        return {"what": "home", "genres": [of[song["id"]]]}

    asked = play(conn, game, ear_of_gold)
    assert len(asked) == 10
    found = games.proposal(conn, game)
    assert (found["verdict"], found["right"]) == ("clear", 10)
    assert {i["do"] for i in found["items"]} == {"stay"}

    # Everything the wrong way round: no border, and the songs would move.
    game = games.begin(conn, "check", deep, random.Random(2))
    play(conn, game, lambda r: {
        "what": "home", "genres": [techno if of[r["songs"][0]["id"]] == deep else deep]
    })  # fmt: skip
    found = games.proposal(conn, game)
    assert (found["verdict"], found["right"]) == ("same", 0)
    before = {i: shown(conn, i) for i in of}
    song = next(i["song"]["id"] for i in found["items"] if i["from"] == deep)
    step = games.settle(conn, game, [{"song": song, "do": "live"}])
    assert shown(conn, song) == {"Techno"}
    assert all(shown(conn, i) == before[i] for i in of if i != song)
    genre_history.undo(conn, step)
    assert {i: shown(conn, i) for i in of} == before


def test_check_says_little_after_few_answers(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    game = games.begin(conn, "check", gid(conn, "Deep House"), random.Random(1))
    r = games.state(conn, game)["round"]
    with pytest.raises(games.GameError):
        games.answer(conn, game, 0, {"what": "home", "genres": [gid(conn, "House")]})
    games.answer(conn, game, r["place"], {"what": "none"})
    found = games.proposal(conn, game)
    assert found["verdict"] == "few" and found["items"][0]["do"] == "out"
    with pytest.raises(games.GameError):
        games.begin(conn, "check", gid(conn, "Electronic"))


def test_a_yes_keeps_the_finer_genre(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    """A Deep House song recognised as House stays Deep House, now as the user's own word."""
    house, techno = gid(conn, "House"), gid(conn, "Techno")
    game = games.begin(conn, "check", house, random.Random(1))
    here = set(lib["deep"] + lib["wrong"])
    play(conn, game, lambda r: {
        "what": "home", "genres": [house if r["songs"][0]["id"] in here else techno]
    })  # fmt: skip
    songs = [i["song"]["id"] for i in games.proposal(conn, game)["items"] if i["from"] == house]
    assert games.settle(conn, game, [{"song": i, "do": "stay"} for i in songs])
    assert all(shown(conn, i) == {"Deep House"} for i in songs)


def test_older_games_survive_the_new_tables(tmp_path: Path) -> None:
    from cratewise.db.connection import connect
    from cratewise.db.migrate import builtin_migrations, migrate

    c = connect(tmp_path / "old.sqlite3")
    every = builtin_migrations()
    migrate(c, [m for m in every if m.version <= 45])
    c.execute("INSERT INTO games (id, kind, created_at) VALUES (7, 'home', 'then')")
    c.execute("INSERT INTO game_rounds (game_id, place, asked, said) VALUES (7, 0, '{}', '{}')")
    migrate(c, every)
    assert [tuple(r) for r in c.execute("SELECT game_id, place, said FROM game_rounds")] == [
        (7, 0, "{}")
    ]
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    c.execute("DELETE FROM games")
    assert not c.execute("SELECT 1 FROM game_rounds").fetchall()
    c.close()


def test_something_is_off_with_one_song(conn: sqlite3.Connection, lib: Songs) -> None:  # noqa: F811
    deep, techno = gid(conn, "Deep House"), gid(conn, "Techno")
    song = lib["wrong"][0]
    with pytest.raises(games.GameError, match="Too few genres"):  # only Techno would be left
        games.begin(conn, "home", deep, random.Random(1), song=song)
    # Without a wrong genre both may be home.
    game = games.begin(conn, "home", None, random.Random(1), song=song)
    s = games.state(conn, game)
    assert s["single"] and s["total"] == 1
    assert [x["id"] for x in s["round"]["songs"]] == [song]
    assert {h["id"] for h in s["round"]["homes"]} == {deep, techno}
    with pytest.raises(games.GameError, match="single song"):
        games.begin(conn, "odd", deep, random.Random(1), song=song)
    with pytest.raises(games.GameError, match="Choose its genre by hand"):
        games.begin(conn, "home", None, random.Random(1), song=999_999)
    # Nothing but Deep House around it: the other genre is still offered, unless it was refused.
    sounds = games._sounds(conn)
    at = next(n for n, g in enumerate(sounds.real) if g == techno)
    calm = lib["deep"][0]
    assert sounds.homes([calm])[0][at] == 0 < games._farther(sounds, calm)[at]
    genres.set_track_genre(conn, [calm], techno, "rejected")
    assert games._farther(games._sounds(conn), calm)[at] == 0


def test_the_wrong_genre_goes(
    conn: sqlite3.Connection,  # noqa: F811
    lib: Songs,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deep, techno, house = (gid(conn, n) for n in ("Deep House", "Techno", "House"))
    song, none = lib["wrong"][:2]
    monkeypatch.setattr(
        games, "_choices", lambda *_: [(techno, lib["techno"][0]), (house, lib["deep"][0])]
    )

    def decide(track: int, said: dict[str, Any]) -> int:
        game = games.begin(conn, "home", deep, random.Random(1), song=track)
        games.answer(conn, game, 0, said)
        items = [i for i in games.proposal(conn, game)["items"] if i["heard"]]
        assert [i["song"]["id"] for i in items] == [track]
        assert shown(conn, track) == {"Deep House"}  # nothing changes before the decision
        to = [g["id"] for g in items[0]["genres"]]
        return games.settle(conn, game, [{"song": track, "do": items[0]["do"], "genres": to}])

    step = decide(song, {"what": "home", "genres": [techno]})
    assert shown(conn, song) == {"Techno"}
    decide(none, {"what": "none"})
    assert "Deep House" not in shown(conn, none)
    genre_history.undo(conn, step)
    assert shown(conn, song) == {"Deep House"}
