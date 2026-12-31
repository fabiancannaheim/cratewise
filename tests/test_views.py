"""Did your view change? (D-119). Only generated data."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.core import genres, sound_map, views
from cratewise.db import transaction
from tests.test_genres import add, client, conn, gid, music  # noqa: F401 (fixtures)

OLD, NEW = "2026-01-10T12:00:00+00:00", "2026-06-10T12:00:00+00:00"


@pytest.fixture
def songs(conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch) -> list[int]:  # noqa: F811
    """Two groups of 15 songs; within a group they sound alike."""
    ids = [add(conn, music, None) for _ in range(30)]
    rng = np.random.default_rng(1)
    v = np.repeat(np.eye(2, 8), 15, axis=0) + rng.normal(0, 0.01, (30, 8))
    v[1] = v[0]  # the most alike of all
    v = (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)
    monkeypatch.setattr(sound_map, "embeddings", lambda _c: (np.array(ids), v))
    return ids


def say(c: sqlite3.Connection, song: int, name: str, yes: bool, at: str, fit: Any = None) -> None:
    genres.set_track_genre(c, [song], gid(c, name), "accepted" if yes else "rejected", fit)
    with transaction(c):
        c.execute(
            "UPDATE track_genres SET created_at = ? WHERE track_id = ? AND genre_id = ?"
            " AND source = 'user'",
            (at, song, gid(c, name)),
        )


def answer(c: sqlite3.Connection, song: int, name: str) -> str | None:
    r = c.execute(
        "SELECT status FROM track_genres WHERE track_id = ? AND genre_id = ? AND source = 'user'",
        (song, gid(c, name)),
    ).fetchone()
    return str(r[0]) if r else None


def test_only_a_real_change_is_asked_about(conn: sqlite3.Connection, songs: list[int]) -> None:  # noqa: F811
    a, b, far = songs[0], songs[1], songs[20]
    say(conn, a, "Deep House", True, OLD)
    assert views.open_checks(conn) == []
    say(conn, far, "Deep House", False, NEW)  # sounds different
    assert views.open_checks(conn) == []
    say(conn, b, "Deep House", False, OLD)  # the same sitting
    assert views.open_checks(conn) == []
    say(conn, b, "Deep House", False, NEW, "near")  # said to be close: no contradiction
    assert views.open_checks(conn) == []
    say(conn, b, "Deep House", False, NEW)
    [pair] = views.open_checks(conn)
    assert (pair["yes"], pair["no"], pair["newer"], pair["name"]) == (a, b, "no", "Deep House")


def test_a_no_to_the_wider_genre_counts(conn: sqlite3.Connection, songs: list[int]) -> None:  # noqa: F811
    say(conn, songs[0], "Deep House", True, NEW)
    say(conn, songs[1], "House", False, OLD)
    [pair] = views.open_checks(conn)
    assert pair["name"] == "House" and pair["newer"] == "yes"


@pytest.mark.parametrize(
    ("said", "first", "second"),
    [
        ("both", "accepted", "rejected"),
        ("newer", "rejected", "rejected"),
        ("older", "accepted", "accepted"),
    ],
)
def test_answers_and_undo(
    conn: sqlite3.Connection,  # noqa: F811
    songs: list[int],
    said: str,
    first: str,
    second: str,
) -> None:
    a, b = songs[0], songs[1]
    say(conn, a, "Deep House", True, OLD)
    say(conn, b, "Deep House", False, NEW)
    before = views.open_checks(conn)
    number = views.settle(conn, gid(conn, "Deep House"), a, b, said)
    assert (answer(conn, a, "Deep House"), answer(conn, b, "Deep House")) == (first, second)
    assert views.open_checks(conn) == []  # not asked twice
    with pytest.raises(views.ViewError):
        views.settle(conn, gid(conn, "Deep House"), a, b, said)
    views.undo(conn, number)
    assert views.open_checks(conn) == before


def test_a_later_answer_is_not_undone(conn: sqlite3.Connection, songs: list[int]) -> None:  # noqa: F811
    a, b = songs[0], songs[1]
    say(conn, a, "Deep House", True, OLD)
    say(conn, b, "Deep House", False, NEW)
    number = views.settle(conn, gid(conn, "Deep House"), a, b, "newer")
    say(conn, a, "Techno", True, NEW)
    with pytest.raises(views.ViewError, match="stays"):
        views.undo(conn, number)
    assert answer(conn, a, "Techno") == "accepted"


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    api, _ = client
    assert api.get("/api/views").json() == {"questions": []}
    said = {"genre_id": 1, "yes": 1, "no": 2, "said": "both"}
    head = {"X-Cratewise": "1"}
    r = api.post("/api/views", json=said, headers=head)
    assert r.status_code == 409 and "no longer" in r.json()["detail"]
    assert api.post("/api/views", json={**said, "said": "x"}, headers=head).status_code == 422
    assert api.delete("/api/views/7", headers=head).status_code == 409


def test_a_song_between_two_genres(conn: sqlite3.Connection, songs: list[int]) -> None:  # noqa: F811
    """Mostly the genre is a yes; mostly another one lies well beside a no."""
    say(conn, songs[1], "Deep House", False, NEW)
    for share, asked in ((0.7, 1), (0.3, 0)):
        genres.set_between(conn, songs[:1], gid(conn, "Deep House"), gid(conn, "Techno"), share)
        with transaction(conn):
            conn.execute(
                "UPDATE track_genres SET created_at = ? WHERE track_id = ? AND source = 'user'",
                (OLD, songs[0]),
            )
        assert len(views.open_checks(conn)) == asked
