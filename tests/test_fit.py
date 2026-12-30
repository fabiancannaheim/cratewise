"""Which of a friend's songs suit my library, and why (D-125)."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path
from typing import Any

from cratewise.core import compare, fit, friends

from .test_compare import conn, friend, never, song  # noqa: F401
from .test_share import add


def test_people() -> None:
    assert fit.people("Ann & Bob feat. Cé", "Dan's Dub Remix") == ["Ann", "Bob", "Cé", "Dan"]
    assert fit.people("Various Artists", "Original Mix") == []
    assert fit.people(None, None) == []
    assert fit.people("Ann, ann", "Extended Mix") == ["Ann"]


def _facts(artist: str, label: str, genres: str, bpm: float | None, year: int) -> dict[str, Any]:
    return {"artist": artist, "mix": None, "label": label, "genres": genres,
            "bpm": bpm, "year": year}  # fmt: skip


def test_songs_like_mine_come_first() -> None:
    """Two made-up tastes that overlap: held-back songs of the one rank above the other's."""
    rng = random.Random(1)

    def one(kind: str) -> dict[str, Any]:
        other = rng.random() < 0.3  # a third is as the other one likes it
        a = (kind == "a") != other
        return _facts(
            f"{'A' if a else 'B'}{rng.randint(1, 40)}", f"L{rng.randint(1, 30)}",
            "Acid" if a else "Disco", rng.gauss(134 if a else 120, 4), 2020,
        )  # fmt: skip

    mine, held = [one("a") for _ in range(200)], [one("a") for _ in range(60)]
    theirs = [one("b") for _ in range(200)]
    taste = fit.Taste(mine, held + theirs)
    a, b = [taste.score(s) for s in held], [taste.score(s) for s in theirs]
    ahead = sum((x > y) + (x == y) / 2 for x in a for y in b) / (len(a) * len(b))
    assert ahead > 0.65


def test_nothing_known_says_nothing() -> None:
    empty = _facts("", "", "", None, 0)
    assert fit.Taste([], []).score(empty) == 0
    taste = fit.Taste([empty], [empty])
    assert taste.score(empty) == 0 and taste.why(empty) == []


def test_ranked_with_true_reasons(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    for n in range(3):
        add(conn, f"{n}.mp3", "Ann", f"Song {n}", label="Tidal")
    add(conn, "2.flac", "Ann", "Song 2", label="Tidal")  # a copy: still three songs
    fid = friend(
        conn, tmp_path, song("Zed", "Far away", label="Else"),
        song("Zoe", "By label", label="Tidal"),
        song("Ann & Bob", "By artist"), song("Yan", "Also far"), song("Ann", "Song 1"),
    )  # fmt: skip
    # Before the comparison: any order, no reasons, no error.
    assert friends.search(conn, fid, sort="fit")[1] == 5
    compare.run(conn, fid, never)
    items, total = friends.search(conn, fid, have="theirs", sort="fit")
    assert total == 4
    assert [s["title"] for s in items[:2]] == ["By artist", "By label"]
    assert items[0]["why"] == [{"kind": "artist", "name": "Ann", "songs": 3}]
    assert items[1]["why"] == [{"kind": "label", "name": "Tidal", "songs": 3}]
    assert items[2]["why"] == items[3]["why"] == []
