"""The Library's charts: counts per value under the current filters, and the song map."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import genres
from cratewise.core.explore import facets, song_map
from cratewise.core.tracks import TrackQuery, search_tracks
from cratewise.db import open_database

ROWS: list[tuple[Any, ...]] = [
    # bpm, key, energy, year, ext, lossless, verdict, genre tag, status
    (122.4, "8A", 0.05, 1999, "mp3", 0, "ok", "Deep House", "present"),
    (124.0, "8A", 0.55, 2020, "flac", 1, "fake_lossless", "Tech House", "present"),
    (124.3, "9A", 0.59, 2020, "wav", 1, "ok", "Deep House", "present"),
    (140.0, "3B", 1.0, 2021, "mp3", 0, "low_bitrate", None, "present"),
    (None, None, None, None, "mp3", 0, None, None, "present"),
    (124.0, "8A", 0.5, 2020, "mp3", 0, "ok", "Deep House", "missing"),
]


@pytest.fixture
def conn(isolated_app_home: Path) -> Iterator[sqlite3.Connection]:
    c = open_database(AppPaths.default().db_file)
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('M', 'm', 'now')")
    for i, row in enumerate(ROWS):
        c.execute(
            "INSERT INTO tracks (root_id, path, path_key, filename, bpm, key_camelot, energy,"
            " year, ext, is_lossless, quality_verdict, genre_tag, status)"
            " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f"M/{i}", f"m/{i}", f"{i}.x", *row),
        )
    genres.ensure_seeded(c)
    yield c
    c.close()


def _counts(result: dict[str, Any], chart: str) -> dict[Any, int]:
    return {x["value"]: x["n"] for x in result[chart]}


def _gid(conn: sqlite3.Connection, name: str) -> int:
    return int(conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()[0])


def test_counts_without_filters(conn: sqlite3.Connection) -> None:
    f = facets(conn, TrackQuery())
    assert f["total"] == 5  # the missing file isn't counted
    assert _counts(f, "bpm") == {122: 1, 124: 2, 140: 1}
    assert _counts(f, "key") == {"8A": 2, "9A": 1, "3B": 1}
    assert _counts(f, "energy") == {0: 1, 5: 2, 9: 1}  # a full 1.0 is in the last step
    assert _counts(f, "format") == {"mp3": 3, "flac": 1, "wav": 1}
    genre = _counts(f, "genre")
    assert genre[_gid(conn, "Deep House")] == 2
    assert genre[_gid(conn, "House")] == 3  # includes the genres below, each track once


def test_a_chart_ignores_its_own_filter_only(conn: sqlite3.Connection) -> None:
    f = facets(conn, TrackQuery(bpm_min=123, bpm_max=125))
    assert f["total"] == 2
    assert _counts(f, "bpm") == {122: 1, 124: 2, 140: 1}  # still offers the other tempos
    assert _counts(f, "key") == {"8A": 1, "9A": 1}
    assert _counts(f, "year") == {2020: 2}

    deep = facets(conn, TrackQuery(genres=[_gid(conn, "Deep House")], keys=["8A"]))
    assert deep["total"] == 1
    assert _counts(deep, "key") == {"8A": 1, "9A": 1}
    assert _counts(deep, "genre")[_gid(conn, "Tech House")] == 1


def test_energy_filter(conn: sqlite3.Connection) -> None:
    items, total = search_tracks(conn, TrackQuery(energy_min=0.5, energy_max=0.6, sort="bpm"))
    assert total == 2
    assert [t["bpm"] for t in items] == [124.0, 124.3]


def test_song_map_ignores_its_axes_and_samples(conn: sqlite3.Connection) -> None:
    m = song_map(conn, TrackQuery(bpm_min=200, energy_min=0.9))
    assert m["total"] == 4 and not m["sampled"]  # the track without tempo has no place
    assert m["dots"][0]["title"] == "0.x"  # no title: the file name
    assert [d["bpm"] for d in song_map(conn, TrackQuery(keys=["9A"]))["dots"]] == [124.3]
    few = song_map(conn, TrackQuery(), limit=2)
    assert few["sampled"] and len(few["dots"]) == 2 and few["total"] == 4


def test_api_takes_the_library_filters(conn: sqlite3.Connection) -> None:
    client = TestClient(create_app(paths=AppPaths.default()), base_url="http://127.0.0.1:8765")
    f = client.get("/api/tracks/facets", params={"key": "8A,9A", "energy_min": 0.5}).json()
    assert f["total"] == 2
    assert len(client.get("/api/tracks/map", params={"format": "flac"}).json()["dots"]) == 1
    assert client.get("/api/tracks", params={"energy_max": 0.1}).json()["total"] == 1
    assert client.get("/api/tracks/facets", params={"key": "99Z"}).status_code == 400
    assert client.get("/api/tracks/map", params={"key": "99Z"}).status_code == 400
