"""Public addresses (D-128): the user names genres as they hear them, and each still has a place in
words others know. A public name is its own address. For the user's own genres Cratewise only
suggests one, from what the world calls their songs; the user confirms it."""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from cratewise.core import genre_reference, genres
from cratewise.core.genre_seed import TREE
from cratewise.core.genre_steps import step
from cratewise.db import utc_now

KINDS = ("same", "kind_of", "mix", "mine")
FEW = 5  # fewer songs with a public genre say nothing about a whole genre
MOST = 0.6  # this part of them in one public genre: a kind of it
MANY = 0.3  # this part in each of two: a mix


@lru_cache(maxsize=1)
def _names() -> dict[str, str]:
    """Spelling -> name, for the genres Cratewise comes with: all of them are in use out there."""
    out = {genres.normalize(a): s.name for s in TREE for a in s.aliases}
    return out | {genres.normalize(s.name): s.name for s in TREE}


def public_name(names: Sequence[str]) -> str | None:
    """How the world writes one of these names; None when it knows none of them."""
    for n in names:
        if found := _names().get(genres.normalize(n)):
            return found
    return next((n for n in names if genre_reference.find([n]) is not None), None)


def _called(conn: sqlite3.Connection, gid: int) -> list[str]:
    row = conn.execute("SELECT name FROM genres WHERE id = ?", (gid,)).fetchone()
    if row is None:
        raise LookupError(f"No genre {gid}.")
    also = conn.execute("SELECT alias FROM genre_aliases WHERE genre_id = ? ORDER BY id", (gid,))
    return [row[0], *(r[0] for r in also)]


def world(conn: sqlite3.Connection, gid: int) -> list[tuple[int, str, int]]:
    """What the world calls the songs the user put into this genre or below: id, name, songs."""
    return [
        tuple(r)
        for r in conn.execute(
            "SELECT g.id, g.name, COUNT(DISTINCT p.track_id) AS n FROM track_genres p"
            " JOIN genres g ON g.id = p.genre_id"
            " JOIN tracks t ON t.id = p.track_id AND t.status = 'present'"
            " WHERE p.public = 1 AND p.track_id IN (SELECT u.track_id FROM track_genres u"
            "  JOIN genre_closure c ON c.descendant_id = u.genre_id AND c.ancestor_id = ?"
            "  WHERE u.source = 'user' AND u.shown = 1)"
            " GROUP BY g.id ORDER BY n DESC, g.name",
            (gid,),
        )
    ]


def _suggest(conn: sqlite3.Connection, gid: int) -> dict[str, Any] | None:
    """`songs` of `of`: how many of its songs speak for it. 0 of 0: only its place in the tree."""
    marks: Counter[str] = Counter()
    songs = conn.execute(
        "SELECT COUNT(DISTINCT p.track_id) FROM track_genres p"
        " JOIN tracks t ON t.id = p.track_id AND t.status = 'present'"
        " JOIN track_genres u ON u.track_id = p.track_id AND u.source = 'user' AND u.shown = 1"
        " JOIN genre_closure c ON c.descendant_id = u.genre_id AND c.ancestor_id = ?"
        " WHERE p.public = 1",
        (gid,),
    ).fetchone()[0]
    for g, _name, n in world(conn, gid):
        if g != gid and (name := public_name(_called(conn, g))):
            marks[name] += n
    top = sorted(marks.items(), key=lambda m: (-m[1], m[0]))[:2]
    if songs >= FEW and top:
        if top[0][1] >= MOST * songs:
            return {"kind": "kind_of", "names": [top[0][0]], "songs": top[0][1], "of": songs}
        if len(top) == 2 and top[1][1] >= MANY * songs:
            both = min(songs, top[0][1] + top[1][1])
            return {"kind": "mix", "names": [t[0] for t in top], "songs": both, "of": songs}
    tree = genres.load_tree(conn)
    level, seen = [gid], {gid}
    while level:
        level = sorted({p for g in level for p in tree.parents.get(g, ())} - seen)
        seen |= set(level)
        for g in level:
            if name := public_name(_called(conn, g)):
                return {"kind": "kind_of", "names": [name], "songs": 0, "of": 0}
    return None


def address(conn: sqlite3.Connection, gid: int) -> dict[str, Any]:
    """`by`: 'you' said it, the 'name' says it, or None: then `hint` may suggest one."""
    names = _called(conn, gid)
    r = conn.execute("SELECT * FROM genre_addresses WHERE genre_id = ?", (gid,)).fetchone()
    said: dict[str, Any] = {"kind": None, "names": [], "by": None, "hint": None}
    if r:
        said |= {
            "kind": r["kind"], "by": "you", "names": [n for n in (r["first"], r["second"]) if n],
        }  # fmt: skip
    elif name := public_name(names):
        said |= {"kind": "same", "names": [name], "by": "name"}
    else:
        said["hint"] = _suggest(conn, gid)
    return said | {"world": [{"id": g, "name": n, "songs": s} for g, n, s in world(conn, gid)]}


def words(conn: sqlite3.Connection, gid: int) -> list[str]:
    """What to type into a shop or say to a friend. Empty: nobody else has a word for it."""
    return list(address(conn, gid)["names"])


def set_address(conn: sqlite3.Connection, gid: int, kind: str, names: Sequence[str] = ()) -> None:
    called = _called(conn, gid)[0]
    if kind not in KINDS:
        raise genres.GenreError(f"Unknown address {kind!r}.")
    if len(names) != {"mine": 0, "mix": 2}.get(kind, 1):
        raise genres.GenreError("A mix has two genres, “only mine” none, everything else one.")
    known = [public_name([n]) for n in names]
    for n, k in zip(names, known, strict=True):
        if k is None:
            raise genres.GenreError(f"“{n}” isn't a name others know. Pick one they do.")
    if len(set(known)) != len(known):
        raise genres.GenreError("That is the same genre twice.")
    what = {
        "same": "is what others call {0}", "kind_of": "is a kind of {0}",
        "mix": "lies between {0} and {1}", "mine": "is only mine",
    }[kind].format(*known)  # fmt: skip
    with step(conn, f"{called} {what}"):
        keep(conn, gid, kind, [k for k in known if k], utc_now())


def keep(conn: sqlite3.Connection, gid: int, kind: str, names: Sequence[str], at: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO genre_addresses VALUES (?, ?, ?, ?, ?)",
        (gid, kind, *[*names, None, None][:2], at),
    )


def remove(conn: sqlite3.Connection, gid: int) -> None:
    with step(conn, f"{_called(conn, gid)[0]} has no public address any more"):
        conn.execute("DELETE FROM genre_addresses WHERE genre_id = ?", (gid,))
