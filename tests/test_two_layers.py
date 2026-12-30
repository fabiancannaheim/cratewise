"""What the world calls a song, beside what the user calls it (D-128). Only generated data."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from cratewise.core import genres, review
from cratewise.db import transaction
from tests.test_genres import add, client, conn, gid, ids, music, shown  # noqa: F401 (fixtures)


def world(c: sqlite3.Connection, song: int) -> set[str]:
    return {
        r[0]
        for r in c.execute(
            "SELECT g.name FROM track_genres x JOIN genres g ON g.id = x.genre_id"
            " WHERE x.track_id = ? AND x.public = 1",
            (song,),
        )
    }


def texts(c: sqlite3.Connection, song: int) -> tuple[str | None, int, str | None]:
    return tuple(
        c.execute(
            "SELECT genre_names, genre_own, genre_public FROM tracks WHERE id = ?", (song,)
        ).fetchone()
    )


def discogs(c: sqlite3.Connection, song: int, *styles: str) -> None:
    with transaction(c):
        c.execute(
            "INSERT OR REPLACE INTO discogs_matches VALUES (?, 1, '20260101', ?, 'x')",
            (song, json.dumps({"styles": styles})),
        )
        genres.recompute(c, [song])


def test_my_word_goes_first_and_the_public_one_stays(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    song = add(conn, music, "Deep House")
    assert texts(conn, song) == ("Deep House", 0, "Deep House")
    techno = gid(conn, "Techno")
    genres.set_track_genre(conn, [song], techno, "accepted")
    assert shown(conn, song) == {"Techno"} and world(conn, song) == {"Deep House"}
    assert texts(conn, song) == ("Techno", 1, "Deep House")
    # A no takes nothing away from what the world says either, but it is never shown again.
    genres.set_track_genre(conn, [song], techno, None)
    genres.set_track_genre(conn, [song], gid(conn, "Deep House"), "rejected")
    assert texts(conn, song) == (None, 0, "Deep House")
    # The same word from both: mine, and still the world's.
    genres.set_track_genre(conn, [song], gid(conn, "Deep House"), "accepted")
    assert texts(conn, song) == ("Deep House", 1, "Deep House")


def test_discogs_stays_public_after_an_answer(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    song = add(conn, music, "House")
    discogs(conn, song, "Deep House")
    assert texts(conn, song) == ("Deep House", 0, "Deep House")
    genres.set_track_genre(conn, [song], gid(conn, "Techno"), "accepted")
    assert texts(conn, song) == ("Techno", 1, "Deep House")
    said = genres.track_genres(conn, song)["public"]
    assert [(p["source"], p["raw"], p["genres"][0]["name"]) for p in said] == [
        ("tag", "House", "House"),
        ("discogs", "Deep House", "Deep House"),
    ]


def test_a_finer_tag_still_shows_but_not_between_two(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    song = add(conn, music, "Deep House")
    genres.set_track_genre(conn, [song], gid(conn, "House"), "accepted")
    assert texts(conn, song) == ("Deep House", 0, "Deep House")  # finer, and borrowed
    genres.set_between(conn, [song], gid(conn, "House"), gid(conn, "Techno"), 0.7)
    assert texts(conn, song) == ("House, Techno", 1, "Deep House")


def test_both_on_review_makes_the_borrowed_one_mine(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    song = add(conn, music, "Techno")
    discogs(conn, song, "Deep House")  # another branch: a question (D-118)
    number = review.answer_genre(conn, gid(conn, "Deep House"), [song], [])
    assert number is not None
    assert shown(conn, song) == {"Techno", "Deep House"} and texts(conn, song)[1] == 1
    review.undo(conn, number)
    assert texts(conn, song) == ("Techno", 0, "Techno")


def test_the_two_maps(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    song, other = add(conn, music, "Deep House"), add(conn, music, "Deep House")
    genres.set_track_genre(conn, [song], gid(conn, "Techno"), "accepted")

    def counts(layer: genres.Layer) -> dict[str, tuple[int, int]]:
        nodes = genres.tree_payload(conn, layer)["nodes"]
        return {n["name"]: (n["tracks"], n["own"]) for n in nodes if n["tracks"]}

    mine, theirs = counts("shown"), counts("public")
    assert mine["Techno"] == (1, 1) and mine["Deep House"] == (1, 0)
    assert "Techno" not in theirs and theirs["Deep House"] == (2, 0)
    stars = {r[0]: (r[1], r[10]) for r in genres.universe(conn)["tracks"]}
    assert stars == {song: (gid(conn, "Techno"), True), other: (gid(conn, "Deep House"), False)}
    assert {r[1] for r in genres.universe(conn, layer="public")["tracks"]} == {
        gid(conn, "Deep House")
    }


def test_once_after_the_update(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    song = add(conn, music, "Deep House")
    genres.set_track_genre(conn, [song], gid(conn, "Techno"), "accepted")
    was = texts(conn, song)
    with transaction(conn):
        conn.execute("UPDATE tracks SET genre_own = NULL, genre_public = NULL")
        conn.execute("DELETE FROM track_genres WHERE source = 'tag'")
        conn.execute("UPDATE track_genres SET public = 0")
    genres.ensure_layers(conn)
    assert texts(conn, song) == was and world(conn, song) == {"Deep House"}


def test_what_mine_and_the_world_make_of_it(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    deep, techno = gid(conn, "Deep House"), gid(conn, "Techno")
    a, b, c, d = (add(conn, music, t) for t in ("Deep House", "House", "Techno", "Deep House"))
    add(conn, music, "Deep House")  # nothing said: not compared
    e = add(conn, music, None)  # the world says nothing
    genres.set_track_genre(conn, [a, b, c, d, e], deep, "accepted")
    genres.set_track_genre(conn, [d], techno, "accepted")
    genres.set_track_genre(conn, [d], deep, None)
    r = genres.compare_layers(conn)
    assert (r["same"], r["close"], r["different"], r["only_mine"]) == (1, 1, 2, 1)
    flows = {(f["mine"]["name"], f["world"]["name"]): (f["songs"], f["kind"]) for f in r["flows"]}
    assert flows == {
        ("Deep House", "Deep House"): (1, "same"),
        ("Deep House", "House"): (1, "close"),
        ("Deep House", "Techno"): (1, "different"),
        ("Techno", "Deep House"): (1, "different"),
    }
    assert genres.compare_songs(conn, deep, techno) == [c]
    # The world's side can be counted and measured too.
    assert genres.genre_stats(conn, techno, layer="public")["tracks"] == 1
    assert genres.genre_stats(conn, deep, layer="public")["tracks"] == 3


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    web, _ = client
    for url in ("/api/genres?layer=public", "/api/genre-universe?layer=public"):
        assert web.get(url).status_code == 200
    assert web.get("/api/genres?layer=tag").status_code == 422
    assert web.get("/api/genres-compare").json()["flows"] == []
    assert web.get("/api/genres-compare/songs?mine=1&world=2").json() == []
