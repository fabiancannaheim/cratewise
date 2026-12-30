"""My library against a friend's (M35 F6): what we both have, only they, only I.

The same rules as for playlists (core/playlist_match.py), the user's decisions included. For
large libraries this takes a while, so a job does it and the result is kept until one of the two
libraries changes.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from cratewise.core import fit
from cratewise.core.playlist_export import song_label
from cratewise.core.playlist_match import (
    STATUSES,
    LibraryIndex,
    LibTrack,
    Verdict,
    decide,
    library_index,
    library_version,
    load_decisions,
    match_item,
    want_of,
)
from cratewise.core.tracks import QueryError, fts_expression
from cratewise.db import transaction, utc_now

VERSION = 3  # of what is kept; another number compares again
STEP = 2000  # rows per write, so that nothing else has to wait for long
GROUPS = {
    "both": ("owned", "owned_edit"),
    "theirs": ("missing",),
    "unsure": ("uncertain",),
}


def signature(conn: sqlite3.Connection) -> str:
    """Changes with my library and with what the user decided about matches."""
    said = conn.execute(
        "SELECT count(*), max(decided_at), sum(verdict = 'same') FROM playlist_decisions"
    ).fetchone()
    off = conn.execute("SELECT group_concat(id) FROM library_roots WHERE enabled = 0").fetchone()
    parts = repr((VERSION, library_version(conn), tuple(said), tuple(off)))
    return hashlib.sha256(parts.encode()).hexdigest()[:32]


def state(conn: sqlite3.Connection, friend_id: int) -> dict[str, Any] | None:
    """`counts` is None until compared; `fresh`: nothing has changed since. None: no such friend."""
    friend = conn.execute("SELECT load_id FROM friends WHERE id = ?", (friend_id,)).fetchone()
    if friend is None:
        return None
    row = _last(conn, friend_id)
    job = conn.execute(
        "SELECT id FROM jobs WHERE kind = 'friend_compare' AND json_extract(params, '$.friend') = ?"
        " AND status IN ('queued', 'running', 'paused') ORDER BY id DESC LIMIT 1",
        (friend_id,),
    ).fetchone()
    return {
        "counts": json.loads(row["counts"]) if row else None,
        "fresh": row is not None and row["signature"] == signature(conn),
        "job": job[0] if job else None,
    }


class Writing:
    """Numbers of the versions that are being written right now, in portions: nobody shows them
    yet, but nobody may clear them away or take the same number either."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._now: set[int] = set()
        self._last = 0  # no number is used twice, even if what had it is gone

    @contextmanager
    def number(self, conn: sqlite3.Connection, highest: str) -> Iterator[int]:
        with self._lock:
            n = self._last = 1 + max(self._last, conn.execute(highest).fetchone()[0])
            self._now.add(n)
        try:
            yield n
        finally:
            with self._lock:
                self._now.discard(n)

    def listed(self) -> str:
        """For SQL. Only sure inside the transaction that deletes: what is finished by then
        can be seen there."""
        with self._lock:
            return f"({', '.join(map(str, sorted(self._now)))})"


_runs = Writing()


def _last(conn: sqlite3.Connection, friend_id: int) -> sqlite3.Row | None:
    """The comparison with the version of their library that is shown."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT c.* FROM friend_compares c JOIN friends f ON f.id = c.friend_id"
        " AND f.load_id = c.load_id WHERE c.friend_id = ?",
        (friend_id,),
    ).fetchone()
    return row


def run_of(conn: sqlite3.Connection, friend_id: int) -> int | None:
    row = _last(conn, friend_id)
    return int(row["run_id"]) if row else None


def _note(v: Verdict) -> str | None:
    if v.status == "uncertain" and v.track:
        return song_label(v.track.artist, v.track.title, v.track.mix)
    if v.status == "owned_edit" and v.track:
        return v.track.mix or "Original"
    if v.status == "missing" and v.others:
        return v.others[0][0].mix or "Original"
    return None


def run(
    conn: sqlite3.Connection, friend_id: int, progress: Callable[[int, int], None]
) -> dict[str, Any] | None:
    """Compare and keep the result. None: the friend was removed meanwhile."""
    friend = conn.execute("SELECT load_id FROM friends WHERE id = ?", (friend_id,)).fetchone()
    if friend is None:
        return None
    sweep(conn)  # what a run that was stopped left behind
    now = signature(conn)  # before reading: a change from here on makes the result out of date
    idx = library_index(conn)
    decisions = load_decisions(conn)
    highest = (
        "SELECT max(coalesce((SELECT max(run_id) FROM friend_compares), 0),"
        " coalesce((SELECT max(run_id) FROM friend_matches), 0),"
        " coalesce((SELECT max(run_id) FROM friend_only_mine), 0))"
    )
    with _runs.number(conn, highest) as run_id:
        counts = _write(conn, run_id, friend_id, friend["load_id"], now, idx, decisions, progress)
    sweep(conn)
    return counts


def _write(
    conn: sqlite3.Connection, run_id: int, friend_id: int, load_id: int, now: str,
    idx: LibraryIndex, decisions: dict[str, list[tuple[int, str]]],
    progress: Callable[[int, int], None],
) -> dict[str, Any]:  # fmt: skip
    theirs = conn.execute(
        "SELECT id, artist, title, mix, isrc, duration_s, label, genres, bpm, year"
        " FROM friend_tracks WHERE load_id = ? ORDER BY id",
        (load_id,),
    ).fetchall()
    taste = fit.Taste(fit.my_songs(conn), (dict(s) for s in theirs))
    counts = dict.fromkeys(STATUSES, 0)
    known: set[int] = set()  # my files of songs they have
    for start in range(0, len(theirs), STEP):
        rows = []
        for n, song in enumerate(theirs[start : start + STEP], start):
            if n % 100 == 0:
                progress(n, len(theirs))
            v = match_item(want_of(dict(song)), idx, decisions, known)
            counts[v.status] += 1
            rows.append(
                (run_id, song["id"], v.status, _note(v), v.track.id if v.track else None,
                 round(taste.score(song), 4), json.dumps(taste.why(song), ensure_ascii=False))
            )  # fmt: skip
        with transaction(conn):
            conn.executemany(
                "INSERT INTO friend_matches (run_id, friend_track_id, status, note, track_id,"
                " fit, why) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    # One row per song of mine, whatever the number of copies.
    best: dict[tuple[Any, ...], LibTrack] = {}
    shared: set[tuple[Any, ...]] = set()
    for t in idx.tracks.values():
        if not t.artist or not t.title:
            continue
        key = (t.title_n, t.main, t.mix_n) if t.title_n and t.main else (t.id,)
        if t.id in known:
            shared.add(key)
        if key not in best or t.rank < best[key].rank:
            best[key] = t
    mine = [(run_id, t.id) for k, t in best.items() if k not in shared]
    for start in range(0, len(mine), STEP):
        with transaction(conn):
            conn.executemany(
                "INSERT INTO friend_only_mine VALUES (?, ?)", mine[start : start + STEP]
            )
    with transaction(conn):
        conn.execute(
            "INSERT OR REPLACE INTO friend_compares VALUES (?, ?, ?, ?, ?, ?)",
            (friend_id, run_id, load_id, now, utc_now(),
             json.dumps({**counts, "mine": len(mine)})),
        )  # fmt: skip
    progress(len(theirs), len(theirs))
    return {**counts, "mine": len(mine)}


def answer(
    conn: sqlite3.Connection, friend_id: int, song_id: int, track_id: int, verdict: str
) -> bool:
    """'My file is / isn't their song' ('clear' forgets it), for playlists too. This song and the
    counts follow at once, the rest ("Only I") with the next comparison: it is out of date now.
    False: their library has changed meanwhile."""
    song = conn.execute(
        "SELECT t.id, t.artist, t.title, t.mix, t.isrc, t.duration_s FROM friend_tracks t"
        " JOIN friends f ON f.load_id = t.load_id WHERE f.id = ? AND t.id = ?",
        (friend_id, song_id),
    ).fetchone()
    if song is None:
        return False
    item = dict(song)
    decide(conn, item, track_id, verdict)
    v = match_item(want_of(item), library_index(conn), load_decisions(conn))
    with transaction(conn):
        last = _last(conn, friend_id)
        row = (
            last
            and conn.execute(
                "SELECT status FROM friend_matches WHERE run_id = ? AND friend_track_id = ?",
                (last["run_id"], song_id),
            ).fetchone()
        )
        if last and row:
            counts = json.loads(last["counts"])
            counts[row["status"]] -= 1
            counts[v.status] += 1
            conn.execute(
                "UPDATE friend_matches SET status = ?, note = ?, track_id = ?"
                " WHERE run_id = ? AND friend_track_id = ?",
                (v.status, _note(v), v.track.id if v.track else None, last["run_id"], song_id),
            )
            conn.execute(
                "UPDATE friend_compares SET counts = ? WHERE friend_id = ?",
                (json.dumps(counts), friend_id),
            )
    return True


def sweep(conn: sqlite3.Connection) -> None:
    """Delete results nobody shows any more, a little at a time."""
    conn.execute("DELETE FROM friend_compares WHERE friend_id NOT IN (SELECT id FROM friends)")
    for table, column in (("friend_matches", "friend_track_id"), ("friend_only_mine", "track_id")):
        with transaction(conn):
            old = [
                r[0]
                for r in conn.execute(
                    f"SELECT DISTINCT run_id FROM {table} WHERE run_id NOT IN"
                    f" (SELECT run_id FROM friend_compares) AND run_id NOT IN {_runs.listed()}"
                )
            ]
        for run_id in old:
            while True:
                with transaction(conn):
                    gone = conn.execute(
                        f"DELETE FROM {table} WHERE run_id = ? AND {column} IN"
                        f" (SELECT {column} FROM {table} WHERE run_id = ? LIMIT {STEP})",
                        (run_id, run_id),
                    ).rowcount
                if gone < STEP:
                    break


# ---------------------------------------------------------------------- only I have it

_GENRES = (
    "(SELECT group_concat(g.name, ', ') FROM track_genres tg JOIN genres g ON g.id = tg.genre_id"
    " WHERE tg.track_id = t.id AND tg.shown = 1)"
)
_SORTS = {
    **{c: f"t.{c} COLLATE NOCASE" for c in ("artist", "title", "mix", "album", "label")},
    "genres": f"{_GENRES} COLLATE NOCASE",
    "format": "t.ext",
    "bpm": "t.bpm",
    "key": "CAST(t.key_camelot AS INTEGER) * 2 + (substr(t.key_camelot, -1) = 'B')",
    "energy": "t.energy",
    "duration": "t.duration_s",
    "year": "t.year",
}


def only_mine(
    conn: sqlite3.Connection,
    friend_id: int,
    q: str = "",
    sort: str = "artist",
    desc: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """One page of my songs the friend doesn't have, in the form of a friend's songs."""
    if sort not in _SORTS:
        raise QueryError(f"Can't sort by '{sort}' (known: {', '.join(_SORTS)}).")
    source = (
        "FROM friend_only_mine m JOIN tracks t ON t.id = m.track_id AND t.status = 'present'"
        " WHERE m.run_id = ?"
    )
    args: list[Any] = [run_of(conn, friend_id) or 0]
    if q and (words := fts_expression(q)):
        source += " AND t.id IN (SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH ?)"
        args.append(words)
    (total,) = conn.execute(f"SELECT count(*) {source}", args).fetchone()
    order, way = _SORTS[sort], "DESC" if desc else "ASC"
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT t.id {source} ORDER BY ({order}) IS NULL, {order} {way},"
            " t.title COLLATE NOCASE, t.id"
            " LIMIT ? OFFSET ?",
            [*args, limit, offset],
        )
    ]
    rows = {
        r["id"]: dict(r)
        for r in conn.execute(
            f"SELECT t.id, t.artist, t.title, t.mix, t.album, t.label, t.year, {_GENRES} AS genres,"
            " t.bpm, t.key_camelot AS key, t.energy, t.duration_s AS duration, t.ext AS format,"
            f" t.isrc FROM tracks t WHERE t.id IN ({','.join('?' * len(ids))})",
            ids,
        )
    }
    return [rows[i] for i in ids], int(total)
