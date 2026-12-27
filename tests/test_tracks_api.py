"""Library browsing API: track list filters/sort/search, detail, audio, stats, settings."""

import json
import shutil
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import desktop, preview
from cratewise.core.binaries import find_tool
from cratewise.core.library import add_root
from cratewise.core.tracks import QueryError, TrackQuery, fts_expression, search_tracks
from cratewise.db import open_database

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}

TRACKS: list[dict[str, Any]] = [
    {"artist": "Björk", "title": "Jóga", "mix": "Ø Remix", "bpm": 124.0, "key_camelot": "8A",
     "ext": "mp3", "is_lossless": 0, "quality_verdict": "low_bitrate", "year": 1997,
     "label": "One Little Indian", "genre_tag": "Electronic", "size_bytes": 8_000_000},
    {"artist": "Aumar", "title": "Guru", "bpm": 121.0, "key_camelot": "9A", "ext": "wav",
     "is_lossless": 1, "quality_verdict": "ok", "year": 2021, "label": "Afterlife",
     "genre_tag": "Melodic House", "size_bytes": 60_000_000},
    {"artist": "aumar", "title": "Other", "bpm": 128.0, "key_camelot": "8B", "ext": "flac",
     "is_lossless": 1, "quality_verdict": "fake_lossless", "year": 2019,
     "size_bytes": 30_000_000},
    {"artist": "Zed", "title": "No Analysis", "ext": "mp3", "is_lossless": 0,
     "size_bytes": 5_000_000},
    {"artist": "Gone", "title": "Missing File", "bpm": 122.0, "key_camelot": "3A",
     "ext": "mp3", "status": "missing"},
]  # fmt: skip


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def library(paths: AppPaths, tmp_path: Path) -> list[int]:
    music = tmp_path / "Music"
    music.mkdir()
    conn = open_database(paths.db_file)
    root = add_root(conn, music)
    ids = []
    for i, t in enumerate(TRACKS):
        row = {"status": "present", "mtime_ns": 1_600_000_000_000_000_000 + i, **t}
        path = music / f"{i:02d} {t['artist']} - {t['title']}.{t['ext']}"
        row |= {"root_id": root.id, "path": str(path), "path_key": str(path).lower(),
                "filename": path.name}  # fmt: skip
        cols = ", ".join(row)
        cur = conn.execute(
            f"INSERT INTO tracks ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values())
        )
        ids.append(int(cur.lastrowid or 0))
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status) VALUES"
        " (?, 'tempo_key', 4, 'ok'), (?, 'tempo_key', 4, 'ok'), (?, 'tempo_key', 4, 'failed')",
        (ids[0], ids[1], ids[2]),
    )
    conn.execute(
        "INSERT INTO issues (track_id, kind, severity, details, created_at)"
        " VALUES (?, 'fake_lossless', 'warning', '{\"cutoff_hz\": 16000}', 'now')",
        (ids[2],),
    )
    gid = conn.execute(
        "INSERT INTO duplicate_groups (kind, keeper_track_id, created_at)"
        " VALUES ('same_audio', ?, 'now')",
        (ids[1],),
    ).lastrowid
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id, score, reasons) VALUES (?, ?, ?, ?)",
        [(gid, ids[1], 0.9, '["lossless"]'), (gid, ids[2], 0.4, "[]")],
    )
    conn.commit()
    conn.close()
    return ids


@pytest.fixture
def client(paths: AppPaths) -> Iterator[TestClient]:
    with TestClient(create_app(paths=paths, start_jobs=False), base_url=BASE) as c:
        yield c


def titles(client: TestClient, **params: Any) -> list[str]:
    resp = client.get("/api/tracks", params=params)
    assert resp.status_code == 200, resp.text
    return [t["title"] for t in resp.json()["items"]]


# ---------------------------------------------------------------------- list


def test_default_list_shows_present_tracks_sorted_by_artist(
    client: TestClient, library: list[int]
) -> None:
    data = client.get("/api/tracks").json()
    assert data["total"] == 4
    # Case-insensitive artist sort, then id.
    assert [t["title"] for t in data["items"]] == ["Guru", "Other", "Jóga", "No Analysis"]
    assert "fingerprint" not in data["items"][0]


def test_search_ignores_accents_and_matches_word_prefixes(
    client: TestClient, library: list[int]
) -> None:
    assert titles(client, q="bjork") == ["Jóga"]
    assert titles(client, q="jog remix") == ["Jóga"]
    assert titles(client, q="aum") == ["Guru", "Other"]
    assert titles(client, q='"; DROP TABLE tracks; --') == []
    assert titles(client, q="!!!") == ["Guru", "Other", "Jóga", "No Analysis"]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"bpm_min": 122, "bpm_max": 126}, ["Jóga"]),
        ({"key": "8A,9A"}, ["Guru", "Jóga"]),
        ({"key": ["8a", "8B"]}, ["Other", "Jóga"]),
        ({"compatible_with": "8A"}, ["Guru", "Other", "Jóga"]),
        ({"compatible_with": "3A,9B"}, ["Guru", "Other"]),
        ({"format": "WAV,flac"}, ["Guru", "Other"]),
        ({"lossless": True}, ["Guru", "Other"]),
        ({"lossless": False}, ["Jóga", "No Analysis"]),
        ({"verdict": "fake_lossless"}, ["Other"]),
        ({"has_issues": True}, ["Other"]),
        ({"in_duplicates": True}, ["Guru", "Other"]),
        ({"in_duplicates": False}, ["Jóga", "No Analysis"]),
        ({"not_analyzed": True}, ["Other", "No Analysis"]),
        ({"year_min": 2000, "year_max": 2020}, ["Other"]),
        ({"label": "afterlife"}, ["Guru"]),
        ({"genre": "electronic"}, ["Jóga"]),
        ({"status": "missing"}, ["Missing File"]),
        ({"status": "present,missing", "bpm_min": 122, "bpm_max": 122}, ["Missing File"]),
    ],
)
def test_filters(
    client: TestClient, library: list[int], params: dict[str, Any], expected: list[str]
) -> None:
    assert titles(client, **params) == expected


def test_sorting_puts_empty_values_last(client: TestClient, library: list[int]) -> None:
    assert titles(client, sort="bpm") == ["Guru", "Jóga", "Other", "No Analysis"]
    assert titles(client, sort="bpm", desc=True) == ["Other", "Jóga", "Guru", "No Analysis"]
    # Camelot order: 8A, 8B, 9A (by number, then A before B).
    assert titles(client, sort="key") == ["Jóga", "Other", "Guru", "No Analysis"]
    assert titles(client, sort="size", desc=True)[0] == "Guru"


def test_ids_filter(client: TestClient, library: list[int]) -> None:
    assert titles(client, ids=f"{library[0]},{library[2]}") == ["Other", "Jóga"]
    assert client.get("/api/tracks", params={"ids": "1,x"}).status_code == 400


def test_paging(client: TestClient, library: list[int]) -> None:
    page = client.get("/api/tracks", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 4
    assert [t["title"] for t in page["items"]] == ["Jóga", "No Analysis"]


@pytest.mark.parametrize("params", [{"sort": "nope"}, {"key": "13A"}, {"compatible_with": "x"}])
def test_bad_filters_are_400(
    client: TestClient, library: list[int], params: dict[str, Any]
) -> None:
    resp = client.get("/api/tracks", params=params)
    assert resp.status_code == 400
    assert resp.json()["detail"]


def test_parallel_requests(client: TestClient, library: list[int]) -> None:
    # FastAPI may open a request's connection and run its endpoint in different threads.
    from concurrent.futures import ThreadPoolExecutor

    urls = ["/api/tracks/values/ext", "/api/stats", "/api/tracks", "/api/ui-settings"] * 10
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda u: client.get(u).status_code, urls))
    assert codes == [200] * len(urls)


def test_value_lists(client: TestClient, library: list[int]) -> None:
    formats = client.get("/api/tracks/values/ext").json()
    assert formats[0] == {"value": "mp3", "n": 2}
    assert client.get("/api/tracks/values/path").status_code == 404


def test_fts_expression() -> None:
    assert fts_expression("Björk  jóga") == '"Björk"* "jóga"*'
    assert fts_expression(" - ") is None


def test_unknown_sort_raises() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.raises(QueryError):
        search_tracks(conn, TrackQuery(sort="bogus"))


# ---------------------------------------------------------------------- detail


def test_track_detail(client: TestClient, library: list[int]) -> None:
    t = client.get(f"/api/tracks/{library[2]}").json()
    assert t["title"] == "Other"
    assert t["has_fingerprint"] is False and "fingerprint" not in t
    assert t["playlists"] == []
    assert t["analysis_runs"][0]["status"] == "failed"
    assert t["issues"][0]["details"] == {"cutoff_hz": 16000}
    (group,) = t["duplicate_groups"]
    assert group["keeper_track_id"] == library[1]
    assert [m["title"] for m in group["members"]] == ["Guru", "Other"]
    assert group["members"][0]["reasons"] == ["lossless"]
    assert client.get("/api/tracks/9999").status_code == 404


# ---------------------------------------------------------------------- stats


def test_stats(client: TestClient, library: list[int]) -> None:
    s = client.get("/api/stats").json()
    assert s["totals"]["tracks"] == 4
    assert s["totals"]["lossless"] == 2
    assert s["totals"]["analyzed"] == 3
    assert s["totals"]["size_bytes"] == 103_000_000
    assert {f["value"]: f["n"] for f in s["formats"]} == {"mp3": 2, "wav": 1, "flac": 1}
    bpm = {b["value"]: b["n"] for b in s["bpm"]}
    assert bpm[124] == 1 and bpm[122] == 0 and len(bpm) == 111
    assert s["problems"]["fake_lossless"] == 1
    assert s["problems"]["duplicate_groups"] == 1
    assert s["problems"]["reclaimable_bytes"] == 30_000_000  # the non-keeper
    assert s["problems"]["open_issues"] == 1
    assert s["year_added"] == [{"value": 2020, "n": 4}]


def test_stats_insights(client: TestClient, library: list[int]) -> None:
    s = client.get("/api/stats/insights").json()
    # Present: Jóga (mp3, low bitrate), Guru (ok, keeper), Other (fake lossless, extra
    # copy), No Analysis (not analyzed). Only Guru is clean.
    assert s["health"] == {"tracks": 4, "clean": 1, "extra_copies": 1, "not_analyzed": 1}
    assert {g["value"]: g["n"] for g in s["genres"]} == {"Electronic": 1, "Melodic House": 1}
    assert [x["value"] for x in s["labels"]] == ["Afterlife", "One Little Indian"]
    assert s["added_by_month"] == [{"value": "2020-09", "n": 4}]
    # Every analyzed track once: by energy step, and by its strongest genre (0 = none).
    bpm = {b["value"]: b["n"] for b in client.get("/api/stats").json()["bpm"] if b["n"]}
    for rows, at, n in ((s["tempo_energy"], 0, 2), (s["tempo_genre"], 1, 2)):
        per: dict[int, int] = {}
        for r in rows:
            per[r[at]] = per.get(r[at], 0) + r[n]
        assert per == bpm
    assert all(step is None or 0 <= step <= 4 for _, step, _ in s["tempo_energy"])
    assert sum(n for _, _, n in s["year_genre"]) == len(
        [t for t in client.get("/api/tracks").json()["items"] if t["year"] is not None]
    )


def test_stats_on_empty_library(client: TestClient) -> None:
    s = client.get("/api/stats").json()
    assert s["totals"]["tracks"] == 0
    assert s["formats"] == []


# ---------------------------------------------------------------------- audio


def _track_for(paths: AppPaths, src: Path, container: str, codec: str) -> int:
    conn = open_database(paths.db_file)
    root = add_root(conn, src.parent)
    cur = conn.execute(
        "INSERT INTO tracks (root_id, path, path_key, filename, ext, container, codec, mtime_ns)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
        (root.id, str(src), str(src).lower(), src.name, src.suffix[1:], container, codec),
    )
    conn.commit()
    conn.close()
    return int(cur.lastrowid or 0)


def test_audio_is_served_with_range_support(
    client: TestClient, paths: AppPaths, fixtures_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "lib" / "Björk – Jóga.mp3"
    src.parent.mkdir()
    shutil.copy(fixtures_dir / "formats" / "same_song_320.mp3", src)
    track_id = _track_for(paths, src, "mp3", "mp3")
    whole = client.get(f"/api/tracks/{track_id}/audio")
    assert whole.status_code == 200
    assert whole.headers["content-type"] == "audio/mpeg"
    assert whole.content == src.read_bytes()
    part = client.get(f"/api/tracks/{track_id}/audio", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206
    assert part.content == src.read_bytes()[100:200]


@pytest.mark.skipif(find_tool("ffmpeg") is None, reason="ffmpeg not available")
def test_aiff_is_converted_for_the_browser(
    client: TestClient, paths: AppPaths, fixtures_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "lib" / "same_song.aiff"
    src.parent.mkdir()
    shutil.copy(fixtures_dir / "formats" / "same_song.aiff", src)
    before = src.read_bytes()
    track_id = _track_for(paths, src, "aiff", "pcm_s16be")
    resp = client.get(f"/api/tracks/{track_id}/audio")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/flac"
    assert resp.content[:4] == b"fLaC"
    assert src.read_bytes() == before  # the library file is untouched
    cached = list((paths.data_dir / "preview-cache").glob("*.flac"))
    assert len(cached) == 1
    # Second request comes from the cache.
    assert client.get(f"/api/tracks/{track_id}/audio").content == resp.content


@pytest.mark.skipif(find_tool("ffmpeg") is None, reason="ffmpeg not available")
def test_proof_of_a_fake(client: TestClient, paths: AppPaths, fixtures_dir: Path) -> None:
    src = fixtures_dir / "formats" / "same_song_fake_lossless.wav"
    track_id = _track_for(paths, src, "wav", "pcm_s16le")
    data = client.get(f"/api/tracks/{track_id}/proof").json()
    assert len(data["hz"]) == len(data["db"]) > 200
    db = dict(zip(data["hz"], data["db"], strict=True))
    assert db[19050] < db[5050] - 30  # nothing above the fake file's ~16 kHz cutoff
    assert client.get("/api/tracks/9999/proof").status_code == 404


def test_audio_of_missing_file_is_404(client: TestClient, paths: AppPaths, tmp_path: Path) -> None:
    src = tmp_path / "lib" / "gone.mp3"
    src.parent.mkdir()
    track_id = _track_for(paths, src, "mp3", "mp3")
    assert client.get(f"/api/tracks/{track_id}/audio").status_code == 404
    assert client.get("/api/tracks/9999/audio").status_code == 404


@pytest.mark.parametrize(
    ("container", "codec", "ext", "expected"),
    [
        ("mp3", "mp3", "mp3", "audio/mpeg"),
        ("wav", "pcm_s24le", "wav", "audio/wav"),
        ("wav", "mp3", "wav", None),  # an MP3 hidden in a .wav
        ("aiff", "pcm_s16be", "aiff", None),
        ("mp4", "aac", "m4a", "audio/mp4"),
        ("mp4", "alac", "m4a", None),
        ("flac", "flac", "flac", "audio/flac"),
        (None, None, "mp3", "audio/mpeg"),
        (None, None, "aiff", None),
    ],
)
def test_direct_media_type(
    container: str | None, codec: str | None, ext: str, expected: str | None
) -> None:
    assert preview.direct_media_type(container, codec, ext) == expected


def test_preview_cache_is_pruned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preview, "CACHE_LIMIT_BYTES", 250)
    for i in range(4):
        (tmp_path / f"{i}-1.flac").write_bytes(b"x" * 100)
    keep = tmp_path / "3-1.flac"
    preview._prune(tmp_path, keep)
    assert len(list(tmp_path.glob("*.flac"))) == 2
    assert keep.exists()


# ---------------------------------------------------------------------- reveal


def test_reveal_runs_the_os_file_manager(
    client: TestClient, library: list[int], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[Any] = []
    popen = "cratewise.core.desktop.subprocess.Popen"
    monkeypatch.setattr(popen, lambda cmd, **kw: calls.append(cmd))
    resp = client.post(f"/api/tracks/{library[0]}/reveal", headers=WRITE)
    assert resp.status_code == 200
    assert len(calls) == 1
    assert client.post("/api/tracks/9999/reveal", headers=WRITE).status_code == 404
    assert client.post(f"/api/tracks/{library[0]}/reveal").status_code == 403  # no header


def test_reveal_commands() -> None:
    p = Path("/music/a b.mp3")
    assert desktop.reveal_command(p, "win32") == f'explorer /select,"{p}"'
    assert desktop.reveal_command(p, "darwin") == ["open", "-R", str(p)]
    assert desktop.reveal_command(p, "linux") == ["xdg-open", str(p.parent)]


# ---------------------------------------------------------------------- settings


def test_settings_roundtrip(client: TestClient, paths: AppPaths) -> None:
    s = client.get("/api/settings").json()
    assert s["config"]["analysis"]["workers"] == 0
    assert s["auto_workers"] >= 1
    assert set(s["binaries"]) == {"ffmpeg", "fpcalc"}
    resp = client.put("/api/settings", json={"analysis": {"workers": 2}}, headers=WRITE)
    assert resp.status_code == 200
    assert resp.json()["config"]["analysis"]["workers"] == 2
    assert resp.json()["config"]["analysis"]["analyze_seconds"] == 90  # kept
    assert "workers = 2" in paths.config_file.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "body",
    [{"analysis": {"workers": -1}}, {"analysis": {"typo": 1}}, {"nope": {}}, {"server": 5}],
)
def test_bad_settings_are_400(client: TestClient, paths: AppPaths, body: dict[str, Any]) -> None:
    assert client.put("/api/settings", json=body, headers=WRITE).status_code == 400
    assert not paths.config_file.exists()


def test_roots_api(client: TestClient, tmp_path: Path) -> None:
    music = tmp_path / "Mü sic"
    music.mkdir()
    resp = client.post("/api/roots", json={"path": str(music)}, headers=WRITE)
    assert resp.status_code == 201
    root = resp.json()
    assert root["path"] == str(music) and root["enabled"] is True
    assert client.post("/api/roots", json={"path": str(music)}, headers=WRITE).status_code == 400
    missing = {"path": str(tmp_path / "nope")}
    assert client.post("/api/roots", json=missing, headers=WRITE).status_code == 400
    resp = client.patch(f"/api/roots/{root['id']}", json={"enabled": False}, headers=WRITE)
    assert resp.json()["enabled"] is False
    assert client.get("/api/roots").json()[0]["enabled"] is False
    resp = client.delete(f"/api/roots/{root['id']}", headers=WRITE)
    assert resp.json() == {"forgotten_tracks": 0}
    assert music.is_dir()  # only forgotten, never deleted
    assert client.delete(f"/api/roots/{root['id']}", headers=WRITE).status_code == 404


def test_ui_settings(client: TestClient) -> None:
    assert client.get("/api/ui-settings").json() == {}
    cols = {"visible": ["artist", "title"], "widths": {"artist": 200}}
    assert client.put("/api/ui-settings/columns", json=cols, headers=WRITE).status_code == 200
    client.put("/api/ui-settings/saved_filters", json=[{"name": "peak"}], headers=WRITE)
    assert client.get("/api/ui-settings").json() == {
        "columns": cols,
        "saved_filters": [{"name": "peak"}],
    }
    assert json.loads(json.dumps(cols)) == cols


def test_folder_picker(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / "A").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "file.mp3").write_bytes(b"")
    data = client.get("/api/fs/folders", params={"path": str(tmp_path)}).json()
    assert [f["name"] for f in data["folders"]] == ["A", "b"]
    assert data["parent"] == str(tmp_path.parent)
    start = client.get("/api/fs/folders").json()
    assert start["folders"][0]["name"] == "Home"
    if sys.platform == "win32":
        assert any(f["path"].endswith(":\\") for f in start["folders"])
    assert client.get("/api/fs/folders", params={"path": "relative"}).status_code == 400
    missing = {"path": str(tmp_path / "nope")}
    assert client.get("/api/fs/folders", params=missing).status_code == 404


def test_only_estimated_formats_are_converted_for_cues() -> None:
    assert not preview.seeks_exactly("mp3", "mp3")
    assert not preview.seeks_exactly(None, "mp3")
    assert preview.seeks_exactly("flac", "flac")
    assert preview.seeks_exactly("wav", "wav")


def test_songs_with_and_without_cues(client: TestClient, library: list[int]) -> None:
    ids = {t["title"]: t["id"] for t in client.get("/api/tracks").json()["items"]}
    assert client.get("/api/cues/counts").json() == {}
    cue = {"kind": "hot", "slot": 0, "time_ms": 5, "color": "green"}
    more = [cue, {**cue, "slot": 1, "time_ms": 9}]
    client.put(
        f"/api/tracks/{ids['Jóga']}/cues", json={"cues": [cue]}, headers={"X-Cratewise": "1"}
    ).raise_for_status()
    client.put(
        f"/api/tracks/{ids['Other']}/cues", json={"cues": more}, headers={"X-Cratewise": "1"}
    ).raise_for_status()
    assert titles(client, has_cues=True) == ["Other", "Jóga"]
    assert titles(client, has_cues=False) == ["Guru", "No Analysis"]
    assert titles(client, sort="cues")[:2] == ["Jóga", "Other"]
    assert titles(client, sort="cues", desc=True)[:2] == ["Other", "Jóga"]
    assert client.get("/api/cues/counts").json() == {str(ids["Jóga"]): 1, str(ids["Other"]): 2}
