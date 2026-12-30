"""Spotify connection and playlist import (M8), against a local fake Spotify."""

from __future__ import annotations

import time
import urllib.parse
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import playlist_export, playlists, spotify
from cratewise.db import open_database
from tests.fake_spotify import LIKED, FakeSpotify, running, track

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}


# ---------------------------------------------------------------------- pure helpers


@pytest.mark.parametrize(
    ("name", "title", "mix"),
    [
        ("Strobe - Radio Edit", "Strobe", "Radio Edit"),
        ("Hey Hey - Dennis Ferrer Remix", "Hey Hey", "Dennis Ferrer Remix"),
        ("Opus - Extended Mix", "Opus", "Extended Mix"),
        ("Gecko (Overdrive) - Radio Edit", "Gecko (Overdrive)", "Radio Edit"),
        ("Jóga (Ø Remix)", "Jóga", "Ø Remix"),
        ("Stay - Bonus", "Stay - Bonus", None),  # not a mix word
        ("Song 2", "Song 2", None),
        ("You & Me - Flume Remix", "You & Me", "Flume Remix"),
    ],
)
def test_split_spotify_title(name: str, title: str, mix: str | None) -> None:
    assert spotify.split_spotify_title(name) == (title, mix)


def test_pkce_challenge_matches_rfc_7636_example() -> None:
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert spotify.code_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert 43 <= len(spotify.make_verifier()) <= 128


def test_parse_item_accepts_old_and_2026_shapes() -> None:
    t = {"type": "track", "id": "x", "name": "Opus - Extended Mix", "duration_ms": 543_000,
         "artists": [{"name": "Eric Prydz"}], "external_ids": {"isrc": "SEXXX0000001"}}  # fmt: skip
    for shape in ({"track": t}, {"item": t, "track": True}):
        info = spotify.parse_item(shape)
        assert info is not None
        assert (info.title, info.mix, info.isrc, info.duration_s) == (
            "Opus", "Extended Mix", "SEXXX0000001", 543.0,
        )  # fmt: skip
    assert spotify.parse_item({"item": {"type": "episode", "name": "Podcast"}}) is None
    assert spotify.parse_item({"track": None}) is None


def test_login_store_states_are_single_use() -> None:
    store = spotify.LoginStore()
    url = store.start("cid", spotify.redirect_uri(8765))
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert q["redirect_uri"] == "http://127.0.0.1:8765/api/spotify/callback"
    assert q["code_challenge_method"] == "S256"
    assert set(q["scope"].split()) == set(spotify.SCOPES)
    assert store.take(q["state"]) is not None
    assert store.take(q["state"]) is None
    assert store.take("unknown") is None


def test_token_file_round_trip(tmp_path: Path) -> None:
    tok = spotify.Token("a", "r", time.time() + 100, "cid", user_name="DJ")
    spotify.save_token(tmp_path, tok)
    assert spotify.load_token(tmp_path) == tok
    assert spotify.delete_token(tmp_path)
    assert spotify.load_token(tmp_path) is None
    assert not spotify.delete_token(tmp_path)


# ---------------------------------------------------------------------- CSV


EXPORTIFY = (
    '"Track URI","Track Name","Artist Name(s)","Album Name","Duration (ms)","ISRC","Added At"\n'
    '"spotify:track:abc","Strobe - Radio Edit","deadmau5","For Lack","214000",'
    '"USUS11000001","2026-01-01"\n'
    '"spotify:track:def","Cola","CamelPhat,Elderbrook","Cola","226000","GBAAA1700001",""\n'
)


def test_parse_exportify_csv() -> None:
    items = playlists.parse_csv("﻿" + EXPORTIFY)
    assert [(i.title, i.mix, i.artists, i.isrc, i.duration_s) for i in items] == [
        ("Strobe", "Radio Edit", ["deadmau5"], "USUS11000001", 214.0),
        ("Cola", None, ["CamelPhat", "Elderbrook"], "GBAAA1700001", 226.0),
    ]
    assert items[0].url == "https://open.spotify.com/track/abc"


def test_parse_simple_csv_with_semicolons_and_minutes() -> None:
    items = playlists.parse_csv("Artist;Title;Length\nBicep;Glue (Original Mix);4:29\n")
    assert [(i.artists, i.title, i.mix, i.duration_s) for i in items] == [
        (["Bicep"], "Glue", "Original Mix", 269.0)
    ]


@pytest.mark.parametrize(
    ("text", "words"),
    [("", "empty"), ("Foo,Bar\n1,2\n", "title and an artist"), ("Artist,Title\n", "No tracks")],
)
def test_bad_csv_is_explained(text: str, words: str) -> None:
    with pytest.raises(playlists.PlaylistError, match=words):
        playlists.parse_csv(text)


def test_reimport_keeps_playlist_id(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "db.sqlite3")
    info = spotify.PlaylistInfo("pl0", "Old name", "DJ", 3, snapshot_id="a")
    items = playlists.parse_csv(EXPORTIFY)
    first = playlists.save_playlist(conn, "spotify", info, items)
    info.name, info.snapshot_id = "New name", "b"
    second = playlists.save_playlist(conn, "spotify", info, items[:1])
    assert first == second
    p = playlists.get_playlist(conn, first)
    assert p is not None and p["name"] == "New name" and p["track_count"] == 1
    assert len(p["items"]) == 1
    assert playlists.imported_spotify_ids(conn)["pl0"]["snapshot_id"] == "b"
    assert playlists.delete_playlist(conn, first)
    assert playlists.list_playlists(conn) == []


# ---------------------------------------------------------------------- API + fake Spotify


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeSpotify]:
    with running(FakeSpotify()) as f:
        monkeypatch.setattr(spotify, "ACCOUNTS_URL", f.accounts_url)
        monkeypatch.setattr(spotify, "API_URL", f.api_url)
        yield f


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def client(paths: AppPaths, fake: FakeSpotify) -> Iterator[TestClient]:
    with TestClient(create_app(paths=paths), base_url=BASE) as c:
        yield c


def connect(client: TestClient, fake: FakeSpotify) -> Any:
    r = client.put("/api/settings", json={"spotify": {"client_id": "my-client"}}, headers=WRITE)
    assert r.status_code == 200, r.text
    url = client.post("/api/spotify/login", headers=WRITE).json()["url"]
    assert url.startswith(fake.accounts_url + "/authorize?")
    code, state = fake.approve(url)
    resp = client.get(
        "/api/spotify/callback", params={"code": code, "state": state}, follow_redirects=False
    )
    assert resp.status_code == 303
    return resp.headers["location"]


def wait_done(client: TestClient, job_id: int) -> dict[str, Any]:
    end = time.monotonic() + 20
    while time.monotonic() < end:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in ("queued", "running", "paused"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def import_job(client: TestClient, params: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(
        "/api/jobs", json={"kind": "spotify_import", "params": params}, headers=WRITE
    )
    assert resp.status_code == 202, resp.text
    return wait_done(client, resp.json()["id"])


def test_connect_list_import_and_disconnect(
    client: TestClient, fake: FakeSpotify, paths: AppPaths
) -> None:
    status = client.get("/api/spotify/status").json()
    assert status["connected"] is False
    assert status["redirect_uri"] == "http://127.0.0.1:8765/api/spotify/callback"
    assert client.post("/api/spotify/login", headers=WRITE).status_code == 400  # no client id

    location = connect(client, fake)
    assert location == "/#/playlists?connected=DJ+Test"
    assert spotify.token_path(paths.data_dir).is_file()
    status = client.get("/api/spotify/status").json()
    assert (status["connected"], status["user"]) == (True, "DJ Test")

    lists = client.get("/api/spotify/playlists").json()
    assert [p["name"] for p in lists["items"]] == [
        "Liked Songs", "Playlist 0", "Playlist 1", "Playlist 2",
    ]  # fmt: skip
    assert lists["items"][0]["tracks"] == len(LIKED)

    fake.rate_limit_next = True  # Spotify says "slow down" once: the job waits and goes on
    job = import_job(client, {"playlists": ["pl0", "discover"], "liked": True})
    assert job["status"] == "completed", job
    assert job["result"]["failed"] == 1  # Spotify-made playlist: explained, not fatal
    errors = client.get(f"/api/jobs/{job['id']}/errors").json()["items"]
    assert "CSV" in errors[0]["error"]

    imported = client.get("/api/playlists").json()
    assert [(p["name"], p["track_count"]) for p in imported] == [
        ("Liked Songs", len(LIKED)), ("Playlist 0", 3),
    ]  # fmt: skip
    pl0 = next(p for p in imported if p["name"] == "Playlist 0")
    detail = client.get(f"/api/playlists/{pl0['id']}").json()
    assert [(i["artist"], i["title"], i["mix"], i["isrc"]) for i in detail["items"]] == [
        ("deadmau5", "Strobe", "Radio Edit", "USUS11000001"),
        ("Dennis Ferrer", "Hey Hey", "Dennis Ferrer Remix", None),
        ("Björk, Ø", "Jóga", "Ø Remix", "GBAAA9700001"),
    ]
    lists = client.get("/api/spotify/playlists").json()
    assert lists["items"][1]["imported_id"] == pl0["id"]

    assert client.delete(f"/api/playlists/{pl0['id']}", headers=WRITE).json() == {"deleted": True}
    gone = client.post("/api/spotify/disconnect", headers=WRITE).json()
    assert gone == {"removed": True, "deleted": 1, "made": 0}  # none of its songs is here
    assert client.get("/api/playlists").json() == []
    assert client.get("/api/spotify/status").json()["connected"] is False
    assert client.get("/api/spotify/playlists").status_code == 409


def test_expired_access_token_is_refreshed(client: TestClient, fake: FakeSpotify) -> None:
    connect(client, fake)
    fake.expire_next = True
    assert client.get("/api/spotify/playlists").status_code == 200
    assert fake.refreshes == 1


def test_old_playlist_route_still_works(client: TestClient, fake: FakeSpotify) -> None:
    connect(client, fake)
    job = import_job(client, {"playlists": ["old"]})
    assert job["status"] == "completed" and job["result"]["imported"][0]["tracks"] == 1


def test_forbidden_explains_user_management(client: TestClient, fake: FakeSpotify) -> None:
    connect(client, fake)
    fake.forbid = True
    resp = client.get("/api/spotify/playlists")
    assert resp.status_code == 400 and "User Management" in resp.json()["detail"]


def test_import_without_connection_fails_clearly(client: TestClient) -> None:
    job = import_job(client, {"liked": True})
    assert job["status"] == "failed"
    assert job["message"] == "Spotify isn't connected. Connect it in Settings."


def test_import_needs_something_to_import(client: TestClient) -> None:
    resp = client.post("/api/jobs", json={"kind": "spotify_import", "params": {}}, headers=WRITE)
    assert resp.status_code == 422


@pytest.mark.parametrize(
    ("params", "words"),
    [({"error": "access_denied"}, "didn't agree"), ({"code": "x"}, "too old or unknown")],
)
def test_callback_problems_return_to_the_app(
    client: TestClient, fake: FakeSpotify, params: dict[str, str], words: str
) -> None:
    client.put("/api/settings", json={"spotify": {"client_id": "cid"}}, headers=WRITE)
    url = client.post("/api/spotify/login", headers=WRITE).json()["url"]
    _code, state = fake.approve(url)
    query = {"state": state if "error" in params else "wrong", **params}
    resp = client.get("/api/spotify/callback", params=query, follow_redirects=False)
    assert resp.status_code == 303
    loc = urllib.parse.unquote_plus(resp.headers["location"])
    assert loc.startswith("/#/playlists?spotify_error=") and words in loc


def test_changed_client_id_needs_reconnect(client: TestClient, fake: FakeSpotify) -> None:
    connect(client, fake)
    client.put("/api/settings", json={"spotify": {"client_id": "other"}}, headers=WRITE)
    status = client.get("/api/spotify/status").json()
    assert (status["connected"], status["needs_reconnect"]) == (False, True)


def test_csv_import_api(client: TestClient) -> None:
    resp = client.post(
        "/api/playlists/import-csv", json={"name": "Discover Weekly", "text": EXPORTIFY},
        headers=WRITE,
    )  # fmt: skip
    assert resp.status_code == 201, resp.text
    assert (resp.json()["source"], resp.json()["track_count"]) == ("csv", 2)
    bad = client.post(
        "/api/playlists/import-csv", json={"name": "x", "text": "a,b\n"}, headers=WRITE
    )
    assert bad.status_code == 400


def test_matching_api(client: TestClient, paths: AppPaths, tmp_path: Path) -> None:
    from cratewise.core.library import add_root
    from tests.cleanup_helpers import insert_track, write_file

    music = tmp_path / "Music"
    music.mkdir()
    conn = open_database(paths.db_file)
    root = add_root(conn, music)
    strobe = insert_track(
        conn, root.id, write_file(music / "strobe.flac", b"x"), root=music,
        artist="deadmau5", title="Strobe", mix="Original Mix", duration_s=637.0,
    )  # fmt: skip
    conn.close()
    resp = client.post(
        "/api/playlists/import-csv", json={"name": "Mine", "text": EXPORTIFY}, headers=WRITE
    )
    pid = resp.json()["id"]

    (listed,) = client.get("/api/playlists").json()
    assert listed["counts"] == {"owned": 0, "owned_edit": 1, "uncertain": 0, "missing": 1}
    items = client.get(f"/api/playlists/{pid}").json()["items"]
    assert items[0]["match"]["status"] == "owned_edit"  # Strobe - Radio Edit: user's rule
    assert items[0]["match"]["track"]["id"] == strobe
    assert items[1]["match"]["status"] == "missing"  # Cola

    url = f"/api/playlists/{pid}/items/1/decision"
    resp = client.post(url, json={"track_id": strobe, "verdict": "same"}, headers=WRITE)
    assert resp.status_code == 200 and resp.json()["match"]["source"] == "user"
    resp = client.post(url, json={"track_id": strobe, "verdict": "clear"}, headers=WRITE)
    assert resp.json()["match"]["status"] == "missing"
    bad = client.post(url, json={"track_id": 999, "verdict": "same"}, headers=WRITE)
    assert bad.status_code == 404


# ---------------------------------------------------------------------- M10 refresh


def test_refresh_fetches_only_changed_playlists(client: TestClient, fake: FakeSpotify) -> None:
    connect(client, fake)
    first = import_job(client, {"playlists": ["pl0"], "liked": True})
    assert first["result"]["unchanged"] == [] and len(first["result"]["imported"]) == 2

    fake.calls.clear()
    job = import_job(client, {"playlists": ["pl0"], "liked": True, "only_changed": True})
    assert job["status"] == "completed", job
    assert sorted(job["result"]["unchanged"]) == ["Liked Songs", "Playlist 0"]
    assert job["result"]["imported"] == []
    assert not any(c.endswith("/pl0/items") for c in fake.calls)  # tracks not fetched

    # On Spotify: one song swapped in Playlist 0, one song newly liked.
    fake.playlists[0] = {**fake.playlists[0], "snapshot_id": "snap0-b"}
    fake.pl0_tracks = [fake.pl0_tracks[0], fake.pl0_tracks[2], track("t4", "New One", ["X"], None)]
    fake.liked.insert(
        0, {"added_at": "2026-12-24T20:00:00Z", "track": track("l-new", "Fresh", ["Y"], None)}
    )
    job = import_job(client, {"playlists": ["pl0"], "liked": True, "only_changed": True})
    got = {r["name"]: (r["tracks"], r["added"], r["removed"]) for r in job["result"]["imported"]}
    assert got == {"Playlist 0": (3, 1, 1), "Liked Songs": (len(LIKED) + 1, 1, 0)}
    assert job["result"]["unchanged"] == []


# ---------------------------------------------------------------------- M10 export


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Sunset Selection", "Sunset Selection.m3u8"),
        ('Peak: "Time" / 2026?', "Peak Time 2026.m3u8"),
        ("CON", "_CON.m3u8"),
        ("Über Ø 夜 🌙...", "Über Ø 夜 🌙.m3u8"),
        ("  ", "playlist.m3u8"),
    ],
)
def test_safe_filename(name: str, expected: str) -> None:
    assert playlist_export.safe_filename(name, "m3u8") == expected


def test_search_query_drops_plain_mixes() -> None:
    q = playlist_export.search_query
    assert q(["deadmau5"], None, "Strobe", "Radio Edit") == "deadmau5 Strobe"
    assert q([], "Dennis Ferrer, Kerri", "Hey Hey", "Dennis Ferrer Remix") == (
        "Dennis Ferrer Kerri Hey Hey Dennis Ferrer Remix"
    )
    assert playlist_export.beatport_search("Björk Jóga") == (
        "https://www.beatport.com/search?q=Bj%C3%B6rk+J%C3%B3ga"
    )


def test_export_m3u8_and_shopping_list(client: TestClient, paths: AppPaths, tmp_path: Path) -> None:
    from cratewise.core.library import add_root
    from tests.cleanup_helpers import insert_track, write_file

    music = tmp_path / "Mü sic"
    music.mkdir()
    conn = open_database(paths.db_file)
    root = add_root(conn, music)
    strobe_path = write_file(music / "Strobe ø.flac", b"x")
    insert_track(
        conn, root.id, strobe_path, root=music,
        artist="deadmau5", title="Strobe", mix="Original Mix", duration_s=637.0,
    )  # fmt: skip
    conn.close()
    pid = client.post(
        "/api/playlists/import-csv", json={"name": "Peak: Time", "text": EXPORTIFY}, headers=WRITE
    ).json()["id"]

    resp = client.get(f"/api/playlists/{pid}/export.m3u8")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("audio/x-mpegurl")
    assert "filename*=UTF-8''Peak%20Time.m3u8" in resp.headers["content-disposition"]
    assert (resp.headers["x-cratewise-tracks"], resp.headers["x-cratewise-skipped"]) == ("1", "0")
    assert resp.content.decode("utf-8").splitlines() == [
        "#EXTM3U",
        "#PLAYLIST:Peak: Time",
        "#EXTINF:637,deadmau5 - Strobe (Original Mix)",  # Spotify's Radio Edit: other edit owned
        str(strobe_path),
    ]

    missing = client.get(f"/api/playlists/{pid}/missing").json()
    (cola,) = missing["items"]
    assert (cola["position"], cola["label"]) == (1, "CamelPhat, Elderbrook \u2013 Cola")
    assert cola["beatport"].startswith("https://www.beatport.com/search?q=CamelPhat")
    assert cola["bandcamp"].endswith("&item_type=t")
    assert missing["text"] == "CamelPhat, Elderbrook \u2013 Cola\n"

    csv_resp = client.get(f"/api/playlists/{pid}/missing.csv")
    text = csv_resp.content.decode("utf-8")
    assert text.startswith("\ufeff#,Artist,Title,Mix,Album,Length,ISRC,Status")
    assert '2,"CamelPhat, Elderbrook",Cola,,Cola,3:46,GBAAA1700001,missing' in text
    assert "Peak%20Time%20-%20missing.csv" in csv_resp.headers["content-disposition"]

    strobe_path.unlink()  # moved away since the last scan: skipped, and said so
    resp = client.get(f"/api/playlists/{pid}/export.m3u8")
    assert (resp.headers["x-cratewise-tracks"], resp.headers["x-cratewise-skipped"]) == ("0", "1")
    assert client.get("/api/playlists/999/export.m3u8").status_code == 404
