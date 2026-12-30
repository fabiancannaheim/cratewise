"""Beat grids set by hand (M39, D-147): exact, for changing tempo too, and nobody but the user
changes them."""

from __future__ import annotations

import sqlite3
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.fileinfo import FileInfo
from cratewise.analyzers.kick import KickAnalyzer
from cratewise.analyzers.song_parts import SongParts
from cratewise.analyzers.tempo_key import TempoKey
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, grids
from cratewise.core import own_playlists as own
from cratewise.core.pipeline import run_analysis
from cratewise.core.scanner import scan
from cratewise.core.usb import anlz, grid, library, rekordbox
from cratewise.core.usb.export import Analysis

from .test_cues import (  # noqa: F401 (fixtures)
    HEADERS,
    RATE,
    _pair,
    _quarantine,
    add,
    beat,
    conn,
    paths,
    write,
)

THREE = [[500.0, 120.0, 1], [20_500.0, 90.5, 1], [40_000.0, 174.0, 3]]


def ms(sections: Any, seconds: float) -> list[tuple[int, int]]:
    return grids.in_ms(grids.clean(sections), seconds)


def bpm_of(c: sqlite3.Connection, tid: int) -> float | None:
    value: float | None = c.execute("SELECT bpm FROM tracks WHERE id = ?", (tid,)).fetchone()[0]
    return value


# ---------------------------------------------------------------------- the beats


def test_one_tempo_counts_both_ways_from_any_beat() -> None:
    assert ms([[10_250, 120, 3]], 2) == [(250, 3), (750, 4), (1250, 1), (1750, 2)]
    # A hair before the start is still the first beat, as when a grid is found.
    assert ms([[-10, 120, 1]], 1) == [(0, 1), (490, 2), (990, 3)]
    assert ms([[-30, 120, 1]], 1)[0] == (470, 2)


def test_no_drift_over_a_long_song() -> None:
    got = ms([[7.5, 127.93, 1]], 3600)
    n = len(got) - 1
    assert n > 7600 and abs(got[-1][0] - (7.5 + n * 60_000 / 127.93)) <= 0.5


def test_every_section_has_its_own_tempo_and_its_own_one() -> None:
    got = ms(THREE, 60)
    at = dict(got)
    assert (at[500], at[20_500], at[40_000]) == (1, 1, 3)
    before = [t for t, _ in got if t < 20_500]
    assert before[-1] == 20_000  # up to the change, and none twice
    gaps = [b[0] - a[0] for a, b in pairwise(got) if a[0] >= 40_000]
    assert {round(g) for g in gaps} <= {344, 345}
    # The last beat before a change stands at least half a beat away from it.
    assert min(b[0] - a[0] for a, b in pairwise(got)) >= 344


@pytest.mark.parametrize(
    "bad",
    [[], [[0, 0, 1]], [[0, 5, 1]], [[0, 500, 1]], [[0, 120, 5]], [[0, float("nan"), 1]],
     [[0, 120]], [[0, 120, 1], [100, 120, 1]], [[1e12, 120, 1]]],
)  # fmt: skip
def test_nonsense_is_refused(bad: list[list[float]]) -> None:
    with pytest.raises(grids.GridError):
        grids.clean(bad)


def test_the_main_tempo_is_the_longest() -> None:
    s = grids.clean(THREE)
    assert grids.main_bpm(s, 50) == 120
    assert grids.main_bpm(s, 200) == 174


def test_rekordbox_beats_become_sections() -> None:
    s = grids.clean(THREE)
    again = grids.of_beats(grids.beats(s, 60))
    assert [x[1] for x in again] == [120, 90.5, 174]
    assert ms(again, 60) == grids.in_ms(s, 60)


# ---------------------------------------------------------------------- kept


def test_the_bpm_follows_and_comes_back(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    tid = add(conn, tmp_path / "music" / "a.wav", bpm=85.0, duration_s=60.0)
    grids.save(conn, tid, [[100, 170, 1]])
    assert bpm_of(conn, tid) == 170
    grids.save(conn, tid, [[100, 128.004, 1]])
    assert bpm_of(conn, tid) == 128
    grids.save(conn, tid, None)
    assert bpm_of(conn, tid) == 85 and grids.of_track(conn, tid) is None


def test_two_windows(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    tid = add(conn, tmp_path / "music" / "a.wav", bpm=120.0)
    grids.save(conn, tid, [[100, 120, 1]], None, check=True)
    with pytest.raises(grids.GridChanged):
        grids.save(conn, tid, [[200, 120, 1]], None, check=True)
    grids.save(conn, tid, [[200, 120, 1]], [[100, 120, 1]], check=True)


def test_a_new_analysis_and_a_moved_file_leave_it_alone(
    conn: sqlite3.Connection,  # noqa: F811
    tmp_path: Path,
) -> None:
    file = write(tmp_path / "music" / "a.wav", beat())
    scan(conn)
    [tid] = [r[0] for r in conn.execute("SELECT id FROM tracks")]
    use = [FileInfo(), TempoKey(), SongParts(), KickAnalyzer()]
    run_analysis(conn, use, also=("parts", "kick"), workers=1)
    found = bpm_of(conn, tid)
    assert found == pytest.approx(125, abs=0.5)
    mine = grids.save(conn, tid, [[240, 62.5, 1]])
    due = "SELECT analyzer FROM analysis_runs WHERE version = 0 ORDER BY 1"
    assert [r[0] for r in conn.execute(due)] == ["kick", "parts"]
    file.rename(file.with_name("ü.wav"))
    scan(conn)
    run_analysis(conn, use, also=("parts", "kick"), workers=1, force=True)
    assert conn.execute("SELECT filename FROM tracks").fetchall()[0][0] == "ü.wav"
    assert grids.of_track(conn, tid) == mine and bpm_of(conn, tid) == 62.5
    assert conn.execute(due).fetchall() == []
    grids.save(conn, tid, None)
    assert bpm_of(conn, tid) == found


def test_it_follows_to_the_kept_copy_and_goes_back(
    conn: sqlite3.Connection,  # noqa: F811
    tmp_path: Path,
) -> None:
    late = np.concatenate([np.zeros(round(0.026 * RATE), np.float32), beat()])
    keep, gone = _pair(conn, tmp_path, late)
    mine = grids.save(conn, gone, [[100, 125, 1], [20_000, 100, 1]])
    batch = _quarantine(conn, gone)
    got = grids.of_track(conn, keep)
    assert got and [s.at_ms for s in got] == pytest.approx([126, 20_026], abs=1)
    actions.undo(conn, batch)
    assert grids.of_track(conn, keep) is None and grids.of_track(conn, gone) == mine
    kept = grids.save(conn, keep, [[1, 99, 1]])
    _quarantine(conn, gone)
    assert grids.of_track(conn, keep) == kept  # its own one stays


# ---------------------------------------------------------------------- the stick


@pytest.mark.parametrize("late", [0.0, 0.0512])
def test_the_stick_has_it_to_the_millisecond(
    conn: sqlite3.Connection,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    late: float,
) -> None:
    song = write(tmp_path / "music" / "a.wav", beat(60))
    tid = add(conn, song, bpm=125.0, duration_s=60.0)
    pid = own.create(conn, "Set", [tid])
    monkeypatch.setattr(grid, "mp3_offset_s", lambda _: late)
    analyser = library._make_analyser(rekordbox.Library())

    def export() -> tuple[str, Analysis]:
        [t] = library.gather(conn, [pid], False, analyser).tracks
        assert t.analyse
        return t.analysis_key, t.analyse()

    key, before = export()
    assert before.grid == "own"
    grids.save(conn, tid, THREE)
    new, a = export()
    assert new != key and a.grid == "hand" and a.bpm == 120
    made = anlz.build("/a.wav", a.samples, a.rate, a.beats, len(a.samples))
    on_stick = anlz.read_beats(dict(anlz.read_tags(made.dat))["PQTZ"])
    at = {round(b.time_s * 1000): (b.beat_in_bar, b.bpm) for b in on_stick}
    shift = round(late * 1000)
    assert at[500 + shift] == (1, 120)
    assert at[20_500 + shift] == (1, 90.5)
    assert at[40_000 + shift] == (3, 174)
    mine = [(round(t + late * 1000), n) for t, n in ms(THREE, 60)]
    theirs = [(round(b.time_s * 1000), b.beat_in_bar) for b in on_stick]
    assert len(set(theirs)) == len(theirs)
    for t, n in mine[:-1]:
        assert any(abs(t - u) <= 1 and n == m for u, m in theirs), t
    grids.save(conn, tid, None)
    assert export()[0] == key


# ---------------------------------------------------------------------- the server


def test_api(paths: AppPaths, conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    tid = add(conn, write(tmp_path / "music" / "a.wav", beat()), bpm=125.0, duration_s=40.0)
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS) as web:
        url = f"/api/tracks/{tid}"
        first = web.get(f"{url}/beats").json()
        assert first["grid"] == "own" and len(first["sections"]) == 1
        # What correcting starts from gives the very same beats.
        assert ms(first["sections"], first["seconds"]) == [tuple(b) for b in first["beats"]]
        r = web.put(f"{url}/grid", json={"sections": THREE, "was": None})
        kept = [[0, 120, 4], *THREE[1:]]  # the same beats, counted from the start of the song
        assert r.status_code == 200 and r.json() == {"sections": kept, "bpm": 120, "again": False}
        now = web.get(f"{url}/beats").json()
        assert now["grid"] == "hand" and now["sure"] and now["sections"] == kept
        assert [tuple(b) for b in now["beats"]] == ms(THREE, now["seconds"])
        assert web.put(f"{url}/grid", json={"sections": None, "was": None}).status_code == 409
        bad = web.put(f"{url}/grid", json={"sections": [[0, 5, 1]], "was": THREE})
        assert bad.status_code == 400 and "tempo" in bad.json()["detail"]
        assert web.put("/api/tracks/999/grid", json={"sections": None}).status_code == 404
        r = web.put(f"{url}/grid", json={"sections": None, "was": THREE})
        assert r.json() == {"sections": None, "bpm": 125, "again": False}
        assert web.get(f"{url}/beats").json()["beats"] == first["beats"]
