"""What a song can be measured by: its place in the own library, axes, landscape and filters."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers import sound as sound_analyzer
from cratewise.analyzers import waveform
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import dimensions, sound, traits
from cratewise.core.explore import song_map
from cratewise.core.labels import THEMES
from cratewise.core.tracks import DIMENSION_SQL, QueryError, TrackQuery, search_tracks, track_ids
from cratewise.db import open_database


@pytest.fixture
def conn(isolated_app_home: Path) -> Iterator[sqlite3.Connection]:
    c = open_database(AppPaths.default().db_file)
    c.execute("INSERT INTO library_roots (id, path, path_key, added_at) VALUES (1, 'M', 'm', '')")
    yield c
    c.close()


def add(conn: sqlite3.Connection, **values: object) -> int:
    n = int(conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]) + 1
    row = {
        "id": n, "root_id": 1, "path": f"M/{n}", "path_key": f"m/{n}", "filename": f"{n}.mp3",
        "status": "present", **values,
    }  # fmt: skip
    conn.execute(
        f"INSERT INTO tracks ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
        list(row.values()),
    )
    return n


def wave(low: list[int], rest: int = 0) -> bytes:
    a = np.array(low, np.uint8)
    b = np.full(len(low), rest, np.uint8)
    return waveform.to_blob(waveform.Waveform(300.0, False, a, a, b, b))


def ranks(conn: sqlite3.Connection, key: str) -> list[float | None]:
    return [r[0] for r in conn.execute(f"SELECT {key} FROM track_traits ORDER BY track_id")]


# ---------------------------------------------------------------- places in the library


def test_the_tuning_goes_below_zero(conn: sqlite3.Connection) -> None:
    for cents in (-31.8, -30, 0, 1, 4):
        add(conn, tuning=cents)
    axis = dimensions.axis(conn, dimensions.get("tuning"))
    assert axis.lo == -32.5 and axis.lo + axis.steps * axis.step >= 5
    low = search_tracks(conn, TrackQuery(dims=dimensions.parse(["tuning:-32.5:-27.5"])))
    assert low[1] == 2


def test_every_trait_is_a_column_and_a_dimension(conn: sqlite3.Connection) -> None:
    columns = [r[1] for r in conn.execute("PRAGMA table_info(track_traits)")]
    assert set(columns) == {"track_id", *traits.KEYS}
    assert set(dimensions.ALL) | {"sound_x", "sound_y"} == set(DIMENSION_SQL)


def test_a_place_compares_with_the_own_library(conn: sqlite3.Connection) -> None:
    # The models call all of them danceable; the places still tell them apart.
    for v in (0.991, 0.999, 0.995, None, 0.995):
        add(conn, danceability=v, lufs=-8.0)
    add(conn, danceability=0.1, status="missing")
    assert traits.update(conn) == 5
    assert ranks(conn, "danceability") == [0.0, 1.0, 0.5, None, 0.5]  # equal songs, equal place
    assert ranks(conn, "loudness") == [0.5] * 5
    add(conn, danceability=0.9)
    traits.update(conn)
    assert ranks(conn, "danceability")[0] == 0.25  # one new song moves the others


def test_themes_tempo_and_waveform_are_read(conn: sqlite3.Connection) -> None:
    for i in range(3):
        n = add(conn)
        themes = np.zeros(56, np.float32)
        themes[THEMES.index("dark")] = 0.1 * i
        heard = sound.Sound(
            values={c: 0.5 for c in sound.COLUMNS},
            embedding=np.ones(1280, np.float32),
            styles=np.zeros(400, np.float32),
            themes=themes,
        )
        blobs = [(n, "sound", sound_analyzer.pack(heard)), (n, "waveform", wave([80 * i] * 200))]
        conn.executemany("INSERT INTO track_blobs VALUES (?, ?, ?)", blobs)
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status, file_mtime_ns,"
            " ran_at, extra) VALUES (?, 'tempo_key', 1, 'ok', 0, '', ?)",
            (n, json.dumps({"energy_raw": {"onset_density": 9 - i, "brightness_hz": i}})),
        )
    traits.update(conn)
    assert ranks(conn, "dark") == ranks(conn, "bass") == ranks(conn, "bright") == [0, 0.5, 1]
    assert ranks(conn, "busy") == [1, 0.5, 0]


def test_the_shape_of_the_waveform() -> None:
    steady, ups = traits.wave_shape(wave([200] * 400)), traits.wave_shape(wave([200, 0] * 200))
    assert steady[1] == ups[1] == 0  # single beats aren't ups and downs
    assert steady[0] > ups[0]
    assert traits.wave_shape(wave([20] * 200 + [200] * 200))[1] > 0.1
    for broken in (None, b"", b"nonsense" * 9):
        assert np.isnan(traits.wave_shape(broken)).all()


def test_an_older_library_gets_its_places_once(conn: sqlite3.Connection) -> None:
    traits.ensure(conn)
    assert ranks(conn, "loudness") == []
    add(conn, bpm=124, lufs=-8)
    traits.ensure(conn)
    assert ranks(conn, "loudness") == [0.5]
    add(conn, bpm=124, lufs=-9)
    traits.ensure(conn)
    assert len(ranks(conn, "loudness")) == 1  # the next analysis does it


# ---------------------------------------------------------------- axes and the landscape


def test_an_axis_leaves_single_outliers_at_its_ends(conn: sqlite3.Connection) -> None:
    for v in [60, *([120, 121.4, 125, 130] * 60), 300]:
        add(conn, bpm=v, energy=0.5)
    a = dimensions.axis(conn, dimensions.get("bpm"))
    assert (a.lo, a.step, a.steps) == (119.5, 1, 11)
    land = dimensions.land(conn, TrackQuery(), "bpm", "energy")
    assert sum(c[2] for c in land["cells"]) == land["total"] == 242
    assert next(c for c in land["cells"] if c[0] == 0)[2] == 61  # with the song at 60 BPM


def test_axes_without_songs_or_with_songs_all_alike(conn: sqlite3.Connection) -> None:
    for d in dimensions.ALL.values():
        assert dimensions.axis(conn, d).steps >= dimensions.FEWEST_STEPS
    assert dimensions.land(conn, TrackQuery(), "bpm", "dark")["cells"] == []
    add(conn, breaks=0, year=3)
    assert dimensions.axis(conn, dimensions.get("breaks")).lo == -0.5  # never below nothing
    assert dimensions.axis(conn, dimensions.get("year")).steps == 6  # year 3 is a typo


def test_a_piece_holds_exactly_the_songs_it_says(conn: sqlite3.Connection) -> None:
    rng = np.random.default_rng(3)
    for i in range(300):
        # Many values on a border: 0.3 / 0.05 is 5.999… for a computer.
        add(conn, duration_s=15 * int(rng.integers(10, 40)), lufs=-int(rng.integers(5, 25)),
            genre_names="House, Techno" if i % 2 else None)  # fmt: skip
    add(conn, duration_s=300)
    traits.update(conn)
    conn.execute("UPDATE track_traits SET loudness = round(loudness * 20) / 20")
    land = dimensions.land(conn, TrackQuery(), "length", "loudness")
    assert (land["total"], land["missing"], land["genres"]) == (301, 1, ["", "House"])
    x, y = land["x"], land["y"]
    for i, j in {(c[0], c[1]) for c in land["cells"]}:
        dims = [
            (a["key"],
             None if n == 0 else a["lo"] + n * a["step"],
             None if n == a["steps"] - 1 else a["lo"] + (n + 1) * a["step"])
            for a, n in ((x, i), (y, j))
        ]  # fmt: skip
        found = search_tracks(conn, TrackQuery(dims=dims))[1]
        assert found == sum(c[2] for c in land["cells"] if c[:2] == [i, j])
        # The picture shows its own filter as a selection, not as a hole.
        assert dimensions.land(conn, TrackQuery(dims=dims), "length", "loudness") == land


def test_dots_have_a_place_in_three_directions(conn: sqlite3.Connection) -> None:
    for i in range(5):
        add(conn, bpm=120 + i, energy=i / 4, lufs=-i, year=None if i else 2020)
    traits.update(conn)
    m = song_map(conn, TrackQuery(), "bpm", "energy", "loudness", "energy")
    assert [d["at"][1] for d in m["dots"]] == [0, 0.25, 0.5, 0.75, 1]
    assert [d["at"][2] for d in m["dots"]] == [1, 0.75, 0.5, 0.25, 0]
    assert m["dots"][4]["tone"] == 1 and [a["key"] for a in m["axes"]] == [
        "bpm", "energy", "loudness",
    ]  # fmt: skip
    flat = song_map(conn, TrackQuery(), "bpm", "energy", "year")["dots"]
    assert [d["at"][2] is None for d in flat] == [False, True, True, True, True]
    with pytest.raises(QueryError):
        song_map(conn, TrackQuery(), "bpm", "energy", "bpm")


@pytest.mark.parametrize("text", ["dark", "dark:1", "dark:a:b", "dark:nan:", "nose:0:1", "a:b:c:d"])
def test_what_is_no_range(text: str) -> None:
    with pytest.raises(QueryError):
        dimensions.parse([text])


def test_over_the_api(conn: sqlite3.Connection) -> None:
    for i in range(4):
        add(conn, bpm=120 + i, energy=i / 3, lufs=-i)
    traits.update(conn)
    client = TestClient(create_app(paths=AppPaths.default()), base_url="http://127.0.0.1:8765")
    known = {d["key"]: d["known"] for d in client.get("/api/tracks/dimensions").json()}
    assert (known["bpm"], known["loudness"], known["dark"]) == (4, 4, 0)
    assert client.get("/api/tracks", params={"dims": "loudness:0.5:"}).json()["total"] == 2
    two = {"dims": "loudness:0.5:,bpm:120.5:"}
    assert client.get("/api/tracks", params=two).json()["total"] == 1
    assert client.get("/api/tracks/land", params={"y": "loudness"}).json()["total"] == 4
    assert client.get("/api/tracks/map", params={"z": "loudness"}).json()["total"] == 4
    heard = client.get("/api/tracks/1/sound").json()["traits"]
    assert [(t["name"], t["rank"]) for t in heard] == [("Loudness", 1)]
    for url in ("tracks?dims=nose:0:1", "tracks/land?x=bpm&y=bpm", "tracks/land?x=nose",
                "tracks/map?z=nose", "tracks/map?x=energy"):  # fmt: skip
        assert client.get(f"/api/{url}").status_code == 400, url


# ---------------------------------------------------------------- sorting, and columns


def _measured(conn: sqlite3.Connection) -> None:
    for dark, hz in ((0.2, 50.0), (None, None), (0.9, 40.0), (0.5, 60.0)):
        n = add(conn, kick_hz=hz)
        conn.execute("INSERT INTO track_traits (track_id, dark) VALUES (?, ?)", (n, dark))
    add(conn)  # nothing measured at all


def test_sorted_by_what_songs_are_measured_by(conn: sqlite3.Connection) -> None:
    _measured(conn)

    def order(sort: str, desc: bool) -> list[int]:
        rows, total = search_tracks(conn, TrackQuery(sort=sort, desc=desc))
        assert total == 5
        assert track_ids(conn, TrackQuery(sort=sort, desc=desc)) == [r["id"] for r in rows]
        return [r["id"] for r in rows]

    # Songs without a value come last, whichever way.
    assert order("dim_dark", True)[:3] == [3, 4, 1]
    assert order("dim_dark", False)[:3] == [1, 4, 3]
    assert order("dim_kick", True)[:3] == [4, 1, 3]
    assert "dims" not in search_tracks(conn, TrackQuery())[0][0]


def test_rows_bring_the_values_that_are_shown(conn: sqlite3.Connection) -> None:
    _measured(conn)
    rows, _ = search_tracks(conn, TrackQuery(sort="dim_dark", desc=True, show=["kick", "dark"]))
    assert rows[0]["dims"] == {"kick": 40.0, "dark": 0.9}
    assert rows[-1]["dims"] == {"kick": None, "dark": None}


@pytest.mark.parametrize("bad", ["nothing", "sound_x", "dark; DROP TABLE tracks"])
def test_unknown_measures_are_refused(conn: sqlite3.Connection, bad: str) -> None:
    add(conn)
    for query in (TrackQuery(sort=f"dim_{bad}"), TrackQuery(show=[bad])):
        with pytest.raises(QueryError):
            search_tracks(conn, query)
