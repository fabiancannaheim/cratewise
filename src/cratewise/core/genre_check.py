"""The health check of a genre (D-131): "Can you tell them apart?". Ten songs without their names,
half from the genre and half from the one it sounds closest to. Does the ear find the border that
the tree draws? The answer is a hint, not a grade: ten songs are few. The user decides."""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from typing import TYPE_CHECKING, Any

from cratewise.core import ear, genre_space, genres

if TYPE_CHECKING:
    from cratewise.core.games import _Heard, _Sounds

EACH = 5  # songs from each side
CLEAR, SAME = 0.8, 0.6  # of the answers; chosen, not measured. Guessing gets about half right
ENOUGH = 6  # with fewer answers there is nothing to say


def opponents(
    conn: sqlite3.Connection, s: _Heard, tree: genres.Tree, genre: int, others: Iterable[int]
) -> Iterator[tuple[int, list[int], list[int]]]:
    """The genres it can be compared with, and the songs that are only in the one or the other."""
    from cratewise.core.games import _members, _once

    here = set(_members(conn, genre, "odd"))
    for other in others:
        if tree.is_ancestor(genre, other) or tree.is_ancestor(other, genre):
            continue
        if genres.too_general(tree, [other]):
            continue
        there = set(_members(conn, other, "odd"))
        mine = _once(s, sorted(here - there), set())
        theirs = _once(s, sorted(there - here), {s.names[i] for i in mine})
        if len(mine) >= EACH and len(theirs) >= EACH:
            yield other, mine, theirs


def rounds(
    conn: sqlite3.Connection, s: _Sounds, genre: int, rng: random.Random
) -> list[dict[str, Any]]:
    import numpy as np

    from cratewise.core.games import _members

    own = [i for i in _members(conn, genre, "odd") if i in s.at]
    if len(own) < EACH:
        return []
    x = s.vectors - s.middle
    centre = x[[s.at[i] for i in own]].mean(0)
    best: tuple[float, int, list[int], list[int]] | None = None
    for other, mine, theirs in opponents(conn, s, s.tree, genre, s.real):
        c = x[[s.at[i] for i in theirs]].mean(0)
        like = float(c @ centre / max(float(np.linalg.norm(c) * np.linalg.norm(centre)), 1e-9))
        if best is None or like > best[0]:
            best = (like, other, mine, theirs)
    if best is None:
        return []
    _, other, mine, theirs = best
    pair = [genre, other]
    rng.shuffle(pair)
    out = [
        {"songs": [i], "from": g, "pair": pair}
        for g, some in ((genre, mine), (other, theirs))
        for i in rng.sample(some, EACH)
    ]
    rng.shuffle(out)
    return out


def blind(song: dict[str, Any], place: int) -> dict[str, Any]:
    """What can be heard of it, without what it is."""
    keep: dict[str, Any] = {k: song[k] for k in ("id", "start_s", "duration_s") if k in song}
    return {**dict.fromkeys(song), **keep, "title": f"Song {place + 1}", "has_artwork": 0}


def _at(conn: sqlite3.Connection, song: int, genre: int) -> list[int]:
    """Where in or below the genre the song lies now, so that a yes doesn't make it less exact."""
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT x.genre_id FROM track_genres x JOIN genre_closure c ON"
            " c.descendant_id = x.genre_id AND c.ancestor_id = ?"
            " WHERE x.track_id = ? AND x.shown = 1",
            (genre, song),
        )
    ]


def report(
    conn: sqlite3.Connection, genre: int, asked: Sequence[dict[str, Any]]
) -> dict[str, Any] | None:
    """`verdict`: clear | partly | same | few. `items`: what each answer would come to."""
    names = genres.load_tree(conn).names
    if not asked or any(g not in names for g in asked[0]["pair"]):
        return None
    other = next(g for g in asked[0]["pair"] if g != genre)
    said = [r for r in asked if r["said"]]
    about = {d["id"]: d for d in ear._described(conn, [r["songs"][0] for r in said])}
    items, sides = [], {g: {"heard": 0, "right": 0} for g in (genre, other)}
    for r in said:
        song, home, what = r["songs"][0], r["from"], r["said"]
        chosen = what.get("genres") or []
        right = chosen == [home]
        sides[home]["heard"] += 1
        sides[home]["right"] += right
        if song not in about:
            continue
        do = {"unsure": "unsure", "none": "out"}.get(what["what"], "stay" if right else "live")
        items.append({"song": about[song], "from": home, "said": chosen, "do": do})
    right_ones = sum(v["right"] for v in sides.values())
    part = right_ones / len(said) if said else 0
    verdict = (
        "few" if len(said) < ENOUGH else "clear" if part >= CLEAR
        else "same" if part <= SAME else "partly"
    )  # fmt: skip
    return {
        "verdict": verdict, "right": right_ones, "answers": len(said), "items": items,
        "sides": [{"id": g, "name": names[g], **v} for g, v in sides.items()],
    }  # fmt: skip


def decide(conn: sqlite3.Connection, asked: Sequence[dict[str, Any]], songs: set[int]) -> None:
    """The answers about these songs count. Inside a step (core/games.py)."""
    for r in asked:
        song, said = r["songs"][0], r["said"]
        if song not in songs or not said or said["what"] == "unsure":
            continue
        if said["what"] == "none":
            genres.set_track_genre(conn, [song], r["from"], "rejected")
        elif said["genres"] == [r["from"]]:
            for g in _at(conn, song, r["from"]) or [r["from"]]:
                genres.set_track_genre(conn, [song], g, "accepted")
        else:
            genre_space.move(conn, song, said["genres"])
