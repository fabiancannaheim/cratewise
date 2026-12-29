"""D-106: which attributes go together, and where some songs stand in all of them."""

from __future__ import annotations

import sqlite3

import numpy as np

from cratewise.core import anatomy
from cratewise.core.tracks import TrackQuery
from tests.test_dimensions import add, conn

__all__ = ["conn"]


def test_places_share_ties_and_leave_out_the_unknown() -> None:
    got = anatomy.places(np.array([[1.0], [3.0], [np.nan], [1.0], [9.0]]))[:, 0]
    assert np.isnan(got[2])
    assert list(got[[0, 1, 3, 4]]) == [0.25, 0.625, 0.25, 0.875]


def test_ties_are_rank_correlations_of_the_songs_that_have_both() -> None:
    rng = np.random.default_rng(3)
    a = rng.normal(size=400)
    table = np.column_stack([a, np.exp(a), -a + rng.normal(size=400), rng.normal(size=400)])
    table[:100, 1] = np.nan
    found = {(i, j): r for i, j, r in anatomy.ties(anatomy.places(table))}
    assert found[0, 1] > 0.99
    assert -0.8 < found[0, 2] < -0.55
    assert not any(3 in pair for pair in found)
    assert (0, 1) not in {
        t[:2] for t in anatomy.ties(anatomy.places(table), [True, True, False, False])
    }
    few = np.full((400, 2), np.nan)
    few[:20] = np.column_stack([a[:20], a[:20]])
    assert anatomy.ties(anatomy.places(few)) == []


def test_some_songs_against_the_library(conn: sqlite3.Connection) -> None:
    for n in range(40):
        add(conn, bpm=100 + n, energy=1 - n / 40, year=None)
    got = anatomy.anatomy(conn, TrackQuery(bpm_min=130))
    dims = {d["key"]: d for d in got["dims"]}
    assert (got["total"], got["songs"]) == (40, 10)
    assert dims["bpm"]["at"] > 0.8 and dims["energy"]["at"] < 0.2
    assert dims["bpm"]["low"] < 105 and dims["bpm"]["high"] > 134
    assert "year" not in dims
    assert got["ties"] == [["bpm", "energy", -1.0]]
    assert all(d["at"] is None for d in anatomy.anatomy(conn, TrackQuery(q="nothing"))["dims"])


def test_an_empty_library(conn: sqlite3.Connection) -> None:
    assert anatomy.anatomy(conn, TrackQuery()) == {"total": 0, "songs": 0, "dims": [], "ties": []}
