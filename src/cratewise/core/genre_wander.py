"""Wander (D-141): something is off, but no idea what. Doubtful songs one after another, each with
the genre it is in; "fits" or "something's off". At the end the way leads to the other games.
"""

from __future__ import annotations

import random
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from cratewise.core import ear, genre_history, genres
from cratewise.core.genre_steps import step

if TYPE_CHECKING:
    from cratewise.core.games import _Sounds

ROUNDS = 10
PER_GENRE = 3  # when it goes through the whole library
FEWEST = 3
MOST = 2000  # songs looked at in one go: against 60,000 others that is a few seconds


def doubtful(
    conn: sqlite3.Connection, s: _Sounds, genre: int | None
) -> list[tuple[float, int, int]]:
    return look(conn, s, genre)[0]


def look(
    conn: sqlite3.Connection, s: _Sounds, genre: int | None
) -> tuple[list[tuple[float, int, int]], float]:
    """(doubt, song, genre): the most doubtful first. Doubt is how much more of what is around a
    song speaks for a genre elsewhere than for its own. What the user confirmed is left out.
    And which part of them was looked at: in a big library every so many-th song."""
    import numpy as np

    from cratewise.core.games import _once

    own = {
        r[0]
        for r in conn.execute(
            "SELECT track_id FROM track_genres WHERE source = ? AND status = 'accepted'",
            (genres.USER,),
        )
    }
    inside: dict[int, set[int]] = defaultdict(set)
    for t, g in conn.execute(
        "SELECT x.track_id, x.genre_id FROM track_genres x JOIN tracks t ON t.id = x.track_id"
        " AND t.status = 'present' WHERE x.shown = 1"
    ):
        if t not in own and t in s.playable:
            inside[t].add(g)
    real = set(s.real)
    # A song with two genres is in between on purpose; one with a wide genre isn't wrong there.
    pool = {
        t: next(iter(gs))
        for t, gs in inside.items()
        if len(gs) == 1
        and gs <= real
        and (genre is None or s.tree.is_ancestor(genre, next(iter(gs))))
    }
    every = sorted(pool)
    if not every:
        return [], 1.0
    songs = every[:: -(-len(every) // MOST)]
    homes = s.homes(songs)
    # A genre above or below its own doesn't speak against it.
    kin = {
        g: np.array([s.tree.is_ancestor(g, x) or s.tree.is_ancestor(x, g) for x in s.real])
        for g in set(pool.values())
    }
    out = []
    for n, i in enumerate(songs):
        near = kin[pool[i]]
        other = float(homes[n][~near].max()) if (~near).any() else 0.0
        out.append((other - float(homes[n][near].sum()), i, pool[i]))
    out.sort(key=lambda x: (-x[0], x[1]))
    kept = set(_once(s, (i for _, i, _ in out), set()))
    return [x for x in out if x[1] in kept], len(songs) / len(every)


def rounds(
    conn: sqlite3.Connection, s: _Sounds, genre: int | None, rng: random.Random
) -> list[dict[str, Any]]:
    many: Counter[int] = Counter()
    out: list[dict[str, Any]] = []
    for _, i, g in doubtful(conn, s, genre):
        if genre is None and many[g] >= PER_GENRE:
            continue
        many[g] += 1
        out.append({"songs": [i], "in": g})
        if len(out) == ROUNDS:
            break
    if len(out) < FEWEST:
        return []
    rng.shuffle(out)
    return out


def report(conn: sqlite3.Connection, s: _Sounds, asked: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """What fits, what doesn't, and the genres where more than one song was off."""
    from cratewise.core.games import _closest

    said = [
        (r["songs"][0], r["in"], r["said"]["what"])
        for r in asked
        if r["said"] and r["in"] in s.tree.names
    ]
    about = {d["id"]: d for d in ear._described(conn, [i for i, _, _ in said])}
    names = s.tree.names

    now: dict[int, set[int]] = defaultdict(set)
    for i, g in conn.execute("SELECT track_id, genre_id FROM track_genres WHERE shown = 1"):
        if i in about:
            now[i].add(g)

    def one(i: int, g: int) -> dict[str, Any]:
        close = _closest(s, i, {g}) if i in s.at else []
        return {
            "song": about[i],
            "genre": {"id": g, "name": names[g]},
            "close": [{"id": x, "name": names[x]} for x in close],
            # Sorted out since, in another game: where it is now.
            "moved": None if g in now[i] else [names[x] for x in sorted(now[i]) if x in names],
        }

    off = [one(i, g) for i, g, w in said if w == "off" and i in about]
    off.sort(key=lambda x: x["moved"] is not None)  # what is still open comes first
    often = Counter(x["genre"]["id"] for x in off if x["moved"] is None)
    return {
        "fits": [one(i, g) for i, g, w in said if w == "fits" and i in about],
        "off": off,
        "often": [{"id": g, "name": names[g], "songs": n} for g, n in often.most_common() if n > 1],
        "answers": len(said),
    }


def keep(conn: sqlite3.Connection, asked: Sequence[dict[str, Any]], songs: Sequence[int]) -> int:
    """The user's yes for songs that fit where they are. Inside a transaction."""
    where: dict[int, list[int]] = defaultdict(list)
    alive = {r[0] for r in conn.execute("SELECT id FROM genres")}
    for r in asked:
        said = (r["said"] or {}).get("what")
        if said == "fits" and r["in"] in alive and r["songs"][0] in songs:
            where[r["in"]].append(r["songs"][0])
    if not where:
        return 0
    before = genre_history.latest(conn)
    with step(conn, f"Wandered: {sum(map(len, where.values()))} songs fit where they are"):
        for g, some in where.items():
            genres.set_track_genre(conn, some, g, "accepted")
    after = genre_history.latest(conn)
    return after if after != before else 0
