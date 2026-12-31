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
PORTION = 256  # songs compared with the library at once
SAID = ("both", "newer", "older")

Rows = list[dict[str, Any]]


class ViewError(ValueError):
    """Something the user can read."""


def _when(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        return None


def open_checks(
    conn: sqlite3.Connection, limit: int = 20, only: tuple[int, int, int] | None = None
) -> list[dict[str, Any]]:
    """Pairs to ask about, the most alike first; every song comes up once at most. `only`: just
    this one (genre, yes, no), if it is still a question."""
    # Borderline, "close, but not it" and a song that is mostly something else are meant to lie
    # side by side: no contradiction.
    said: dict[int, dict[str, dict[int, str]]] = defaultdict(lambda: {"yes": {}, "no": {}})
    for r in conn.execute(
        "SELECT x.track_id, x.genre_id, x.created_at, 'no' AS what FROM track_genres x"
        " JOIN tracks t ON t.id = x.track_id AND t.status = 'present'"
        " WHERE x.source = :user AND x.status = 'rejected' AND x.fit IS NULL"
        " UNION ALL SELECT x.track_id, c.ancestor_id, x.created_at, 'yes' FROM track_genres x"
        " JOIN tracks t ON t.id = x.track_id AND t.status = 'present'"
        " JOIN genre_closure c ON c.descendant_id = x.genre_id"
        " WHERE x.source = :user AND x.status = 'accepted'"
        " AND (x.fit IS NULL OR x.fit = 'core') AND (x.share IS NULL OR x.share >= 0.5)",
        {"user": USER},
    ):
        if only and (r["genre_id"], r["track_id"]) not in (only[:2], (only[0], only[2])):
            continue
        mine = said[r["genre_id"]][r["what"]]
        mine[r["track_id"]] = max(r["created_at"], mine.get(r["track_id"], ""))
    done = {tuple(r) for r in conn.execute("SELECT genre_id, yes_id, no_id FROM view_checks")}
    # What sounds alike is slow to look up, so only for a no with a yes far enough away.
    dated = {g: {t: d for t, at in s["yes"].items() if (d := _when(at))} for g, s in said.items()}
    nos: dict[int, list[tuple[int, datetime]]] = defaultdict(list)
    for g, s in said.items():
        if dated[g]:
            first, last = min(dated[g].values()), max(dated[g].values())
            for no, at in s["no"].items():
                b = _when(at)
                if b and max(abs(b - first), abs(b - last)) >= APART:
                    nos[no].append((g, b))
    if not nos:
        return []

    import numpy as np

    from cratewise.core.sound_map import embeddings

    ids, vectors = embeddings(conn)
    row_of = {int(t): n for n, t in enumerate(ids)}
    names = genres.load_tree(conn).names
    found: list[tuple[float, dict[str, Any]]] = []
    known = [no for no in nos if no in row_of]
    for k in range(0, len(known), PORTION):
        part = known[k : k + PORTION]
        like = vectors[[row_of[no] for no in part]] @ vectors.T
        for no, row in zip(part, like, strict=True):
            row[row_of[no]] = -2
            best = np.argpartition(-row, min(NEAR, len(row) - 1))[:NEAR]
            for n in best:
                yes = int(ids[n])
                for g, b in nos[no]:
                    a = dated[g].get(yes)
                    if a is None or abs(a - b) < APART or (g, yes, no) in done:
                        continue
                    found.append((float(row[n]), {
                        "genre_id": g, "name": names[g], "yes": yes, "no": no,
                        "yes_at": said[g]["yes"][yes], "no_at": said[g]["no"][no],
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
            " inherited_from, fit, share FROM track_genres WHERE track_id = ? AND source = ?"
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
        pair = next(iter(open_checks(conn, only=(genre_id, yes, no))), None)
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
