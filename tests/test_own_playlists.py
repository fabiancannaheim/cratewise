"""Own playlists (M22): edit them, survive a duplicate cleanup and its undo, export them."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, own_playlists, playlist_match, playlists
from cratewise.core.library import add_root
from cratewise.core.spotify import ItemInfo, PlaylistInfo
from cratewise.core.usb.library import gather
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file


@pytest.fixture
def paths() -> AppPaths:
    p = AppPaths.default()
    p.data_dir.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture
def conn(paths: AppPaths) -> sqlite3.Connection:
    return open_database(paths.db_file)


@pytest.fixture
def ids(conn: sqlite3.Connection, tmp_path: Path) -> list[int]:
    music = tmp_path / "Music"
    music.mkdir()
    root = add_root(conn, music)
    out = []
    for n, (title, mix) in enumerate(
        [("Alpha", None), ("Beta", None), ("Gamma", None), ("Alpha", "Radio Edit")]
    ):
        path = write_file(music / f"{n}.mp3", f"track {n}".encode())
        out.append(
            insert_track(
                conn, root.id, path, music, artist="Nora", title=title, mix=mix,
                duration_s=300.0 - n, bpm=120.0 + n,
            )
        )  # fmt: skip
    conn.commit()
    return out


@pytest.fixture
def client(paths: AppPaths, ids: list[int]) -> TestClient:
    return TestClient(
        create_app(paths=paths), base_url="http://127.0.0.1", headers={"X-Cratewise": "1"}
    )


def files(client: TestClient, pid: int) -> list[int | None]:
    items = client.get(f"/api/playlists/{pid}").json()["items"]
    return [it["match"]["track"] and it["match"]["track"]["id"] for it in items]


def group(conn: sqlite3.Connection, keeper: int, *others: int) -> int:
    cur = conn.execute(
        "INSERT INTO duplicate_groups (kind, confidence, keeper_track_id, keeper_source, status,"
        " created_at, updated_at) VALUES ('exact', 1, ?, 'auto', 'open', 'x', 'x')",
        (keeper,),
    )
    for tid in (keeper, *others):
        conn.execute(
            "INSERT INTO duplicate_members (group_id, track_id, score, reasons)"
            " VALUES (?, ?, 1, '[]')",
            (cur.lastrowid, tid),
        )
    conn.commit()
    return int(cur.lastrowid or 0)


def quarantine(conn: sqlite3.Connection, tracks: list[int], groups: list[int]) -> str:
    plan = actions.plan_quarantine(conn, tracks, groups=groups)
    actions.record_plan(conn, plan)
    assert actions.apply_batch(conn, plan.batch_id).failed == 0
    return plan.batch_id


def test_create_add_order_remove_rename_delete(client: TestClient, ids: list[int]) -> None:
    a, b, c, _ = ids
    r = client.post("/api/playlists", json={"name": "  Friday   warm-up ", "track_ids": [a]})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert (r.json()["name"], r.json()["source"]) == ("Friday warm-up", "own")
    r = client.post(f"/api/playlists/{pid}/tracks", json={"track_ids": [b, a, c, 9999]})
    assert r.json() == {"added": 2, "already": 1}
    assert files(client, pid) == [a, b, c]
    r = client.put(f"/api/playlists/{pid}/tracks", json={"positions": [2, 0, 1], "expected": 3})
    assert r.status_code == 200
    assert files(client, pid) == [c, a, b]
    r = client.put(f"/api/playlists/{pid}/tracks", json={"positions": [0, 2], "expected": 3})
    assert r.json()["track_count"] == 2
    assert files(client, pid) == [c, b]
    assert client.patch(f"/api/playlists/{pid}", json={"name": "Later"}).status_code == 200
    (listed,) = client.get("/api/playlists").json()
    assert (listed["name"], listed["counts"]["owned"]) == ("Later", 2)
    assert client.get(f"/api/tracks/{b}").json()["playlists"][0]["name"] == "Later"
    assert client.delete(f"/api/playlists/{pid}").status_code == 200
    assert client.get("/api/playlists").json() == []


def test_an_old_page_cannot_throw_tracks_out(client: TestClient, ids: list[int]) -> None:
    pid = client.post("/api/playlists", json={"name": "P", "track_ids": ids[:3]}).json()["id"]
    for body in (
        {"positions": [1, 0], "expected": 2},  # it showed two entries, there are three
        {"positions": [0, 0, 1], "expected": 3},
        {"positions": [0, 7], "expected": 3},
    ):
        assert client.put(f"/api/playlists/{pid}/tracks", json=body).status_code == 409
    assert files(client, pid) == ids[:3]


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_a_playlist_needs_a_sensible_name(client: TestClient, name: str) -> None:
    assert client.post("/api/playlists", json={"name": name}).status_code == 400


def spotify(conn: sqlite3.Connection) -> int:
    def song(title: str, mix: str | None = None) -> ItemInfo:
        return ItemInfo(external_id=title, artists=["Nora"], title=title, mix=mix, album=None,
                        isrc=None, duration_s=299.0, url=None, added_at=None)  # fmt: skip

    info = PlaylistInfo(source_id="s1", name="From Spotify", owner=None, track_count=3)
    return playlists.save_playlist(
        conn, "spotify", info, [song("Gamma"), song("Not owned"), song("Beta")]
    )


def test_own_copy_of_an_imported_playlist(
    conn: sqlite3.Connection, client: TestClient, ids: list[int]
) -> None:
    pid = spotify(conn)
    r = client.post("/api/playlists", json={"name": "Mine", "from_playlist": pid})
    assert files(client, r.json()["id"]) == [ids[2], ids[1]]
    # The imported one can't be changed.
    assert client.patch(f"/api/playlists/{pid}", json={"name": "x"}).status_code == 400
    r = client.post(f"/api/playlists/{pid}/tracks", json={"track_ids": [ids[0]]})
    assert r.status_code == 400
    assert client.get(f"/api/playlists/{pid}").json()["track_count"] == 3
    assert client.post("/api/playlists", json={"name": "x", "from_playlist": 99}).status_code == 404


def test_cleanup_switches_to_the_kept_copy_and_undo_goes_back(
    conn: sqlite3.Connection, client: TestClient, ids: list[int]
) -> None:
    a, b, c, _ = ids
    pid = own_playlists.create(conn, "Set", [a, b])
    gid = group(conn, c, a)  # Gamma is kept, Alpha goes
    batch = quarantine(conn, [a], [gid])
    assert files(client, pid) == [c, b]
    # A later search may drop the resolved group; the playlist must not depend on it.
    conn.execute("DELETE FROM duplicate_groups")
    conn.commit()
    assert files(client, pid) == [c, b]
    assert actions.undo(conn, batch).done == 1
    assert files(client, pid) == [a, b]


def test_a_file_that_is_gone_is_shown_as_missing_not_replaced_by_another_edit(
    conn: sqlite3.Connection, client: TestClient, ids: list[int]
) -> None:
    a, b, _, _radio = ids
    pid = own_playlists.create(conn, "Set", [a, b])
    batch = quarantine(conn, [a], [])
    assert files(client, pid) == [None, b]
    item = client.get(f"/api/playlists/{pid}").json()["items"][0]
    assert (item["title"], item["match"]["status"]) == ("Alpha", "missing")
    actions.undo(conn, batch)
    assert files(client, pid) == [a, b]
    conn.execute("DELETE FROM tracks WHERE id = ?", (a,))  # its music folder was removed
    conn.commit()
    assert client.get(f"/api/playlists/{pid}").json()["track_count"] == 2


def test_shows_the_tracks_present_details(conn: sqlite3.Connection, ids: list[int]) -> None:
    pid = own_playlists.create(conn, "Set", [ids[0]])
    conn.execute("UPDATE tracks SET title = 'Better name' WHERE id = ?", (ids[0],))
    conn.commit()
    (item,) = playlist_match.match_playlist(conn, pid)
    assert item["title"] == "Better name"


def test_usb_and_rekordbox_export_use_exactly_these_files(
    conn: sqlite3.Connection, client: TestClient, ids: list[int]
) -> None:
    a, b, _, radio = ids
    pid = own_playlists.create(conn, "Set", [radio, b, a])
    sel = gather(conn, [pid], uncertain=False)
    assert [Path(t.source).name for t in sel.tracks] == ["3.mp3", "1.mp3", "0.mp3"]
    text = client.get(f"/api/playlists/{pid}/export.m3u8").text
    assert [Path(x).name for x in text.splitlines() if not x.startswith("#")] == [
        "3.mp3", "1.mp3", "0.mp3",
    ]  # fmt: skip


def test_select_all_gives_every_filtered_track_in_list_order(
    client: TestClient, ids: list[int]
) -> None:
    query: dict[str, Any] = {"bpm_min": 121, "sort": "bpm", "desc": True}
    listed = [t["id"] for t in client.get("/api/tracks", params=query).json()["items"]]
    assert client.get("/api/tracks/ids", params=query).json() == listed == ids[:0:-1]
    assert client.get("/api/tracks/ids", params={"sort": "nonsense"}).status_code == 400


# ---------------------------------------------------------------------- suggested order (M32)


def test_suggested_order(client: TestClient, conn: sqlite3.Connection, ids: list[int]) -> None:
    for tid, bpm, key, energy in zip(
        ids, (120, 126, 122, 124), ("1A", "4A", "2A", "3A"), (0.1, 0.9, 0.3, 0.6), strict=True
    ):
        conn.execute(
            "UPDATE tracks SET bpm = ?, key_camelot = ?, energy = ? WHERE id = ?",
            (bpm, key, energy, tid),
        )
    conn.commit()
    pid = client.post("/api/playlists", json={"name": "Set", "track_ids": ids}).json()["id"]
    r = client.post(f"/api/playlists/{pid}/suggest-order", json={"shape": "build"}).json()
    assert r["positions"] == [0, 2, 3, 1]
    assert (r["before"]["key_clashes"], r["after"]["key_clashes"]) == (2, 0)
    assert files(client, pid) == ids  # only a suggestion

    body = {"positions": r["positions"], "expected": 4}
    assert client.put(f"/api/playlists/{pid}/tracks", json=body).status_code == 200
    assert files(client, pid) == [ids[0], ids[2], ids[3], ids[1]]

    conn.execute("UPDATE tracks SET status = 'missing' WHERE id = ?", (ids[0],))
    conn.commit()
    r = client.post(f"/api/playlists/{pid}/suggest-order", json={}).json()
    assert r["positions"][-1] == 0  # nothing known about it any more

    assert (
        client.post(f"/api/playlists/{pid}/suggest-order", json={"shape": "x"}).status_code == 422
    )
    assert client.post("/api/playlists/999/suggest-order", json={}).status_code == 400


def test_no_order_for_imported_playlists(client: TestClient, conn: sqlite3.Connection) -> None:
    pid = playlists.import_csv(conn, "Theirs", "Track Name,Artist Name(s)\nAlpha,Nora\n")
    r = client.post(f"/api/playlists/{pid}/suggest-order", json={})
    assert r.status_code == 400 and "Make your own copy" in r.json()["detail"]


def spotify_list(conn: sqlite3.Connection, number: str, titles: list[str]) -> int:
    items = [
        ItemInfo(external_id=f"{number}{n}", artists=["Nora"], title=t, mix=None,
                 album=None, isrc=None, duration_s=300.0 - n, url=None, added_at=None)
        for n, t in enumerate(titles)
    ]  # fmt: skip
    info = PlaylistInfo(
        source_id=number, name=f"List {number}", owner="x", description=None, url=None,
        image_url=None, snapshot_id="1", track_count=len(items),
    )  # fmt: skip
    return playlists.save_playlist(conn, "spotify", info, items)


def test_leaving_spotify_keeps_only_what_is_mine(
    conn: sqlite3.Connection, ids: list[int], client: TestClient
) -> None:
    """D-129: what came from Spotify goes; my files in it can become my own playlists."""
    spotify_list(conn, "a", ["Alpha", "Beta", "Nothing I have"])
    spotify_list(conn, "b", ["Nothing either"])
    spotify_list(conn, "c", ["Beta"])
    mine = own_playlists.create(conn, "Mine", [ids[2], ids[1]])  # has all of c already
    conn.execute(
        "INSERT INTO playlist_decisions (item_key, track_id, verdict, decided_at)"
        " VALUES ('sp:a0', ?, 'same', '2026')",
        (ids[0],),
    )
    conn.commit()

    gone = client.post("/api/spotify/disconnect", json={"keep": True}).json()
    assert (gone["deleted"], gone["made"]) == (3, 1)
    left = playlists.list_playlists(conn)
    assert [(p["source"], p["name"], p["track_count"]) for p in left] == [
        ("own", "List a", 2), ("own", "Mine", 2),
    ]  # fmt: skip
    # Nothing of Spotify's stays in the copy, and my answers stay.
    rows = conn.execute("SELECT external_id, url, track_id FROM playlist_items").fetchall()
    assert {r[0] for r in rows} == {None} and {r[1] for r in rows} == {None}
    assert conn.execute("SELECT COUNT(*) FROM playlist_decisions").fetchone()[0] == 1
    assert [i["track_id"] for i in playlist_match._items(conn, mine)] == [ids[2], ids[1]]


def test_leaving_spotify_without_copies_or_during_an_import(
    conn: sqlite3.Connection, ids: list[int], client: TestClient
) -> None:
    spotify_list(conn, "a", ["Alpha"])
    conn.execute(
        "INSERT INTO jobs (kind, status, params, created_at)"
        " VALUES ('spotify_import', 'running', '{}', '2026')"
    )
    conn.commit()
    assert client.post("/api/spotify/disconnect", json={"keep": False}).status_code == 400
    assert len(playlists.list_playlists(conn)) == 1  # nothing half done
    conn.execute("DELETE FROM jobs")
    conn.commit()
    gone = client.post("/api/spotify/disconnect", json={"keep": False}).json()
    assert (gone["deleted"], gone["made"]) == (1, 0) and playlists.list_playlists(conn) == []
