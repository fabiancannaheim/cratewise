"""My library against a friend's, and the shopping list (M35 F6)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import compare, friends, share, wishlist
from cratewise.core.library import add_root
from cratewise.core.playlist_match import decide
from cratewise.db import open_database

from .cleanup_helpers import insert_track
from .test_share import add


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = open_database(tmp_path / "a.sqlite3")
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    yield c
    c.close()


def friend(
    conn: sqlite3.Connection, tmp_path: Path, *songs: dict[str, Any], serial: int = 1
) -> int:
    file = tmp_path / f"f{share.SUFFIX}"
    clean = [s for s in map(share.clean_song, songs) if s]
    head = share.Header("a" * 32, "Mira", "2026-12-20T18:00:00Z", serial)
    share.write(file, share.pack(share.Shared(clean, [], []), head))
    return int(friends.load(conn, file)["friend"])


def song(artist: str, title: str, mix: str | None = None, **more: Any) -> dict[str, Any]:
    return {"artist": artist, "title": title, "mix": mix, **more}


def never(done: int, total: int) -> None:
    assert done <= total


def titles(conn: sqlite3.Connection, fid: int, have: str) -> list[tuple[str, str | None]]:
    return [(s["title"], s["note"]) for s in friends.search(conn, fid, have=have)[0]]


def test_the_groups(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, "1.mp3", "Süße", "Same")
    add(conn, "2.flac", "Süße", "Same")  # a copy: one song
    add(conn, "3.mp3", "Ann", "Edited", mix="Radio Edit")
    add(conn, "4.mp3", "Ann", "Other", mix="Bob Remix")
    add(conn, "5.mp3", "Ann", "Nearly the same name")
    add(conn, "6.mp3", "Ann", "Mine alone")
    add(conn, "7.flac", "Ann", "Mine alone")
    fid = friend(
        conn, tmp_path, song("SÜSSE", "same"), song("Ann", "Edited", "Extended Mix"),
        song("Ann", "Other"), song("Ann", "Nearly the same nane"), song("Zoe", "Theirs"),
    )  # fmt: skip
    counts = compare.run(conn, fid, never)
    assert counts == {"owned": 1, "owned_edit": 1, "uncertain": 1, "missing": 2, "mine": 2}
    assert titles(conn, fid, "both") == [("Edited", "Radio Edit"), ("same", None)]
    assert titles(conn, fid, "theirs") == [("Other", "Bob Remix"), ("Theirs", None)]
    ((_, note),) = titles(conn, fid, "unsure")
    assert note and "Nearly the same name" in note
    mine, total = compare.only_mine(conn, fid)
    assert ([m["title"] for m in mine], total) == (["Mine alone", "Other"], 2)
    for by in compare._SORTS:
        assert compare.only_mine(conn, fid, sort=by, desc=True)[1] == 2


def test_out_of_date_and_cleared(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, "1.mp3", "Ann", "Nearly the same name")
    fid = friend(conn, tmp_path, song("Ann", "Nearly the same nane"))
    compare.run(conn, fid, never)

    def fresh() -> bool:
        state = compare.state(conn, fid)
        assert state is not None
        return bool(state["fresh"])

    assert fresh()
    decide(conn, song("Ann", "Nearly the same nane"), 1, "same")  # said in a playlist
    assert not fresh()
    assert compare.run(conn, fid, never) == {
        "owned": 1, "owned_edit": 0, "uncertain": 0, "missing": 0, "mine": 0,
    }  # fmt: skip
    add(conn, "2.mp3", "Ann", "New")
    assert not fresh()
    # Their new version: the old result says nothing about it.
    friend(conn, tmp_path, song("Zoe", "Theirs"), serial=2)
    assert compare.state(conn, fid) == {"counts": None, "fresh": False, "job": None}
    assert friends.search(conn, fid)[0][0]["have"] is None
    compare.run(conn, fid, never)
    assert conn.execute("SELECT count(*) FROM friend_matches").fetchone()[0] == 1
    friends.remove(conn, fid)
    for table in ("friend_compares", "friend_matches", "friend_only_mine"):
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    assert compare.run(conn, fid, never) is None


def test_the_list_notices_what_i_have_got(conn: sqlite3.Connection, tmp_path: Path) -> None:
    fid = friend(conn, tmp_path, song("Ann", "Wanted"), song("東京", "夜"))
    ids = [s["id"] for s in friends.search(conn, fid)[0]]
    assert len(wishlist.add_from_friend(conn, fid, ids) or []) == 2
    assert {w["have"] for w in wishlist.items(conn)} == {"missing"}
    add(conn, "1.mp3", "Ann", "Wanted")
    assert {w["title"]: w["have"] for w in wishlist.items(conn)} == {
        "Wanted": "owned", "夜": "missing",
    }  # fmt: skip
    wishlist.remove(conn, [1])
    conn.execute("UPDATE wishlist SET removed_at = '2020-01-01T00:00:00Z' WHERE id = 1")
    wishlist.add_from_friend(conn, fid, ids)
    assert len(wishlist.items(conn)) == 2
    assert conn.execute("SELECT count(*) FROM wishlist").fetchone()[0] == 2


def test_nothing_clears_away_a_comparison_that_is_running(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fid = friend(conn, tmp_path, *(song("Ann", f"T{i}") for i in range(5)))
    monkeypatch.setattr(compare, "STEP", 2)

    real = compare.match_item  # type: ignore[attr-defined]

    def match(*a: Any) -> Any:
        compare.sweep(conn)  # as if another friend was removed at that moment
        return real(*a)

    monkeypatch.setattr(compare, "match_item", match)
    compare.run(conn, fid, never)
    assert len(titles(conn, fid, "theirs")) == 5


def test_an_answer_counts_at_once_and_can_be_taken_back(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    add(conn, "1.mp3", "Ann", "Nearly the same name")
    fid = friend(conn, tmp_path, song("Ann", "Nearly the same nane"), song("Zoe", "Theirs"))
    compare.run(conn, fid, never)

    def shown() -> dict[str, Any]:
        return next(s for s in friends.search(conn, fid)[0] if s["artist"] == "Ann")

    def counts() -> tuple[int, int, int]:
        state = compare.state(conn, fid)
        assert state is not None
        c = state["counts"]
        return c["owned"], c["uncertain"], c["missing"]

    s = shown()
    assert (s["my"]["id"], s["my"]["title"], s["said"]) == (1, "Nearly the same name", None)
    assert compare.answer(conn, fid, s["id"], 1, "same")
    assert shown()["have"] == "owned" and shown()["my"] is None
    assert shown()["said"] == {"track_id": 1, "verdict": "same"}
    assert counts() == (1, 0, 1)
    state = compare.state(conn, fid)
    assert state is not None and not state["fresh"]  # "Only I" follows with the next comparison
    assert compare.answer(conn, fid, s["id"], 1, "not")
    assert shown()["have"] == "missing" and shown()["said"]["verdict"] == "not"
    assert counts() == (0, 0, 2)
    assert compare.answer(conn, fid, s["id"], 1, "clear")
    assert shown()["have"] == "uncertain" and shown()["said"] is None
    assert counts() == (0, 1, 1)
    # The full comparison comes to the same result.
    compare.answer(conn, fid, s["id"], 1, "same")
    before = counts()
    compare.run(conn, fid, never)
    assert counts() == before and shown()["said"]["verdict"] == "same"
    # An answer stays when a copy goes, but doesn't explain anything any more.
    conn.execute("UPDATE tracks SET status = 'missing' WHERE id = 1")
    compare.run(conn, fid, never)
    assert shown()["said"] is None
    assert not compare.answer(conn, fid, 9999, 1, "same")


def test_no_to_one_copy_is_no_to_its_duplicates(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "c.sqlite3")
    music = tmp_path / "Music"
    music.mkdir()
    root = add_root(conn, music).id
    a, b, other = (
        insert_track(conn, root, music / n, music, artist="Ann", title="Nearly the same name",
                     duration_s=200.0)
        for n in ("a.mp3", "b.mp3", "other.mp3")
    )  # fmt: skip
    for gid, members, status in ((1, (a, b), "open"), (2, (a, other), "ignored")):
        conn.execute(
            "INSERT INTO duplicate_groups (id, kind, confidence, keeper_track_id, keeper_source,"
            " status, created_at, updated_at) VALUES (?, 'same_audio', 1, ?, 'auto', ?, '1', '1')",
            (gid, members[0], status),
        )
        conn.executemany(
            "INSERT INTO duplicate_members (group_id, track_id) VALUES (?, ?)",
            [(gid, m) for m in members],
        )
    item = song("Ann", "Nearly the same nane")
    said = "SELECT track_id FROM playlist_decisions WHERE verdict = 'not' ORDER BY track_id"

    decide(conn, item, a, "not")  # not the file "other": that isn't a copy, the user said
    assert [r[0] for r in conn.execute(said)] == [a, b]
    decide(conn, item, a, "clear")
    assert conn.execute("SELECT count(*) FROM playlist_decisions").fetchone()[0] == 0
    decide(conn, item, b, "same")
    decide(conn, item, a, "not")  # what was said about the copy itself stays
    assert [r[0] for r in conn.execute(said)] == [a]
    conn.close()
