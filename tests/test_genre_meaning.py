"""How well a song fits a genre, and notes between genres (D-117). Only generated data."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.core import answers, genre_history, genres, review
from cratewise.db import transaction
from tests.test_genres import WRITE, add, conn, gid, music  # noqa: F401 (fixtures)
from tests.test_genres import client as client


def fits(c: sqlite3.Connection, song: int) -> dict[str, tuple[str, str | None]]:
    return {
        r[0]: (r[1], r[2])
        for r in c.execute(
            "SELECT g.name, x.status, x.fit FROM track_genres x JOIN genres g ON g.id = x.genre_id"
            " WHERE x.track_id = ? AND x.source = 'user'",
            (song,),
        )
    }


def test_fit_is_part_of_the_answer(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    song = add(conn, music, "Deep House")
    genres.set_track_genre(conn, [song], deep, "accepted", "borderline")
    genres.set_track_genre(conn, [song], tech, "rejected", "near")
    with transaction(conn):
        genres.recompute(conn)
    assert fits(conn, song) == {
        "Deep House": ("accepted", "borderline"),
        "Tech House": ("rejected", "near"),
    }
    seen = genres.track_genres(conn, song)
    assert seen["genres"][0]["fit"] == "borderline" and seen["rejected"][0]["fit"] == "near"
    assert genres.genre_detail(conn, deep)["fits"] == {"borderline": 1}
    genres.set_track_genre(conn, [song], deep, "accepted")  # the newest answer counts
    assert fits(conn, song)["Deep House"] == ("accepted", None)
    for verdict, fit in (("accepted", "near"), ("rejected", "core"), (None, "core")):
        with pytest.raises(genres.GenreError):
            genres.set_track_genre(conn, [song], deep, verdict, fit)


def test_fit_survives_a_merge_and_its_undo(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    song = add(conn, music, None)
    genres.set_track_genre(conn, [song], deep, "accepted", "core")
    genres.merge(conn, deep, tech)
    assert fits(conn, song) == {"Tech House": ("accepted", "core")}
    genre_history.undo(conn, genre_history.latest(conn))
    assert fits(conn, song) == {"Deep House": ("accepted", "core")}


def test_a_stored_step_from_before_a_new_column(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    song = add(conn, music, None)
    genres.set_track_genre(conn, [song], deep, "accepted")
    genres.merge(conn, deep, tech)
    number = genre_history.latest(conn)
    changes = json.loads(
        conn.execute("SELECT changes FROM genre_steps WHERE id = ?", (number,)).fetchone()[0]
    )
    for pair in changes["track_genres"]:
        for row in pair:
            if row:
                del row["fit"]
    conn.execute("UPDATE genre_steps SET changes = ? WHERE id = ?", (json.dumps(changes), number))
    conn.commit()
    genre_history.undo(conn, number)
    assert fits(conn, song) == {"Deep House": ("accepted", None)}


def test_review_undo_brings_the_fit_back(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    song = add(conn, music, None)
    genres.set_track_genre(conn, [song], deep, "accepted", "core")
    with transaction(conn):
        conn.execute(
            "INSERT INTO track_genres (track_id, genre_id, source, status, created_at)"
            " VALUES (?, ?, 'model', 'review', 'x')",
            (song, tech),
        )
    number = review.answer_genre(conn, tech, [song], [])
    assert number is not None and set(fits(conn, song)) == {"Deep House", "Tech House"}
    assert review.undo(conn, number)["restored"] == 1
    assert fits(conn, song) == {"Deep House": ("accepted", "core")}


def test_links_are_notes_not_places(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    disco = gid(conn, "Disco")
    song = add(conn, music, "Deep House")
    before = genres.track_genres(conn, song), genres.load_tree(conn).parents
    genres.set_link(conn, tech, deep, "confused", "Tech House is drier")
    genres.set_link(conn, deep, disco, "influenced")
    assert (genres.track_genres(conn, song), genres.load_tree(conn).parents) == before

    def links(g: int) -> list[tuple[Any, ...]]:
        return [
            (x["name"], x["kind"], x["way"], x["note"])
            for x in genres.genre_detail(conn, g)["links"]
        ]

    both = ("confused", "both", "Tech House is drier")
    assert links(deep) == [("Tech House", *both), ("Disco", "influenced", "from", None)]
    assert links(tech) == [("Deep House", *both)]
    assert links(disco) == [("Deep House", "influenced", "to", None)]
    genres.set_link(conn, deep, tech, "confused", "new words")  # either way round: the same one
    assert links(tech) == [("Deep House", "confused", "both", "new words")]
    genres.merge(conn, deep, tech)  # the link between them goes, the other one moves
    assert links(tech) == [("Disco", "influenced", "from", None)]
    genre_history.undo(conn, genre_history.latest(conn))
    assert len(links(deep)) == 2
    genres.remove_link(conn, tech, deep, "confused")
    assert links(tech) == []
    with pytest.raises(genres.GenreError):
        genres.set_link(conn, tech, tech, "confused")


def test_the_file_of_answers_has_both(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    from cratewise.db import open_database

    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    song = add(conn, music, None)
    genres.set_track_genre(conn, [song], deep, "accepted", "core")
    genres.set_link(conn, deep, tech, "confused", "a note")
    raw = json.dumps(answers.export(conn)).encode()
    other = open_database(tmp_path / "other.sqlite3")
    answers.load(other, raw)
    assert other.execute("SELECT value, fit FROM kept_answers").fetchall()[0][:] == (
        "accepted",
        "core",
    )
    assert genres.genre_detail(other, gid(other, "Deep House"))["links"][0]["note"] == "a note"
    assert json.loads(raw)["links"] == answers.export(other)["links"]


def test_api(client: tuple[TestClient, int]) -> None:
    web, song = client
    ids = {g["name"]: g["id"] for g in web.get("/api/genres").json()["nodes"]}
    deep, tech = ids["Deep House"], ids["Tech House"]
    body = {"track_ids": [song], "genre_id": deep, "verdict": "accepted", "fit": "core"}
    assert web.put("/api/tracks/genres", headers=WRITE, json=body).json() == {"changed": 1}
    assert web.get(f"/api/tracks/{song}/genres").json()["genres"][0]["fit"] == "core"
    bad = body | {"fit": "near"}
    assert web.put("/api/tracks/genres", headers=WRITE, json=bad).status_code == 400
    link = {"other": tech, "kind": "confused"}
    assert web.put(f"/api/genres/{deep}/links", headers=WRITE, json=link).json()["step"] > 0
    assert web.get(f"/api/genres/{tech}").json()["links"][0]["id"] == deep
    gone = web.delete(f"/api/genres/{tech}/links/{deep}?kind=confused", headers=WRITE)
    assert gone.json()["step"] > 0 and web.get(f"/api/genres/{tech}").json()["links"] == []
