"""Sharing over the API: two separate programs exchange their libraries (M35)."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import share
from cratewise.db import open_database

from .test_share import add

HEADERS = {"X-Cratewise": "1"}


def program(folder: Path, artist: str) -> tuple[AppPaths, sqlite3.Connection]:
    paths = AppPaths(folder / "config", folder / "data", folder / "logs")
    conn = open_database(paths.db_file)
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    for i in range(3):
        add(conn, f"{i}.mp3", artist, f"Song {i}", bpm=120.0 + i)
    add(conn, "secret-folder.mp3", artist, "Named by the file", guessed=["title"])
    conn.commit()
    return paths, conn


@pytest.fixture
def two(tmp_path: Path) -> Iterator[tuple[TestClient, TestClient]]:
    a, b = program(tmp_path / "a", "Mira"), program(tmp_path / "b", "Oru")
    base = "http://127.0.0.1"
    with (
        TestClient(create_app(paths=a[0]), base_url=base, headers=HEADERS) as one,
        TestClient(create_app(paths=b[0]), base_url=base, headers=HEADERS) as other,
    ):
        yield one, other
    a[1].close()
    b[1].close()


def export(web: TestClient, name: str, **choice: Any) -> bytes:
    shown = web.post("/api/share/preview", json=choice).json()
    r = web.post("/api/share/file", json={"preview": shown["preview"], "name": name})
    assert r.status_code == 200, r.text
    return r.content


def receive(web: TestClient, data: bytes) -> dict[str, Any]:
    r = web.post("/api/friends/open", content=data)
    assert r.status_code == 202, r.text
    for _ in range(200):
        job = web.get(f"/api/jobs/{r.json()['job_id']}").json()
        if job["status"] in ("completed", "failed"):
            result: dict[str, Any] = job["result"]
            return result
        time.sleep(0.05)
    raise AssertionError("the job never ended")


def test_two_programs_exchange_their_libraries(
    two: tuple[TestClient, TestClient], tmp_path: Path
) -> None:
    mira, oru = two
    assert receive(oru, export(mira, "Mira ✨"))["state"] == "new"
    assert receive(mira, export(oru, "Oru"))["state"] == "new"
    (friend,) = oru.get("/api/friends").json()
    assert (friend["name"], friend["songs"]) == ("Mira ✨", 3)
    url = f"/api/friends/{friend['id']}"
    page = oru.get(f"{url}/tracks", params={"sort": "bpm", "desc": True, "limit": 2}).json()
    # The same names as in the preview: the page shows both with one table.
    assert set(page["items"][0]) == {
        "id",
        "have",
        "note",
        "my",
        "said",
        "wanted",
        "why",
        *share.SONG,
    }
    assert [t["title"] for t in page["items"]] == ["Song 2", "Song 1"] and page["total"] == 3
    assert oru.get(f"{url}/tracks", params={"sort": "path"}).status_code == 400
    assert oru.get("/api/tracks").json()["total"] == 4  # their own, unchanged
    assert receive(oru, export(mira, "Mira"))["state"] == "updated"

    assert oru.patch(url, json={"name": "M"}).json()[0]["name"] == "M"
    assert oru.delete(url).json() == []
    assert oru.delete(url).status_code == 404 and oru.patch(url, json={"name": "x"}).is_error
    assert not list((tmp_path / "b" / "data" / "friend-inbox").iterdir())


def test_the_file_is_what_the_preview_showed(two: tuple[TestClient, TestClient]) -> None:
    mira, _ = two
    shown = mira.post("/api/share/preview", json={}).json()
    assert (shown["songs"], shown["left_out"]) == (3, 1)
    url = f"/api/share/preview/{shown['preview']}"
    assert mira.get(url, params={"q": "song 1"}).json()["items"] == [
        {"artist": "Mira", "title": "Song 1", "bpm": 121.0, "format": "mp3"}
    ]
    left = mira.get(url, params={"left_out": True}).json()["items"]
    assert [x["title"] for x in left] == ["Named by the file"]
    mira.post("/api/share/preview", json={"genres": False})
    assert mira.get(url).status_code == 410  # an old preview can't be exported any more
    body = {"preview": shown["preview"], "name": "Mira"}
    assert mira.post("/api/share/file", json=body).status_code == 410
    assert mira.get("/api/share").json()["name"] == ""
    export(mira, "Mira")
    assert mira.get("/api/share").json()["name"] == "Mira"


def test_playlists_come_along_only_when_chosen(two: tuple[TestClient, TestClient]) -> None:
    mira, oru = two
    ids = [t["id"] for t in mira.get("/api/tracks").json()["items"]]
    pid = mira.post("/api/playlists", json={"name": "Warm"}).json()["id"]
    mira.post(f"/api/playlists/{pid}/tracks", json={"track_ids": [ids[2], ids[0]]})
    fid = receive(oru, export(mira, "Mira"))["friend"]
    assert oru.get(f"/api/friends/{fid}/about").json()["playlists"] == []
    receive(oru, export(mira, "Mira", playlists=[pid]))
    (lst,) = oru.get(f"/api/friends/{fid}/about").json()["playlists"]
    assert (lst["name"], lst["songs"]) == ("Warm", 2)
    q = {"playlist": lst["id"], "sort": "place"}
    got = oru.get(f"/api/friends/{fid}/tracks", params=q).json()
    want = [mira.get(f"/api/tracks/{i}").json()["title"] for i in (ids[2], ids[0])]
    assert [t["title"] for t in got["items"]] == want and got["total"] == 2


def test_bad_uploads(
    two: tuple[TestClient, TestClient], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    mira, _ = two
    out = receive(mira, b"not a library")
    assert out["state"] == "refused" and "isn't a shared" in out["why"]
    monkeypatch.setattr(share, "MAX_PACKED", 10)
    assert mira.post("/api/friends/open", content=b"x" * 11).status_code == 413
    assert mira.get("/api/friends").json() == []
    assert not list((tmp_path / "a" / "data" / "friend-inbox").iterdir())


def test_the_same_through_a_shared_folder(
    two: tuple[TestClient, TestClient], tmp_path: Path
) -> None:
    mira, oru = two
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    assert mira.get("/api/share").json()["folder"] is None  # off by default

    def start(web: TestClient, name: str, folder: Path = cloud) -> Any:
        shown = web.post("/api/share/preview", json={"genres": False}).json()["preview"]
        body = {"preview": shown, "name": name, "folder": str(folder)}
        return web.post("/api/share/folder", json=body)

    assert start(mira, "Mira", tmp_path / "nowhere").status_code == 400
    state = start(mira, "Mira").json()
    assert (state["folder"], state["file"], state["genres"]) == (
        str(cloud), "mira.cratewise-share", False,
    )  # fmt: skip
    (found,) = start(oru, "Oru").json()["found"]
    assert found["name"] == "Mira"
    fid = oru.post("/api/share/add", json={"file": found["file"]}).json()["friend"]
    assert oru.get(f"/api/friends/{fid}/tracks").json()["total"] == 3
    assert oru.post("/api/share/add", json={"file": "../x"}).status_code == 400

    assert mira.delete("/api/share/folder").json()["was"] == "removed"
    assert [p.name for p in cloud.iterdir()] == ["oru.cratewise-share"]
    assert oru.post("/api/share/look").json()["gone"] == [fid]


def test_compare_and_shopping_list(two: tuple[TestClient, TestClient]) -> None:
    mira, oru = two
    fid = receive(oru, export(mira, "Mira"))["friend"]
    url = f"/api/friends/{fid}"
    assert oru.get(f"{url}/compare").json() == {"counts": None, "fresh": False, "job": None}
    job = oru.post(f"{url}/compare").json()["job"]
    for _ in range(200):
        if oru.get(f"/api/jobs/{job}").json()["status"] == "completed":
            break
        time.sleep(0.05)
    state = oru.post(f"{url}/compare").json()  # nothing has changed: no second job
    assert (state["fresh"], state["job"]) == (True, None)
    assert (state["counts"]["missing"], state["counts"]["mine"]) == (3, 4)
    assert oru.get("/api/friends").json()[0]["counts"] == state["counts"]
    assert oru.get(f"{url}/mine", params={"q": "named"}).json()["total"] == 1
    assert oru.get(f"{url}/tracks", params={"have": "both"}).json()["total"] == 0
    assert oru.get(f"{url}/tracks", params={"have": "x"}).status_code == 400
    assert oru.get("/api/friends/99/compare").status_code == 404

    song = oru.get(f"{url}/tracks", params={"have": "theirs"}).json()["items"][0]
    say = f"{url}/tracks/{song['id']}/decision"
    got = oru.post(say, json={"track_id": 1, "verdict": "same"}).json()
    assert (got["song"]["have"], got["counts"]["missing"]) == ("owned", 2)
    got = oru.post(say, json={"track_id": 1, "verdict": "clear"}).json()
    assert (got["song"]["have"], got["counts"]["missing"]) == ("missing", 3)
    assert oru.post(say, json={"track_id": 1, "verdict": "x"}).status_code == 422
    assert oru.post(say, json={"track_id": 999, "verdict": "same"}).status_code == 404
    gone = f"{url}/tracks/999/decision"
    assert oru.post(gone, json={"track_id": 1, "verdict": "same"}).status_code == 404
    assert (song["have"], song["wanted"]) == ("missing", None)
    wish = {"friend": fid, "songs": [song["id"], song["id"]]}
    (one,) = oru.post("/api/wishlist", json=wish).json()["added"]
    assert oru.post("/api/wishlist", json=wish).json()["added"] == []
    assert oru.post("/api/wishlist", json={"friend": fid, "songs": [999]}).status_code == 404
    assert oru.get(f"{url}/tracks").json()["items"][0]["wanted"] == one
    assert oru.get("/api/wishlist/count").json() == {"songs": 1}
    (item,) = oru.get("/api/wishlist").json()
    assert (item["title"], item["from_name"], item["have"]) == ("Song 0", "Mira", "missing")
    assert item["beatport"].startswith("https://www.beatport.com/search?q=Mira+Song+0")
    assert oru.post("/api/wishlist/remove", json={"ids": [one]}).json() == []
    assert len(oru.post("/api/wishlist/restore", json={"ids": [one]}).json()) == 1
    oru.delete(url)  # the list stays when the friend goes
    assert len(oru.get("/api/wishlist").json()) == 1
