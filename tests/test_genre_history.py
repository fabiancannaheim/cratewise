"""The genre tree remembers every change and can go back exactly (D-116). Only generated data."""

from __future__ import annotations

import random
import sqlite3
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.core import genre_history, genres
from cratewise.core.genre_steps import step
from tests.test_genres import (  # noqa: F401 (fixtures)
    WRITE,
    add,
    client,
    conn,
    gid,
    music,
)


def picture(c: sqlite3.Connection) -> dict[str, Any]:
    """Everything that must come back; not when a derived row was written."""
    out: dict[str, Any] = {
        t: sorted(tuple(r) for r in c.execute(f"SELECT * FROM {t}"))
        for t in ("genres", "genre_parents", "genre_aliases", "genre_map", "genre_closure")
    }
    out["tracks"] = [tuple(r) for r in c.execute("SELECT id, genre_names FROM tracks ORDER BY id")]
    out["songs"] = sorted(
        tuple(r)
        for r in c.execute(
            "SELECT track_id, genre_id, source, raw_name, confidence, status, shown,"
            " CASE source WHEN 'user' THEN created_at END FROM track_genres"
        )
    )
    return out


def first_parent(c: sqlite3.Connection, child: int) -> int | None:
    return min(genres.load_tree(c).parents[child], default=None)


def last(c: sqlite3.Connection) -> int:
    return genre_history.latest(c)


def test_undo_a_merge(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    a, b = gid(conn, "Deep House"), gid(conn, "Tech House")
    songs = [add(conn, music, "Deep House"), add(conn, music, None), add(conn, music, None)]
    genres.set_track_genre(conn, [songs[1]], a, "accepted")
    genres.set_track_genre(conn, [songs[2]], a, "rejected")
    genres.set_mapping(conn, "tag", "Deepness", [a])
    before = picture(conn)
    genres.merge(conn, a, b)
    assert picture(conn) != before
    done = genre_history.undo(conn, last(conn))
    assert picture(conn) == before
    assert done["what"] == "Undone: “Deep House” became part of “Tech House”"
    genre_history.undo(conn, done["step"])  # and again
    assert conn.execute("SELECT 1 FROM genres WHERE id = ?", (a,)).fetchone() is None
    assert genre_history.history(conn)[0]["what"].startswith("Again: ")


def test_a_newer_answer_stays(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    a, b = gid(conn, "Deep House"), gid(conn, "Tech House")
    song = add(conn, music, None)
    genres.set_track_genre(conn, [song], a, "accepted")
    genres.merge(conn, a, b)
    number = last(conn)
    genres.set_track_genre(conn, [song], b, "rejected")
    genre_history.undo(conn, number)
    said = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT genre_id, status FROM track_genres WHERE track_id = ? AND source = 'user'",
            (song,),
        )
    }
    assert said == {a: "accepted", b: "rejected"}


def test_what_builds_on_it_goes_first(conn: sqlite3.Connection) -> None:  # noqa: F811
    new = genres.create(conn, "Mine")
    made = last(conn)
    genres.create(conn, "Below mine", [new])
    before = picture(conn)
    with pytest.raises(genre_history.HistoryError, match="later"):
        genre_history.undo(conn, made)
    assert picture(conn) == before
    genre_history.undo(conn, last(conn))
    genre_history.undo(conn, made)
    assert conn.execute("SELECT 1 FROM genres WHERE name = 'Mine'").fetchone() is None
    with pytest.raises(genre_history.HistoryError, match="already"):
        genre_history.undo(conn, made)


def test_a_name_or_place_taken_since(conn: sqlite3.Connection) -> None:  # noqa: F811
    a = genres.create(conn, "First")
    genres.delete(conn, a)
    gone = last(conn)
    b = genres.create(conn, "Second")
    genres.add_alias(conn, b, "First")
    with pytest.raises(genre_history.HistoryError):
        genre_history.undo(conn, gone)
    # Undoing an old "no longer below" may not make a loop either.
    x, y = genres.create(conn, "X"), genres.create(conn, "Y")
    genres.add_parent(conn, x, y)
    genres.remove_parent(conn, x, y)
    cut = last(conn)
    genres.add_parent(conn, y, x)
    before = picture(conn)
    with pytest.raises(genre_history.HistoryError):
        genre_history.undo(conn, cut)
    assert picture(conn) == before


def test_several_changes_are_one_step(conn: sqlite3.Connection) -> None:  # noqa: F811
    before, was = picture(conn), len(genre_history.history(conn))
    with step(conn, "Split “House” in two"):
        a = genres.create(conn, "Half one", [gid(conn, "House")])
        genres.create(conn, "Half two", [gid(conn, "House")])
        genres.add_alias(conn, a, "1/2")
    steps = genre_history.history(conn)
    assert len(steps) == was + 1 and steps[0]["what"] == "Split “House” in two"
    genre_history.undo(conn, steps[0]["id"])
    assert picture(conn) == before


def test_nothing_changed_is_no_step(conn: sqlite3.Connection) -> None:  # noqa: F811
    genres.update(conn, gid(conn, "House"), name="House")
    assert genre_history.history(conn) == []


@pytest.mark.parametrize("seed", range(6))
def test_any_path_leads_back(conn: sqlite3.Connection, music: Path, seed: int) -> None:  # noqa: F811
    """Random edits, merges, answers and undos: every state comes back exactly."""
    rng = random.Random(seed)
    tags = ["Deep House", "Techno", "Tech House; Disco", "Something else", None]
    songs = [add(conn, music, rng.choice(tags)) for _ in range(12)]
    for s in songs[:6]:
        some = rng.choice(list(genres.load_tree(conn).names))
        genres.set_track_genre(conn, [s], some, rng.choice(["accepted", "rejected"]))
    seen = {last(conn): picture(conn)}
    for n in range(30):
        ids = list(genres.load_tree(conn).names)
        a, b = rng.sample(ids, 2)
        edits: list[Callable[[], Any]] = [
            partial(genres.create, conn, f"New {n}", [a], [f"Also {n}"]),
            partial(genres.update, conn, a, name=f"Name {n}"),
            partial(genres.add_parent, conn, a, b),
            partial(genres.move, conn, a, first_parent(conn, a), b),
            partial(genres.merge, conn, a, b),
            partial(genres.delete, conn, a, rng.choice(["up", "drop"])),
            partial(genres.set_mapping, conn, "tag", "Something else", [a]),
            partial(genre_history.undo, conn, last(conn)),
            partial(genre_history.undo, conn, rng.choice(list(seen))),
        ]
        try:
            rng.choice(edits)()
        except (genres.GenreError, LookupError):
            assert picture(conn) == seen[last(conn)]  # refused: nothing changed
            continue
        assert genres.check_tree(conn) == []
        seen[last(conn)] = picture(conn)
    now = last(conn)
    older = [n for n in seen if n != now]
    for number in rng.sample(older, min(5, len(older))):
        genre_history.back_to(conn, number)
        assert picture(conn) == seen[number]
        genre_history.undo(conn, last(conn))
        assert picture(conn) == seen[now]


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    web = client[0]
    made = web.post("/api/genres", json={"name": "Mine"}, headers=WRITE).json()
    steps = web.get("/api/genres/history").json()
    assert steps[0]["id"] == made["step"] and steps[0]["what"] == "New genre “Mine”"
    url = f"/api/genres/history/{made['step']}"
    assert web.post(f"{url}/undo", headers=WRITE).status_code == 200
    assert web.post(f"{url}/undo", headers=WRITE).status_code == 400
    assert web.post(f"{url}/return", headers=WRITE).status_code == 200
    names = [g["name"] for g in web.get("/api/genres").json()["nodes"]]
    assert "Mine" in names
    same = web.patch(f"/api/genres/{made['id']}", json={"name": "Mine"}, headers=WRITE).json()
    assert same == {"step": 0}  # nothing changed, nothing to undo
    assert web.post("/api/genres/history/999/undo", headers=WRITE).status_code == 404


def test_undo_with_many_answers(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    """A big library's answers don't make a change of the tree slow."""
    from cratewise.db import transaction

    song = add(conn, music, None)
    columns = [r[1] for r in conn.execute("PRAGMA table_info(tracks)") if r[1] not in ("id",)]
    names = ", ".join(columns)
    pick = ", ".join(f"{c} || n.v" if c in ("path", "path_key") else c for c in columns)
    with transaction(conn):
        conn.execute(
            "WITH RECURSIVE n(v) AS (SELECT 1 UNION ALL SELECT v + 1 FROM n WHERE v < 20000)"
            f" INSERT INTO tracks ({names}) SELECT {pick} FROM tracks, n WHERE tracks.id = ?",
            (song,),
        )
        conn.execute(
            "INSERT INTO track_genres (track_id, genre_id, source, status, created_at)"
            " SELECT id, ?, 'user', 'accepted', 'x' FROM tracks",
            (gid(conn, "Techno"),),
        )
    t = time.perf_counter()
    with step(conn, "nothing"):
        pass
    assert time.perf_counter() - t < 1.0
