"""Picking and ordering songs for a set (M36)."""

from __future__ import annotations

import random
from itertools import pairwise

from cratewise.core import set_builder as sb
from cratewise.core.set_order import Song, quality, suggest, transition_costs


def library(n: int, seed: int = 1) -> list[Song]:
    r = random.Random(seed)
    return [
        Song(r.uniform(118, 130), f"{r.randint(1, 12)}{r.choice('AB')}", r.random(), f"A{i % 60}")
        for i in range(n)
    ]


def test_a_good_choice_mixes_and_rises() -> None:
    songs = library(200)
    got = sb.choose(songs, 18, "build")
    assert len(set(got)) == 18
    q = quality([songs[i] for i in got])
    assert (q.key_clashes, q.tempo_jumps, q.artist_repeats) == (0, 0, 0)
    e = [songs[i].energy or 0 for i in got]
    assert sum(e[:6]) < sum(e[6:12]) < sum(e[12:])
    assert len({songs[i].artist for i in got}) >= 16
    assert got == sb.choose(songs, 18, "build")
    assert got != sb.choose(songs, 18, "build", seed=1)


def test_another_draft_is_different_and_still_good() -> None:
    songs = library(200)
    drafts = [sb.choose(songs, 18, "peak", seed=n) for n in range(5)]
    for a, b in pairwise(drafts):
        assert len(set(a) & set(b)) < 15
    assert all(quality([songs[i] for i in d]).key_clashes <= 1 for d in drafts)
    few = library(12)  # every song is needed: at least the order changes
    assert sb.choose(few, 12) != sb.choose(few, 12, seed=1)


def test_what_is_kept_stays() -> None:
    songs = library(100)
    for seed in range(4):
        got = sb.choose(songs, 12, "peak", kept={0: 7, 5: 8, 11: 9}, must=[20, 21, 7], seed=seed)
        assert (got[0], got[5], got[11]) == (7, 8, 9)
        assert {20, 21} <= set(got) and len(set(got)) == len(got) == 12
    assert sb.choose(songs, 2, kept={0: 1, 1: 2}) == [1, 2]
    got = sb.choose(songs[:4], 5, kept={0: 1, 4: 2})  # fewer songs than places
    assert got[0] == 1 and sorted(got) == [0, 1, 2, 3]
    assert sorted(sb.choose(songs, 2, must=[1, 2, 3])) == [1, 2, 3]


def test_few_songs_and_unknown_values() -> None:
    songs = [Song(), Song(120), Song(None, "8A"), Song(artist="X"), Song(energy=0.5)]
    for shape in ("smooth", "build", "peak", "wind"):
        assert sorted(sb.choose(songs, 9, shape)) == [0, 1, 2, 3, 4]


def test_the_count_of_the_search_is_right() -> None:
    """The best order found is really cheaper than chance."""
    songs = library(60, 3)
    d = transition_costs(songs)
    got = sb.choose(songs, 15, "smooth")
    mine = sum(d[a, b] for a, b in pairwise(got))
    r = random.Random(1)
    chance = min(sum(d[a, b] for a, b in pairwise(r.sample(range(60), 15))) for _ in range(2000))
    assert mine < chance * 0.6


def test_with_every_song_it_is_as_good_as_the_order_suggestion() -> None:
    songs = library(90, 5)
    d = transition_costs(songs)

    def cost(order: list[int]) -> float:
        return float(sum(d[a, b] for a, b in pairwise(order)))

    assert cost(sb.choose(songs, 90, "smooth")) < cost(suggest(songs, "smooth")) * 1.08


def test_the_pool_is_fair_and_has_what_is_needed() -> None:
    songs = library(5000)
    got = sb.pool(songs, [3, 4], 0)
    assert len(got) <= sb.POOL and {3, 4} <= set(got)
    calm = sum((songs[i].energy or 0) < 0.5 for i in got)
    assert abs(calm - len(got) / 2) < 25


def test_between_two_songs() -> None:
    a, b = Song(120, "8A", 0.5, "A"), Song(126, "10A", 0.6, "B")
    songs = [Song(123, "3B", 0.5, "C"), Song(123, "9A", 0.55, "D"), Song(123, "9A", 0.1, "D")]
    assert sb.hard(a, b) == ["key"] and sb.hard(a, Song(140, "8A")) == ["tempo"]
    assert sb.hard(Song(87, "8A"), Song(174, "8A")) == [] and sb.hard(a, Song()) == []
    assert sb.between(songs, a, b) == [1, 0]  # one per artist
