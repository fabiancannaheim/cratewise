"""Friends' libraries: loading, updating, and never mixing with the own one (M35)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from cratewise.config import Config
from cratewise.core import friends, jobs, share
from cratewise.core.stats import library_stats
from cratewise.core.tracks import QueryError, TrackQuery, search_tracks
from cratewise.db import open_database

HEAD = share.Header("b" * 32, "Oru", "2026-12-27T10:00:00Z", 5)
SONGS = [
    {"artist": "Björk", "title": "Jóga", "bpm": 100.0, "genres": ["House", "Deep House"]},
    {"artist": "Mira", "title": "Night Ferry", "mix": "Dub", "key": "8A", "year": 2020},
    {"artist": "Oru", "title": "夜", "bpm": 124.0, "genres": ["Deep House"], "format": "flac"},
]


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return open_database(tmp_path / "a.sqlite3")


def give(folder: Path, songs: list[dict[str, Any]] = SONGS, lists: Any = (), **head: Any) -> Path:
    file = folder / "Oru.cratewise-share"
    share.write(file, share.pack(share.Shared(songs, list(lists)), replace(HEAD, **head)))
    return file


def titles(conn: sqlite3.Connection, fid: int, **q: Any) -> list[str]:
    return [s["title"] for s in friends.search(conn, fid, **q)[0]]


def test_load_search_sort_and_filter(conn: sqlite3.Connection, tmp_path: Path) -> None:
    got = friends.load(conn, give(tmp_path, lists=[{"name": "Set", "songs": [2, 0]}]))
    fid = got["friend"]
    assert (got["state"], got["songs"]) == ("new", 3)
    assert titles(conn, fid) == ["Jóga", "Night Ferry", "夜"]
    assert titles(conn, fid, q="bjork jog") == ["Jóga"]
    assert titles(conn, fid, genre="Deep House") == ["Jóga", "夜"]
    assert titles(conn, fid, genre="House") == ["Jóga"]
    assert titles(conn, fid, sort="bpm", desc=True) == ["夜", "Jóga", "Night Ferry"]
    assert friends.search(conn, fid, limit=1, offset=1)[1] == 3
    assert titles(conn, fid + 1) == []
    with pytest.raises(QueryError):
        friends.search(conn, fid, sort="path")
    assert [(p["name"], p["songs"]) for p in friends.playlists(conn, fid)] == [("Set", 2)]


def test_a_new_version_replaces_the_old_one_and_an_older_one_does_nothing(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    fid = friends.load(conn, give(tmp_path))["friend"]
    assert friends.rename(conn, fid, " Oru from the club ")
    assert friends.load(conn, give(tmp_path))["state"] == "same"
    assert friends.load(conn, give(tmp_path, SONGS[:1], serial=4))["state"] == "older"
    assert len(titles(conn, fid)) == 3
    got = friends.load(conn, give(tmp_path, SONGS[1:2], serial=6, name="Oru B"))
    assert got == {"friend": fid, "state": "updated", "songs": 1}
    assert titles(conn, fid) == ["Night Ferry"] and titles(conn, fid, q="joga") == []
    (one,) = friends.overview(conn)
    assert (one["name"], one["their_name"], one["songs"]) == ("Oru from the club", "Oru B", 1)
    friends.rename(conn, fid, "")
    assert friends.overview(conn)[0]["name"] == "Oru B"


def test_a_bad_file_leaves_the_last_good_version(conn: sqlite3.Connection, tmp_path: Path) -> None:
    file = give(tmp_path)
    fid = friends.load(conn, file)["friend"]
    good = give(tmp_path, SONGS[:1], serial=9).read_bytes()
    file.write_bytes(good[: len(good) // 2])
    job = jobs.create_job(conn, "friend_file", {"file": str(file)})
    ctx = jobs.JobContext(conn, job, jobs.JobControl())
    out = jobs.JOB_KINDS["friend_file"](ctx, {"file": str(file)}, Config())
    assert out["state"] == "refused" and "damaged" in out["why"]
    assert len(titles(conn, fid)) == 3
    file.unlink()
    with pytest.raises(share.ShareError, match="can't be opened"):
        friends.load(conn, file)


def test_my_own_file_is_not_a_friend(conn: sqlite3.Connection, tmp_path: Path) -> None:
    mine = friends.my_id(conn)
    assert friends.my_id(conn) == mine
    with pytest.raises(share.ShareError, match="your own"):
        friends.load(conn, give(tmp_path, id=mine))
    assert friends.overview(conn) == []


def test_nothing_of_a_friend_shows_up_in_my_library(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    before = library_stats(conn)
    fid = friends.load(conn, give(tmp_path))["friend"]
    assert search_tracks(conn, TrackQuery()) == ([], 0)
    assert library_stats(conn) == before
    assert share.collect(conn).songs == []  # nor is it passed on
    assert friends.remove(conn, fid) and not friends.remove(conn, fid)
    for table in ("friend_tracks", "friend_playlists"):
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    assert not conn.execute(
        "SELECT rowid FROM friend_tracks_fts WHERE friend_tracks_fts MATCH 'mira'"
    ).fetchall()


def test_a_load_that_was_stopped_halfway_is_not_seen_and_cleaned_up(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fid = friends.load(conn, give(tmp_path))["friend"]
    many = [{"artist": "Mira", "title": f"T{i}"} for i in range(7)]
    monkeypatch.setattr(friends, "STEP", 2)
    with monkeypatch.context() as m:
        m.setattr(friends, "utc_now", lambda: 1 / 0)  # the program ends before the switch
        with pytest.raises(ZeroDivisionError):
            friends.load(conn, give(tmp_path, many, serial=6))
    assert len(titles(conn, fid)) == 3 and friends.overview(conn)[0]["songs"] == 3
    assert friends.load(conn, give(tmp_path, many, serial=6))["state"] == "updated"
    assert titles(conn, fid) == [f"T{i}" for i in range(7)]
    assert conn.execute("SELECT count(*) FROM friend_tracks").fetchone()[0] == 7


def test_nothing_clears_away_a_library_that_is_being_loaded(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The background round loads one while the user removes another friend or opens a file."""
    (tmp_path / "zoe").mkdir()
    (tmp_path / "kim").mkdir()
    zoe = friends.load(conn, give(tmp_path / "zoe", id="f" * 32, name="Zoe"))["friend"]
    kim = give(tmp_path / "kim", id="e" * 32, name="Kim")
    many = [{"artist": "Mira", "title": f"T{i}"} for i in range(7)]
    file = give(tmp_path, many)
    other = open_database(tmp_path / "a.sqlite3")
    monkeypatch.setattr(friends, "STEP", 2)
    done: list[bool] = []

    def meanwhile() -> None:  # the songs are written, but nobody shows them yet
        if not done:
            done.append(True)
            assert friends.remove(other, zoe)
            assert friends.load(other, kim)["state"] == "new"

    real = friends.transaction  # type: ignore[attr-defined]

    def before_the_last(c: sqlite3.Connection) -> Any:
        if c is conn and c.execute("SELECT count(*) FROM friend_tracks WHERE title = 'T6'"
                                   ).fetchone()[0]:  # fmt: skip
            meanwhile()
        return real(c)

    monkeypatch.setattr(friends, "transaction", before_the_last)
    fid = friends.load(conn, file)["friend"]
    assert done and titles(conn, fid) == [f"T{i}" for i in range(7)]
    assert {f["name"]: f["songs"] for f in friends.overview(conn)} == {"Oru": 7, "Kim": 3}
    assert conn.execute("SELECT count(*) FROM friend_tracks").fetchone()[0] == 10
