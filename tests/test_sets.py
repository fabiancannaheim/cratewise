"""Building a set over the API (M36)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import sets
from cratewise.db import open_database

from .test_share import add

KEYS = ["8A", "9A", "10A", "11A"]


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    c = open_database(paths.db_file)
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    for i in range(40):
        add(c, f"{i}.mp3", f"Artist {i}", f"Süß {i}", bpm=120.0 + i % 8, key_camelot=KEYS[i % 4],
            energy=i / 40, duration_s=400.0)  # fmt: skip
    yield c
    c.close()


@pytest.fixture
def web(conn: sqlite3.Connection, tmp_path: Path) -> Iterator[TestClient]:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    app = create_app(paths=paths, start_jobs=False)
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-Cratewise": "1"}) as c:
        yield c


def ids(got: dict[str, Any]) -> list[int]:
    return [s["track"]["id"] for s in got["songs"]]


def test_length_range_and_reasons(conn: sqlite3.Connection) -> None:
    add(conn, "copy.flac", "Artist 3", "Süß 3", bpm=123.0, key_camelot="8A", duration_s=400.0)
    add(conn, "mix.mp3", "Me", "Recording", bpm=123.0, duration_s=5000.0)
    add(conn, "blip.mp3", "Me", "Blip", bpm=123.0, duration_s=9.0)
    add(conn, "none.mp3", "Me", "No tempo", duration_s=300.0)
    add(conn, "half.mp3", "Me", "Half", bpm=61.0, key_camelot="8A", duration_s=400.0)
    got = sets.build(conn, sets.Wish("library", minutes=60, bpm_min=120, bpm_max=125, ban=(1,)))
    assert len(got["songs"]) == 12 and got["seconds"] == 3600 and got["enough"]
    assert [s["start_s"] for s in got["songs"][:3]] == [0, 300, 600]
    why = got["left_out"]
    assert (why["ban"], why["long"], why["short"], why["no_tempo"], why["copy"]) == (1, 1, 1, 1, 1)
    assert why["tempo"] == 10 and sum(why.values()) + 12 == 45
    assert all(sets.in_range(s["track"]["bpm"], 120, 125) for s in got["songs"])


def test_never_means_every_edit_of_the_song(conn: sqlite3.Connection) -> None:
    club = add(conn, "club.mp3", "Artist 0", "Süß 0", mix="Club Mix", bpm=120.0,
               key_camelot="8A", energy=0.1, duration_s=400.0)  # fmt: skip
    wish = sets.Wish("library", minutes=600, ban=(1,))
    got = sets.build(conn, wish)
    assert not {1, club} & set(ids(got)) and got["left_out"] == {"ban": 2}
    assert club not in [t["id"] for t in sets.fits(conn, wish, ids(got)[:5], 2, bridge=False)]
    # Put in by hand it is welcome.
    assert club in ids(sets.build(conn, sets.Wish("library", minutes=600, ban=(1,), must=(club,))))


def test_another_draft_is_never_the_same(conn: sqlite3.Connection) -> None:
    keep = {0: 1}
    now = ids(sets.build(conn, sets.Wish("library", minutes=600, keep=keep)))
    for seed in range(1, 5):
        got = ids(
            sets.build(conn, sets.Wish("library", minutes=600, keep=keep, seed=seed, unlike=now))
        )
        assert got != now and got[0] == 1
        now = got
    # With every song kept there is no other: the same one comes back.
    same = sets.Wish("library", minutes=600, keep=dict(enumerate(now)), unlike=now, seed=9)
    assert ids(sets.build(conn, same)) == now


def test_too_few_songs(conn: sqlite3.Connection) -> None:
    got = sets.build(conn, sets.Wish("library", minutes=600))
    assert len(got["songs"]) == 40 and not got["enough"]
    got = sets.build(conn, sets.Wish("library", bpm_min=300))
    assert got["songs"] == [] and got["left_out"] == {"tempo": 40}


def test_draft_change_save(web: TestClient) -> None:
    lst = web.post("/api/playlists", json={"name": "Süß", "track_ids": list(range(1, 31))}).json()
    wish = {"source": "playlist", "source_id": lst["id"], "minutes": 50}
    first = web.post("/api/sets/build", json=wish).json()
    order = ids(first)
    assert len(order) == 10 and set(order) <= set(range(1, 31))
    assert web.post("/api/sets/build", json=wish).json() == first
    assert ids(web.post("/api/sets/build", json={**wish, "seed": 1}).json()) != order

    # One song never again, the others stay where they are.
    keep = [{"place": p, "id": i} for p, i in enumerate(order) if p != 4]
    other = ids(web.post("/api/sets/build", json={**wish, "keep": keep, "ban": [order[4]]}).json())
    assert [i for p, i in enumerate(other) if p != 4] == [i for p, i in enumerate(order) if p != 4]
    assert other[4] != order[4]
    # A shorter set still has what was kept, and a song from outside the playlist when asked.
    short = ids(web.post("/api/sets/build", json={**wish, "minutes": 20, "keep": keep[-1:],
                                                  "must": [40]}).json())  # fmt: skip
    assert len(short) == 4 and {order[-1], 40} <= set(short)

    body = {"wish": wish, "track_ids": order, "place": 4}
    swaps = web.post("/api/sets/fits", json=body).json()
    assert len(swaps) == 8 and not {s["id"] for s in swaps} & set(order)
    assert {s["id"] for s in swaps} <= set(range(1, 31))
    assert web.post("/api/sets/fits", json={**body, "place": 10}).status_code == 409
    got = web.post("/api/sets/describe", json={"track_ids": order[:2]}).json()
    assert ids(got) == order[:2] and got["seconds"] == 600

    assert web.post("/api/sets/build", json={**wish, "source_id": 99}).status_code == 404
    bad = {**wish, "bpm_min": 130, "bpm_max": 120}
    assert web.post("/api/sets/build", json=bad).status_code == 422


def test_a_bridge_over_a_hard_step(web: TestClient, conn: sqlite3.Connection) -> None:
    a = add(conn, "a.mp3", "X", "From", bpm=120.0, key_camelot="8A", energy=0.5)
    b = add(conn, "b.mp3", "Y", "To", bpm=121.0, key_camelot="10A", energy=0.5)
    conn.commit()
    got = web.post("/api/sets/describe", json={"track_ids": [a, b]}).json()
    assert got["songs"][1]["hard"] == ["key"]
    body = {"wish": {"source": "library"}, "track_ids": [a, b], "place": 1, "bridge": True}
    found = web.post("/api/sets/fits", json=body).json()
    assert found and {s["key_camelot"] for s in found} == {"9A"}
    assert all(s["hard_before"] == s["hard_after"] == [] for s in found)
