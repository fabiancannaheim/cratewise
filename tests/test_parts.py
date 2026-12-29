"""The parts of a song (S1)."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.song_parts import SongParts
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import arrangement, character, kick, parts
from cratewise.core.audio import Signal
from cratewise.core.tracks import TrackQuery, parts_known, search_tracks
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track
from tests.test_audio_analyzers import context
from tests.test_cues import write

HZ = [30.0, 60.0, 400.0, 1500.0, 5000.0]
# What plays, as power per band: bass, bass, middle, middle, highs.
HATS = [1e-4, 1e-4, 1e-3, 1e-3, 1.0]
DRUMS = [1.0, 1.0, 1e-2, 1e-2, 0.5]
ALL = [1.0, 1.0, 1.0, 1.0, 1.0]
PAD = [1e-4, 1e-4, 1.0, 0.1, 1e-3]
RISE = [1e-4, 1e-4, 1.0, 1.0, 1.0]


def song(*blocks: tuple[list[float], int], pickup: int = 0) -> tuple[np.ndarray, list[int]]:
    rng = np.random.default_rng(1)
    rows = np.concatenate([np.tile(b, (4 * bars, 1)) for b, bars in blocks])
    rows = np.concatenate([np.tile(blocks[0][0], (pickup, 1)), rows])
    rows = rows * rng.uniform(0.8, 1.25, rows.shape)
    return rows, [(i - pickup) % 4 + 1 for i in range(len(rows))]


def names(levels: np.ndarray, numbers: list[int]) -> list[tuple[str, int]]:
    return [(p.kind, p.bars) for p in parts.find(levels, HZ, numbers)]


def test_a_club_track() -> None:
    found = names(*song((HATS, 16), (ALL, 32), (PAD, 16), (RISE, 8), (ALL, 32), (DRUMS, 16)))
    assert found == [
        ("intro", 16), ("groove", 32), ("break", 16), ("build", 8), ("drop", 32), ("outro", 16),
    ]  # fmt: skip


def test_a_drop_ends_before_the_next_break() -> None:
    """It ends where the sound changes, after 32 bars at the latest; then it is groove."""
    start, end = ((HATS, 16), (ALL, 32), (PAD, 16)), ((PAD, 16), (ALL, 32))
    thin = [1.0, 1.0, 0.3, 0.3, 0.3]

    def after(*blocks: tuple[list[float], int]) -> list[tuple[str, int]]:
        found = names(*song(*start, *blocks, *end))
        assert found[:3] == [("intro", 16), ("groove", 32), ("break", 16)]
        assert found[-2:] == [("break", 16), ("drop", 32)]
        return found[3:-2]

    assert after((ALL, 64)) == [("drop", 32), ("groove", 32)]
    assert after((ALL, 24), (thin, 32)) == [("drop", 24), ("groove", 32)]
    assert after((ALL, 16), (thin, 16), (ALL, 32)) == [("drop", 32), ("groove", 32)]
    assert after((ALL, 8), (thin, 48)) == [("drop", 32), ("groove", 24)]
    assert after((ALL, 36)) == [("drop", 36)]  # four bars are no part of their own


def test_the_parts_have_no_gaps_when_a_drop_is_cut() -> None:
    p = parts.find(*_args(song((HATS, 16), (ALL, 32), (PAD, 16), (ALL, 64), pickup=3)))
    assert [(a.kind, a.end) for a in p] == [
        ("intro", 67), ("groove", 195), ("break", 259), ("drop", 387), ("groove", 515),
    ]  # fmt: skip
    assert all(a.end == b.start for a, b in pairwise(p))


def test_bass_in_intro_and_outro() -> None:
    p = parts.find(*_args(song((DRUMS, 16), (ALL, 48), (PAD, 8))))
    assert [(x.kind, x.bass) for x in p] == [("intro", True), ("groove", True), ("outro", False)]
    assert p[0].start == 0 and p[-1].end == 72 * 4
    assert all(a.end == b.start for a, b in pairwise(p))


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")


def _args(s: tuple[np.ndarray, list[int]]) -> tuple[np.ndarray, list[float], list[int]]:
    return s[0], HZ, s[1]


def test_a_pickup_belongs_to_the_first_part() -> None:
    p = parts.find(*_args(song((HATS, 16), (ALL, 32), pickup=3)))
    assert [(x.kind, x.start, x.end) for x in p] == [("intro", 0, 67), ("groove", 67, 195)]


def test_a_fill_is_not_a_break() -> None:
    assert names(*song((ALL, 31), (PAD, 1), (ALL, 32))) == [("groove", 64)]


def test_a_sudden_end_is_no_outro() -> None:
    assert names(*song((ALL, 32), ([1e-6] * 5, 1))) == [("groove", 33)]


def test_the_same_all_the_way_silence_and_short_songs() -> None:
    assert names(*song((ALL, 80))) == [("groove", 80)]
    assert names(*song((ALL, 15))) == []
    assert parts.find(np.zeros((400, 5)), HZ, [i % 4 + 1 for i in range(400)]) is not None
    assert parts.find(np.zeros((0, 5)), HZ, []) == []


def club_song() -> Signal:
    """120 BPM: hats for 8 bars, kick and bass for 16, a pad for 8, all again for 16."""
    rate, beat = 44100, 22050
    t = np.arange(beat) / rate
    rng = np.random.default_rng(2)
    kick = np.sin(2 * np.pi * 55 * t) * np.exp(-6 * t)
    hat = np.diff(rng.normal(0, 0.1, beat + 1)) * np.exp(-40 * t)
    pad = 0.2 * np.sin(2 * np.pi * 440 * t)
    blocks = [(hat, 8), (kick + hat + pad, 16), (pad, 8), (kick + hat + pad, 16)]
    x: Signal = np.concatenate([np.tile(b, 4 * n) for b, n in blocks]).astype(np.float32)
    return x


def test_from_sound() -> None:
    rate, x = 44100, club_song()
    beats = [(i * 500, i % 4 + 1) for i in range(48 * 4)]
    found = parts.of_song(x, rate, beats)
    assert [(p["kind"], p["start_ms"], p["end_ms"]) for p in found] == [
        ("intro", 0, 16_000), ("groove", 16_000, 48_000),
        ("break", 48_000, 64_000), ("drop", 64_000, 96_000),
    ]  # fmt: skip
    assert parts.of_song(x, rate, beats[:20]) == []


def test_levels_do_not_depend_on_the_pieces() -> None:
    x: Signal = np.random.default_rng(3).normal(0, 0.1, 44100 * 100).astype(np.float32)
    starts = [i * 0.5 for i in range(200)]
    levels, hz = parts.beat_levels(x, 44100, starts)
    assert levels.shape == (200, len(hz)) and hz[0] < 25
    alone, _ = parts.beat_levels(x[: 44100 * 40], 44100, starts[:70])
    assert np.allclose(levels[:69], alone[:69], rtol=1e-5)


def _part(kind: str, bars: int, bass: bool) -> dict[str, object]:
    return {"kind": kind, "bars": bars, "bass": bass}


def test_summary() -> None:
    song = [
        _part("intro", 16, False), _part("groove", 32, True), _part("break", 8, False),
        _part("build", 8, False), _part("drop", 32, True), _part("outro", 16, True),
    ]  # fmt: skip
    full = {"intro_bars": 16, "bass_in_bars": 16, "breaks": 1, "outro_bars": 16}
    assert parts.summary(song) == full
    # Of a long mix only the beginning is read: nothing is said about the rest.
    assert parts.summary(song, whole=False) == {**full, "breaks": None, "outro_bars": None}
    plain = {"intro_bars": 0, "bass_in_bars": 0, "breaks": 0, "outro_bars": 0}
    assert parts.summary([_part("groove", 80, True)]) == plain
    assert parts.summary([]) == {}


def test_the_analyzer(tmp_path: Path) -> None:
    x = club_song()[::2]  # `write` makes files with 22,050 samples a second
    ctx = context(write(tmp_path / "ü.wav", x), bpm=120.0)
    r = SongParts().analyze(ctx)
    assert r.fields == {"intro_bars": 8, "bass_in_bars": 8, "breaks": 1, "outro_bars": 0}
    kinds = [p["kind"] for p in r.extra["parts"]]
    assert kinds == ["intro", "groove", "break", "drop"]
    noise = np.random.default_rng(4).normal(0, 0.1, 44100 * 60).astype("f4")
    r = SongParts().analyze(context(write(tmp_path / "noise.wav", noise), bpm=120.0))
    assert r.fields == {} and r.extra == {"no_beat": True}
    r = SongParts().analyze(context(tmp_path / "noise.wav"))  # no tempo known
    assert r.extra == {"no_beat": True}


def test_filters(paths: AppPaths) -> None:
    conn = open_database(paths.db_file)
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('m', 'm', 'x')")
    numbers = {"long": (32, 32, 2, 16), "short": (0, 0, 0, 0), "mix": (16, 16, None, None)}
    for name, (intro, bass, breaks, outro) in numbers.items():
        tid = insert_track(conn, 1, Path(f"{name}.mp3"), title=name)
        conn.execute(
            "UPDATE tracks SET intro_bars=?, bass_in_bars=?, breaks=?, outro_bars=? WHERE id=?",
            (intro, bass, breaks, outro, tid),
        )
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at)"
            " VALUES (?, 'parts', ?, 'ok', 'x')",
            (tid, parts.VERSION),
        )
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at)"
            " VALUES (?, 'kick', ?, 'ok', 'x')",
            (tid, kick.VERSION),
        )
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at)"
            " VALUES (?, 'character', ?, 'ok', 'x')",
            (tid, character.VERSION),
        )
    insert_track(conn, 1, Path("unread.mp3"), title="unread")
    conn.commit()

    def found(**query: int) -> set[str]:
        return {t["title"] for t in search_tracks(conn, TrackQuery(**query))[0]}  # type: ignore[arg-type]

    assert found(intro_min=16) == {"long", "mix"}
    assert found(bass_in_min=32) == {"long"}
    assert found(outro_min=8) == {"long"}
    assert found(breaks_min=0, breaks_max=0) == {"short"}
    assert found(breaks_min=1) == {"long"}
    assert parts_known(conn) == {"songs": 4, "done": 3}
    conn.execute("UPDATE analysis_runs SET version = version - 1 WHERE track_id = ?", (tid,))
    assert parts_known(conn) == {"songs": 4, "done": 2}  # read by the older way
    conn.execute("UPDATE analysis_runs SET version = ? WHERE analyzer = 'parts'", (parts.VERSION,))
    assert parts_known(conn) == {"songs": 4, "done": 2}  # the kick is still missing
    conn.execute("UPDATE analysis_runs SET version = ? WHERE analyzer = 'kick'", (kick.VERSION,))
    conn.execute(
        "UPDATE analysis_runs SET version = ? WHERE analyzer = 'character'", (character.VERSION,)
    )
    order = [t["title"] for t in search_tracks(conn, TrackQuery(sort="intro", desc=True))[0]]
    assert order == ["long", "mix", "short", "unread"]
    conn.close()
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        assert web.get("/api/tracks/parts").json() == {"songs": 4, "done": 3}
        items = web.get("/api/tracks", params={"intro_min": 16, "breaks_min": 2}).json()["items"]
        assert [(t["title"], t["intro_bars"]) for t in items] == [("long", 32)]


def test_bar_by_bar(tmp_path: Path) -> None:
    song = write(tmp_path / "ü.wav", club_song()[::2])  # a file no analysis has seen
    found = arrangement.of_file(song, None, tmp_path / "keep")
    assert found["bpm"] == pytest.approx(120, abs=0.1)
    assert [p["kind"] for p in found["parts"]] == ["intro", "groove", "break", "drop"]
    assert sum(p["bars"] for p in found["parts"]) == len(found["bars"])
    bass = [bar[0] for bar in found["bars"]]
    first = found["parts"][0]["bars"]
    assert max(bass[:first]) == 0 and min(bass[first : first + 8]) >= 7
    assert arrangement.of_file(song, None, tmp_path / "keep") == found

    noise = np.random.default_rng(4).normal(0, 0.1, 22050 * 60).astype("f4")
    nothing = arrangement.of_file(write(tmp_path / "n.wav", noise), None, tmp_path / "keep")
    assert (nothing["bpm"], nothing["bars"], nothing["parts"]) == (None, [], [])
