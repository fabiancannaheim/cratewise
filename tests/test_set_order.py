"""The suggested order of a playlist (M32)."""

from __future__ import annotations

import random
from itertools import pairwise
from typing import get_args

import numpy as np
import pytest

from cratewise.core.labels import _RULES
from cratewise.core.set_order import (
    ROLE_PLACES,
    Shape,
    Song,
    key_cost,
    quality,
    suggest,
    tempo_change,
)

SHAPES: tuple[Shape, ...] = get_args(Shape)


def _songs(n: int, seed: int = 1) -> list[Song]:
    r = random.Random(seed)
    return [
        Song(r.uniform(120, 128), f"{r.randint(1, 12)}{r.choice('AB')}", r.random(), f"A{i % 9}")
        for i in range(n)
    ]


def test_tempo_and_key_steps() -> None:
    for a, b, percent, folded in ((120, 126, 5, False), (126, 120, 5, False), (174, 87, 0, True)):
        change, half_time = tempo_change(a, b)
        assert change == pytest.approx(percent) and half_time is folded
    assert key_cost("8A", "8A") == 0 < key_cost("8A", "9A") == key_cost("12B", "1B")
    assert (
        key_cost("8A", "9A") < key_cost("8A", None) < key_cost("8A", "10A") < key_cost("8A", "2A")
    )


@pytest.mark.parametrize("shape", SHAPES)
def test_every_song_stays_once_and_the_answer_is_the_same(shape: Shape) -> None:
    songs = _songs(30)
    order = suggest(songs, shape)
    assert sorted(order) == list(range(30))
    assert suggest(songs, shape) == order


def test_a_shuffled_chain_is_found_again() -> None:
    chain = [Song(120 + n, f"{n % 12 + 1}A", 0.5, f"A{n}") for n in range(16)]
    mixed = random.Random(3).sample(range(16), 16)
    order = [mixed[i] for i in suggest([chain[i] for i in mixed])]
    assert order in (list(range(16)), list(range(15, -1, -1)))


def test_it_gets_better_and_never_worse() -> None:
    songs = _songs(40)
    before, after = quality(songs), quality([songs[i] for i in suggest(songs)])
    assert after.key_clashes < before.key_clashes / 3
    assert after.artist_repeats == 0
    best = [songs[i] for i in suggest(songs)]
    assert suggest(best) == list(range(40)) or (
        quality([best[i] for i in suggest(best)]).key_clashes <= after.key_clashes + 1
    )


def _energy(songs: list[Song], order: list[int]) -> list[float]:
    e = [songs[i].energy or 0 for i in order]
    return [float(np.mean(e[k : k + 6])) for k in range(0, 24, 6)]


def test_shapes() -> None:
    songs = _songs(24)
    a, b, c, d = _energy(songs, suggest(songs, "build"))
    assert a < b < c < d
    a, b, c, d = _energy(songs, suggest(songs, "wind"))
    assert a > b > c > d
    a, b, c, d = _energy(songs, suggest(songs, "peak"))
    assert a < b < c > a and max(c, d) == max(a, b, c, d)


def test_set_roles_find_their_place_around_the_peak() -> None:
    assert set(ROLE_PLACES) <= set(_RULES)
    songs = [Song(124, "8A", None, f"A{n}") for n in range(10)]
    songs[3] = Song(124, "8A", None, "X", "role:closing")
    songs[7] = Song(124, "8A", None, "Y", "role:opener")
    order = suggest(songs, "peak")
    assert order[0] == 7 and order[-1] == 3


@pytest.mark.parametrize("shape", SHAPES)
def test_first_and_last_can_stay(shape: Shape) -> None:
    order = suggest(_songs(20), shape, keep_first=True, keep_last=True)
    assert order[0] == 0 and order[-1] == 19 and sorted(order) == list(range(20))


def test_sound_brings_alike_tracks_together() -> None:
    rng = np.random.default_rng(1)
    kinds = rng.normal(size=(2, 50))
    songs = [
        Song(124, "8A", 0.5, f"A{n}", sound=(kinds[n % 2] + rng.normal(size=50) / 9).astype("f4"))
        for n in range(12)
    ]
    sides = [i % 2 for i in suggest(songs)]
    assert sum(a != b for a, b in pairwise(sides)) == 1


@pytest.mark.parametrize("n", [0, 1, 2, 3])
@pytest.mark.parametrize("shape", SHAPES)
def test_short_and_empty(n: int, shape: Shape) -> None:
    assert sorted(suggest([Song()] * n, shape)) == list(range(n))
    assert sorted(suggest([Song()] * n, shape, True, True)) == list(range(n))
    assert quality([Song()] * n).key_clashes == 0


def test_too_many() -> None:
    with pytest.raises(ValueError):
        suggest([Song()] * 1001)
