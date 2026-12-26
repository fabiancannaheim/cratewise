"""Identify online (M12, D-038): fingerprint compression, the accept / ask / reject
rules, values written as found values (never over a real tag or the user's value),
R1 (nothing online when switched off), R7 (shared speed limit), R8 (no keys in the
log), retries, the cache, the user's yes / no, covers and found ISRCs in playlist
matching. Everything runs against a local fake server (tests/fake_online.py)."""

from __future__ import annotations

import json
import random
import sqlite3
import subprocess
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths, Config, OnlineConfig, save_config
from cratewise.core import identify, keystore, online, values
from cratewise.core.binaries import find_tool
from cratewise.core.fpcompress import compress, decompress
from cratewise.core.library import add_root
from cratewise.core.playlist_match import build_index
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file
from tests.fake_online import FakeOnline, hit, serve

APP_KEY = "app-key-SECRET-1"
USER_KEY = "user-key-SECRET-2"
WRITE = {"X-Cratewise": "1"}
BASE = "http://127.0.0.1:8765"


# ---------------------------------------------------------------------- fixtures


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOnline]:
    with serve() as f:
        monkeypatch.setattr(online, "ACOUSTID_URL", f"{f.root}/acoustid/v2")
        monkeypatch.setattr(online, "MUSICBRAINZ_URL", f"{f.root}/mb")
        monkeypatch.setattr(online, "COVERART_URL", f"{f.root}/caa")
        monkeypatch.setattr(
            online, "SERVICES", {k: replace(s, interval_s=0.0) for k, s in online.SERVICES.items()}
        )
        monkeypatch.setenv(keystore.env_name("acoustid_client"), APP_KEY)
        monkeypatch.setenv(keystore.env_name("acoustid_user"), USER_KEY)
        yield f


@pytest.fixture
def paths() -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def music(tmp_path: Path) -> Path:
    m = tmp_path / "Music"
    m.mkdir()
    return m


@pytest.fixture
def conn(paths: AppPaths, music: Path) -> sqlite3.Connection:
    c = open_database(paths.db_file)
    add_root(c, music)
    return c


def on(**kw: bool) -> Config:
    cfg = Config()
    cfg.online = OnlineConfig(**{"acoustid": True, "musicbrainz": True, "coverart": True, **kw})
    return cfg


def fp(seed: int) -> np.ndarray[Any, np.dtype[np.uint32]]:
    return np.random.default_rng(seed).integers(0, 2**32, 300, dtype=np.uint64).astype(np.uint32)


def add(conn: sqlite3.Connection, music: Path, name: str, seed: int, **fields: Any) -> int:
    path = write_file(music / name, name.encode())
    fields.setdefault("has_artwork", 0)
    return insert_track(conn, 1, path, root=music, fingerprint=fp(seed), **fields)


def run(conn: sqlite3.Connection, paths: AppPaths, cfg: Config, **params: Any) -> dict[str, Any]:
    client = online.Client(conn, cfg.online, sleep=lambda s: None)
    return identify.run(conn, cfg, paths.data_dir, params, client=client)


def ident(conn: sqlite3.Connection, tid: int) -> sqlite3.Row:
    r: sqlite3.Row | None = conn.execute(
        "SELECT * FROM identifications WHERE track_id = ?", (tid,)
    ).fetchone()
    assert r is not None
    return r


def track(conn: sqlite3.Connection, tid: int) -> sqlite3.Row:
    r: sqlite3.Row | None = conn.execute("SELECT * FROM tracks WHERE id = ?", (tid,)).fetchone()
    assert r is not None
    return r


def found(conn: sqlite3.Connection, tid: int) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in conn.execute(
        "SELECT field, value FROM track_values WHERE track_id = ? AND source = 'musicbrainz'"
        " ORDER BY id",
        (tid,),
    ):
        out.setdefault(r["field"], []).append(r["value"])
    return out


def strobe(conn: sqlite3.Connection, music: Path, name: str = "strobe.mp3", **kw: Any) -> int:
    fields: dict[str, Any] = {
        "artist": "deadmau5", "title": "Strobe", "mix": "Radio Edit", "duration_s": 214.4,
    }  # fmt: skip
    fields.update(kw)
    seed = fields.pop("seed", 1)
    return add(conn, music, name, seed, **fields)


# ---------------------------------------------------------------------- fingerprint


def test_compress_round_trip() -> None:
    rng = random.Random(7)
    for n in (1, 2, 17, 500):
        raw = [rng.getrandbits(32) for _ in range(n)]
        raw[0] = 0 if n > 3 else raw[0]  # an all-zero value too
        algorithm, back = decompress(compress(raw))
        assert algorithm == 1 and back == raw


def test_compress_matches_fpcalc(tmp_path: Path) -> None:
    fpcalc = find_tool("fpcalc")
    if fpcalc is None:
        pytest.skip("fpcalc not available")
    rng = np.random.default_rng(3)
    t = np.arange(44_100 * 20) / 44_100
    x = 0.3 * np.sin(2 * np.pi * 220 * t) * (1 + np.sin(t)) + 0.05 * rng.standard_normal(t.size)
    pcm = (x * 32767).astype("<i2").tobytes()
    args = ["-json", "-format", "s16le", "-rate", "44100", "-channels", "1", "-"]
    raw = json.loads(subprocess.run([str(fpcalc), "-raw", *args], input=pcm,
                                    capture_output=True, check=True).stdout)  # fmt: skip
    plain = json.loads(subprocess.run([str(fpcalc), *args], input=pcm,
                                      capture_output=True, check=True).stdout)  # fmt: skip
    assert compress(raw["fingerprint"]) == plain["fingerprint"]


# ---------------------------------------------------------------------- R1


def test_nothing_goes_online_when_switched_off(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    strobe(conn, music)

    def no_network(*a: Any, **k: Any) -> Any:
        raise AssertionError("a request was made")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    with pytest.raises(online.ServiceOff):
        run(conn, paths, Config())  # all off
    with pytest.raises(online.ServiceOff):
        run(conn, paths, on(musicbrainz=False))
    # AcoustID off, MusicBrainz on: a file without ISRC isn't looked up at all, and is
    # left for later (not marked "not found")
    res = run(conn, paths, on(acoustid=False, coverart=False))
    assert res["skipped"] == 1
    assert conn.execute("SELECT COUNT(*) FROM identifications").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM request_log").fetchone()[0] == 0


# ---------------------------------------------------------------------- the rules


def test_clear_match_fills_gaps_but_never_replaces_a_tag(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music, album="Some Promo")
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    res = run(conn, paths, on())
    assert res["auto"] == 1 and res["lookups"] == 1
    i = ident(conn, tid)
    assert i["state"] == "auto" and i["recording_mbid"] == "rec-strobe"
    assert i["release_mbid"] == "rel-single"  # the single, not the compilation
    f = found(conn, tid)
    assert f["title"] == ["Strobe"] and f["mix"] == ["Radio Edit"]
    assert f["label"] == ["mau5trap"] and f["catalog_no"] == ["MAU5001"]
    assert f["year"] == ["2009"] and f["isrc"] == ["USUS11000001", "USUS11000099"]
    t = track(conn, tid)
    assert t["album"] == "Some Promo"  # the real tag stays
    assert t["label"] == "mau5trap" and t["year"] == 2009  # empty tags are filled
    assert json.loads(t["value_sources"])["label"] == "musicbrainz"
    # the keys went along, but never into the log (R8)
    assert fake.forms[0]["client"] == APP_KEY
    assert fake.forms[0]["user"] == USER_KEY
    assert fake.headers[0].get("Acoustid-User-Key") == USER_KEY
    log = json.dumps([dict(r) for r in conn.execute("SELECT * FROM request_log")])
    assert APP_KEY not in log and USER_KEY not in log
    assert "musicbrainz" in log and "acoustid" in log
    # a cover from the Cover Art Archive (the file has none)
    assert i["cover"] == "release-rel-single.jpg"
    assert (paths.data_dir / "online-covers" / i["cover"]).is_file()


def test_user_value_is_never_touched(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music)
    values.set_user_value(conn, [tid], "label", "My Label")
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    run(conn, paths, on())
    assert track(conn, tid)["label"] == "My Label"


def test_other_version_is_rejected(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = add(conn, music, "heyhey.mp3", 2, artist="Dennis Ferrer", title="Hey Hey",
              duration_s=400.2)  # fmt: skip
    fake.acoustid[400] = [hit("rec-heyhey-remix", 0.95)]
    res = run(conn, paths, on())
    assert res["rejected"] == 1
    i = ident(conn, tid)
    assert i["state"] == "rejected" and i["decided_at"] is None
    assert "another version" in i["reason"]
    assert found(conn, tid) == {}


def test_two_versions_ask_and_yes_writes_values(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = add(conn, music, "Track 01.mp3", 3, title="Track 01", duration_s=400.0)
    fake.acoustid[400] = [hit("rec-heyhey", 0.93), hit("rec-heyhey-remix", 0.91)]
    res = run(conn, paths, on())
    assert res["review"] == 1
    assert ident(conn, tid)["state"] == "review" and found(conn, tid) == {}
    assert identify.review_count(conn) == 1
    items = identify.review_items(conn)["items"]
    assert [c["mbid"] for c in items[0]["candidates"]] == ["rec-heyhey", "rec-heyhey-remix"]

    save_config(on(), paths.config_file)
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        assert client.get("/api/review/count").json()["identify"] == 1
        r = client.post("/api/identify/decide", headers=WRITE,
                        json={"track_ids": [tid], "recording_mbid": "rec-heyhey"})  # fmt: skip
        assert r.status_code == 200 and r.json() == {"decided": 1}
        ident_api = client.get(f"/api/tracks/{tid}/identity").json()
        assert ident_api["state"] == "accepted"
        assert ident_api["recording"]["title"] == "Hey Hey"
        assert ident_api["release"]["label"] == "Defected"
    t = track(conn, tid)
    assert t["title"] == "Hey Hey" and t["artist"] == "Dennis Ferrer"  # junk tag replaced
    assert found(conn, tid)["label"] == ["Defected"]
    assert "catalog_no" not in found(conn, tid)  # "[none]" isn't a catalogue number


def test_low_score_and_long_mix_are_not_matches(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    low = strobe(conn, music, "low.mp3", seed=4, duration_s=600.0)
    fake.acoustid[600] = [hit("rec-strobe", 0.5)]
    mix = strobe(conn, music, "mix.mp3", seed=5, duration_s=3600.0)
    fake.acoustid[3600] = [hit("rec-strobe", 0.95)]
    run(conn, paths, on())
    assert ident(conn, low)["state"] == "none"
    assert ident(conn, mix)["state"] == "rejected"
    assert "length differs" in ident(conn, mix)["reason"]


def test_copies_share_one_lookup_and_reruns_use_the_cache(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    a = strobe(conn, music, "a.mp3", seed=9)
    b = strobe(conn, music, "b.flac", seed=9)
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    res = run(conn, paths, on())
    assert res["tracks"] == 2 and res["lookups"] == 1 and res["auto"] == 2
    assert sum(c.endswith("/lookup") for c in fake.calls) == 1
    assert ident(conn, a)["state"] == ident(conn, b)["state"] == "auto"
    before = len(fake.calls)
    assert run(conn, paths, on())["tracks"] == 0  # nothing left to do
    res = run(conn, paths, on(), again=True)
    assert res["auto"] == 2 and len(fake.calls) == before  # all from the cache


def test_isrc_tag_needs_no_acoustid(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music, isrc="USUS11000001")
    res = run(conn, paths, on(acoustid=False))
    assert res["auto"] == 1
    assert ident(conn, tid)["via"] == "isrc"
    assert not any(c.endswith("/lookup") for c in fake.calls)


def test_the_users_no_is_final(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music)
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    run(conn, paths, on())
    assert track(conn, tid)["label"] == "mau5trap"
    assert identify.reject(conn, [tid]) == 1
    assert found(conn, tid) == {} and track(conn, tid)["label"] is None
    assert run(conn, paths, on(), again=True)["tracks"] == 0  # never asked again
    assert identify.forget(conn, [tid]) == 1  # unless the user asks for it
    assert run(conn, paths, on())["auto"] == 1


def test_missing_or_wrong_key_stops_the_job(
    conn: sqlite3.Connection,
    paths: AppPaths,
    music: Path,
    fake: FakeOnline,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    strobe(conn, music)
    fake.bad_key = True
    with pytest.raises(identify.KeyMissing, match="doesn't accept the application key"):
        run(conn, paths, on())
    fake.bad_key = False
    fake.error_in_answer = {"code": 21, "message": "user key required"}
    with pytest.raises(identify.KeyMissing, match="doesn't accept the user key"):
        run(conn, paths, on())
    fake.error_in_answer = None
    calls = len(fake.calls)
    monkeypatch.delenv(keystore.env_name("acoustid_user"))
    with pytest.raises(identify.KeyMissing, match="user key is missing"):
        run(conn, paths, on())
    monkeypatch.delenv(keystore.env_name("acoustid_client"))
    monkeypatch.setattr(keystore, "get_key", lambda name: None)
    with pytest.raises(identify.KeyMissing, match="application key is missing"):
        run(conn, paths, on())
    assert len(fake.calls) == calls  # stopped before asking anything
    # AcoustID switched off: no key needed (files with an ISRC are still looked up)
    assert run(conn, paths, on(acoustid=False))["tracks"] == 1


def test_bad_key_inside_a_normal_answer(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    strobe(conn, music)
    fake.error_in_answer = {"code": 4, "message": "invalid API key"}
    with pytest.raises(identify.KeyMissing, match="application key"):
        run(conn, paths, on())
    fake.error_in_answer = {"code": 3, "message": "invalid fingerprint"}
    errors: list[str] = []
    client = online.Client(conn, on().online, sleep=lambda s: None)
    res = identify.run(conn, on(), paths.data_dir, {}, client=client,
                       error=lambda msg, **kw: errors.append(msg))  # fmt: skip
    assert res["failed"] == 1 and "invalid fingerprint" in errors[0]


def test_check_key(conn: sqlite3.Connection, fake: FakeOnline) -> None:
    client = online.Client(conn, on().online)
    identify.check_acoustid_key(client)
    assert fake.forms[-1]["client"] == APP_KEY and "trackid" in fake.forms[-1]
    assert fake.forms[-1]["user"] == USER_KEY
    fake.bad_key = True
    with pytest.raises(identify.KeyMissing, match="doesn't accept"):
        identify.check_acoustid_key(client)
    with pytest.raises(online.ServiceOff):
        identify.check_acoustid_key(online.Client(conn, on(acoustid=False).online))


def test_busy_service_is_retried_and_slowed_down(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music)
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    fake.fail_next = 2
    run(conn, paths, on())
    assert ident(conn, tid)["state"] == "auto"
    statuses = [r[0] for r in conn.execute("SELECT status FROM request_log ORDER BY id")]
    assert statuses[:3] == [503, 503, 200]


def test_failed_lookup_is_tried_again_next_run(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music)
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    fake.fail_next = online.MAX_ATTEMPTS
    errors: list[str] = []
    client = online.Client(conn, on().online, sleep=lambda s: None)
    res = identify.run(conn, on(), paths.data_dir, {}, client=client,
                       error=lambda msg, **kw: errors.append(msg))  # fmt: skip
    assert res["failed"] == 1 and errors and ident(conn, tid)["state"] == "failed"
    assert run(conn, paths, on())["auto"] == 1


# ---------------------------------------------------------------------- R7, keys


def test_speed_limit_is_shared_through_the_database(
    paths: AppPaths, conn: sqlite3.Connection
) -> None:
    other = open_database(paths.db_file)
    assert online.reserve_slot(conn, "musicbrainz", 1.0) == 0
    wait = online.reserve_slot(other, "musicbrainz", 1.0)
    assert 0.8 < wait <= 1.0
    online.slow_down(conn, "musicbrainz", 30)
    assert online.reserve_slot(other, "musicbrainz", 1.0) > 25


def test_keys_from_store_or_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], str] = {}
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda s, n: store.get((s, n)))
    monkeypatch.setattr(keyring, "set_password", lambda s, n, v: store.__setitem__((s, n), v))
    monkeypatch.setattr(keyring, "delete_password", lambda s, n: store.pop((s, n)))
    monkeypatch.delenv(keystore.env_name("acoustid_client"), raising=False)
    assert keystore.key_source("acoustid_client") is None
    keystore.set_key("acoustid_client", "  abc123 ")
    assert keystore.get_key("acoustid_client") == "abc123"
    assert keystore.key_source("acoustid_client") == "store"
    monkeypatch.setenv(keystore.env_name("acoustid_client"), "fromenv")
    assert keystore.get_key("acoustid_client") == "fromenv"
    assert keystore.key_source("acoustid_client") == "env"
    with pytest.raises(keystore.KeyStoreError):
        keystore.set_key("acoustid_client", "has space")
    keystore.delete_key("acoustid_client")
    assert store == {}
    # a store that says "saved" but doesn't keep it is reported, not trusted
    monkeypatch.delenv(keystore.env_name("acoustid_client"))
    monkeypatch.setattr(keyring, "set_password", lambda s, n, v: None)
    with pytest.raises(keystore.KeyStoreError, match="didn't keep"):
        keystore.set_key("acoustid_client", "abc123")


def test_online_api_keys_and_status(monkeypatch: pytest.MonkeyPatch, paths: AppPaths) -> None:
    store: dict[str, str] = {}
    monkeypatch.setattr(keystore, "set_key", lambda n, v: store.__setitem__(n, v))
    monkeypatch.setattr(keystore, "key_source", lambda n: "store" if n in store else None)
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        st = client.get("/api/online").json()
        assert [s["enabled"] for s in st["services"]] == [False, False, False]
        assert st["keys"]["acoustid_client"]["set"] is None
        r = client.put(
            "/api/online/keys/acoustid_client", headers=WRITE, json={"value": "Zq9secret"}
        )
        assert r.json()["set"] == "store"
        assert "Zq9secret" not in json.dumps(client.get("/api/online").json()["keys"])
        assert (
            client.put("/api/online/keys/nope", headers=WRITE, json={"value": "k"}).status_code
            == 404
        )
        client.put("/api/settings", headers=WRITE, json={"online": {"acoustid": True}})
        st = client.get("/api/online").json()
        assert st["services"][0]["enabled"] is True
        assert st["identify"]["not_tried"] == 0


def test_identify_job_refused_right_away_without_key(
    monkeypatch: pytest.MonkeyPatch, paths: AppPaths
) -> None:
    monkeypatch.setattr(keystore, "get_key", lambda name: None)
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        job = {"kind": "identify", "params": {}}
        r = client.post("/api/jobs", headers=WRITE, json=job)
        assert r.status_code == 400 and "MusicBrainz" in r.json()["detail"]
        client.put("/api/settings", headers=WRITE,
                   json={"online": {"acoustid": True, "musicbrainz": True}})  # fmt: skip
        r = client.post("/api/jobs", headers=WRITE, json=job)
        assert r.status_code == 400 and "key is missing" in r.json()["detail"]
        r = client.post("/api/online/keys/check", headers=WRITE)
        assert r.status_code == 400 and "key is missing" in r.json()["detail"]
        client.put("/api/settings", headers=WRITE, json={"online": {"acoustid": False}})
        assert client.post("/api/jobs", headers=WRITE, json=job).status_code == 202


# ---------------------------------------------------------------------- uses


def test_found_isrcs_count_in_playlist_matching(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music, isrc="USUS11000001")
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    run(conn, paths, on())
    idx = build_index(conn)
    assert [t.id for t in idx.by_isrc["USUS11000099"]] == [tid]  # the second ISRC


def test_online_cover_is_served_when_the_file_has_none(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music)
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    run(conn, paths, on())
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        r = client.get(f"/api/tracks/{tid}/artwork?size=64")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    identify.reject(conn, [tid])
    assert identify.cover_file(conn, paths.data_dir, tid) is None


def test_identify_job_runs_through_the_api(
    conn: sqlite3.Connection, paths: AppPaths, music: Path, fake: FakeOnline
) -> None:
    tid = strobe(conn, music)
    fake.acoustid[214] = [hit("rec-strobe", 0.97)]
    save_config(on(), paths.config_file)
    with TestClient(create_app(paths=paths), base_url=BASE) as client:
        job = client.post("/api/jobs", headers=WRITE, json={"kind": "identify"}).json()
        import time

        for _ in range(200):
            j = client.get(f"/api/jobs/{job['id']}").json()
            if j["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert j["status"] == "completed", j
        assert j["result"]["auto"] == 1
    assert ident(conn, tid)["state"] == "auto"
