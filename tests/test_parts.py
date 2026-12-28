"""The parts of a song (S1)."""

from __future__ import annotations

from itertools import pairwise

import numpy as np

from cratewise.core import parts
from cratewise.core.audio import Signal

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


def test_bass_in_intro_and_outro() -> None:
    p = parts.find(*_args(song((DRUMS, 16), (ALL, 48), (PAD, 8))))
    assert [(x.kind, x.bass) for x in p] == [("intro", True), ("groove", True), ("outro", False)]
    assert p[0].start == 0 and p[-1].end == 72 * 4
    assert all(a.end == b.start for a, b in pairwise(p))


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


def test_from_sound() -> None:
    """120 BPM: hats for 8 bars, kick and bass for 16, a pad for 8, all again for 16."""
    rate, beat = 44100, 22050
    t = np.arange(beat) / rate
    rng = np.random.default_rng(2)
    kick = np.sin(2 * np.pi * 55 * t) * np.exp(-6 * t)
    hat = np.diff(rng.normal(0, 0.1, beat + 1)) * np.exp(-40 * t)
    pad = 0.2 * np.sin(2 * np.pi * 440 * t)
    blocks = [(hat, 8), (kick + hat + pad, 16), (pad, 8), (kick + hat + pad, 16)]
    x: Signal = np.concatenate([np.tile(b, 4 * n) for b, n in blocks]).astype(np.float32)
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
