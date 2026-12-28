"""Better copies (M21): when a file counts as an upgrade, swapping it in, undo, the wanted list.
Only generated files in temporary folders are moved."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, cues, jobs, own_playlists, playlist_match, upgrades
from cratewise.core.duplicates import find_duplicates, set_group_status, set_keeper
from cratewise.core.library import add_root
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, make_fp, noisy, write_file
from tests.test_cleanup_api import BASE, WRITE, wait_done

OLD: dict[str, Any] = {"is_lossless": 0, "bitrate_kbps": 128, "cutoff_hz": 16000}
NEW: dict[str, Any] = {"is_lossless": 1, "bitrate_kbps": 900, "cutoff_hz": 22000}
SONG: dict[str, Any] = {"artist": "A", "title": "Song", "duration_s": 300.0, "lufs": -8.0}


class Shelf:
    """A small library; `pair` adds an old and a new file of one song."""

    def __init__(self, conn: sqlite3.Connection, music: Path) -> None:
        self.conn, self.music = conn, music
        self.root = add_root(conn, music).id
        self.n = 0

    def add(self, name: str, fp: Any = None, problems: tuple[str, ...] = (), **kw: Any) -> int:
        self.n += 1
        path = write_file(self.music / name, f"{name} {self.n}".encode())
        row = {**SONG, "content_hash": name, **kw}
        tid = insert_track(self.conn, self.root, path, self.music, fp, **row)
        for p in problems:
            self.conn.execute(
                "INSERT INTO issues (track_id, kind, severity, details, status, created_at)"
                " VALUES (?, ?, 'problem', '{}', 'open', '2026')",
                (tid, p),
            )
        return tid

    def pair(
        self, old: dict[str, Any] | None = None, new: dict[str, Any] | None = None
    ) -> tuple[int, int]:
        fp = make_fp(self.n + 1)
        title = f"Song {self.n}"
        a = {"title": title, "quality_verdict": "low_bitrate", **OLD, **(old or {})}
        b = {"title": title, "quality_verdict": "ok", **NEW, **(new or {})}
        return (
            self.add(f"{title}.mp3", fp, **a),
            self.add(f"New/{title}.flac", noisy(fp, 0.02), **b),
        )

    def found(self) -> list[dict[str, Any]]:
        find_duplicates(self.conn)
        return upgrades.find(self.conn)


@pytest.fixture
def shelf(tmp_path: Path) -> Iterator[Shelf]:
    conn = open_database(tmp_path / "db" / "c.sqlite3")
    music = tmp_path / "Music"
    music.mkdir()
    yield Shelf(conn, music)
    conn.close()


def test_a_better_copy_is_ready(shelf: Shelf) -> None:
    old, new = shelf.pair()
    [u] = shelf.found()
    assert (u["level"], u["new"]["id"], [o["id"] for o in u["old"]]) == ("ready", new, [old])
    assert u["gains"] == ["really lossless", "more highs"] and not u["against"]


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ({}, {"quality_verdict": "suspicious"}, "may be made from an MP3"),
        ({}, {"lufs": -15.0}, "7 dB quieter"),
        ({}, {"problems": ("dropouts",)}, "has dropouts"),
        ({}, {"problems": ("clipping",)}, "clipped"),
        ({}, {"quality_verdict": None}, "isn't analyzed yet"),
        (
            {"mix": "Radio Edit"},
            {"mix": "Extended Mix"},
            "Different version names: Radio Edit and Extended Mix",
        ),
        ({"cutoff_hz": 21000}, {"cutoff_hz": 19000}, "fewer highs"),
    ],
)
def test_have_a_look_first(
    shelf: Shelf, old: dict[str, Any], new: dict[str, Any], says: str
) -> None:
    shelf.pair(old, new)
    [u] = shelf.found()
    assert u["level"] == "look" and any(says in x for x in u["against"])


def test_never_looser_than_the_duplicates(shelf: Shelf) -> None:
    """The same name alone (the sound says otherwise, or was never compared) isn't enough, and
    in a chain of copies every one is compared with the new file itself."""
    shelf.add("x.mp3", make_fp(1), quality_verdict="low_bitrate", **OLD)
    shelf.add("x.flac", make_fp(2), quality_verdict="ok", **NEW)
    [u] = shelf.found()
    assert u["level"] == "look" and "Their sound isn't quite the same." in u["against"]


def test_same_isrc_needs_the_same_length(shelf: Shelf) -> None:
    kw: dict[str, Any] = {"isrc": "GB1", "quality_verdict": "low_bitrate", **OLD}
    shelf.add("x.mp3", None, **kw)
    shelf.add("x.flac", None, **{**kw, "quality_verdict": "ok", **NEW, "duration_s": 302.0})
    [u] = shelf.found()
    assert u["level"] == "ready"
    shelf.conn.execute("UPDATE tracks SET duration_s = 304 WHERE ext = 'flac'")
    [u] = upgrades.find(shelf.conn)
    assert u["level"] == "look" and "Their sound hasn't been compared yet." in u["against"]


def test_what_is_no_upgrade(shelf: Shelf) -> None:
    good = {"quality_verdict": "ok", "bitrate_kbps": 320, "cutoff_hz": 20000}
    shelf.pair(good, {"quality_verdict": "ok", "is_lossless": 0, "bitrate_kbps": 320,
                      "cutoff_hz": 20200})  # fmt: skip
    assert shelf.found() == []  # two good MP3s: only duplicates
    old, _ = shelf.pair()
    [u] = shelf.found()
    set_keeper(shelf.conn, u["group_id"], old)
    assert upgrades.find(shelf.conn) == []  # the user wants to keep the old one


def test_the_purchase_was_a_fake_too(shelf: Shelf) -> None:
    old, new = shelf.pair({}, {"quality_verdict": "fake_lossless", "cutoff_hz": 16000})
    assert shelf.found() == []
    assert upgrades.want(shelf.conn, [old], True) == [old]
    [u] = upgrades.find(shelf.conn)
    assert u["level"] == "no" and "fake too" in u["against"][0] and u["new"]["id"] == new
    assert upgrades.wanted(shelf.conn)[0]["found"] == "no"


def test_a_cut_off_file_is_never_the_one_to_keep(shelf: Shelf) -> None:
    fp = make_fp(9)
    broken = shelf.add("b.flac", fp, ("truncated",), quality_verdict="ok", **NEW)
    shelf.conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
        " VALUES (?, 'quality', 1, 'ok', ?)",
        (broken, json.dumps({"truncated": True})),
    )
    whole: dict[str, Any] = {
        "is_lossless": 0,
        "bitrate_kbps": 320,
        "cutoff_hz": 20000,
        "quality_verdict": "ok",
    }
    mp3 = shelf.add("b.mp3", fp, **whole)
    [u] = shelf.found()
    assert u["new"]["id"] == mp3 and "plays to the end" in u["gains"]
    assert u["level"] == "look"  # an MP3 for a lossless file: the user decides


def test_a_cut_off_file_never_replaces_a_whole_one(shelf: Shelf) -> None:
    old, _ = shelf.pair({}, {"problems": ("truncated",)})
    assert shelf.found() == []
    upgrades.want(shelf.conn, [old], True)
    [u] = upgrades.find(shelf.conn)
    assert u["level"] == "no" and u["against"] == ["The new file stops early."]


def test_wanted_list(shelf: Shelf) -> None:
    old, _new = shelf.pair()
    lone = shelf.add("lone.mp3", make_fp(50), title="Lone", quality_verdict="low_bitrate", **OLD)
    assert upgrades.want(shelf.conn, [old, lone, 999], True) == [old, lone]
    assert upgrades.want(shelf.conn, [old], True) == []  # there already: an undo leaves it
    shelf.found()
    by_id = {w["id"]: w for w in upgrades.wanted(shelf.conn)}
    assert by_id[old]["found"] == "ready" and by_id[lone]["found"] is None
    assert by_id[lone]["beatport"].endswith("q=A+Lone")
    assert upgrades.want(shelf.conn, [lone, 999], False) == [lone]
    assert [w["id"] for w in upgrades.wanted(shelf.conn)] == [old]


def test_a_plan_older_than_the_duplicates_moves_nothing(shelf: Shelf) -> None:
    old, new = shelf.pair()
    [u] = shelf.found()
    plan = actions.plan_quarantine(shelf.conn, [old], groups=[u["group_id"]])
    actions.record_plan(shelf.conn, plan)
    set_keeper(shelf.conn, u["group_id"], old)
    res = actions.apply_batch(shelf.conn, plan.batch_id)
    assert (res.done, res.failed) == (0, 1) and "copy to keep" in res.errors[0]["error"]
    plan = actions.plan_quarantine(shelf.conn, [old], groups=[u["group_id"]])
    actions.record_plan(shelf.conn, plan)
    shelf.conn.execute("DELETE FROM duplicate_groups")
    res = actions.apply_batch(shelf.conn, plan.batch_id)
    assert (res.done, res.failed) == (0, 1) and "searched again" in res.errors[0]["error"]
    assert (shelf.music / "Song 0.mp3").is_file() and new


# ---------------------------------------------------------------------- through the API


def test_swap_and_undo(isolated_app_home: Path, tmp_path: Path) -> None:
    paths = AppPaths.default()
    conn = open_database(paths.db_file)
    music = tmp_path / "Music"
    music.mkdir()
    shelf = Shelf(conn, music)
    old, new = shelf.pair({"problems": ("low_bitrate",)})
    shelf.pair({}, {"lufs": -20.0})
    find_duplicates(conn)
    file = music / "Song 0.mp3"
    content = file.read_bytes()
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        made = client.post("/api/playlists", json={"name": "Set", "track_ids": [old]},
                           headers=WRITE)  # fmt: skip
        assert made.status_code < 300, made.text
        in_list = "SELECT track_id FROM playlist_items"
        client.put("/api/upgrades/wanted", json={"track_ids": [old]}, headers=WRITE)
        items = client.get("/api/upgrades").json()["items"]
        assert [i["level"] for i in items] == ["ready", "look"]
        gid = items[0]["group_id"]
        plan = client.post(
            "/api/upgrades/plan", json={"group_ids": [gid, 9999]}, headers=WRITE
        ).json()
        assert plan["label"] == "Upgraded 1 song" and plan["count"] == 1
        assert any("left out" in w for w in plan["warnings"])
        res = client.post("/api/actions/apply", json={"plan_id": plan["plan_id"]}, headers=WRITE)
        wait_done(client, res.json()["job"]["id"])
        assert not file.exists() and (music / "New" / "Song 0.flac").is_file()
        after = client.get("/api/upgrades").json()
        assert after["done"] == {"files": 1, "was": {"low_bitrate": 1}}
        assert len(after["items"]) == 1 and client.get("/api/upgrades/wanted").json() == []
        rows = _playlist_tracks(conn, in_list)
        assert rows == [new]

        batch = res.json()["batch_id"]
        res = client.post(f"/api/actions/batches/{batch}/undo", json={}, headers=WRITE)
        wait_done(client, res.json()["job"]["id"])
        assert file.read_bytes() == content and _playlist_tracks(conn, in_list) == [old]
        after = client.get("/api/upgrades").json()
        assert after["done"]["files"] == 0 and len(after["items"]) == 2
        assert [w["id"] for w in client.get("/api/upgrades/wanted").json()] == [old]
        res = client.post("/api/upgrades/plan", json={"group_ids": [9999]}, headers=WRITE)
        assert res.status_code == 400
    conn.close()


def _playlist_tracks(conn: sqlite3.Connection, sql: str) -> list[int]:
    return [r[0] for r in conn.execute(sql)]


# ---------------------------------------------------------------------- from the safety review


def trio(shelf: Shelf, third: dict[str, Any], new: dict[str, Any] | None = None) -> list[int]:
    """An old MP3, a new FLAC and one more copy of the same sound; the FLAC is to be kept."""
    fp = make_fp(77)
    old = shelf.add("t.mp3", fp, title="T", quality_verdict="low_bitrate", **OLD)
    b = {"title": "T", "quality_verdict": "ok", **NEW, **(new or {})}
    flac = shelf.add("t.flac", noisy(fp, 0.01), **b)
    c = {"title": "T", "quality_verdict": "ok", **NEW, **third}
    more = shelf.add("t2.wav", noisy(fp, 0.01, 1), **c)
    find_duplicates(shelf.conn)
    [gid] = [r[0] for r in shelf.conn.execute("SELECT id FROM duplicate_groups")]
    set_keeper(shelf.conn, gid, flac)
    return [old, flac, more]


def test_a_copy_that_is_better_or_another_version_is_never_swept_along(shelf: Shelf) -> None:
    trio(shelf, {"cutoff_hz": 22000}, {"cutoff_hz": 19500})  # the third has more highs
    assert upgrades.find(shelf.conn) == []


def test_a_third_copy_of_another_version_keeps_the_group_out(shelf: Shelf) -> None:
    trio(shelf, {"mix": "Dub"})
    assert upgrades.find(shelf.conn) == []


def test_an_equal_third_copy_goes_too(shelf: Shelf) -> None:
    old, _, more = trio(shelf, {})
    [u] = upgrades.find(shelf.conn)
    assert u["level"] == "ready" and {o["id"] for o in u["old"]} == {old, more}


def test_a_sound_that_could_not_be_measured_is_not_ready(shelf: Shelf) -> None:
    shelf.pair({}, {"quality_verdict": "unknown", "cutoff_hz": None, "sample_rate": 22050})
    [u] = shelf.found()
    assert u["level"] == "look" and not u["gains"] and "couldn't be measured" in u["against"][0]


def _swap(shelf: Shelf, ids: list[int], gid: int) -> actions.ActionResult:
    plan = actions.plan_quarantine(shelf.conn, ids, groups=[gid])
    actions.record_plan(shelf.conn, plan)
    return actions.apply_batch(shelf.conn, plan.batch_id)


def test_confirmed_playlist_songs_follow_and_come_back(shelf: Shelf) -> None:
    old, new = shelf.pair()
    [u] = shelf.found()
    said = "SELECT track_id FROM playlist_decisions ORDER BY track_id"
    playlist_match.decide(shelf.conn, {"artist": "Odd", "title": "Name"}, old, "same")
    res = _swap(shelf, [old], u["group_id"])
    assert [r[0] for r in shelf.conn.execute(said)] == [old, new]
    actions.undo(shelf.conn, res.batch_id)
    assert [r[0] for r in shelf.conn.execute(said)] == [old]


def test_not_duplicates_said_after_the_plan_counts(shelf: Shelf) -> None:
    old, _ = shelf.pair()
    [u] = shelf.found()
    plan = actions.plan_quarantine(shelf.conn, [old], groups=[u["group_id"]])
    actions.record_plan(shelf.conn, plan)
    set_group_status(shelf.conn, u["group_id"], "ignored")
    res = actions.apply_batch(shelf.conn, plan.batch_id)
    assert (res.done, res.failed) == (0, 1) and "not duplicates" in res.errors[0]["error"]


def test_a_missing_third_copy_does_not_hold_the_edits_back(shelf: Shelf) -> None:
    old, new, more = trio(shelf, {})
    [gid] = [r[0] for r in shelf.conn.execute("SELECT id FROM duplicate_groups")]
    pid = own_playlists.create(shelf.conn, "Set", [old])
    shelf.conn.execute("UPDATE tracks SET status = 'missing' WHERE id = ?", (more,))
    res = _swap(shelf, [old], gid)
    assert (res.done, res.groups_resolved) == (1, 0)  # the missing one may come back
    rows = shelf.conn.execute("SELECT track_id FROM playlist_items WHERE playlist_id = ?", (pid,))
    assert [r[0] for r in rows] == [new]


def test_cues_that_cannot_follow_are_said(shelf: Shelf) -> None:
    old, _ = shelf.pair()
    [u] = shelf.found()
    cues.save(shelf.conn, old, [{"kind": "hot", "slot": 0, "time_ms": 1000, "color": "green"}], [])
    res = _swap(shelf, [old], u["group_id"])  # these files hold no sound to line up
    assert res.done == 1 and res.to_dict()["cues_left"] == 1


def test_the_duplicate_search_waits_for_moving_files(
    isolated_app_home: Path, tmp_path: Path
) -> None:
    paths = AppPaths.default()
    open_database(paths.db_file).close()
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        jobs.LIBRARY_LOCK.acquire()
        try:
            job = client.post("/api/jobs", json={"kind": "find_duplicates"}, headers=WRITE).json()
            time.sleep(1.0)
            assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "running"
        finally:
            jobs.LIBRARY_LOCK.release()
        assert wait_done(client, job["id"])["status"] == "completed"
