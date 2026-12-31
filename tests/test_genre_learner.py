"""Genres learned from the user's own answers (D-123)."""

from __future__ import annotations

import sqlite3

import numpy as np

from cratewise.core import genre_hints, genre_learner, genres, yardstick
from cratewise.db import transaction
from tests.test_genre_hints import add, asked, conn, gid, hear  # noqa: F401 (fixture)


def say(conn: sqlite3.Connection, tid: int, name: str, answer: str = "accepted") -> None:  # noqa: F811
    genres.set_track_genre(conn, [tid], gid(conn, name), answer)


def teach(conn: sqlite3.Connection, each: int = 15) -> None:  # noqa: F811
    """Two genres that sound different; every song by another artist."""
    for _ in range(each):
        for direction, name in ((0, "Deep House"), (1, "Techno")):
            t = add(conn, "Electronic")
            hear(conn, t, direction)
            say(conn, t, name)


def test_the_users_answers_teach(conn: sqlite3.Connection) -> None:  # noqa: F811
    teach(conn)
    deep, techno, silent = (add(conn, "Electronic") for _ in range(3))
    hear(conn, deep, 0)
    hear(conn, techno, 1)
    genre_hints.suggest(conn)
    assert asked(conn, deep) == [("Deep House", "answers")]
    assert asked(conn, techno) == [("Techno", "answers")]
    assert asked(conn, silent) == []  # nothing heard, nothing guessed
    names = conn.execute("SELECT genre_names FROM tracks WHERE id = ?", (deep,)).fetchone()[0]
    assert names == "Electronic"  # a question, not an answer


def test_a_few_answers_are_not_enough(conn: sqlite3.Connection) -> None:  # noqa: F811
    teach(conn, 5)
    song = add(conn, "Electronic")
    hear(conn, song, 0)
    assert genre_learner.guess(conn, [song], set(), lambda _: False) == {}


def test_a_no_is_final_and_doubt_is_silent(conn: sqlite3.Connection) -> None:  # noqa: F811
    teach(conn)
    no, between = add(conn, "Electronic"), add(conn, "Electronic")
    hear(conn, no, 0)
    hear(conn, between, 2)  # like neither
    say(conn, no, "Deep House", "rejected")
    genre_hints.suggest(conn)
    assert asked(conn, no) == []
    assert ("Deep House", "answers") not in asked(conn, between)
    assert ("Techno", "answers") not in asked(conn, between)


def test_what_measures_does_not_teach(conn: sqlite3.Connection) -> None:  # noqa: F811
    teach(conn)
    everyone = {r[0] for r in conn.execute("SELECT id FROM tracks")}
    assert genre_learner.answers(conn, set(), lambda _: False) is not None
    assert genre_learner.answers(conn, everyone, lambda _: False) is None
    assert yardstick.hidden(conn) == set()


def test_rare_genres_are_something_else(conn: sqlite3.Connection) -> None:  # noqa: F811
    """A genre with two songs can't be suggested, and its like isn't called something else."""
    teach(conn)
    for _ in range(2):
        t = add(conn, "Electronic")
        hear(conn, t, 3)
        say(conn, t, "Trance")
    song = add(conn, "Electronic")
    hear(conn, song, 3)
    assert genre_learner.guess(conn, [song], set(), lambda _: False) == {}


def test_a_no_teaches_too(conn: sqlite3.Connection) -> None:  # noqa: F811
    teach(conn)
    t = add(conn, "Electronic")
    say(conn, t, "Techno", "rejected")
    got = genre_learner.answers(conn, set(), lambda _: False)
    assert got is not None
    songs, known, said = got
    row = said[songs.index(t)]
    assert row[known.index(gid(conn, "Techno"))] == 0 and row.sum() == 1


def test_the_hints_decide_where_the_sound_cannot() -> None:
    n = 40
    genre = np.arange(n) % 2
    songs = genre_learner.Songs(
        np.tile(np.array([[1.0, 0.0]], np.float32), (n, 1)),
        genre_learner.tempo_shape([120.0 + 20 * g for g in genre]),
        [frozenset()] * n,
        [frozenset({f"tag:{'a' if g else 'b'}"}) for g in genre],
    )
    said = np.eye(2)[genre]
    for hints in (("tempo",), ("words",)):
        got = genre_learner.learn(songs, said, hints).scores(songs).argmax(1)
        assert (got == genre).all()
    assert np.allclose(genre_learner.lead(genre_learner.learn(songs, said, ()).scores(songs)), 0)


def test_the_app_and_the_answers_outlive_a_rescan(conn: sqlite3.Connection) -> None:  # noqa: F811
    teach(conn)
    song = add(conn, "Electronic")
    hear(conn, song, 0)
    genre_hints.suggest(conn)
    with transaction(conn):
        genres.recompute(conn)
    assert asked(conn, song) == [("Deep House", "answers")]
