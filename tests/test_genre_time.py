"""The genres at earlier moments (D-146): exactly as they were, and nothing is written."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.core import genre_history, genre_space, genre_time, genres
from cratewise.core.genre_steps import step
from tests.test_genres import (  # noqa: F401 (fixtures)
    WRITE,
    add,
    client,
    conn,
    gid,
    music,
)


def file_of(c: sqlite3.Connection) -> Path:
    return Path(c.execute("PRAGMA database_list").fetchone()[2])


def seen(c: sqlite3.Connection) -> tuple[Any, Any]:
    return genres.tree_payload(c), genre_space.songs(c)["songs"]


def everything(c: sqlite3.Connection) -> list[str]:
    return list(c.iterdump())


def test_every_moment_is_as_it_was(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    songs = [add(conn, music, t) for t in ("Deep House", "Tech House", "Techno", None, "Wüst ü")]
    genres.recompute(conn)
    deep, tech = gid(conn, "Deep House"), gid(conn, "Tech House")
    was = {0: seen(conn)}

    def now() -> None:
        was[genre_history.latest(conn)] = seen(conn)

    night = genres.create(conn, "Nachtbus ü", [deep])
    now()
    with step(conn, "one more"):
        genres.set_track_genre(conn, [songs[3]], night, "accepted")
    now()
    genre_space.move(conn, songs[2], [deep, tech], 0.7)
    now()
    genres.update(conn, night, name="Night Bus")
    now()
    genres.merge(conn, tech, deep)
    now()
    genre_history.undo(conn, genre_history.latest(conn))
    now()
    genres.delete(conn, night)
    now()
    assert len(was) == 8
    before = everything(conn)
    for number, (tree, places) in was.items():
        then = genre_time.at(file_of(conn), number)
        assert then["tree"] == tree, number
        assert then["songs"] == places, number
    assert everything(conn) == before


def test_only_what_still_counts_is_a_moment(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    add(conn, music, "Techno")
    assert genre_time.moments(conn) == []
    genres.create(conn, "One")
    genres.create(conn, "Two")
    genre_history.undo(conn, genre_history.latest(conn))
    found = genre_time.moments(conn)
    # The last one is today, after the undo.
    assert [m["id"] for m in found] == [0, 3] and "One" in found[1]["what"]
    for i in range(genre_time.MOMENTS + 25):
        genres.create(conn, f"Many {i}")
    found = genre_time.moments(conn)
    assert len(found) == genre_time.MOMENTS + 1
    assert found[1]["id"] == 1 and found[-1]["id"] == genre_history.latest(conn)


def test_an_answer_about_a_song_appears_when_it_was_given(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    songs = [add(conn, music, None) for _ in range(2)]
    techno = gid(conn, "Techno")
    genres.set_track_genre(conn, [songs[0]], techno, "accepted")
    genres.create(conn, "One")
    first = genre_history.latest(conn)
    genres.create(conn, "Two")
    genres.set_track_genre(conn, [songs[1]], techno, "accepted")
    for t, at in ((songs[0], "2026-01-01T00:00:00Z"), (songs[1], "2026-03-01T00:00:00Z")):
        conn.execute("UPDATE track_genres SET created_at = ? WHERE track_id = ?", (at, t))
    conn.execute("UPDATE genre_steps SET created_at = '2026-02-01T00:00:00Z'")

    def own(number: int) -> list[bool]:
        return [s[3] for s in genre_time.at(file_of(conn), number)["songs"]]

    assert own(0) == [False, False]  # as the songs came
    assert own(first) == [True, False]
    assert own(genre_history.latest(conn)) == [True, True]


def test_the_past_cannot_write_to_the_database(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    add(conn, music, "Techno")
    genres.create(conn, "One")
    with (
        genre_time._then(file_of(conn), 0) as past,
        pytest.raises(sqlite3.OperationalError, match="readonly"),
    ):
        past.execute("DELETE FROM now.genres")


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    api, _song = client
    assert api.get("/api/genres/moments").json() == []
    made = api.post("/api/genres", json={"name": "Night Bus"}, headers=WRITE).json()
    first, last = api.get("/api/genres/moments").json()
    assert (first["id"], last["id"]) == (0, made["step"])

    def names(number: int) -> set[str]:
        got = api.get(f"/api/genres/moments/{number}").json()
        return {n["name"] for n in got["tree"]["nodes"]}

    assert names(last["id"]) - names(0) == {"Night Bus"}
    assert api.get("/api/genres/moments/999").status_code == 404
