"""Split lab (D-139): "there are two things in here". The user picks two songs that differ in the
way they mean, puts ten more to the one or the other, and names the two at the end, if at all.

The sound finds a coarse border alone, but not a fine one (Deep House and Tech House thrown
together: no better than a coin). So the ear leads. Cratewise tests itself on the user's answers:
would it have put each song where they did, knowing only the others? Only then does it suggest
where more songs belong, and only those it is surest about. Measured on pairs of known genres:
whoever answers at random passes in 0 to 5 of 100 games. After a passed test the surest third was
right for 91 to 100 % of the songs where the border is easy to hear, and for 60 to 85 % where it is
fine; there the test is passed in few games.
"""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from cratewise.core import ear, genre_history, genres
from cratewise.core.genre_steps import step

if TYPE_CHECKING:
    from cratewise.core.games import Floats, _Sounds

FEWEST = 30  # songs that are only in this genre, nothing finer
SONGS = 10
PAIRS = 4
ENOUGH = 6  # songs on a side, both together, before anything is said
PASSED = 0.8  # of the user's own answers foreseen
SUREST = 1 / 3
AT_MOST = 40  # suggested per side; the game can be played again


def _axes(s: _Sounds, pool: Sequence[int]) -> Floats:
    """The songs seen from the middle of their own genre."""
    import numpy as np

    x = s.vectors[[s.at[i] for i in pool]]
    x = x - x.mean(0)
    length = np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
    return np.asarray(x / length, np.float32)


def rounds(
    conn: sqlite3.Connection, s: _Sounds, genre: int, rng: random.Random
) -> list[dict[str, Any]]:
    """First the pairs to choose from: the two ends of each way in which the genre varies most."""
    import numpy as np

    from cratewise.core.games import _members, _once

    pool = [i for i in _once(s, _members(conn, genre, "home"), set()) if i in s.at]
    if len(pool) < FEWEST:
        return []
    x = _axes(s, pool)
    ways = np.linalg.svd(x - x.mean(0), full_matrices=False)[2][:PAIRS]
    pairs: list[list[int]] = []
    used: set[int] = set()
    for way in ways:
        order = [int(i) for i in np.argsort(x @ way) if int(i) not in used]
        edge = max(3, len(order) // 10)
        pair = []
        for end in (order[:edge], order[-edge:]):
            # The most typical of this end, not the strangest song of all.
            pair.append(end[int(np.argmax(x[end] @ x[end].mean(0)))])
        used |= set(pair)
        rng.shuffle(pair)
        pairs.append([pool[i] for i in pair])
    rest = [i for n, i in enumerate(pool) if n not in used]
    return [
        {"songs": [i for p in pairs for i in p], "pairs": pairs},
        *({"songs": [i]} for i in rng.sample(rest, SONGS)),
    ]


def ends(asked: Sequence[dict[str, Any]]) -> list[int] | None:
    """The two songs the user chose; None: not yet, or no pair differed."""
    said = asked[0]["said"] if asked else None
    return asked[0]["pairs"][said["pair"]] if said and said["what"] == "pair" else None


def _leaning(x: Floats, one: list[int], two: list[int]) -> Floats:
    """Above 0: nearer to the first side."""
    import numpy as np

    a, b = x[one].mean(0), x[two].mean(0)
    return np.asarray(x @ (a - b) - (a + b) @ (a - b) / 2, np.float32)


def report(
    conn: sqlite3.Connection, s: _Sounds, genre: int, asked: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """`verdict`: same (no pair differed) | few | heard (Cratewise hears it too) | unheard."""
    from cratewise.core.games import _members, _once

    chosen = ends(asked)
    out: dict[str, Any] = {"verdict": "same", "right": 0, "answers": 0, "sides": [], "both": []}
    if chosen is None:
        out["verdict"] = "same" if asked and asked[0]["said"] else "few"
        return out
    pool = [i for i in _once(s, _members(conn, genre, "home"), set()) if i in s.at]
    said = {r["songs"][0]: r["said"] for r in asked[1:] if r["said"]}
    piles = [
        [e, *(i for i, a in said.items() if a["what"] == "side" and a["side"] == n)]
        for n, e in enumerate(chosen)
    ]
    both = [i for i, a in said.items() if a["what"] == "both"]
    more: list[list[int]] = [[], []]
    # Songs the user moved away in the meantime no longer tell anything about this genre.
    at = {i: n for n, i in enumerate(pool)}
    seen = [[at[i] for i in pile if i in at] for pile in piles]
    total = len(seen[0]) + len(seen[1])
    out["verdict"] = "few"
    if total >= ENOUGH and min(len(p) for p in seen) >= 2:
        x = _axes(s, pool)
        right = 0
        for n, pile in enumerate(seen):
            for i in pile:
                rest = [[j for j in p if j != i] for p in seen]
                right += bool((_leaning(x[[*rest[0], *rest[1], i]], list(range(len(rest[0]))),
                                        list(range(len(rest[0]), total - 1)))[-1] > 0)
                              == (n == 0))  # fmt: skip
        out |= {"right": right, "answers": total}
        out["verdict"] = "heard" if right / total >= PASSED else "unheard"
        if out["verdict"] == "heard":
            leaning = _leaning(x, *seen)
            told = {*piles[0], *piles[1], *said}
            open_ = [n for n, i in enumerate(pool) if i not in told]
            for n in sorted(open_, key=lambda n: -abs(leaning[n]))[: int(len(open_) * SUREST)]:
                side = more[0 if leaning[n] > 0 else 1]
                if len(side) < AT_MOST:
                    side.append(pool[n])
    about = {
        d["id"]: d for d in ear._described(conn, [i for p in (*piles, *more, both) for i in p])
    }
    out["sides"] = [
        {"songs": [about[i] for i in pile if i in about],
         "more": [about[i] for i in extra if i in about]}
        for pile, extra in zip(piles, more, strict=True)
    ]  # fmt: skip
    out["both"] = [about[i] for i in both if i in about]
    return out


def split(conn: sqlite3.Connection, genre: int, title: str, sides: Sequence[dict[str, Any]]) -> int:
    """Two sides, each {"name": a new genre inside this one, or None: stays just this, "songs"}.
    Inside a transaction. Returns the step in the history."""
    before = genre_history.latest(conn)
    with step(conn, title):
        for side in sides:
            songs = list(dict.fromkeys(side["songs"]))
            name = (side.get("name") or "").strip()
            if not songs:
                continue
            to = genres.create(conn, name, [genre]) if name else genre
            genres.set_track_genre(conn, songs, to, "accepted")
    after = genre_history.latest(conn)
    return after if after != before else 0
