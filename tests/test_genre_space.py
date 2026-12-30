"""Every song once on the map, between its genres (map prototypes, G5). Only generated data."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from cratewise.core import genre_history, genre_space, genres
from tests.test_genres import WRITE, add, client, conn, gid, music  # noqa: F401 (fixtures)


def test_each_song_once_with_its_shares(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, techno = gid(conn, "Deep House"), gid(conn, "Techno")
    plain, none = add(conn, music, "Deep House"), add(conn, music, None)
    two = add(conn, music, "Minimal / Deep Tech")
    between = add(conn, music, "Deep House")
    genres.set_between(conn, [between], techno, deep, 0.7)
    rows = {r[0]: r for r in genre_space.songs(conn)["songs"]}
    assert len(rows) == 4 and all(len(r) == 10 for r in rows.values())
    assert rows[plain][1:4] == [[deep], [1.0], False]
    assert rows[none][1:4] == [[], [], False]
    assert rows[two][2] == [0.5, 0.5]
    assert rows[between][1:4] == [[techno, deep], [0.7, 0.3], True]
    world = {r[0]: r for r in genre_space.songs(conn, "public")["songs"]}
    assert world[between][1:4] == [[deep], [1.0], False]


def test_pull_a_song_elsewhere_and_back(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    deep, tech, techno = (gid(conn, n) for n in ("Deep House", "Tech House", "Techno"))
    song = add(conn, music, "Deep House")

    def place() -> list[list[float]]:
        return next(  # type: ignore[no-any-return]
            r[1:3] for r in genre_space.songs(conn)["songs"] if r[0] == song
        )

    genre_space.move(conn, song, [techno])
    assert place() == [[techno], [1.0]]
    genre_space.move(conn, song, [tech, techno], 0.8)
    assert place() == [[tech, techno], [0.8, 0.2]]
    genre_space.move(conn, song, [deep])  # back home: an earlier no doesn't hold it off
    assert place() == [[deep], [1.0]]
    genre_history.undo(conn, genre_history.latest(conn))
    assert place() == [[tech, techno], [0.8, 0.2]]


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    web, _ = client
    got = web.get("/api/genre-space").json()
    assert got["total"] == len(got["songs"]) and not got["sampled"]
    assert web.get("/api/genre-space?layer=x").status_code == 422
    song = got["songs"][0][0]
    body = {"track_id": song, "genres": [web.get("/api/genres").json()["nodes"][0]["id"]]}
    assert web.put("/api/genre-space", headers=WRITE, json=body).json()["step"] > 0
    assert (
        web.put("/api/genre-space", headers=WRITE, json=body | {"genres": [999_999]}).status_code
        == 400
    )
    assert web.put("/api/genre-space", headers=WRITE, json=body | {"share": 1}).status_code == 422
