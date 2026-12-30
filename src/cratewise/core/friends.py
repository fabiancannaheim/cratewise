"""The libraries of friends (M35, docs/PLAN_SHARE.md): loading their file, and reading it.

Read-only for the user and strictly apart from the own library. A new version replaces the old one
in one short step; if anything is wrong with the file, what was loaded before stays.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from cratewise.core import compare, share, wishlist
from cratewise.core.matching import match_key
from cratewise.core.playlist_match import item_keys
from cratewise.core.tracks import QueryError, fts_expression
from cratewise.db import transaction, utc_now

STEP = 2000  # songs per write, so that nothing else has to wait for long
# In `settings`: the random id in my own file, the name I chose, how often I wrote it.
MY_ID, MY_NAME, MY_SERIAL = "share.id", "share.name", "share.serial"

_COLUMNS = (
    "id", "artist", "title", "mix", "album", "label", "year", "genres", "bpm", "key_camelot AS key",
    "energy", "duration_s AS duration", "format", "isrc",
)  # fmt: skip
_TEXT = ("artist", "title", "mix", "album", "label", "genres", "format")
SORTS: dict[str, str] = {
    **{c: f"f.{c} COLLATE NOCASE" for c in _TEXT},
    "bpm": "f.bpm",
    "key": "CAST(f.key_camelot AS INTEGER) * 2 + (substr(f.key_camelot, -1) = 'B')",
    "energy": "f.energy",
    "duration": "f.duration_s",
    "year": "f.year",
}

_loads = compare.Writing()


def my_id(conn: sqlite3.Connection) -> str:
    """The random id of this install, made the first time it is needed."""
    conn.execute(
        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (MY_ID, uuid.uuid4().hex)
    )
    return str(conn.execute("SELECT value FROM settings WHERE key = ?", (MY_ID,)).fetchone()[0])


def my_name(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (MY_NAME,)).fetchone()
    return str(row[0]) if row else ""


def next_header(conn: sqlite3.Connection, name: str) -> share.Header:
    """For a new version of my file: the running number goes up by one."""
    ident = my_id(conn)
    with transaction(conn):
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (MY_NAME, name))
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, '1') ON CONFLICT (key)"
            " DO UPDATE SET value = CAST(value AS INTEGER) + 1",
            (MY_SERIAL,),
        )
        serial = conn.execute("SELECT value FROM settings WHERE key = ?", (MY_SERIAL,)).fetchone()
    return share.Header(ident, name, utc_now(), int(serial[0]))


# ---------------------------------------------------------------------- loading


def load(conn: sqlite3.Connection, file: Path) -> dict[str, Any]:
    """Read a friend's file and take it over. `state`: new, updated, same or older. Raises
    ShareError with a reason for the user, and then nothing has changed."""
    try:
        header, shared = share.read(file)
    except OSError as e:
        raise share.ShareError("The file can't be opened.") from e
    if header.id == my_id(conn):
        raise share.ShareError("This is your own library.")
    old = conn.execute("SELECT id, serial FROM friends WHERE share_id = ?", (header.id,)).fetchone()
    if old is not None and header.serial <= old["serial"]:
        state = "same" if header.serial == old["serial"] else "older"
        return {"friend": old["id"], "state": state, "songs": len(shared.songs)}

    _sweep(conn)  # what a load that was stopped halfway left behind
    highest = (
        "SELECT max(coalesce((SELECT max(load_id) FROM friend_tracks), 0),"
        " coalesce((SELECT max(load_id) FROM friends), 0))"
    )
    with _loads.number(conn, highest) as version:
        fid = _write(conn, version, header, shared)
    _sweep(conn)
    return {"friend": fid, "state": "new" if old is None else "updated",
            "songs": len(shared.songs)}  # fmt: skip


def _write(
    conn: sqlite3.Connection, version: int, header: share.Header, shared: share.Shared
) -> int:
    rows = [
        (version, n, s["artist"], s["title"], s.get("mix"), s.get("album"), s.get("label"),
         s.get("year"), ", ".join(s.get("genres", [])) or None, s.get("bpm"), s.get("key"),
         s.get("energy"), s.get("duration"), s.get("format"), s.get("isrc"),
         match_key(s["artist"], s["title"], s.get("mix")))
        for n, s in enumerate(shared.songs)
    ]  # fmt: skip
    for start in range(0, len(rows), STEP):
        with transaction(conn):
            conn.executemany(
                "INSERT INTO friend_tracks (load_id, place, artist, title, mix, album, label, year,"
                " genres, bpm, key_camelot, energy, duration_s, format, isrc, match_key)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows[start : start + STEP],
            )
    # From here on the new version is the one shown.
    with transaction(conn):
        conn.executemany(
            "INSERT INTO friend_playlists (load_id, position, name, places) VALUES (?, ?, ?, ?)",
            [
                (version, n, p["name"], json.dumps(p["songs"]))
                for n, p in enumerate(shared.playlists)
            ],
        )
        conn.execute(
            "INSERT INTO friends (share_id, name, serial, updated_at, loaded_at, songs, load_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (share_id) DO UPDATE SET"
            " name = excluded.name, serial = excluded.serial, updated_at = excluded.updated_at,"
            " loaded_at = excluded.loaded_at, songs = excluded.songs, load_id = excluded.load_id"
            # Unless somebody else has loaded a newer one meanwhile.
            " WHERE excluded.serial >= friends.serial",
            (header.id, header.name, header.serial, header.updated, utc_now(), len(rows), version),
        )
        fid = conn.execute("SELECT id FROM friends WHERE share_id = ?", (header.id,)).fetchone()[0]
    return int(fid)


def _sweep(conn: sqlite3.Connection) -> None:
    """Delete versions nobody shows any more, a little at a time."""

    def old() -> str:
        return f"load_id NOT IN (SELECT load_id FROM friends) AND load_id NOT IN {_loads.listed()}"

    with transaction(conn):
        conn.execute(f"DELETE FROM friend_playlists WHERE {old()}")
    while True:
        with transaction(conn):
            gone = conn.execute(
                f"DELETE FROM friend_tracks WHERE id IN"
                f" (SELECT id FROM friend_tracks WHERE {old()} LIMIT {STEP})"
            ).rowcount
        if gone < STEP:
            return


# ---------------------------------------------------------------------- friends


def overview(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        {**dict(r), "counts": json.loads(r["counts"]) if r["counts"] else None}
        for r in conn.execute(
            "SELECT f.id, coalesce(f.own_name, f.name) AS name, f.name AS their_name,"
            " f.updated_at, f.loaded_at, f.songs, c.counts,"
            " (SELECT count(*) FROM friend_playlists p WHERE p.load_id = f.load_id) AS playlists"
            " FROM friends f LEFT JOIN friend_compares c ON c.friend_id = f.id"
            " AND c.load_id = f.load_id ORDER BY coalesce(f.own_name, f.name) COLLATE NOCASE, f.id"
        )
    ]


def rename(conn: sqlite3.Connection, friend_id: int, name: str) -> bool:
    """Empty: back to the name they chose."""
    cur = conn.execute(
        "UPDATE friends SET own_name = ? WHERE id = ?", (share.text(name, 80) or None, friend_id)
    )
    return cur.rowcount > 0


def remove(conn: sqlite3.Connection, friend_id: int) -> bool:
    """Forget a friend's library. Their file isn't touched."""
    with transaction(conn):
        found = conn.execute("DELETE FROM friends WHERE id = ?", (friend_id,)).rowcount > 0
    _sweep(conn)
    compare.sweep(conn)
    return found


def playlists(conn: sqlite3.Connection, friend_id: int) -> list[dict[str, Any]]:
    return [
        {"id": r["id"], "name": r["name"], "songs": len(json.loads(r["places"]))}
        for r in conn.execute(
            "SELECT id, name, places FROM friend_playlists WHERE load_id ="
            " (SELECT load_id FROM friends WHERE id = ?) ORDER BY position",
            (friend_id,),
        )
    ]


def genres(conn: sqlite3.Connection, friend_id: int) -> list[dict[str, Any]]:
    """Their genre names, the most used first."""
    count: Counter[str] = Counter()
    for names, n in conn.execute(
        "SELECT genres, count(*) FROM friend_tracks WHERE genres IS NOT NULL AND load_id ="
        " (SELECT load_id FROM friends WHERE id = ?) GROUP BY genres",
        (friend_id,),
    ):
        for name in names.split(", "):
            count[name] += n
    return [{"name": k, "songs": v} for k, v in count.most_common()]


def search(
    conn: sqlite3.Connection,
    friend_id: int,
    q: str = "",
    genre: str = "",
    sort: str = "artist",
    desc: bool = False,
    limit: int = 100,
    offset: int = 0,
    playlist: int | None = None,
    have: str = "",
) -> tuple[list[dict[str, Any]], int]:
    """One page of a friend's songs and how many there are. `playlist`: only its songs, and
    with the sort "place" in its order."""
    if sort not in (*SORTS, "fit") and not (sort == "place" and playlist is not None):
        raise QueryError(f"Can't sort by '{sort}' (known: {', '.join(SORTS)}).")
    where, args = "f.load_id = (SELECT load_id FROM friends WHERE id = ?)", [friend_id]  # type: str, list[Any]
    if q and (words := fts_expression(q)):
        where += (
            " AND f.id IN (SELECT rowid FROM friend_tracks_fts WHERE friend_tracks_fts MATCH ?)"
        )
        args.append(words)
    if genre:
        where += " AND instr(', ' || f.genres || ', ', ', ' || ? || ', ') > 0"
        args.append(genre)
    run_id = compare.run_of(conn, friend_id)
    if have:
        if have not in compare.GROUPS:
            raise QueryError(f"Can't filter by '{have}' (known: {', '.join(compare.GROUPS)}).")
        status = ", ".join(f"'{s}'" for s in compare.GROUPS[have])
        where += (
            " AND f.id IN (SELECT friend_track_id FROM friend_matches"
            f" WHERE run_id = ? AND status IN ({status}))"
        )
        args.append(run_id or 0)
    order = SORTS.get(sort, "")
    if sort == "fit":  # what suits my library best comes first
        order = (
            f"(SELECT -m.fit FROM friend_matches m WHERE m.run_id = {run_id or 0}"
            " AND m.friend_track_id = f.id)"
        )
    if playlist is not None:
        # A song that is in it twice shows once, at its first place.
        listed = (
            "(SELECT min(j.key) FROM friend_playlists p, json_each(p.places) j"
            f" WHERE p.id = {int(playlist)} AND p.load_id = f.load_id AND j.value = f.place)"
        )
        where += f" AND {listed} IS NOT NULL"
        order = order or listed
    (total,) = conn.execute(f"SELECT count(*) FROM friend_tracks f WHERE {where}", args).fetchone()
    way = "DESC" if desc else "ASC"
    # Only ids are sorted, then the page is fetched (as in core/tracks.py).
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT f.id FROM friend_tracks f WHERE {where}"
            f" ORDER BY ({order}) IS NULL, {order} {way}, f.id {way} LIMIT ? OFFSET ?",
            [*args, limit, offset],
        )
    ]
    if not ids:
        return [], int(total)
    return songs(conn, run_id, ids), int(total)


def songs(conn: sqlite3.Connection, run_id: int | None, ids: list[int]) -> list[dict[str, Any]]:
    """These songs of a friend, with what is known about them in my library."""
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT {', '.join(_COLUMNS)}, m.status AS have, m.note, m.track_id, m.why"
        " FROM friend_tracks LEFT JOIN"
        f" friend_matches m ON m.run_id = ? AND m.friend_track_id = id WHERE id IN ({marks})",
        [run_id or 0, *ids],
    )
    by_id = {r["id"]: dict(r) for r in rows}
    wanted = wishlist.listed(conn)
    for song in by_id.values():
        song["why"] = json.loads(song["why"] or "[]")
        keys = wishlist.keys_of(song) if wanted else []
        song["wanted"] = next((wanted[k] for k in keys if k in wanted), None)  # its number there
    _my_side(conn, list(by_id.values()))
    return [by_id[i] for i in ids]


def _my_side(conn: sqlite3.Connection, page: list[dict[str, Any]]) -> None:
    """`my`: the file of mine that may be this song. `said`: what the user answered, as long as
    it is the reason for what is shown."""
    maybe = [s["track_id"] for s in page if s["have"] == "uncertain" and s["track_id"]]
    files = {
        r["id"]: dict(r)
        for r in conn.execute(
            "SELECT id, artist, title, mix, bpm, key_camelot AS key, duration_s FROM tracks"
            f" WHERE status = 'present' AND id IN ({','.join('?' * len(maybe))})",
            maybe,
        )
    }
    keys: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in page:
        for k in item_keys(s):
            keys[k].append(s)
    answers = conn.execute(
        "SELECT item_key, track_id, verdict FROM playlist_decisions"
        f" WHERE item_key IN ({','.join('?' * len(keys))}) ORDER BY decided_at",
        list(keys),
    ).fetchall()
    said: dict[int, dict[str, Any]] = {}
    for a in answers:
        for song in keys[a["item_key"]]:
            why = {"same": "owned", "not": "missing"}[a["verdict"]]
            if song["have"] == why and (why == "missing" or song["track_id"] == a["track_id"]):
                said[song["id"]] = {"track_id": a["track_id"], "verdict": a["verdict"]}
    for song in page:
        mine = song.pop("track_id")
        song["my"] = files.get(mine) if song["have"] == "uncertain" else None
        song["said"] = said.get(song["id"])
