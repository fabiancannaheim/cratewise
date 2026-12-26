"""Value layers (M11, D-035, docs/PLAN_ENRICH.md section 3).

Per text field a track has up to three layers:

- **tag**: what the file says (`tracks.tag_<field>`, written only by the tags analyzer);
- **found / user**: rows in `track_values`, each with source, confidence, status, date;
- **shown**: the value in the familiar column (`tracks.<field>`) that every list, filter,
  search and matcher reads.

The shown value is, per field, the first that exists:

1. the user's own value (`source = 'user'`), never changed by any job (R2);
2. a found value the user accepted in the review list;
3. the tag, unless it is empty, junk ("Unknown Artist", "Track 01", …) or only guessed
   from the file name;
4. a found value accepted automatically by its source's rules, best source first;
5. the tag after all (a junk or file-name tag beats an empty field).

`refresh_shown` recomputes it; everything that changes a layer calls it.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from cratewise.core.matching import match_key
from cratewise.db import transaction, utc_now

USER = "user"
COPY = "copy"  # the same field of another copy of the song (duplicate group)
STATUSES = ("auto", "review", "accepted", "rejected")


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str = "text"  # 'text' | 'year' | 'isrc'


FIELDS: dict[str, Field] = {
    f.name: f
    for f in (
        Field("artist", "Artist"),
        Field("title", "Title"),
        Field("mix", "Mix"),
        Field("album", "Album"),
        Field("label", "Label"),
        Field("catalog_no", "Catalogue no."),
        Field("year", "Year", "year"),
        Field("isrc", "ISRC", "isrc"),
    )
}

# Found sources in order of trust, per field (PLAN_ENRICH.md 3.3, Q10). Sources not
# listed rank last. 'copy' is trusted least: it's another file's tag.
_PRIORITY_DEFAULT = ("musicbrainz", "discogs", "llm", COPY)
_PRIORITY = {
    "label": ("discogs", "musicbrainz", "llm", COPY),
    "catalog_no": ("discogs", "musicbrainz", "llm", COPY),
}

_ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$")
_JUNK = {
    "artist": {"unknown", "unknown artist", "artist", "various", "various artists", "va", "-"},
    "title": {"unknown", "untitled", "title", "track", "-"},
}
_JUNK_TITLE_RE = re.compile(r"^(track|titel|piste)\s*\d+$|^\d{5,}$", re.IGNORECASE)
_SITE_RE = re.compile(r"www\.|\.(com|net|org|ru|to)\b", re.IGNORECASE)


class BadValue(ValueError):
    """A value the user typed that can't be used; the message is shown to the user."""


# ---------------------------------------------------------------------- validation


def clean(field: str, value: Any) -> str:
    """Normalize a value for storage; raises BadValue with a readable message."""
    f = FIELDS.get(field)
    if f is None:
        raise BadValue(f"{field!r} can't be edited.")
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    if (
        f.kind == "year"
        and text
        and not (re.fullmatch(r"\d{4}", text) and 1900 <= int(text) <= 2100)
    ):
        raise BadValue("The year needs four digits, e.g. 2014.")
    if f.kind == "isrc" and text:
        text = text.replace("-", "").replace(" ", "").upper()
        if not _ISRC_RE.match(text):
            raise BadValue("An ISRC looks like GBAYE0601498 (12 letters and digits).")
    if len(text) > 500:
        raise BadValue("That's too long (500 characters at most).")
    return text


def is_junk(field: str, value: Any) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    if not text:
        return True
    low = text.casefold()
    if low in _JUNK.get(field, ()):
        return True
    if field == "title" and _JUNK_TITLE_RE.match(text):
        return True
    return field in ("artist", "title", "album", "label") and bool(_SITE_RE.search(text))


def _typed(field: str, value: str | None) -> Any:
    if value is None:
        return None
    if FIELDS[field].kind == "year":
        return int(value) if value else None
    return value or None


# ---------------------------------------------------------------------- shown value


def _from_filename(conn: sqlite3.Connection, ids: Sequence[int]) -> dict[int, set[str]]:
    """Fields the tags analyzer only guessed from the file name, per track."""
    out: dict[int, set[str]] = {}
    for chunk in _chunks(ids):
        rows = conn.execute(
            f"SELECT track_id, extra FROM analysis_runs WHERE analyzer = 'tags'"
            f" AND track_id IN ({','.join('?' * len(chunk))})",
            chunk,
        )
        for r in rows:
            try:
                extra = json.loads(r["extra"] or "{}")
            except ValueError:
                continue
            if guessed := extra.get("from_filename"):
                out[r["track_id"]] = set(guessed)
    return out


def _chunks(ids: Sequence[int], size: int = 500) -> Iterable[list[int]]:
    for i in range(0, len(ids), size):
        yield list(ids[i : i + size])


def _rank(field: str, source: str) -> int:
    order = _PRIORITY.get(field, _PRIORITY_DEFAULT)
    return order.index(source) if source in order else len(order)


def resolve(
    field: str, tag: Any, rows: list[sqlite3.Row], tag_guessed: bool = False
) -> tuple[Any, str]:
    """(shown value, its source) for one field of one track."""
    user = next((r for r in rows if r["source"] == USER), None)
    if user is not None:
        return _typed(field, user["value"]), USER
    accepted = [r for r in rows if r["status"] == "accepted"]
    if accepted:
        best = max(accepted, key=lambda r: (r["decided_at"] or "", r["id"]))
        return _typed(field, best["value"]), best["source"]
    if not tag_guessed and not is_junk(field, tag):
        return tag, "tag"
    auto = [r for r in rows if r["status"] == "auto"]
    if auto:
        best = min(auto, key=lambda r: (_rank(field, r["source"]), -r["confidence"], -r["id"]))
        return _typed(field, best["value"]), best["source"]
    return tag, "tag"


def refresh_shown(conn: sqlite3.Connection, track_ids: Iterable[int] | None = None) -> int:
    """Recompute the shown values (and `match_key`) of these tracks (all if None).
    Returns how many tracks changed. Run inside the caller's transaction if any."""
    if track_ids is None:
        ids = [r[0] for r in conn.execute("SELECT id FROM tracks")]
    else:
        ids = sorted(set(track_ids))
    if not ids:
        return 0
    cols = ", ".join(f"{f}, tag_{f}" for f in FIELDS)
    guessed = _from_filename(conn, ids)
    changed = 0
    for chunk in _chunks(ids):
        marks = ",".join("?" * len(chunk))
        tracks = conn.execute(
            f"SELECT id, {cols}, match_key, value_sources FROM tracks WHERE id IN ({marks})",
            chunk,
        ).fetchall()
        rows: dict[tuple[int, str], list[sqlite3.Row]] = defaultdict(list)
        for r in conn.execute(
            f"SELECT * FROM track_values WHERE track_id IN ({marks})"
            " AND (source = 'user' OR status IN ('auto', 'accepted'))",
            chunk,
        ):
            rows[(r["track_id"], r["field"])].append(r)
        for t in tracks:
            shown: dict[str, Any] = {}
            sources: dict[str, str] = {}
            for f in FIELDS:
                value, source = resolve(
                    f, t[f"tag_{f}"], rows.get((t["id"], f), []), f in guessed.get(t["id"], ())
                )
                shown[f] = value
                if source != "tag":
                    sources[f] = source
            key = match_key(shown["artist"], shown["title"], shown["mix"])
            src_json = json.dumps(sources, sort_keys=True) if sources else None
            if (
                all(shown[f] == t[f] for f in FIELDS)
                and key == t["match_key"]
                and src_json == t["value_sources"]
            ):
                continue
            assignments = ", ".join(f"{f} = ?" for f in FIELDS)
            conn.execute(
                f"UPDATE tracks SET {assignments}, match_key = ?, value_sources = ? WHERE id = ?",
                [*(shown[f] for f in FIELDS), key, src_json, t["id"]],
            )
            changed += 1
    return changed


# ---------------------------------------------------------------------- copies


def copies_of(conn: sqlite3.Connection, track_id: int) -> list[int]:
    """The track and the other present files of the same song (its duplicate groups
    that aren't marked "not duplicates")."""
    rows = conn.execute(
        """SELECT DISTINCT m2.track_id FROM duplicate_members m
           JOIN duplicate_groups g ON g.id = m.group_id AND g.status != 'ignored'
           JOIN duplicate_members m2 ON m2.group_id = m.group_id
           JOIN tracks t ON t.id = m2.track_id AND t.status = 'present'
           WHERE m.track_id = ?""",
        (track_id,),
    ).fetchall()
    return sorted({track_id, *(int(r[0]) for r in rows)})


# ---------------------------------------------------------------------- own values


def set_user_value(
    conn: sqlite3.Connection, track_ids: Iterable[int], field: str, value: Any
) -> list[int]:
    """Set (or with value None: remove) the user's own value on these tracks.
    Returns the tracks that exist."""
    ids = sorted(set(track_ids))
    text = None if value is None else clean(field, value)
    now = utc_now()
    with transaction(conn):
        existing = [
            int(r[0])
            for chunk in _chunks(ids)
            for r in conn.execute(
                f"SELECT id FROM tracks WHERE id IN ({','.join('?' * len(chunk))})", chunk
            )
        ]
        for tid in existing:
            conn.execute(
                "DELETE FROM track_values WHERE track_id = ? AND field = ? AND source = ?",
                (tid, field, USER),
            )
            if text is not None:
                conn.execute(
                    "INSERT INTO track_values (track_id, field, value, source, confidence,"
                    " status, fetched_at, decided_at) VALUES (?, ?, ?, ?, 1.0, 'accepted', ?, ?)",
                    (tid, field, text, USER, now, now),
                )
        refresh_shown(conn, existing)
    return existing


def add_found(
    conn: sqlite3.Connection,
    track_id: int,
    field: str,
    value: Any,
    source: str,
    status: str,
    confidence: float = 1.0,
    source_ref: str | None = None,
    url: str | None = None,
    quote: str | None = None,
) -> int | None:
    """Store a value found by a source. The same value from the same source isn't stored
    twice (so a rejected suggestion stays rejected). Returns the new row id, if any.
    Callers run `refresh_shown` afterwards (once for many rows)."""
    if source == USER:
        raise ValueError("user values go through set_user_value")
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    text = clean(field, value)
    if not text:
        return None
    seen = conn.execute(
        "SELECT 1 FROM track_values WHERE track_id = ? AND field = ? AND source = ? AND value = ?",
        (track_id, field, source, text),
    ).fetchone()
    if seen:
        return None
    cur = conn.execute(
        "INSERT INTO track_values (track_id, field, value, source, source_ref, confidence,"
        " status, url, quote, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (track_id, field, text, source, source_ref, confidence, status, url, quote, utc_now()),
    )
    return cur.lastrowid


# ---------------------------------------------------------------------- review


def decide(conn: sqlite3.Connection, value_ids: Iterable[int], accept: bool) -> int:
    """Accept or reject found values (the review list). Accepting one value of a field
    rejects the other suggestions for that field of the same track."""
    ids = sorted(set(value_ids))
    now = utc_now()
    touched: set[int] = set()
    n = 0
    with transaction(conn):
        for vid in ids:
            r = conn.execute(
                "SELECT * FROM track_values WHERE id = ? AND source != ?", (vid, USER)
            ).fetchone()
            if r is None:
                continue
            conn.execute(
                "UPDATE track_values SET status = ?, decided_at = ? WHERE id = ?",
                ("accepted" if accept else "rejected", now, vid),
            )
            if accept:
                conn.execute(
                    "UPDATE track_values SET status = 'rejected', decided_at = ?"
                    " WHERE track_id = ? AND field = ? AND id != ? AND source != ?"
                    " AND status = 'review'",
                    (now, r["track_id"], r["field"], vid, USER),
                )
            touched.add(r["track_id"])
            n += 1
        refresh_shown(conn, touched)
    return n


def review_items(
    conn: sqlite3.Connection, limit: int = 200, offset: int = 0, field: str | None = None
) -> dict[str, Any]:
    """Suggestions waiting for the user, grouped per track (oldest first); `field`: only
    this detail. `fields` counts the tracks per detail, for the filter."""
    total = review_count(conn, field)
    counts = conn.execute(
        "SELECT v.field, COUNT(DISTINCT v.track_id) FROM track_values v"
        " JOIN tracks t ON t.id = v.track_id WHERE v.status = 'review' AND t.status = 'present'"
        " GROUP BY v.field"
    ).fetchall()
    n = {r[0]: r[1] for r in counts}
    tracks = conn.execute(
        """SELECT t.id, t.artist, t.title, t.mix, t.filename, t.rel_path, t.duration_s,
                  t.has_artwork, t.value_sources, MIN(v.id) AS first
           FROM track_values v JOIN tracks t ON t.id = v.track_id
           WHERE v.status = 'review' AND t.status = 'present' AND (? IS NULL OR v.field = ?)
           GROUP BY t.id ORDER BY first LIMIT ? OFFSET ?""",
        (field, field, limit, offset),
    ).fetchall()
    items = []
    for t in tracks:
        sugg = conn.execute(
            """SELECT v.id, v.field, v.value, v.source, v.source_ref, v.confidence, v.url,
                      v.quote, v.fetched_at, s.filename AS ref_filename
               FROM track_values v
               LEFT JOIN tracks s ON v.source = 'copy' AND s.id = CAST(v.source_ref AS INTEGER)
               WHERE v.track_id = ? AND v.status = 'review' AND (? IS NULL OR v.field = ?)
               ORDER BY v.id""",
            (t["id"], field, field),
        ).fetchall()
        current = conn.execute(
            f"SELECT {', '.join(FIELDS)}, {', '.join(f'tag_{f}' for f in FIELDS)}"
            " FROM tracks WHERE id = ?",
            (t["id"],),
        ).fetchone()
        sources = json.loads(t["value_sources"] or "{}")
        items.append({
            "track_id": t["id"], "artist": t["artist"], "title": t["title"], "mix": t["mix"],
            "filename": t["filename"], "rel_path": t["rel_path"],
            "duration_s": t["duration_s"], "has_artwork": t["has_artwork"],
            "suggestions": [
                {**dict(s), "label": FIELDS[s["field"]].label,
                 "current": current[s["field"]], "current_source": sources.get(s["field"], "tag"),
                 "tag": current[f"tag_{s['field']}"]}
                for s in sugg if s["field"] in FIELDS
            ],
        })  # fmt: skip
    return {
        "items": items,
        "total": total,
        "fields": [
            {"field": f.name, "label": f.label, "tracks": n[f.name]}
            for f in FIELDS.values()
            if f.name in n
        ],
    }


def review_count(conn: sqlite3.Connection, field: str | None = None) -> int:
    return int(
        conn.execute(
            "SELECT COUNT(DISTINCT v.track_id) FROM track_values v JOIN tracks t"
            " ON t.id = v.track_id WHERE v.status = 'review' AND t.status = 'present'"
            " AND (? IS NULL OR v.field = ?)",
            (field, field),
        ).fetchone()[0]
    )


# ---------------------------------------------------------------------- per track


def track_layers(conn: sqlite3.Connection, track_id: int) -> dict[str, Any] | None:
    """Every field of one track: shown value and source, tag, own value, found values."""
    t = conn.execute(
        f"SELECT {', '.join(FIELDS)}, {', '.join(f'tag_{f}' for f in FIELDS)}, value_sources"
        " FROM tracks WHERE id = ?",
        (track_id,),
    ).fetchone()
    if t is None:
        return None
    sources = json.loads(t["value_sources"] or "{}")
    guessed = _from_filename(conn, [track_id]).get(track_id, set())
    rows = conn.execute(
        "SELECT * FROM track_values WHERE track_id = ? ORDER BY id", (track_id,)
    ).fetchall()
    out = []
    for f in FIELDS.values():
        mine = [r for r in rows if r["field"] == f.name]
        user = next((r for r in mine if r["source"] == USER), None)
        out.append({
            "field": f.name, "label": f.label, "kind": f.kind,
            "shown": t[f.name], "source": sources.get(f.name, "tag"),
            "tag": t[f"tag_{f.name}"], "tag_guessed": f.name in guessed,
            "tag_junk": is_junk(f.name, t[f"tag_{f.name}"]),
            "user": None if user is None else user["value"],
            "inherited": bool(user is not None and user["inherited_from"]),
            "found": [
                {k: r[k] for k in ("id", "value", "source", "source_ref", "confidence",
                                   "status", "url", "fetched_at")}
                for r in mine if r["source"] != USER
            ],
        })  # fmt: skip
    return {
        "fields": out,
        "copies": copies_of(conn, track_id),
    }


# ---------------------------------------------------------------------- sources


def source_counts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT source, COUNT(*) AS n, COUNT(DISTINCT track_id) AS tracks,
                  SUM(status = 'review') AS review, MAX(fetched_at) AS latest
           FROM track_values GROUP BY source ORDER BY source = 'user' DESC, n DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def forget_source(conn: sqlite3.Connection, source: str) -> int:
    """Remove every value from one source (R11). The user's own values can only be
    removed one by one or with `forget_source('user')` on purpose."""
    with transaction(conn):
        ids = [
            int(r[0])
            for r in conn.execute(
                "SELECT DISTINCT track_id FROM track_values WHERE source = ?", (source,)
            )
        ]
        cur = conn.execute("DELETE FROM track_values WHERE source = ?", (source,))
        refresh_shown(conn, ids)
        if source == "llm":  # its questions can be asked again
            conn.execute("DELETE FROM ai_answers")
        if source == "discogs":  # its genres come from the matched releases
            from cratewise.core import genres

            matched = [int(r[0]) for r in conn.execute("SELECT track_id FROM discogs_matches")]
            conn.execute("DELETE FROM discogs_matches")
            conn.execute("DELETE FROM settings WHERE key = 'discogs_dump'")
            genres.recompute(conn, matched)
    return cur.rowcount


# ---------------------------------------------------------------------- resolve / undo


def inherit_to_keeper(conn: sqlite3.Connection, group_id: int) -> int:
    """A duplicate group was resolved: copy the removed copies' own values and accepted
    decisions to the keeper, for fields where the keeper has none (PLAN_ENRICH.md 7).
    Copied rows carry `inherited_from`, so undoing the resolve removes them again."""
    g = conn.execute(
        "SELECT keeper_track_id FROM duplicate_groups WHERE id = ?", (group_id,)
    ).fetchone()
    if g is None or g[0] is None:
        return 0
    keeper = int(g[0])
    from cratewise.core import labels

    labels.inherit(conn, group_id, keeper)  # labels and genres the user set
    rows = conn.execute(
        """SELECT v.* FROM track_values v JOIN duplicate_members m ON m.track_id = v.track_id
           JOIN tracks t ON t.id = v.track_id
           WHERE m.group_id = ? AND v.track_id != ? AND t.status = 'quarantined'
             AND (v.source = 'user' OR v.status = 'accepted')
           ORDER BY v.source = 'user' DESC, v.decided_at DESC, v.id DESC""",
        (group_id, keeper),
    ).fetchall()
    have_user = {
        r[0]
        for r in conn.execute(
            "SELECT field FROM track_values WHERE track_id = ? AND source = 'user'", (keeper,)
        )
    }
    have_accepted = {
        r[0]
        for r in conn.execute(
            "SELECT field FROM track_values WHERE track_id = ? AND status = 'accepted'", (keeper,)
        )
    }
    n = 0
    for r in rows:
        field = r["field"]
        if r["source"] == USER:
            if field in have_user:
                continue
            have_user.add(field)
        else:
            if field in have_user or field in have_accepted:
                continue
            have_accepted.add(field)
        conn.execute(
            "INSERT INTO track_values (track_id, field, value, source, source_ref, confidence,"
            " status, url, quote, fetched_at, decided_at, inherited_from)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (keeper, field, r["value"], r["source"], r["source_ref"], r["confidence"],
             r["status"], r["url"], r["quote"], r["fetched_at"], r["decided_at"],
             r["track_id"]),
        )  # fmt: skip
        n += 1
    if n:
        refresh_shown(conn, [keeper])
    return n


def drop_inherited(conn: sqlite3.Connection, restored_track_id: int) -> int:
    """A quarantined copy came back (undo): remove what its resolve copied to keepers."""
    from cratewise.core import labels

    labels.drop_inherited(conn, restored_track_id)
    keepers = [
        int(r[0])
        for r in conn.execute(
            "SELECT DISTINCT track_id FROM track_values WHERE inherited_from = ?",
            (restored_track_id,),
        )
    ]
    cur = conn.execute("DELETE FROM track_values WHERE inherited_from = ?", (restored_track_id,))
    refresh_shown(conn, keepers)
    return cur.rowcount


# ---------------------------------------------------------------------- suggestions


def suggest_from_copies(conn: sqlite3.Connection) -> int:
    """Files whose tags lack artist/title (or other fields) get the values of another
    copy of the same song as suggestions (status 'review', source 'copy').
    Returns how many suggestions were added."""
    candidates = conn.execute(
        """SELECT DISTINCT m.track_id AS tid, m2.track_id AS other
           FROM duplicate_members m
           JOIN duplicate_groups g ON g.id = m.group_id AND g.status != 'ignored'
           JOIN duplicate_members m2 ON m2.group_id = m.group_id AND m2.track_id != m.track_id
           JOIN tracks t ON t.id = m.track_id AND t.status = 'present'
           JOIN tracks o ON o.id = m2.track_id AND o.status IN ('present', 'quarantined')
           ORDER BY m.track_id, m2.track_id"""
    ).fetchall()
    if not candidates:
        return 0
    ids = sorted({int(r["tid"]) for r in candidates} | {int(r["other"]) for r in candidates})
    guessed = _from_filename(conn, ids)
    tags: dict[int, sqlite3.Row] = {}
    for chunk in _chunks(ids):
        for r in conn.execute(
            f"SELECT id, {', '.join(f'tag_{f}' for f in FIELDS)} FROM tracks"
            f" WHERE id IN ({','.join('?' * len(chunk))})",
            chunk,
        ):
            tags[int(r["id"])] = r

    def real(tid: int, f: str) -> Any:
        v = tags[tid][f"tag_{f}"]
        return None if f in guessed.get(tid, ()) or is_junk(f, v) else v

    added = 0
    touched: set[int] = set()
    with transaction(conn):
        for c in candidates:
            tid, other = int(c["tid"]), int(c["other"])
            # Only from a copy that has real artist and title tags itself.
            if real(other, "artist") is None or real(other, "title") is None:
                continue
            for f in FIELDS:
                mine, theirs = real(tid, f), real(other, f)
                if mine is not None or theirs is None:
                    continue
                guess = tags[tid][f"tag_{f}"]  # e.g. guessed from the file name
                if guess is not None and str(guess).strip().casefold() == str(theirs).casefold():
                    continue  # already shown that way: nothing to decide
                if add_found(conn, tid, f, theirs, COPY, "review", 0.9, str(other)):
                    added += 1
                    touched.add(tid)
        refresh_shown(conn, touched)
    return added
