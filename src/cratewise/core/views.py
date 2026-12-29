"""Did your view change? (D-119)

A feeling for music moves on. When two songs sound alike and the user once said yes to a genre for
one and, weeks apart, no for the other, one of three things is true: both are right, the newer
answer is how they hear it today, or the newer one was a slip. Only the user knows, so this asks,
and never changes an answer by itself.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from cratewise.core import genres
from cratewise.core.values import USER
from cratewise.db import transaction, utc_now

NEAR = 10  # among so many nearest songs of the library: alike
APART = timedelta(days=14)  # answers of one sitting are no change of view
SAID = ("both", "newer", "older")

Rows = list[dict[str, Any]]


class ViewError(ValueError):
    """Something the user can read."""


def _when(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        return None


def open_checks(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    """Pairs to ask about, the most alike first; every song comes up once at most."""
    # Borderline and "close, but not it" are meant to lie side by side: no contradiction.
    said: dict[int, dict[str, dict[int, str]]] = defaultdict(lambda: {"yes": {}, "no": {}})
    for r in conn.execute(
        "SELECT x.track_id, x.genre_id, x.created_at, 'no' AS what FROM track_genres x"
        " JOIN tracks t ON t.id = x.track_id AND t.status = 'present'"
        " WHERE x.source = :user AND x.status = 'rejected' AND x.fit IS NULL"
        " UNION ALL SELECT x.track_id, c.ancestor_id, x.created_at, 'yes' FROM track_genres x"
        " JOIN tracks t ON t.id = x.track_id AND t.status = 'present'"
        " JOIN genre_closure c ON c.descendant_id = x.genre_id"
        " WHERE x.source = :user AND x.status = 'accepted'"
        " AND (x.fit IS NULL OR x.fit = 'core')",
        {"user": USER},
    ):
        mine = said[r["genre_id"]][r["what"]]
        mine[r["track_id"]] = max(r["created_at"], mine.get(r["track_id"], ""))
    said = {g: s for g, s in said.items() if s["yes"] and s["no"]}
    if not said:
        return []

    import numpy as np

    from cratewise.core.sound_map import embeddings

    ids, vectors = embeddings(conn)
    at = {int(t): n for n, t in enumerate(ids)}
    done = {tuple(r) for r in conn.execute("SELECT genre_id, yes_id, no_id FROM view_checks")}
    names = genres.load_tree(conn).names
    found: list[tuple[float, dict[str, Any]]] = []
    near: dict[int, dict[int, float]] = {}
    for g, s in said.items():
        for no, no_at in s["no"].items():
            if no not in at:
                continue
            if no not in near:
                like = vectors @ vectors[at[no]]
                like[at[no]] = -2
                best = np.argsort(-like)[:NEAR]
                near[no] = {int(ids[i]): float(like[i]) for i in best}
            for yes, alike in near[no].items():
                a, b = _when(s["yes"].get(yes, "")), _when(no_at)
                if a is None or b is None or abs(a - b) < APART or (g, yes, no) in done:
                    continue
                found.append((alike, {
                    "genre_id": g, "name": names[g], "yes": yes, "no": no,
                    "yes_at": s["yes"][yes], "no_at": no_at,
                    "newer": "yes" if a > b else "no",
                }))  # fmt: skip
    out: list[dict[str, Any]] = []
    used: set[int] = set()
    for _alike, pair in sorted(found, key=lambda f: (-f[0], f[1]["genre_id"])):
        if used.isdisjoint((pair["yes"], pair["no"])):
            used |= {pair["yes"], pair["no"]}
            out.append(pair)
    return out[:limit]


def _said(conn: sqlite3.Connection, song: int) -> Rows:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT track_id, genre_id, source, raw_name, confidence, status, created_at,"
            " inherited_from, fit FROM track_genres WHERE track_id = ? AND source = ?"
            " ORDER BY genre_id",
            (song, USER),
        )
    ]


def settle(conn: sqlite3.Connection, genre_id: int, yes: int, no: int, said: str) -> int:
    """`both`: each answer stays. `newer`: that is how I hear it now, so the older answer follows.
    `older`: the newer one was a slip and follows the older. Returns a number to undo it with."""
    if said not in SAID:
        raise ViewError(f"Unknown answer {said!r}.")
    with transaction(conn):
        pair = next(
            (
                p
                for p in open_checks(conn, limit=10**6)
                if (p["genre_id"], p["yes"], p["no"]) == (genre_id, yes, no)
            ),
            None,
        )
        if pair is None:
            raise ViewError("These two answers no longer disagree.")
        changes: dict[str, Any] = {}
        if said != "both":
            wins = pair["newer"] if said == "newer" else {"yes": "no", "no": "yes"}[pair["newer"]]
            song = no if wins == "yes" else yes
            before = _said(conn, song)
            genres.set_track_genre(
                conn, [song], genre_id, "accepted" if wins == "yes" else "rejected"
            )
            changes = {"song": song, "before": before, "after": _said(conn, song)}
        cur = conn.execute(
            "INSERT INTO view_checks (genre_id, yes_id, no_id, said, changes, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (genre_id, yes, no, said, json.dumps(changes), utc_now()),
        )
        return int(cur.lastrowid or 0)


def undo(conn: sqlite3.Connection, number: int) -> None:
    """The question is open again. A song answered anew since then keeps that answer."""
    with transaction(conn):
        r = conn.execute("SELECT * FROM view_checks WHERE id = ?", (number,)).fetchone()
        if r is None:
            raise ViewError("This answer was already taken back.")
        c = json.loads(r["changes"])
        if c:
            if _said(conn, c["song"]) != c["after"]:
                raise ViewError("You have answered this song again since then. That stays.")
            conn.execute(
                "DELETE FROM track_genres WHERE track_id = ? AND source = ?", (c["song"], USER)
            )
            known = {g[0] for g in conn.execute("SELECT id FROM genres")}
            for row in c["before"]:
                if row["genre_id"] in known:
                    conn.execute(
                        f"INSERT INTO track_genres ({', '.join(row)})"
                        f" VALUES ({', '.join('?' * len(row))})",
                        list(row.values()),
                    )
            genres.recompute(conn, [c["song"]])
        conn.execute("DELETE FROM view_checks WHERE id = ?", (number,))
