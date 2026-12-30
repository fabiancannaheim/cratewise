"""Collect the vibe (D-140): a feeling without a word. From one song the user goes on to others that
have it: six at a time, tap those that do. The sound chooses which six come next.

Tried with songs whose genre is known, as if the genre were the feeling: what is offered hits it 2
to 15 times as often as chance when it is rare, but only about one in four is right (hip-hop: all).
Hence six at once, and at the end the user sees how many of the offered songs they took.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from cratewise.core import ear, genre_history, genres
from cratewise.core.genre_steps import step

if TYPE_CHECKING:
    from cratewise.core.games import _Sounds

ROUNDS = 5
EACH = 6
MORE = 18  # offered at the end
COPY = 0.95  # so alike is only the same recording (test library: 24 of 24 other pairs were)
AGAINST = 0.5  # what a song passed over weighs, beside one taken (1)


def closest(s: _Sounds, yes: Sequence[int], no: Sequence[int], most: int) -> list[int]:
    """The songs most like those taken and least like those passed over, none asked about before.
    One file per recording."""
    import numpy as np

    from cratewise.core.games import _once

    yes = [i for i in yes if i in s.at]
    if not yes:
        return []

    def like(songs: Sequence[int]) -> Any:
        return np.sort(s.alike(songs), axis=0)[-3:].mean(0)

    score = like(yes)
    no = [i for i in no if i in s.at]
    if no:
        score = score - AGAINST * like(no)
    used = {s.names.get(i, "") for i in (*yes, *no)}
    heard = [*yes, *no]
    out: list[int] = []
    for i in _once(s, (s.ids[int(n)] for n in np.argsort(-score)), used):
        if len(out) == most:
            break
        near = s.alike([i])[0]
        # The same song once more, under another title or without its artist.
        if all(near[s.at[x]] < COPY for x in (*heard, *out)):
            out.append(i)
    return out


def sorted_out(seed: int, asked: Sequence[dict[str, Any]]) -> tuple[list[int], list[int]]:
    """The songs taken (the first one is the start) and those passed over."""
    yes, no = [seed], []
    for r in asked:
        if r["said"] and r["said"]["what"] == "some":
            took = set(r["said"]["songs"])
            yes += [i for i in r["songs"] if i in took]
            no += [i for i in r["songs"] if i not in took]
    return yes, no


def report(conn: sqlite3.Connection, s: _Sounds, asked: Sequence[dict[str, Any]]) -> dict[str, Any]:
    seed = asked[0]["seed"]
    yes, no = sorted_out(seed, asked)
    more = closest(s, yes, no, MORE) if len(yes) > 1 else []
    about = {d["id"]: d for d in ear._described(conn, [*yes, *more])}
    names = genres.load_tree(conn).names
    live: dict[int, int] = {}
    for i in yes:
        for (g,) in conn.execute(
            "SELECT DISTINCT genre_id FROM track_genres WHERE track_id = ? AND shown = 1", (i,)
        ):
            live[g] = live.get(g, 0) + 1
    return {
        "songs": [about[i] for i in yes if i in about],
        "more": [about[i] for i in more if i in about],
        "taken": len(yes) - 1, "offered": len(yes) - 1 + len(no),
        "live": [{"id": g, "name": names[g], "songs": n}
                 for g, n in sorted(live.items(), key=lambda x: (-x[1], names[x[0]]))[:3]],
    }  # fmt: skip


def keep(conn: sqlite3.Connection, name: str, parent: int | None, songs: Sequence[int]) -> int:
    """The songs become the genre of this name: an existing one, or a new one. Inside a
    transaction. Returns the step in the history."""
    before = genre_history.latest(conn)
    r = conn.execute("SELECT id FROM genres WHERE name_norm = ?", (genres.normalize(name),))
    known = r.fetchone()
    with step(conn, f"Collected “{name}”: {len(songs)} songs"):
        gid = known[0] if known else genres.create(conn, name, [parent] if parent else [])
        genres.set_track_genre(conn, songs, gid, "accepted")
    after = genre_history.latest(conn)
    return after if after != before else 0
