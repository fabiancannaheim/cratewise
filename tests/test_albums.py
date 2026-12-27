"""An album found from one of its songs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.tags import parse_place
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import albums
from cratewise.db import open_database

from .cleanup_helpers import insert_track


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")


@pytest.fixture
def conn(paths: AppPaths) -> sqlite3.Connection:
    c = open_database(paths.db_file)
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    c.commit()
    return c


def add(conn: sqlite3.Connection, where: str, title: str, artist: str, **f: Any) -> int:
    no, disc = f.pop("no", None), f.pop("disc", None)
    f = {"album": "Night Ferry", **f}
    tid = insert_track(conn, 1, Path("/m") / where, title=title, artist=artist, **f)
    extra = {k: v for k, v in (("track_no", no), ("disc_no", disc)) if v}
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at, extra)"
        " VALUES (?, 'tags', 3, 'ok', 'x', ?)",
        (tid, json.dumps(extra) if extra else None),
    )
    conn.commit()
    return tid


def titles(conn: sqlite3.Connection, tid: int) -> list[str]:
    a = albums.of_track(conn, tid)
    assert a is not None
    return [s["title"] for s in a["songs"]]


def test_in_the_order_of_the_album(conn: sqlite3.Connection) -> None:
    b = add(conn, "x/b.mp3", "Second", "Mira", no=2, year=2020, label="Kiesel")
    add(conn, "y/a.mp3", "First", "Mira", no=1, year=2020, album="night ferry ")
    add(conn, "y/c.mp3", "Bonus", "Mira & Pike", no=1, disc=2, year=2021)
    add(conn, "y/d.mp3", "Unnumbered", "Mira")
    add(conn, "z/e.mp3", "Other", "Mira", album="Day Ferry")
    add(conn, "z/g.mp3", "Gone", "Mira", status="missing")
    assert titles(conn, b) == ["First", "Second", "Unnumbered", "Bonus"]
    a = albums.of_track(conn, b)
    assert a and (a["album"], a["artist"], a["year"]) == ("Night Ferry", "Mira", 2020)
    assert a["label"] == "Kiesel" and a["numbered"]


def test_the_same_name_is_not_the_same_album(conn: sqlite3.Connection) -> None:
    one = add(conn, "a/1.mp3", "One", "Mira", album="Remixes")
    two = add(conn, "b/1.mp3", "Two", "Oru", album="Remixes")
    three = add(conn, "a/2.mp3", "Three", "Mira", album="Remixes", album_artist="Mira")
    four = add(conn, "a/3.mp3", "Four", "Mira", album="Remixes", album_artist="Somebody")
    assert titles(conn, two) == ["Two"]
    assert titles(conn, three) == ["One", "Three"]
    assert titles(conn, four) == ["Four", "One"]
    assert "Two" not in titles(conn, one)


def test_a_compilation_stays_together(conn: sqlite3.Connection) -> None:
    ids = [
        add(conn, f"{n}/s.mp3", f"T{n}", f"Artist {n}", album_artist="Various", no=n)
        for n in (3, 1, 2)
    ]
    assert titles(conn, ids[0]) == ["T1", "T2", "T3"]
    folder = [add(conn, f"va/{n}.mp3", f"F{n}", f"Name {n}", album="Mix") for n in (1, 2)]
    a = albums.of_track(conn, folder[1])
    assert a and a["artist"] == albums.VARIOUS and not a["numbered"] and len(a["songs"]) == 2


def test_a_song_owned_twice_is_one_song(conn: sqlite3.Connection) -> None:
    small = add(conn, "a/1.mp3", "One", "Mira", no=4, bitrate_kbps=128, is_lossless=0)
    best = add(conn, "b/1.wav", "One", "Mira", is_lossless=1)
    a = albums.of_track(conn, small)
    assert a and [(s["id"], s["copies"], s["track_no"]) for s in a["songs"]] == [(best, 2, 4)]


def test_api(conn: sqlite3.Connection, paths: AppPaths) -> None:
    tid = add(conn, "a/ü.mp3", "夜", "Mira")
    none = add(conn, "a/n.mp3", "No album", "Mira", album=" ")
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        assert web.get(f"/api/tracks/{tid}/album").json()["songs"][0]["title"] == "夜"
        assert web.get(f"/api/tracks/{none}/album").status_code == 404
        assert web.get("/api/tracks/99/album").status_code == 404


@pytest.mark.parametrize(
    ("text", "want"), [("3/12", 3), ("03", 3), ("0", None), ("A1", None), (None, None), ("7 ", 7)]
)
def test_place(text: str | None, want: int | None) -> None:
    assert parse_place(text) == want
