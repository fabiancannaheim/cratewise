"""Mood, time of day and set role (D-049), and the user's own tags (D-158).

Flat lists the user can edit. The app guesses labels from what the sound models heard; the
user's word always wins and is never recomputed. Own tags start empty and are never guessed.

A guess compares a track with the rest of the user's library: "peak" means "among the most
intense tracks you own", not a fixed number. The models' raw values lie so close together that
fixed limits would put nearly everything into one label.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core.matching import fold
from cratewise.db import transaction, utc_now

USER, RULE = "user", "rule"
OWN = "own"  # the list of the user's own tags
SEED_KEY = "labels_seeded"
MIN_TRACKS = 20  # fewer can't be compared with each other
Floats = NDArray[np.float64]


class LabelError(ValueError):
    """Worded for the user."""


# ------------------------------------------------------------------------ lists and rules

# The 56 themes of the MTG-Jamendo model, in its order.
THEMES = tuple(
    """action adventure advertising background ballad calm children christmas commercial cool
    corporate dark deep documentary drama dramatic dream emotional energetic epic fast film fun
    funny game groovy happy heavy holiday hopeful inspiring love meditative melancholic melodic
    motivational movie nature party positive powerful relaxing retro romantic sad sexy slow soft
    soundscape space sport summer trailer travel upbeat uplifting""".split()  # noqa: SIM905
)


@dataclass(frozen=True)
class Seed:
    name: str
    # What speaks for (+) and against (-) it. "~x": being in the middle of x.
    rule: dict[str, float]


@dataclass(frozen=True)
class SetSeed:
    key: str
    name: str
    most: int  # guesses per track
    least: float  # how far a track must stand out (standard deviations)
    labels: tuple[Seed, ...]


SETS = (
    SetSeed("mood", "Mood", 2, 1.0, (
        Seed("Warm", {"mood_relaxed": 1, "valence": 1, "soft": 1, "romantic": 1, "dark": -1}),
        Seed("Dark", {"dark": 2, "valence": -1, "mood_happy": -1}),
        Seed("Euphoric", {"arousal": 1, "valence": 1, "uplifting": 1, "energetic": 1}),
        Seed("Melancholic", {"melancholic": 1, "mood_sad": 1, "emotional": 1, "valence": -1}),
        Seed("Dreamy", {"dream": 2, "space": 1, "soundscape": 1, "arousal": -1}),
        Seed("Hypnotic", {"deep": 1, "meditative": 1, "voice": -1, "melodic": -1}),
        Seed("Groovy", {"groovy": 2, "sexy": 1, "cool": 1, "mood_party": 1}),
        Seed("Uplifting", {"positive": 1, "hopeful": 1, "uplifting": 1, "valence": 1}),
        Seed("Tense", {"mood_aggressive": 1, "dramatic": 1, "action": 1, "mood_relaxed": -1}),
    )),
    SetSeed("time", "Time of day", 1, 0.5, (
        Seed("Morning", {"arousal": -1, "valence": 1, "relaxing": 1, "dark": -1, "energy": -1}),
        Seed("Day", {"summer": 1, "mood_happy": 1, "valence": 1, "dark": -1, "~energy": 1}),
        Seed("Sunset", {"dream": 1, "melodic": 1, "romantic": 1, "emotional": 1, "~arousal": 1}),
        Seed("Evening", {"groovy": 1, "sexy": 1, "cool": 1, "~energy": 1, "~arousal": 1}),
        Seed("Night", {"arousal": 1, "energy": 1, "mood_party": 1, "energetic": 1}),
        Seed("Late night", {"dark": 1, "deep": 1, "valence": -1, "voice": -1, "mood_happy": -1}),
    )),
    SetSeed("role", "Set role", 1, 0.5, (
        Seed("Opener", {"energy": -1, "arousal": -1, "bpm": -1, "soundscape": 1}),
        Seed("Warm-up", {"groovy": 1, "deep": 1, "arousal": -1, "bpm": -1, "mood_relaxed": 1}),
        Seed("Build", {"~energy": 2, "~arousal": 1, "mood_party": 1}),
        Seed("Peak", {"energy": 2, "arousal": 1, "mood_party": 1, "bpm": 1, "powerful": 1}),
        Seed("Cool-down", {"melodic": 1, "dream": 1, "mood_relaxed": 1, "energy": -1}),
        Seed("Closing", {"emotional": 1, "inspiring": 1, "hopeful": 1, "melodic": 1}),
        Seed("Tool", {"voice": -2, "melodic": -1, "emotional": -1, "mood_party": 1}),
    )),
)  # fmt: skip
_RULES = {f"{s.key}:{fold(x.name)}": x.rule for s in SETS for x in s.labels}
_COLUMNS = (
    "arousal", "valence", "energy", "bpm", "voice",
    "mood_happy", "mood_sad", "mood_relaxed", "mood_aggressive", "mood_party",
)  # fmt: skip


def ensure_seeded(conn: sqlite3.Connection) -> None:
    """The first lists, once: a list the user emptied stays empty."""
    if not conn.execute("SELECT 1 FROM settings WHERE key = ?", (SEED_KEY,)).fetchone():
        _seed(conn)
    if not conn.execute("SELECT 1 FROM label_sets WHERE key = ?", (OWN,)).fetchone():
        with transaction(conn):
            conn.execute(
                "INSERT INTO label_sets (key, name, single) VALUES (?, 'My tags', 0)", (OWN,)
            )


def _seed(conn: sqlite3.Connection) -> None:
    with transaction(conn):
        for s in SETS:
            cur = conn.execute(
                "INSERT INTO label_sets (key, name, single) VALUES (?, ?, ?)",
                (s.key, s.name, int(s.most == 1)),
            )
            conn.executemany(
                "INSERT INTO labels (set_id, name, name_norm, sort, rule) VALUES (?, ?, ?, ?, ?)",
                [
                    (cur.lastrowid, x.name, fold(x.name), i, f"{s.key}:{fold(x.name)}")
                    for i, x in enumerate(s.labels)
                ],
            )
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (SEED_KEY, utc_now()))


# ------------------------------------------------------------------------ guessing


def _ranks(values: Floats) -> Floats:
    """0-1: the share of the library below; equal values share a place."""
    order = np.sort(values)
    low = np.searchsorted(order, values, "left")
    high = np.searchsorted(order, values, "right")
    return np.asarray((low + high - 1) / 2 / max(1, len(values) - 1), dtype=np.float64)


def scores(features: dict[str, Floats], rule: dict[str, float]) -> Floats:
    """How much each track stands out for this rule, in standard deviations."""
    total = np.zeros(len(next(iter(features.values()))))
    for name, weight in rule.items():
        r = _ranks(features[name.lstrip("~")])
        total += weight * (1 - 2 * np.abs(r - 0.5) if name.startswith("~") else r)
    spread = float(total.std())
    if spread < 1e-9:
        return np.zeros_like(total)
    return np.asarray((total - total.mean()) / spread, dtype=np.float64)


def rule(key: str) -> dict[str, float]:
    return _RULES[key]


def features(conn: sqlite3.Connection) -> tuple[list[int], dict[str, Floats]]:
    from cratewise.analyzers.sound import unpack

    ids: list[int] = []
    rows: list[list[float]] = []
    for r in conn.execute(
        f"SELECT t.id, {', '.join(f't.{c}' for c in _COLUMNS)}, b.data FROM tracks t"
        " JOIN track_blobs b ON b.track_id = t.id AND b.name = 'sound'"
        " WHERE t.status = 'present' AND t.arousal IS NOT NULL ORDER BY t.id"
    ):
        heard = unpack(r["data"])
        if heard is None:
            continue
        ids.append(int(r["id"]))
        plain = [np.nan if r[c] is None else float(r[c]) for c in _COLUMNS]
        rows.append([*plain, *(float(x) for x in heard.themes)])
    table = np.array(rows, dtype=np.float64).reshape(len(ids), len(_COLUMNS) + len(THEMES))
    if ids:  # a value that's missing speaks neither for nor against
        middle = np.nan_to_num(np.nanmedian(np.where(np.isnan(table), np.nan, table), axis=0))
        table = np.where(np.isnan(table), middle, table)
    return ids, {n: table[:, i] for i, n in enumerate((*_COLUMNS, *THEMES))}


def guess(conn: sqlite3.Connection) -> int:
    """Guess all labels again; the user's own stay. Returns how many tracks have a guess."""
    ids, heard = features(conn)
    rows: list[tuple[int, int, float]] = []
    if len(ids) >= MIN_TRACKS:
        for s in SETS:
            known = [
                (int(r["id"]), _RULES[r["rule"]])
                for r in conn.execute(
                    "SELECT l.id, l.rule FROM labels l JOIN label_sets s ON s.id = l.set_id"
                    " WHERE s.key = ? AND l.rule IS NOT NULL ORDER BY l.sort, l.id",
                    (s.key,),
                )
                if r["rule"] in _RULES
            ]
            if not known:
                continue
            table = np.stack([scores(heard, rule) for _, rule in known], axis=1)
            best = np.argsort(-table, axis=1, kind="stable")[:, : s.most]
            for i, tops in enumerate(best):
                for j in tops:
                    if (z := float(table[i, j])) >= s.least:
                        rows.append((ids[i], known[j][0], round(min(0.95, 0.5 + z / 6), 2)))
    now = utc_now()
    with transaction(conn):
        conn.execute("DELETE FROM track_labels WHERE source = ?", (RULE,))
        conn.executemany(
            "INSERT INTO track_labels (track_id, label_id, source, confidence, status, created_at)"
            " SELECT id, ?, 'rule', ?, 'auto', ? FROM tracks WHERE id = ?",
            [(label, sure, now, tid) for tid, label, sure in rows],
        )
        refresh(conn)
    return len({r[0] for r in rows})


def refresh(conn: sqlite3.Connection, track_ids: Sequence[int] | None = None) -> None:
    """What counts: the user's labels, and guesses the user didn't answer. In a list with one
    guess per track, the user's own label replaces the guess."""
    for ids in _chunks(track_ids):
        some = f" AND track_id IN ({','.join('?' * len(ids))})" if ids is not None else ""
        conn.execute(
            f"""
            UPDATE track_labels SET shown = status = 'accepted' OR status = 'auto' AND NOT EXISTS (
                SELECT 1 FROM track_labels u JOIN labels ul ON ul.id = u.label_id
                JOIN labels l ON l.id = track_labels.label_id
                JOIN label_sets s ON s.id = l.set_id
                WHERE u.track_id = track_labels.track_id AND u.source = 'user'
                  AND (u.label_id = l.id
                       OR s.single AND ul.set_id = l.set_id AND u.status = 'accepted'))
            WHERE 1{some}""",
            ids or [],
        )


def _chunks(ids: Sequence[int] | None, size: int = 500) -> Iterable[list[int] | None]:
    if ids is None:
        yield None
        return
    for i in range(0, len(ids), size):
        yield list(ids[i : i + size])


# ------------------------------------------------------------------------ the user's word


def set_label(
    conn: sqlite3.Connection, track_ids: Iterable[int], label_id: int, verdict: str | None
) -> int:
    """The user says these tracks are (accepted) / aren't (rejected) this, or takes it back."""
    if verdict not in ("accepted", "rejected", None):
        raise LabelError("verdict must be 'accepted', 'rejected' or empty")
    ids = sorted(set(track_ids))
    now = utc_now()
    with transaction(conn):
        _label(conn, label_id)
        conn.executemany(
            "DELETE FROM track_labels WHERE track_id = ? AND label_id = ? AND source = 'user'",
            [(t, label_id) for t in ids],
        )
        if verdict:
            conn.executemany(
                "INSERT INTO track_labels (track_id, label_id, source, confidence, status,"
                " created_at) SELECT id, ?, 'user', 1, ?, ? FROM tracks WHERE id = ?",
                [(label_id, verdict, now, t) for t in ids],
            )
        refresh(conn, ids)
    return len(ids)


def said(conn: sqlite3.Connection, track_ids: Iterable[int], label_id: int) -> dict[str, list[int]]:
    """Which of these tracks the user gave (accepted) or denied (rejected) this label. For undo."""
    out: dict[str, list[int]] = {"accepted": [], "rejected": []}
    for ids in _chunks(sorted(set(track_ids))):
        assert ids is not None
        for r in conn.execute(
            "SELECT track_id, status FROM track_labels WHERE label_id = ? AND source = 'user'"
            f" AND track_id IN ({','.join('?' * len(ids))})",
            (label_id, *ids),
        ):
            out[r["status"]].append(r["track_id"])
    return out


def track_labels(conn: sqlite3.Connection, track_id: int) -> list[dict[str, Any]]:
    """The track's labels per list; `guess`: the app's, not the user's."""
    found: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute(
        "SELECT l.id, l.name, l.set_id, tl.source, tl.confidence FROM track_labels tl"
        " JOIN labels l ON l.id = tl.label_id WHERE tl.track_id = ? AND tl.shown = 1"
        " ORDER BY tl.source = 'user' DESC, tl.confidence DESC, l.sort",
        (track_id,),
    ):
        if all(x["id"] != r["id"] for x in found[r["set_id"]]):
            found[r["set_id"]].append(
                {"id": r["id"], "name": r["name"], "guess": r["source"] == RULE}
            )
    return [
        {"key": s["key"], "name": s["name"], "labels": found[s["id"]]}
        for s in conn.execute("SELECT id, key, name FROM label_sets ORDER BY id")
    ]


# ------------------------------------------------------------------------ the lists


def lists(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """All lists with how many tracks have each label, and how many of those are the user's."""
    counts = {
        r[0]: (r[1], r[2])
        for r in conn.execute(
            "SELECT tl.label_id, COUNT(DISTINCT tl.track_id),"
            " COUNT(DISTINCT CASE WHEN tl.source = 'user' THEN tl.track_id END)"
            " FROM track_labels tl JOIN tracks t ON t.id = tl.track_id AND t.status = 'present'"
            " WHERE tl.shown = 1 GROUP BY tl.label_id"
        )
    }
    out = []
    for s in conn.execute("SELECT * FROM label_sets ORDER BY id").fetchall():
        labels = [
            {"id": r["id"], "name": r["name"], "rule": r["rule"],
             "tracks": counts.get(r["id"], (0, 0))[0], "own": counts.get(r["id"], (0, 0))[1]}
            for r in conn.execute(
                "SELECT * FROM labels WHERE set_id = ? ORDER BY sort, id", (s["id"],)
            )
        ]  # fmt: skip
        out.append({"key": s["key"], "name": s["name"], "labels": labels})
    return out


def _label(conn: sqlite3.Connection, label_id: int) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM labels WHERE id = ?", (label_id,)
    ).fetchone()
    if row is None:
        raise LookupError("That label doesn't exist any more.")
    return row


def _name(conn: sqlite3.Connection, set_id: int, name: str, but: int = 0) -> tuple[str, str]:
    name = " ".join(name.split())
    norm = fold(name)
    if not norm or len(name) > 40:
        raise LabelError("A label needs a name of up to 40 characters.")
    if conn.execute(
        "SELECT 1 FROM labels WHERE set_id = ? AND name_norm = ? AND id != ?", (set_id, norm, but)
    ).fetchone():
        raise LabelError(f"There is already a label “{name}” in this list.")
    return name, norm


def add(conn: sqlite3.Connection, set_key: str, name: str) -> int:
    with transaction(conn):
        s = conn.execute("SELECT id FROM label_sets WHERE key = ?", (set_key,)).fetchone()
        if s is None:
            raise LookupError("There is no such list.")
        name, norm = _name(conn, s[0], name)
        # A built-in label that was deleted gets its rule back with its name.
        rule = f"{set_key}:{norm}" if f"{set_key}:{norm}" in _RULES else None
        cur = conn.execute(
            "INSERT INTO labels (set_id, name, name_norm, sort, rule) VALUES (?, ?, ?,"
            " (SELECT COALESCE(MAX(sort), -1) + 1 FROM labels WHERE set_id = ?), ?)",
            (s[0], name, norm, s[0], rule),
        )
    return int(cur.lastrowid or 0)


def rename(conn: sqlite3.Connection, label_id: int, name: str) -> None:
    with transaction(conn):
        row = _label(conn, label_id)
        name, norm = _name(conn, row["set_id"], name, label_id)
        conn.execute(
            "UPDATE labels SET name = ?, name_norm = ? WHERE id = ?", (name, norm, label_id)
        )


def move(conn: sqlite3.Connection, label_id: int, by: int) -> None:
    """One place up (-1) or down (+1) in its list."""
    with transaction(conn):
        row = _label(conn, label_id)
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM labels WHERE set_id = ? ORDER BY sort, id", (row["set_id"],)
            )
        ]
        i = ids.index(label_id)
        j = max(0, min(len(ids) - 1, i + by))
        ids.insert(j, ids.pop(i))
        conn.executemany("UPDATE labels SET sort = ? WHERE id = ?", list(enumerate(ids)))


def delete(conn: sqlite3.Connection, label_id: int) -> None:
    with transaction(conn):
        _label(conn, label_id)
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT track_id FROM track_labels WHERE label_id = ?", (label_id,)
            )
        ]
        conn.execute("DELETE FROM labels WHERE id = ?", (label_id,))
        refresh(conn, ids)


# ------------------------------------------------------------------------ filter and charts


def filter_sql(chosen: Sequence[int], every_tag: bool = False) -> tuple[list[str], list[Any]]:
    """WHERE parts for `tracks t`: any of the labels within a list, and every list. `every_tag`:
    of the user's own tags all of them, not just one."""
    if not chosen:
        return [], []
    marks = ",".join("?" * len(chosen))
    own = f"(SELECT id FROM label_sets WHERE key = '{OWN}')"
    every = (
        f" AND COUNT(DISTINCT CASE WHEN l.set_id = {own} THEN l.id END) ="
        f" (SELECT COUNT(*) FROM labels WHERE set_id = {own} AND id IN ({marks}))"
        if every_tag
        else ""
    )
    # As many lists must match as the chosen labels belong to.
    return [
        "t.id IN (SELECT tl.track_id FROM track_labels tl JOIN labels l ON l.id = tl.label_id"
        f" WHERE tl.shown = 1 AND tl.label_id IN ({marks}) GROUP BY tl.track_id"
        " HAVING COUNT(DISTINCT l.set_id) ="
        f" (SELECT COUNT(DISTINCT set_id) FROM labels WHERE id IN ({marks})){every})"
    ], [*chosen, *chosen, *(chosen if every_tag else ())]


# ------------------------------------------------------------------------ duplicates


def inherit(conn: sqlite3.Connection, group_id: int, keeper: int) -> None:
    """The kept file gets what the user said about the removed copies (labels and genres),
    where it has no answer of its own. `inherited_from` lets undo take it back."""
    from cratewise.core import genres

    for table, what in (("track_labels", "label_id"), ("track_genres", "genre_id")):
        extra = ", raw_name, fit, share" if table == "track_genres" else ""
        # "Not House" on the kept file also rules out Deep House from a copy, and the reverse.
        related = (
            " AND NOT EXISTS (SELECT 1 FROM track_genres k JOIN genre_closure c ON"
            " k.status = 'rejected' AND c.ancestor_id = k.genre_id AND c.descendant_id = x.genre_id"
            " OR k.status = 'accepted' AND c.ancestor_id = x.genre_id AND"
            " c.descendant_id = k.genre_id AND x.status = 'rejected'"
            f" WHERE k.track_id = {int(keeper)} AND k.source = 'user')"
            if extra
            else ""
        )
        conn.execute(
            f"INSERT OR IGNORE INTO {table} (track_id, {what}, source, confidence, status,"
            f" created_at, inherited_from{extra})"
            f" SELECT ?, x.{what}, x.source, x.confidence, x.status, x.created_at, x.track_id"
            f"{', x.raw_name, x.fit, x.share' if extra else ''} FROM {table} x"
            " JOIN duplicate_members m ON m.track_id = x.track_id AND m.group_id = ?"
            " JOIN tracks t ON t.id = x.track_id AND t.status = 'quarantined'"
            f" WHERE x.source = 'user' AND x.track_id != ? AND NOT EXISTS (SELECT 1 FROM {table} k"
            " WHERE k.track_id = ? AND k.source = 'user' AND k.inherited_from IS NULL"
            f" AND k.{what} = x.{what}){related} ORDER BY x.created_at DESC",
            (keeper, group_id, keeper, keeper),
        )
    refresh(conn, [keeper])
    genres.recompute(conn, [keeper])


def drop_inherited(conn: sqlite3.Connection, restored: int) -> None:
    from cratewise.core import genres

    keepers: set[int] = set()
    for table in ("track_labels", "track_genres"):
        keepers |= {
            int(r[0])
            for r in conn.execute(
                f"SELECT DISTINCT track_id FROM {table} WHERE inherited_from = ?", (restored,)
            )
        }
        conn.execute(f"DELETE FROM {table} WHERE inherited_from = ?", (restored,))
    # Another removed copy may have said the same: then the kept file keeps it.
    for keeper in sorted(keepers):
        for g in conn.execute(
            "SELECT id FROM duplicate_groups WHERE keeper_track_id = ?", (keeper,)
        ).fetchall():
            inherit(conn, int(g[0]), keeper)
    if keepers:
        refresh(conn, sorted(keepers))
        genres.recompute(conn, keepers)
