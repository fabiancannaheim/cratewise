"""Review as questions (U9, D-063): what waits for the user, put together so that one answer can
settle many songs, and an undo that puts everything back exactly.

A question has a `key`, a kind and the ids of its songs:

- `genre:<id>`: "Are these Deep House?"
- `detail:<source>:<fill|change|check>`: details one source found. `fill` only fills empty ones,
  `change` replaces something, `check` is what Cratewise couldn't confirm (never answered in bulk).
- `recording:<track id>`: "Which recording is this?", one per recording (copies answer together).

Every answer stores the rows it touched before and after. Undo restores a song only while it is
still as the answer left it: what the user did since then wins.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from cratewise.core import genres, identify, online, values
from cratewise.core.genres import ASSISTANT, LIBRARY
from cratewise.core.values import FIELDS, USER
from cratewise.db import transaction
from cratewise.db.connection import utc_now

KEEP = 1000  # answers that can still be undone
UNSURE = 0.5  # an AI finding below this was not found on its page
SONG = (
    "id, artist, title, mix, bpm, key_camelot, energy, duration_s, has_artwork, filename,"
    " genre_names, album, label, year, ext"
)

Rows = list[dict[str, Any]]


class ReviewError(ValueError):
    """Something the user can read."""


def _marks(ids: Sequence[Any]) -> str:
    return ",".join("?" * len(ids))


def _by_track(
    conn: sqlite3.Connection, sql: str, ids: Sequence[int], *args: Any
) -> dict[int, Rows]:
    """`sql` with {ids} filled in, in portions, grouped by track_id."""
    out: dict[int, Rows] = defaultdict(list)
    for i in range(0, len(ids), 500):
        part = ids[i : i + 500]
        for r in conn.execute(sql.replace("{ids}", _marks(part)), (*part, *args)):
            out[r["track_id"]].append(dict(r))
    return out


# ---------------------------------------------------------------------- questions


def _details(conn: sqlite3.Connection, field: str | None = None) -> dict[str, dict[int, Rows]]:
    """Open details: key -> track -> its suggestions, in the order they were found."""
    per: dict[tuple[str, int], Rows] = defaultdict(list)
    for r in conn.execute(
        f"""SELECT v.id, v.track_id, v.field, v.value, v.source, v.source_ref, v.confidence, v.url,
                   v.quote, s.filename AS ref_filename,
                   {", ".join(f"t.{f} AS now_{f}" for f in FIELDS)}
            FROM track_values v JOIN tracks t ON t.id = v.track_id
            LEFT JOIN tracks s ON v.source = 'copy' AND s.id = CAST(v.source_ref AS INTEGER)
            WHERE v.status = 'review' AND t.status = 'present' AND (? IS NULL OR v.field = ?)
            ORDER BY v.id""",
        (field, field),
    ):
        if r["field"] not in FIELDS:
            continue
        d = {k: r[k] for k in ("id", "field", "value", "source", "source_ref", "confidence", "url",
                               "quote", "ref_filename")}  # fmt: skip
        d["label"] = FIELDS[r["field"]].label
        d["now"] = r[f"now_{r['field']}"]
        check = r["source"] == "llm" and r["confidence"] < UNSURE
        per[(f"{r['source']}:check" if check else r["source"], r["track_id"])].append(d)
    out: dict[str, dict[int, Rows]] = defaultdict(dict)
    for (source, tid), rows in per.items():
        how = ":change" if any(d["now"] for d in rows) else ":fill"
        kind = "" if source.endswith(":check") else how
        out[f"detail:{source}{kind}"][tid] = rows
    return out


def questions(conn: sqlite3.Connection, field: str | None = None) -> list[dict[str, Any]]:
    """Everything that waits, biggest first within its kind: genres, details, recordings.
    `field`: only suggestions for this detail."""
    out: list[dict[str, Any]] = []
    if field is None:
        per: dict[str, dict[str, Any]] = {}
        for r in conn.execute(
            """SELECT tg.genre_id, g.name, tg.track_id, tg.source, tg.raw_name,
                      MAX(tg.confidence) AS sure, t.genre_names,
                      CASE tg.source WHEN 'discogs' THEN (SELECT group_concat(genre_id, '-')
                        FROM track_genres o WHERE o.track_id = t.id AND o.shown = 1) END AS other
               FROM track_genres tg JOIN genres g ON g.id = tg.genre_id
               JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
               WHERE tg.status = 'review' GROUP BY tg.track_id, tg.genre_id
               ORDER BY sure DESC, t.bpm, tg.track_id"""
        ):
            # Two sources name different genres: a question of its own per pair (D-118).
            key = f"genre:{r['genre_id']}" + (f":{r['other']}" if r["other"] else "")
            q = per.setdefault(key, {
                "key": key, "kind": "genre", "name": r["name"],
                "other": r["genre_names"] if r["other"] else None,
                "genre_id": r["genre_id"], "ids": [], "why": Counter(),
            })  # fmt: skip
            q["ids"].append(r["track_id"])
            q["why"][(r["source"], r["raw_name"] if r["source"] == LIBRARY else None)] += 1
        for q in sorted(per.values(), key=lambda q: (-len(q["ids"]), q["name"])):
            why = [{"source": s, "raw_name": raw, "n": n} for (s, raw), n in q["why"].most_common()]
            out.append({**q, "why": why})
    for key, tracks in sorted(_details(conn, field).items(), key=lambda kv: (-len(kv[1]), kv[0])):
        _, source, how = key.split(":")
        labels = Counter(lab for rows in tracks.values() for lab in {d["label"] for d in rows})
        order = sorted(
            (f.label for f in FIELDS.values() if labels[f.label]), key=lambda x: -labels[x]
        )
        out.append({
            "key": key, "kind": "detail", "source": source, "how": how, "ids": list(tracks),
            "fields": [{"label": lab, "n": labels[lab]} for lab in order],
        })  # fmt: skip
    if field is None:
        same: dict[Any, list[int]] = defaultdict(list)
        for r in conn.execute(
            """SELECT i.track_id, i.recording_mbid FROM identifications i
               JOIN tracks t ON t.id = i.track_id AND t.status = 'present'
               WHERE i.state = 'review' ORDER BY i.recording_mbid, t.id"""
        ):
            same[r["recording_mbid"] or r["track_id"]].append(r["track_id"])
        out += [
            {"key": f"recording:{ids[0]}", "kind": "recording", "ids": ids} for ids in same.values()
        ]
    return out


def items(
    conn: sqlite3.Connection, key: str, ids: Sequence[int], field: str | None = None
) -> list[dict[str, Any]]:
    """The songs of a question with what is suggested for each, in the order of `ids`. Songs
    without an open suggestion any more are left out."""
    kind, _, rest = key.partition(":")
    songs = {
        t["track_id"]: t
        for rows in _by_track(
            conn, f"SELECT {SONG}, id AS track_id FROM tracks WHERE id IN ({{ids}})", ids
        ).values()
        for t in rows
    }
    extra: dict[int, dict[str, Any]] = {}
    if kind == "genre":
        for tid, rows in _by_track(
            conn,
            "SELECT track_id, source, raw_name, confidence FROM track_genres"
            " WHERE track_id IN ({ids}) AND genre_id = ? AND status = 'review'"
            " ORDER BY confidence DESC",
            ids, rest.split(":")[0],
        ).items():  # fmt: skip
            extra[tid] = {"source": rows[0]["source"], "raw_name": rows[0]["raw_name"]}
    elif kind == "detail":
        open_ = _details(conn, field).get(key, {})
        extra = {tid: {"values": open_[tid]} for tid in ids if tid in open_}
    elif kind == "recording":
        for tid, rows in _by_track(
            conn,
            "SELECT track_id, reason, candidates FROM identifications"
            " WHERE track_id IN ({ids}) AND state = 'review'",
            ids,
        ).items():
            found = json.loads(rows[0]["candidates"] or "[]")
            extra[tid] = {
                "reason": rows[0]["reason"],
                "candidates": [c for c in found if c["verdict"] == "pass"],
            }
    return [{**songs[i], **extra[i]} for i in ids if i in songs and i in extra]


# ---------------------------------------------------------------------- answers


def _user_genres(conn: sqlite3.Connection, ids: Sequence[int]) -> dict[int, Rows]:
    found = _by_track(
        conn,
        "SELECT track_id, genre_id, raw_name, confidence, status, created_at, inherited_from, fit,"
        " share FROM track_genres WHERE track_id IN ({ids}) AND source = ? ORDER BY genre_id",
        ids, USER,
    )  # fmt: skip
    # Without an empty `fit` or `share`, answers stored before they existed can still be undone.
    return {
        i: [{k: v for k, v in r.items() if k not in ("fit", "share") or v} for r in rows]
        for i, rows in found.items()
    }


def _hints(conn: sqlite3.Connection, ids: Sequence[int]) -> dict[int, Rows]:
    """Suggestions of the library and of assistants: an answer deletes them, nothing makes them
    again."""
    return _by_track(
        conn,
        "SELECT track_id, genre_id, source, raw_name, confidence, created_at FROM track_genres"
        " WHERE track_id IN ({ids}) AND source IN (?, ?)",
        ids, LIBRARY, ASSISTANT,
    )  # fmt: skip


def _online(conn: sqlite3.Connection, ids: Sequence[int]) -> dict[int, dict[str, Any]]:
    idents = _by_track(conn, "SELECT * FROM identifications WHERE track_id IN ({ids})", ids)
    vals = _by_track(
        conn,
        "SELECT * FROM track_values WHERE track_id IN ({ids}) AND source = ? ORDER BY id",
        ids, identify.SOURCE,
    )  # fmt: skip
    return {
        i: {"ident": idents[i][0] if i in idents else None, "values": vals.get(i, [])} for i in ids
    }


def _store(conn: sqlite3.Connection, kind: str, changes: dict[int, Any]) -> int | None:
    if not changes:
        return None
    cur = conn.execute(
        "INSERT INTO review_answers (kind, changes, created_at) VALUES (?, ?, ?)",
        (kind, json.dumps(changes), utc_now()),
    )
    conn.execute(
        "DELETE FROM review_answers WHERE id <= (SELECT MAX(id) FROM review_answers) - ?", (KEEP,)
    )
    return cur.lastrowid


def answer_genre(
    conn: sqlite3.Connection,
    genre_id: int,
    yes: Iterable[int],
    no: Iterable[int],
    instead: Iterable[int] = (),
) -> int | None:
    """These songs are this genre, those aren't. `instead`: they are, and what they are called now
    is wrong. Only songs still asked about: another answer
    may have settled one meanwhile. Returns the answer's number, for undo."""
    with transaction(conn):
        waiting = {
            r[0]
            for r in conn.execute(
                "SELECT track_id FROM track_genres WHERE genre_id = ? AND status = 'review'",
                (genre_id,),
            )
        }
        swap = sorted(set(instead) & waiting)
        good = sorted((set(yes) | set(swap)) & waiting)
        bad = sorted((set(no) & waiting) - set(good))
        ids = good + bad
        before, hints = _user_genres(conn, ids), _hints(conn, ids)
        # "Both": the genre borrowed so far becomes the user's word too, or theirs would replace it.
        both: dict[int, list[int]] = defaultdict(list)
        for i, rows in _by_track(
            conn,
            "SELECT track_id, genre_id FROM track_genres WHERE track_id IN ({ids})"
            " AND shown = 1 AND source != 'user' AND NOT EXISTS (SELECT 1 FROM genre_closure c"
            " WHERE c.ancestor_id = track_genres.genre_id AND c.descendant_id = ?"
            " OR c.descendant_id = track_genres.genre_id AND c.ancestor_id = ?)",
            sorted(set(good) - set(swap)), genre_id, genre_id,
        ).items():  # fmt: skip
            for r in rows:
                both[r["genre_id"]].append(i)
        for g, those in both.items():
            genres.set_track_genre(conn, those, g, "accepted")
        if good:
            genres.set_track_genre(conn, good, genre_id, "accepted")
        wrong: dict[int, list[int]] = defaultdict(list)
        for i, rows in _by_track(
            conn,
            "SELECT track_id, genre_id FROM track_genres WHERE track_id IN ({ids})"
            " AND shown = 1 AND genre_id NOT IN (SELECT ancestor_id FROM genre_closure"
            " WHERE descendant_id = ?)",
            swap, genre_id,
        ).items():  # fmt: skip
            for r in rows:
                wrong[r["genre_id"]].append(i)
        for g, those in wrong.items():
            genres.set_track_genre(conn, those, g, "rejected")
        if bad:
            genres.set_track_genre(conn, bad, genre_id, "rejected")
        after = _user_genres(conn, ids)
        return _store(conn, "genre", {
            i: {"before": before.get(i, []), "after": after.get(i, []), "hints": hints.get(i, [])}
            for i in ids if after.get(i, []) != before.get(i, [])
        })  # fmt: skip


def _status(conn: sqlite3.Connection, ids: Sequence[int]) -> dict[int, Rows]:
    return _by_track(
        conn,
        "SELECT track_id, id, status, decided_at FROM track_values WHERE track_id IN ({ids})"
        " AND source != ? ORDER BY id",
        ids, USER,
    )  # fmt: skip


def answer_values(
    conn: sqlite3.Connection, accept: Iterable[int], reject: Iterable[int]
) -> int | None:
    """Use these found values, don't use those."""
    good, bad = sorted(set(accept)), sorted(set(reject))
    both = good + bad
    ids = sorted({
        r[0] for i in range(0, len(both), 500)
        for r in conn.execute(
            f"SELECT track_id FROM track_values WHERE id IN ({_marks(both[i : i + 500])})",
            both[i : i + 500],
        )
    })  # fmt: skip
    with transaction(conn):
        before = _status(conn, ids)
        values.decide(conn, bad, False)
        values.decide(conn, good, True)
        after = _status(conn, ids)
        changes = {}
        for i in ids:
            was = {r["id"]: r for r in before[i]}
            rows = [
                {"id": r["id"], "before": [was[r["id"]]["status"], was[r["id"]]["decided_at"]],
                 "after": [r["status"], r["decided_at"]]}
                for r in after[i] if r["id"] in was and r != was[r["id"]]
            ]  # fmt: skip
            if rows:
                changes[i] = rows
        return _store(conn, "detail", changes)


def answer_details(
    conn: sqlite3.Connection, key: str, yes: Iterable[int], no: Iterable[int],
    field: str | None = None,
) -> int | None:  # fmt: skip
    """The same answer for many songs: everything this source suggests for them. When it has
    several values for one detail, the first is used."""
    open_ = _details(conn, field).get(key, {})
    accept, reject = [], []
    for tid in set(yes):
        seen = set()
        for d in open_.get(tid, []):
            if d["field"] not in seen:
                accept.append(d["id"])
                seen.add(d["field"])
    for tid in set(no) - set(yes):
        reject += [d["id"] for d in open_.get(tid, [])]
    return answer_values(conn, accept, reject)


def answer_recording(
    conn: sqlite3.Connection, data_dir: Path, client: Callable[[], online.Client],
    track_ids: Sequence[int], mbid: str | None,
) -> int | None:  # fmt: skip
    """These files are this recording, or none of the offered ones (None)."""
    ids = sorted(set(track_ids))
    before = _online(conn, ids)
    try:
        if mbid is None:
            identify.reject(conn, ids)
        else:
            identify.accept(client(), data_dir, ids, mbid)
    finally:  # when the service fails half-way, what is done can still be undone
        after = _online(conn, ids)
        with transaction(conn):
            number = _store(conn, "recording", {
                i: {"before": before[i], "after": after[i]} for i in ids if before[i] != after[i]
            })  # fmt: skip
    return number


# ---------------------------------------------------------------------- undo


def _insert(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    conn.execute(
        f"INSERT OR IGNORE INTO {table} ({', '.join(row)}) VALUES ({_marks(list(row))})",
        list(row.values()),
    )


def _undo_genre(conn: sqlite3.Connection, changes: dict[int, Any], ids: list[int]) -> list[int]:
    now = _user_genres(conn, ids)
    known = {r[0] for r in conn.execute("SELECT id FROM genres")}
    back = [i for i in ids if now.get(i, []) == changes[i]["after"]]
    for i in back:
        conn.execute("DELETE FROM track_genres WHERE track_id = ? AND source = ?", (i, USER))
        for r in changes[i]["before"]:
            if r["genre_id"] in known:
                _insert(conn, "track_genres", {**r, "source": USER})
        for r in changes[i]["hints"]:
            if r["genre_id"] in known:
                _insert(conn, "track_genres", {"source": LIBRARY, **r, "status": "review"})
    genres.recompute(conn, back)
    return back


def _undo_detail(conn: sqlite3.Connection, changes: dict[int, Any], ids: list[int]) -> list[int]:
    now = _status(conn, ids)
    back = []
    for i in ids:
        have = {r["id"]: [r["status"], r["decided_at"]] for r in now.get(i, [])}
        if any(have.get(r["id"]) != r["after"] for r in changes[i]):
            continue
        for r in changes[i]:
            conn.execute(
                "UPDATE track_values SET status = ?, decided_at = ? WHERE id = ?",
                (*r["before"], r["id"]),
            )
        back.append(i)
    values.refresh_shown(conn, back)
    return back


def _undo_recording(conn: sqlite3.Connection, changes: dict[int, Any], ids: list[int]) -> list[int]:
    now = _online(conn, ids)
    back = [i for i in ids if now[i] == changes[i]["after"]]
    for i in back:
        conn.execute(
            "DELETE FROM track_values WHERE track_id = ? AND source = ?", (i, identify.SOURCE)
        )
        conn.execute("DELETE FROM identifications WHERE track_id = ?", (i,))
        if changes[i]["before"]["ident"]:
            _insert(conn, "identifications", changes[i]["before"]["ident"])
        for r in changes[i]["before"]["values"]:
            taken = conn.execute("SELECT 1 FROM track_values WHERE id = ?", (r["id"],)).fetchone()
            _insert(conn, "track_values", {k: v for k, v in r.items() if k != "id" or not taken})
    values.refresh_shown(conn, back)
    return back


def undo(conn: sqlite3.Connection, number: int) -> dict[str, Any]:
    """Take one answer back. `skipped`: songs that changed since and stay as they are."""
    with transaction(conn):
        a = conn.execute("SELECT * FROM review_answers WHERE id = ?", (number,)).fetchone()
        if a is None or a["undone_at"]:
            raise ReviewError("This answer was already taken back.")
        changes = {int(k): v for k, v in json.loads(a["changes"]).items()}
        ids = [
            t for rows in _by_track(
                conn, "SELECT id AS track_id FROM tracks WHERE id IN ({ids})", list(changes)
            ).values() for t in (rows[0]["track_id"],)
        ]  # fmt: skip
        how = {"genre": _undo_genre, "detail": _undo_detail, "recording": _undo_recording}
        back = how[a["kind"]](conn, changes, ids)
        conn.execute("UPDATE review_answers SET undone_at = ? WHERE id = ?", (utc_now(), number))
    return {"restored": len(back), "skipped": len(changes) - len(back)}


def last_answer(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The newest answer that can be taken back, for after a restart."""
    r = conn.execute(
        "SELECT id, kind, created_at, changes FROM review_answers WHERE undone_at IS NULL"
        " ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if r is None:
        return None
    return {"id": r["id"], "kind": r["kind"], "created_at": r["created_at"],
            "songs": len(json.loads(r["changes"]))}  # fmt: skip
