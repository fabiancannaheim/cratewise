"""How far attributes can be trusted: origin, coverage, doubles, and the user's ear (D-136)."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.core import attribute_trust as trust
from cratewise.core.tracks import QueryError
from tests.test_dimensions import add, conn  # noqa: F401 (fixture)

SONGS = 120


@pytest.fixture
def lib(conn: sqlite3.Connection) -> sqlite3.Connection:  # noqa: F811
    """`dark` rises from song to song, `voice` falls with it, `relaxed` goes its own way. The
    last ten songs were never measured."""
    for n in range(1, SONGS + 1):
        add(conn, bpm=120 + n % 7, duration_s=300, title=f"Song {n}", match_key=f"song {n}")
        if n <= SONGS - 10:
            conn.execute(
                "INSERT INTO track_traits (track_id, dark, voice, relaxed, groovy)"
                " VALUES (?, ?, ?, ?, ?)",
                (n, n / SONGS, 1 - n / SONGS, (n * 37 % 101) / 101, n / SONGS),
            )
    return conn


def of(conn: sqlite3.Connection, key: str) -> dict[str, object]:  # noqa: F811
    found: dict[str, object] = next(a for a in trust.report(conn)["attributes"] if a["key"] == key)
    return found


def hear(conn: sqlite3.Connection, left: int, right: int, said: str, again: int = 0) -> None:  # noqa: F811
    conn.execute(
        "INSERT INTO comparisons (scale, left_id, right_id, answer, again, created_at)"
        " VALUES ('dark', ?, ?, ?, ?, '')",
        (left, right, said, again),
    )


def test_where_from_and_for_how_many(lib: sqlite3.Connection) -> None:
    assert trust.report(lib)["songs"] == SONGS
    dark = of(lib, "dark")
    assert (dark["origin"], dark["known"], dark["held"]) == ("model", SONGS - 10, False)
    assert of(lib, "bpm")["origin"] == "measured" and of(lib, "bpm")["known"] == SONGS
    assert of(lib, "year")["origin"] == "tags" and of(lib, "year")["known"] == 0
    assert of(lib, "groovy")["held"] is True


def test_two_that_say_the_same(lib: sqlite3.Connection) -> None:
    follows = of(lib, "voice")["follows"]
    assert follows == {"key": "dark", "name": "Dark", "r": -1}  # not "groovy": that is held back
    assert of(lib, "groovy")["follows"] == {"key": "dark", "name": "Dark", "r": 1}
    assert of(lib, "relaxed")["follows"] is None


def test_agrees_with_the_ear(lib: sqlite3.Connection) -> None:
    assert of(lib, "dark")["agree"] == {"right": 0, "of": 0}
    hear(lib, 50, 10, "left")  # right: 50 is darker
    hear(lib, 10, 60, "right")  # right
    hear(lib, 10, 60, "left")  # wrong
    hear(lib, 10, 60, "same")  # says nothing about the order
    hear(lib, 10, 60, "right", again=1)  # asked to see how steady the user is
    hear(lib, 10, SONGS, "right")  # that one has no value
    assert of(lib, "dark")["agree"] == {"right": 2, "of": 3}
    assert of(lib, "sub")["agree"] is None  # measured: there is no such question


def test_songs_from_both_ends(lib: sqlite3.Connection) -> None:
    lib.execute("UPDATE tracks SET match_key = 'song 1' WHERE id = 2")  # a copy
    found = trust.ends(lib, "dark")
    assert [s["id"] for s in found["low"]] == [1, 3, 4, 5, 6]
    assert [s["id"] for s in found["high"]] == [110, 109, 108, 107, 106]
    assert trust.ends(lib, "sub") == {"low": [], "high": []}
    with pytest.raises(QueryError):
        trust.ends(lib, "nonsense")


def test_an_empty_library(conn: sqlite3.Connection) -> None:  # noqa: F811
    found = trust.report(conn)
    assert found["songs"] == 0 and all(a["known"] == 0 for a in found["attributes"])


def test_api(isolated_app_home: object) -> None:
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/tracks/attributes").json()["songs"] == 0
        assert c.get("/api/tracks/attributes/dark").json() == {"low": [], "high": []}
        assert c.get("/api/tracks/attributes/nonsense").status_code == 404
