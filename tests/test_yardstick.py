"""The yardstick: drawn once, asked in order, never learned from (D-115)."""

from __future__ import annotations

import json
import random
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import answers, genre_hints, genres, yardstick
from cratewise.core.library import add_root, remove_root
from tests.test_answers import gid, library, song


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = library(tmp_path / "a")
    for n in range(1, 61):
        song(c, tmp_path / "a", n)
    return c


def draw(conn: sqlite3.Connection, seed: int = 1) -> list[sqlite3.Row]:
    yardstick.begin(conn, random.Random(seed))
    return conn.execute(
        "SELECT y.*, k.track_id FROM yardstick y JOIN kept_songs k ON k.id = y.song_id"
        " ORDER BY place"
    ).fetchall()


def test_every_song_once_and_a_few_again_later(conn: sqlite3.Connection) -> None:
    rows = draw(conn)
    first = {r["song_id"]: r["place"] for r in rows if r["why"] != "again"}
    again = [r for r in rows if r["why"] == "again"]
    assert len(first) == 30 and len(again) == 3  # half of 60 songs: 30 is the least that measures
    assert sum(r["why"] == "random" for r in rows) == 21
    assert all(r["place"] - first[r["song_id"]] >= 10 for r in again)
    with pytest.raises(yardstick.YardstickError, match="already"):
        yardstick.begin(conn)


def test_a_small_library_keeps_most_songs_out_of_it() -> None:
    got = yardstick._draw([(i, (1,)) for i in range(150)], random.Random(3))
    assert len({t for t, _ in got}) == 50


def test_large_library_draws_200_and_brings_up_rare_genres() -> None:
    rng = random.Random(3)
    songs: list[tuple[int, tuple[int, ...]]] = [(i, (1,)) for i in range(3000)]
    songs += [(3000 + i, (2 + i % 9,)) for i in range(45)]
    got = yardstick._draw(songs, rng)
    of = dict(songs)
    first = [(t, why) for t, why in got if why != "again"]
    assert len(first) == 200 == len({t for t, _ in first}) and len(got) == 220
    assert sum(why == "random" for _, why in first) == 140
    rare = [of[t][0] for t, _ in first]
    assert all(rare.count(g) >= 4 for g in range(2, 11))


def test_copies_and_answered_songs_are_not_drawn(conn: sqlite3.Connection, tmp_path: Path) -> None:
    copy = song(conn, tmp_path / "a", 1, "copy.flac")
    genres.set_track_genre(conn, [5], gid(conn, "House"), "accepted")
    drawn = {r["track_id"] for r in draw(conn)}
    assert copy not in drawn and 1 in drawn and 5 not in drawn


def test_too_few_songs(tmp_path: Path) -> None:
    with pytest.raises(yardstick.YardstickError, match="at least"):
        yardstick.begin(library(tmp_path / "a"))


def test_answers_undo_and_result(conn: sqlite3.Connection) -> None:
    draw(conn)
    q = yardstick.ask(conn)
    assert q["done"] == 0 and q["last"] is None
    assert not {"genre", "genre_names", "genres"} & set(q["song"])  # it would answer
    entry = q["song"]["entry"]
    with pytest.raises(yardstick.YardstickError):
        yardstick.answer(conn, entry, "clear", " ")
    yardstick.answer(conn, entry, "clear", "deep  HOUSE", "Deep House")
    r = conn.execute("SELECT * FROM yardstick WHERE id = ?", (entry,)).fetchone()
    assert (r["genre"], r["second"], r["genre_id"]) == ("Deep House", None, gid(conn, "Deep House"))
    q = yardstick.ask(conn)
    assert q["done"] == 1 and q["last"] == entry and q["song"]["entry"] != entry
    yardstick.take_back(conn, entry)
    assert yardstick.ask(conn)["song"]["entry"] == entry
    while (q := yardstick.ask(conn))["song"]:
        odd = q["song"]["id"] % 2
        yardstick.answer(conn, q["song"]["entry"], "clear" if odd else "borderline", "Foggy stuff")
    assert q["result"]["again"] == {"same": 3, "near": 0, "of": 3}
    assert q["result"]["genres"] == [{"name": "Foggy stuff", "songs": 30}]
    # Not one of them became a genre of the song.
    assert not conn.execute("SELECT 1 FROM track_genres WHERE source = 'user'").fetchone()


def test_nothing_learns_from_them(conn: sqlite3.Connection, tmp_path: Path) -> None:
    """Four songs of a label are Techno, so a fifth is asked about. With the four in the
    yardstick there is nobody left who could say so."""
    techno = gid(conn, "Techno")
    ids = [r[0] for r in conn.execute("SELECT id FROM tracks ORDER BY id")]
    conn.execute("UPDATE tracks SET label = 'Fog', tag_label = 'Fog' WHERE id <= 5")
    genres.set_track_genre(conn, ids[:4], techno, "accepted")
    genres.recompute(conn)
    asks = "SELECT track_id FROM track_genres WHERE source = 'library'"
    genre_hints.suggest(conn)
    assert [r[0] for r in conn.execute(asks)] == [5]
    for t in ids[:4]:
        conn.execute(
            "INSERT INTO yardstick (song_id, place, why) VALUES (?, 0, 'random')",
            (yardstick._keep(conn, t),),
        )
    conn.commit()
    genre_hints.suggest(conn)
    assert not conn.execute(asks).fetchall()


def test_copies_and_the_same_release_are_hidden_too(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    folder = tmp_path / "a"
    one = song(conn, folder, 70, album="Night EP", artist="Xaver Foss")
    copy = song(conn, folder, 70, "c.flac", album="Best of", artist="Xaver Foss")
    beside = song(conn, folder, 71, album="Night EP", artist="Xaver Foss")
    other = song(conn, folder, 72, album="Night EP", artist="Yolanda Fir")
    conn.execute(
        "INSERT INTO yardstick (song_id, place, why) VALUES (?, 0, 'random')",
        (yardstick._keep(conn, one),),
    )
    assert yardstick.hidden(conn) == {one, copy, beside}
    assert other not in yardstick.hidden(conn)


def test_it_goes_along_to_another_library(conn: sqlite3.Connection, tmp_path: Path) -> None:
    draw(conn)
    for word in ("Techno", "Foggy stuff", None):
        entry = yardstick.ask(conn)["song"]["entry"]
        yardstick.answer(conn, entry, "clear" if word else "unknown", word)
    said = (
        "SELECT t.title, y.why, y.sure, y.genre, y.said_at FROM yardstick y JOIN kept_songs k"
        " ON k.id = y.song_id JOIN tracks t ON t.id = k.track_id WHERE said_at IS NOT NULL"
        " ORDER BY place"
    )
    before = [tuple(r) for r in conn.execute(said)]
    assert len(before) == 3
    file = answers.export(conn)
    assert len(file["songs"]) == 3
    # Forgotten and added again.
    remove_root(conn, 1)
    assert yardstick.ask(conn)["song"] is None
    add_root(conn, tmp_path / "a" / "Music")
    for n in range(1, 61):
        song(conn, tmp_path / "a", n, f"new/{n}.mp3")
    answers.bring_back(conn)
    assert [tuple(r) for r in conn.execute(said)] == before
    # Another library.
    new = library(tmp_path / "bcd")
    for n in range(1, 61):
        song(new, tmp_path / "bcd", n)
    raw = json.dumps(file).encode()
    answers.load(new, raw)
    answers.load(new, raw)
    assert [tuple(r) for r in new.execute(said)] == before


def test_api(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    app = create_app(paths=paths)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as c:
        assert c.get("/api/yardstick").json()["total"] == 0
        assert c.post("/api/yardstick/begin").status_code == 400
        assert c.put("/api/yardstick/1", json={"sure": "maybe"}).status_code == 422
        assert c.put("/api/yardstick/1", json={"sure": "unknown"}).status_code == 404
        assert c.delete("/api/yardstick/1").status_code == 404


def test_starting_twice_goes_on_with_the_same_songs(conn: sqlite3.Connection) -> None:
    """Two windows: the second one must not draw again, and not get stuck either."""
    from cratewise.api.routes.yardstick import begin

    first = begin(conn)
    drawn = [tuple(r) for r in conn.execute("SELECT * FROM yardstick ORDER BY id")]
    second = begin(conn)
    assert second["song"]["id"] == first["song"]["id"] and second["total"] == first["total"]
    assert [tuple(r) for r in conn.execute("SELECT * FROM yardstick ORDER BY id")] == drawn
