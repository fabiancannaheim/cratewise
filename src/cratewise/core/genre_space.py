"""Every song once, with how much of it lies in each of its genres (map prototypes, G5). The tree
stays the picture of the genres; a song between two of them lies between them. Its shares add up
to one."""

from __future__ import annotations

import sqlite3
from typing import Any

from cratewise.core import genres
from cratewise.core.genre_steps import step

LIMIT = 60_000


def songs(conn: sqlite3.Connection, layer: genres.Layer = "shown") -> dict[str, Any]:
    """Rows: id, genres (the main one first), their shares, own word, energy, where it lies by
    sound (x, y; empty when never listened to), artist, title, artwork. No genre: empty lists."""
    flag = "public" if layer == "public" else "shown"  # goes into the SQL, never from outside
    of: dict[int, dict[int, float | None]] = {}
    mine: set[int] = set()
    for r in conn.execute(
        f"SELECT x.track_id, x.genre_id, MAX(x.share), MAX(x.source = 'user') FROM track_genres x"
        f" JOIN tracks t ON t.id = x.track_id AND t.status = 'present' WHERE x.{flag} = 1"
        " GROUP BY x.track_id, x.genre_id ORDER BY x.track_id, x.genre_id"
    ):
        of.setdefault(r[0], {})[r[1]] = r[2]
        if r[3]:
            mine.add(r[0])
    rows = conn.execute(
        "SELECT id, energy, sound_x, sound_y, artist, title, filename, has_artwork FROM tracks"
        " WHERE status = 'present' ORDER BY id"
    ).fetchall()
    total = len(rows)
    if total > LIMIT:
        rows = [rows[int(i * total / LIMIT)] for i in range(LIMIT)]
    out = []
    for t in rows:
        parts = _parts(of.get(t["id"], {}))
        out.append([
            t["id"], [g for g, _ in parts], [w for _, w in parts], t["id"] in mine,
            _short(t["energy"]), _short(t["sound_x"]), _short(t["sound_y"]),
            t["artist"] or "", t["title"] or t["filename"] or "", bool(t["has_artwork"]),
        ])  # fmt: skip
    return {"songs": out, "total": total, "sampled": total > LIMIT}


def move(conn: sqlite3.Connection, track: int, to: list[int], share: float = 0.5) -> None:
    """The user pulled a song to another place on the map: into a genre, or between two (`share` of
    it is the first). The genres it was in until now, and that don't lead to the new ones, are a no
    from then on. One step, which can be taken back."""
    song = conn.execute("SELECT title, filename FROM tracks WHERE id = ?", (track,)).fetchone()
    names = genres.load_tree(conn).names
    if song is None or not 1 <= len(to) <= 2 or any(g not in names for g in to):
        raise genres.GenreError("This place on the map doesn't exist.")
    marks = ",".join("?" * len(to))
    old = conn.execute(
        "SELECT DISTINCT genre_id FROM track_genres WHERE track_id = ? AND shown = 1 AND genre_id"
        f" NOT IN (SELECT ancestor_id FROM genre_closure WHERE descendant_id IN ({marks}))"
        f" AND genre_id NOT IN ({marks})",
        (track, *to, *to),
    ).fetchall()
    where = " and ".join(names[g] for g in to)
    with step(conn, f"{song['title'] or song['filename']}: to {where}"):
        for r in old:
            genres.set_track_genre(conn, [track], r[0], "rejected")
        if len(to) == 2:
            genres.set_between(conn, [track], to[0], to[1], share)
        else:
            genres.set_track_genre(conn, [track], to[0], "accepted")


def _parts(shares: dict[int, float | None]) -> list[tuple[int, float]]:
    """Counts only when exactly two genres have a share (D-127); otherwise all are equal."""
    said = {g: s for g, s in shares.items() if s}
    if len(shares) == 2 and len(said) == 2:
        whole = sum(said.values())
        return sorted(((g, round(s / whole, 3)) for g, s in said.items()), key=lambda p: -p[1])
    return [(g, round(1 / len(shares), 3)) for g in shares]


def _short(x: float | None) -> float | None:
    return None if x is None else round(x, 3)
