"""The user's own genre tree (D-033, D-037).

- **Tree:** genres with several parents and aliases; no loops (checked here, inside the
  write transaction, because SQLite triggers can't run recursive queries). The closure
  table (every ancestor/descendant pair) is rebuilt after every change.
- **Map:** outside names (file tag, later Discogs, MusicBrainz, model) -> own genres.
- **Track genres:** per track the most specific known genres with source and confidence;
  user rows (added / removed by hand) are never recomputed (G9).
"""

from __future__ import annotations

import difflib
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from cratewise.core.genre_seed import TAG_MAP, TREE
from cratewise.core.genre_steps import step
from cratewise.db import transaction, utc_now

USER = "user"
TAG = "tag"
TEMPO = "tempo"
DISCOGS = "discogs"  # styles of the release
MODEL = "model"  # styles heard by the sound models
ASSISTANT = "assistant"  # what an AI assistant proposes (core/assistant.py)
LIBRARY = "library"  # what the user's similar tracks are (core/genre_hints.py)
SEED_KEY = "genres_seeded"
SLOW_KEY = "genres_slow_house_gone"
SHOWN_NAMES = 2  # the library column shows at most this many names (Q-G6)

# Confidence per source (later sources add theirs).
CONFIDENCE = {USER: 1.0, TAG: 0.9, DISCOGS: 0.8, TEMPO: 0.5, ASSISTANT: 0.5}
# A release with more styles than this says little about one of its tracks.
MAX_STYLES = 3
# A style the models are at least this sure of may be suggested.
MIN_MODEL = 0.3
# ... or a wider genre that several styles belong to ("House"), when there is none at all.
MIN_MODEL_SUM = 0.5
# Tempo hints only fire on plausible tempos (5.5).
_BPM_RANGE = (60.0, 200.0)

_SPLIT_VALUES = re.compile(r"\s*[;,]\s*")  # several values in one tag field
_SPLIT_COMPOUND = re.compile(r"\s*/\s*")  # "Tech House/Deep House"
_PUNCT = re.compile(r"[\s\-_.,:;/\\()\[\]'\"!?" + chr(0x2019) + "]+")  # incl. curly apostrophe


class GenreError(ValueError):
    """A tree or mapping change that can't be done; the message is for the user."""

    user_facing = True


class LoopError(GenreError):
    def __init__(self, message: str, path: list[str]) -> None:
        super().__init__(message)
        self.path = path


def normalize(name: str) -> str:
    """Comparison key: NFC, casefold, '&' = 'and', punctuation and spaces collapsed.
    'Drum & Bass' == 'drum and bass' == 'Drum-and-Bass'."""
    s = unicodedata.normalize("NFC", name).casefold()
    s = s.replace("&", " and ").replace("+", " and ")
    s = _PUNCT.sub(" ", s)
    return s.strip()


def _clean_name(name: str) -> str:
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFC", name or "")).strip()
    if not text or not normalize(text):
        raise GenreError("A genre needs a name.")
    if len(text) > 80:
        raise GenreError("That name is too long (80 characters at most).")
    return text


def split_values(raw: str | None) -> list[str]:
    """One tag field can hold several genres ('Deep House, Organic House')."""
    if not raw:
        return []
    return [v for v in (p.strip() for p in _SPLIT_VALUES.split(raw)) if v]


# ---------------------------------------------------------------------- tree state


@dataclass
class Tree:
    """An in-memory snapshot, enough for resolving and checking."""

    names: dict[int, str] = field(default_factory=dict)
    parents: dict[int, set[int]] = field(default_factory=lambda: defaultdict(set))
    children: dict[int, set[int]] = field(default_factory=lambda: defaultdict(set))
    ancestors: dict[int, set[int]] = field(default_factory=dict)  # incl. itself
    by_norm: dict[str, int] = field(default_factory=dict)  # names and aliases
    hints: dict[int, tuple[float, float]] = field(default_factory=dict)

    def is_ancestor(self, a: int, d: int) -> bool:
        return a in self.ancestors.get(d, {d})


def load_tree(conn: sqlite3.Connection) -> Tree:
    t = Tree()
    for r in conn.execute("SELECT id, name, name_norm, bpm_hint_min, bpm_hint_max FROM genres"):
        t.names[r[0]] = r[1]
        t.by_norm[r[2]] = r[0]
        if r[3] is not None and r[4] is not None:
            t.hints[r[0]] = (float(r[3]), float(r[4]))
    for a_norm, gid in conn.execute("SELECT alias_norm, genre_id FROM genre_aliases"):
        t.by_norm.setdefault(a_norm, gid)
    for c, p in conn.execute("SELECT child_id, parent_id FROM genre_parents"):
        t.parents[c].add(p)
        t.children[p].add(c)
    t.ancestors = _ancestors(t.names, t.parents)
    return t


def _ancestors(nodes: Iterable[int], parents: dict[int, set[int]]) -> dict[int, set[int]]:
    out: dict[int, set[int]] = {}
    for n in nodes:
        seen = {n}
        todo = deque([n])
        while todo:
            for p in parents.get(todo.popleft(), ()):
                if p not in seen:
                    seen.add(p)
                    todo.append(p)
        out[n] = seen
    return out


def rebuild_closure(conn: sqlite3.Connection) -> int:
    """Recompute genre_closure from genre_parents (shortest depth per pair)."""
    ids = [r[0] for r in conn.execute("SELECT id FROM genres")]
    parents: dict[int, set[int]] = defaultdict(set)
    for c, p in conn.execute("SELECT child_id, parent_id FROM genre_parents"):
        parents[c].add(p)
    rows = []
    for n in ids:
        depth = {n: 0}
        todo = deque([n])
        while todo:
            x = todo.popleft()
            for p in parents.get(x, ()):
                if p not in depth:
                    depth[p] = depth[x] + 1
                    todo.append(p)
        rows += [(a, n, d) for a, d in depth.items()]
    conn.execute("DELETE FROM genre_closure")
    conn.executemany(
        "INSERT INTO genre_closure (ancestor_id, descendant_id, depth) VALUES (?, ?, ?)", rows
    )
    return len(rows)


def check_tree(conn: sqlite3.Connection) -> list[str]:
    """Self-check (startup, tests): no cycles, closure up to date. Returns problems."""
    problems = []
    t = load_tree(conn)
    for n in t.names:
        for p in t.parents.get(n, ()):
            if p in _descendants(t, n) - {n} or p == n:
                problems.append(f"loop through {t.names[n]!r} and {t.names.get(p)!r}")
    stored = {
        tuple(r) for r in conn.execute("SELECT ancestor_id, descendant_id FROM genre_closure")
    }
    fresh = {(a, d) for d, anc in t.ancestors.items() for a in anc}
    if stored != fresh:
        problems.append("genre_closure is out of date")
    return problems


def _descendants(t: Tree, n: int) -> set[int]:
    seen = {n}
    todo = deque([n])
    while todo:
        for c in t.children.get(todo.popleft(), ()):
            if c not in seen:
                seen.add(c)
                todo.append(c)
    return seen


def _path_down(t: Tree, top: int, bottom: int) -> list[str]:
    """Names on a shortest path from `top` down to `bottom`."""
    prev: dict[int, int | None] = {top: None}
    todo = deque([top])
    while todo:
        x = todo.popleft()
        if x == bottom:
            break
        for c in sorted(t.children.get(x, ())):
            if c not in prev:
                prev[c] = x
                todo.append(c)
    path: list[str] = []
    node: int | None = bottom
    while node is not None:
        path.append(t.names[node])
        node = prev.get(node)
    return path[::-1]


# ---------------------------------------------------------------------- seeding


def ensure_seeded(conn: sqlite3.Connection) -> bool:
    """Create the first tree once (an empty tree the user made stays empty)."""
    done = conn.execute("SELECT value FROM settings WHERE key = ?", (SEED_KEY,)).fetchone()
    if done:
        return False
    now = utc_now()
    with transaction(conn):
        if conn.execute("SELECT COUNT(*) FROM genres").fetchone()[0] == 0:
            ids: dict[str, int] = {}
            for s in TREE:
                cur = conn.execute(
                    "INSERT INTO genres (name, name_norm, bpm_hint_min, bpm_hint_max,"
                    " created_by, created_at) VALUES (?, ?, ?, ?, 'seed', ?)",
                    (s.name, normalize(s.name), *(s.bpm or (None, None)), now),
                )
                ids[s.name] = int(cur.lastrowid or 0)
                for p in s.parents:
                    conn.execute(
                        "INSERT INTO genre_parents (child_id, parent_id) VALUES (?, ?)",
                        (ids[s.name], ids[p]),
                    )
                for a in s.aliases:
                    conn.execute(
                        "INSERT OR IGNORE INTO genre_aliases (genre_id, alias, alias_norm)"
                        " VALUES (?, ?, ?)",
                        (ids[s.name], a, normalize(a)),
                    )
            for raw, targets in TAG_MAP.items():
                for name in targets:
                    conn.execute(
                        "INSERT OR IGNORE INTO genre_map (source, raw_norm, raw_example,"
                        " target_kind, target_id, created_by, created_at)"
                        " VALUES (?, ?, ?, 'genre', ?, 'seed', ?)",
                        (TAG, normalize(raw), raw, ids[name], now),
                    )
            rebuild_closure(conn)
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (SEED_KEY, now))
        recompute(conn)
    return True


def drop_slow_house(conn: sqlite3.Connection) -> bool:
    """Once: "Slow House" of the first tree becomes Downtempo (D-160), as one step that can be taken
    back. Not one the user made, renamed or gave a bag."""
    if conn.execute("SELECT 1 FROM settings WHERE key = ?", (SLOW_KEY,)).fetchone():
        return False
    with transaction(conn):
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (SLOW_KEY, utc_now()))
        found = {
            r["name_norm"]: r
            for r in conn.execute(
                "SELECT * FROM genres WHERE name_norm IN (?, ?)",
                (normalize("Slow House"), normalize("Downtempo")),
            )
        }
        slow, into = found.get(normalize("Slow House")), found.get(normalize("Downtempo"))
        if not slow or not into or slow["created_by"] != "seed" or slow["bag"]:
            return False
        with step(conn, "“Slow House” became part of Downtempo"):
            # Downtempo doesn't become a kind of House by it, and "not Slow House" doesn't mean
            # "not Downtempo".
            conn.execute("DELETE FROM genre_parents WHERE child_id = ?", (slow["id"],))
            conn.execute(
                "DELETE FROM track_genres"
                " WHERE genre_id = ? AND source = ? AND status = 'rejected'",
                (slow["id"], USER),
            )
            rebuild_closure(conn)
            merge(conn, slow["id"], into["id"])
    return True


# ---------------------------------------------------------------------- editing


def _genre(conn: sqlite3.Connection, gid: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM genres WHERE id = ?", (gid,)).fetchone()
    if r is None:
        raise LookupError(f"No genre {gid}.")
    return r  # type: ignore[no-any-return]


def _called(conn: sqlite3.Connection, *ids: int) -> list[str]:
    """Names in quotes, for the history of the tree."""
    return [f"“{_genre(conn, i)['name']}”" for i in ids]


def _name_taken(conn: sqlite3.Connection, norm: str, except_id: int | None = None) -> str | None:
    r = conn.execute("SELECT id, name FROM genres WHERE name_norm = ?", (norm,)).fetchone()
    if r and r[0] != except_id:
        return f"There is already a genre called {r[1]!r}."
    r = conn.execute(
        "SELECT a.genre_id, a.alias, g.name FROM genre_aliases a JOIN genres g ON g.id ="
        " a.genre_id WHERE a.alias_norm = ?",
        (norm,),
    ).fetchone()
    if r and r[0] != except_id:
        return f"{r[1]!r} is already another name for {r[2]!r}."
    return None


def _after_tree_change(conn: sqlite3.Connection) -> None:
    rebuild_closure(conn)
    recompute(conn)


def create(
    conn: sqlite3.Connection,
    name: str,
    parent_ids: Sequence[int] = (),
    aliases: Sequence[str] = (),
    bpm_hint: tuple[float, float] | None = None,
) -> int:
    text = _clean_name(name)
    with step(conn, f"New genre “{text}”"):
        if problem := _name_taken(conn, normalize(text)):
            raise GenreError(problem)
        for p in parent_ids:
            _genre(conn, p)
        cur = conn.execute(
            "INSERT INTO genres (name, name_norm, bpm_hint_min, bpm_hint_max, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (text, normalize(text), *(bpm_hint or (None, None)), utc_now()),
        )
        gid = int(cur.lastrowid or 0)
        conn.executemany(
            "INSERT INTO genre_parents (child_id, parent_id) VALUES (?, ?)",
            [(gid, p) for p in dict.fromkeys(parent_ids)],
        )
        for a in aliases:
            _add_alias(conn, gid, a)
        _after_tree_change(conn)
    return gid


def update(
    conn: sqlite3.Connection,
    gid: int,
    *,
    name: str | None = None,
    description: str | None = None,
    bpm_hint: tuple[float, float] | bool | None = False,  # False = leave as is
) -> None:
    """Rename (the old name becomes an alias, so old tags keep mapping), describe, set
    the tempo hint."""
    old = _called(conn, gid)[0]
    renamed = name is not None and _clean_name(name) != _genre(conn, gid)["name"]
    what = f"{old} is now called “{_clean_name(name or '')}”" if renamed else f"Details of {old}"
    with step(conn, what):
        g = _genre(conn, gid)
        if name is not None:
            text = _clean_name(name)
            norm = normalize(text)
            if norm != g["name_norm"]:
                if problem := _name_taken(conn, norm, except_id=gid):
                    raise GenreError(problem)
                conn.execute("DELETE FROM genre_aliases WHERE alias_norm = ?", (norm,))
                conn.execute(
                    "INSERT OR IGNORE INTO genre_aliases (genre_id, alias, alias_norm)"
                    " VALUES (?, ?, ?)",
                    (gid, g["name"], g["name_norm"]),
                )
            conn.execute(
                "UPDATE genres SET name = ?, name_norm = ? WHERE id = ?", (text, norm, gid)
            )
        if description is not None:
            conn.execute(
                "UPDATE genres SET description = ? WHERE id = ?", (description.strip() or None, gid)
            )
        if bpm_hint is not False:
            lo, hi = bpm_hint if isinstance(bpm_hint, tuple) else (None, None)
            if lo is not None and hi is not None and not 40 <= lo < hi <= 250:
                raise GenreError("The tempo range needs two values between 40 and 250 BPM.")
            conn.execute(
                "UPDATE genres SET bpm_hint_min = ?, bpm_hint_max = ? WHERE id = ?", (lo, hi, gid)
            )
        recompute(conn)


def add_parent(conn: sqlite3.Connection, child: int, parent: int) -> None:
    """Make `parent` a parent of `child`. Refused if it would make a loop (G2)."""
    a, b = _called(conn, child, parent)
    with step(conn, f"{a} is also a kind of {b}"):
        _add_parent(conn, child, parent)
        _after_tree_change(conn)


def _add_parent(conn: sqlite3.Connection, child: int, parent: int) -> None:
    c, p = _genre(conn, child), _genre(conn, parent)
    if child == parent:
        raise LoopError(f"{c['name']!r} can't be its own parent.", [c["name"]])
    t = load_tree(conn)
    if t.is_ancestor(child, parent):  # parent is below child already
        path = _path_down(t, child, parent)
        raise LoopError(
            f"{p['name']!r} is already below {c['name']!r}: {' → '.join(path)}. "
            "Putting it above as well would make a loop.",
            path,
        )
    conn.execute(
        "INSERT OR IGNORE INTO genre_parents (child_id, parent_id) VALUES (?, ?)", (child, parent)
    )


def remove_parent(conn: sqlite3.Connection, child: int, parent: int) -> None:
    """Allowed; without parents left the genre becomes a top-level genre."""
    a, b = _called(conn, child, parent)
    with step(conn, f"{a} is no longer a kind of {b}"):
        conn.execute(
            "DELETE FROM genre_parents WHERE child_id = ? AND parent_id = ?", (child, parent)
        )
        _after_tree_change(conn)


def move(
    conn: sqlite3.Connection, child: int, old_parent: int | None, new_parent: int | None
) -> None:
    """Remove one parent and add another as one step (drag and drop)."""
    a = _called(conn, child)[0]
    to = _called(conn, new_parent)[0] if new_parent is not None else "the top"
    with step(conn, f"{a} moved to {to}"):
        if old_parent is not None:
            conn.execute(
                "DELETE FROM genre_parents WHERE child_id = ? AND parent_id = ?",
                (child, old_parent),
            )
        if new_parent is not None:
            _add_parent(conn, child, new_parent)
        _after_tree_change(conn)


def _add_alias(conn: sqlite3.Connection, gid: int, alias: str) -> None:
    text = _clean_name(alias)
    norm = normalize(text)
    if problem := _name_taken(conn, norm, except_id=None):
        own = conn.execute(
            "SELECT 1 FROM genre_aliases WHERE alias_norm = ? AND genre_id = ?", (norm, gid)
        ).fetchone()
        if own:
            return
        raise GenreError(problem)
    conn.execute(
        "INSERT INTO genre_aliases (genre_id, alias, alias_norm) VALUES (?, ?, ?)",
        (gid, text, norm),
    )


def add_alias(conn: sqlite3.Connection, gid: int, alias: str) -> None:
    a = _called(conn, gid)[0]
    with step(conn, f"“{alias.strip()}” is another name for {a}"):
        _genre(conn, gid)
        _add_alias(conn, gid, alias)
        recompute(conn)


def remove_alias(conn: sqlite3.Connection, gid: int, alias: str) -> None:
    a = _called(conn, gid)[0]
    with step(conn, f"“{alias.strip()}” is no other name for {a} any more"):
        conn.execute(
            "DELETE FROM genre_aliases WHERE genre_id = ? AND alias_norm = ?",
            (gid, normalize(alias)),
        )
        recompute(conn)


def _move_user_rows(conn: sqlite3.Connection, source: int, into: int) -> None:
    """Copy the user's choices from one genre to another. A choice made there already wins,
    unless it only came from a removed duplicate: undoing that would take it away again."""
    conn.execute(
        "DELETE FROM track_genres WHERE genre_id = ? AND source = ? AND inherited_from IS NOT NULL"
        " AND track_id IN (SELECT track_id FROM track_genres WHERE genre_id = ? AND source = ?"
        " AND inherited_from IS NULL)",
        (into, USER, source, USER),
    )
    conn.execute(
        "INSERT OR IGNORE INTO track_genres (track_id, genre_id, source, raw_name, confidence,"
        " status, created_at, inherited_from, fit, share) SELECT track_id, ?, source, raw_name,"
        " confidence, status, created_at, inherited_from, fit, share FROM track_genres"
        " WHERE genre_id = ? AND source = ?",
        (into, source, USER),
    )
    conn.execute(  # answers waiting for their song
        "INSERT OR IGNORE INTO kept_answers (song_id, genre_id, value, created_at, fit, share)"
        " SELECT song_id, ?, value, created_at, fit, share FROM kept_answers WHERE genre_id = ?",
        (into, source),
    )


def merge(conn: sqlite3.Connection, source: int, into: int) -> None:
    """A's tracks, aliases, mappings and children move to B; A's name becomes an alias."""
    if source == into:
        raise GenreError("A genre can't be merged into itself.")
    names = _called(conn, source, into)
    with step(conn, f"{names[0]} became part of {names[1]}"):
        a, _b = _genre(conn, source), _genre(conn, into)
        t = load_tree(conn)
        _move_user_rows(conn, source, into)
        conn.execute(
            "UPDATE OR IGNORE genre_aliases SET genre_id = ? WHERE genre_id = ?", (into, source)
        )
        conn.execute(
            "INSERT OR IGNORE INTO genre_aliases (genre_id, alias, alias_norm) VALUES (?, ?, ?)",
            (into, a["name"], a["name_norm"]),
        )
        conn.execute(
            "UPDATE OR IGNORE genre_map SET target_id = ? WHERE target_id = ?", (into, source)
        )
        # Children of A become children of B, parents of A parents of B (no loops).
        below_b = _descendants(t, into)
        for c in t.children.get(source, set()):
            if c != into and c not in t.ancestors.get(into, set()):
                conn.execute(
                    "INSERT OR IGNORE INTO genre_parents (child_id, parent_id) VALUES (?, ?)",
                    (c, into),
                )
        for p in t.parents.get(source, set()):
            if p != into and p not in below_b:
                conn.execute(
                    "INSERT OR IGNORE INTO genre_parents (child_id, parent_id) VALUES (?, ?)",
                    (into, p),
                )
        for r in conn.execute(
            "SELECT * FROM genre_links WHERE ? IN (from_id, to_id)", (source,)
        ).fetchall():
            ends = [into if r[k] == source else r[k] for k in ("from_id", "to_id")]
            if ends[0] != ends[1]:
                keep_link(conn, ends[0], ends[1], r["kind"], r["note"], r["created_at"])
        for column in ("genre_id", "second_id"):  # what the yardstick's answers mean now
            conn.execute(f"UPDATE yardstick SET {column} = ? WHERE {column} = ?", (into, source))
        conn.execute("DELETE FROM genres WHERE id = ?", (source,))
        _after_tree_change(conn)


LINKS = ("influenced", "confused")


def keep_link(
    conn: sqlite3.Connection, a: int, b: int, kind: str, note: str | None, at: str
) -> None:
    if kind == "confused" and a > b:  # the same both ways
        a, b = b, a
    conn.execute(
        "INSERT OR IGNORE INTO genre_links (from_id, to_id, kind, note, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (a, b, kind, note, at),
    )


def set_link(conn: sqlite3.Connection, a: int, b: int, kind: str, note: str | None = None) -> None:
    """A note about two genres: `a` was influenced by `b`, or the two are often confused.
    It never gives a song a genre. Said again, the new note replaces the old one."""
    if kind not in LINKS:
        raise GenreError(f"Unknown link {kind!r}.")
    if a == b:
        raise GenreError("That is the same genre twice.")
    names = _called(conn, a, b)
    what = "comes from" if kind == "influenced" else "is often confused with"
    with step(conn, f"{names[0]} {what} {names[1]}"):
        _unlink(conn, a, b, kind)
        keep_link(conn, a, b, kind, (note or "").strip() or None, utc_now())


def _unlink(conn: sqlite3.Connection, a: int, b: int, kind: str) -> None:
    ends = (min(a, b), max(a, b)) if kind == "confused" else (a, b)
    conn.execute("DELETE FROM genre_links WHERE from_id = ? AND to_id = ? AND kind = ?",
                 (*ends, kind))  # fmt: skip


def remove_link(conn: sqlite3.Connection, a: int, b: int, kind: str) -> None:
    names = _called(conn, a, b)
    with step(conn, f"No link between {names[0]} and {names[1]} any more"):
        _unlink(conn, a, b, kind)


def _links(conn: sqlite3.Connection, gid: int) -> list[dict[str, Any]]:
    """`way`: 'from' = this genre comes from the other, 'to' = the other from this one, 'both'."""
    out = []
    for r in conn.execute(
        "SELECT l.*, a.name AS from_name, b.name AS to_name FROM genre_links l"
        " JOIN genres a ON a.id = l.from_id JOIN genres b ON b.id = l.to_id"
        " WHERE ? IN (l.from_id, l.to_id)",
        (gid,),
    ):
        mine = r["from_id"] == gid
        out.append({
            "id": r["to_id"] if mine else r["from_id"],
            "name": r["to_name"] if mine else r["from_name"],
            "kind": r["kind"], "note": r["note"],
            "way": "both" if r["kind"] == "confused" else "from" if mine else "to",
        })  # fmt: skip
    return sorted(out, key=lambda x: (x["kind"], x["name"]))


def delete(conn: sqlite3.Connection, gid: int, tracks: str = "up") -> None:
    """Delete a genre. Its children attach to its parents. The user's genre choices on
    tracks move up to the parents ('up') or are dropped ('drop'). Mappings pointing to
    it go, so those names show up as unmapped again."""
    if tracks not in ("up", "drop"):
        raise GenreError("tracks must be 'up' or 'drop'")
    a = _called(conn, gid)[0]
    with step(conn, f"Deleted {a}"):
        _genre(conn, gid)
        t = load_tree(conn)
        parents = t.parents.get(gid, set())
        for c in t.children.get(gid, set()):
            for p in parents:
                conn.execute(
                    "INSERT OR IGNORE INTO genre_parents (child_id, parent_id) VALUES (?, ?)",
                    (c, p),
                )
        if tracks == "up":
            for p in parents:
                _move_user_rows(conn, gid, p)
        conn.execute("DELETE FROM genres WHERE id = ?", (gid,))
        _after_tree_change(conn)


# ---------------------------------------------------------------------- mapping


@dataclass
class Resolved:
    genres: list[int]
    kind: str  # 'map' | 'name' | 'other_source' | 'ignore' | 'label' | 'unmapped'


def _map_index(conn: sqlite3.Connection) -> dict[tuple[str, str], list[tuple[str, int | None]]]:
    idx: dict[tuple[str, str], list[tuple[str, int | None]]] = defaultdict(list)
    for source, norm, kind, target in conn.execute(
        "SELECT source, raw_norm, target_kind, target_id FROM genre_map ORDER BY id"
    ):
        idx[(source, norm)].append((kind, target))
    return idx


class Mapper:
    """Resolves outside names for one recompute run (D-037):
    1. an explicit mapping for this source; 2. a genre name or alias;
    3. an explicit mapping from another source; otherwise unmapped.
    (Name before other source, so what a word means in the user's files doesn't
    leak into what it means on Discogs.)"""

    def __init__(self, conn: sqlite3.Connection, tree: Tree) -> None:
        self.tree = tree
        self.idx = _map_index(conn)
        self.any_source: dict[str, list[tuple[str, int | None]]] = defaultdict(list)
        for (_src, norm), rows in self.idx.items():
            self.any_source[norm] += rows
        self.cache: dict[tuple[str, str], Resolved] = {}

    def resolve(self, source: str, raw: str) -> Resolved:
        norm = normalize(raw)
        key = (source, norm)
        if key in self.cache:
            return self.cache[key]
        res = self._resolve(source, norm)
        self.cache[key] = res
        return res

    def _from_rows(self, rows: list[tuple[str, int | None]], kind: str) -> Resolved:
        ids = [t for k, t in rows if k == "genre" and t is not None and t in self.tree.names]
        if ids:
            return Resolved(list(dict.fromkeys(ids)), kind)
        kinds = {k for k, _ in rows}
        return Resolved([], "label" if "label" in kinds else "ignore")

    def _resolve(self, source: str, norm: str) -> Resolved:
        if not norm:
            return Resolved([], "ignore")
        if rows := self.idx.get((source, norm)):
            return self._from_rows(rows, "map")
        if (gid := self.tree.by_norm.get(norm)) is not None:
            return Resolved([gid], "name")
        if rows := self.any_source.get(norm):
            return self._from_rows(rows, "other_source")
        return Resolved([], "unmapped")


def set_mapping(
    conn: sqlite3.Connection,
    source: str,
    raw: str,
    targets: Sequence[int],
    kind: str = "genre",
) -> int:
    """Replace the mapping of one outside name (per source). kind 'genre' with targets,
    'ignore' (junk) or 'label'. Returns how many tracks' genres changed."""
    norm = normalize(raw)
    if not norm:
        raise GenreError("Empty name.")
    if kind not in ("genre", "ignore", "label"):
        raise GenreError(f"Unknown mapping kind {kind!r}.")
    if kind == "genre" and not targets:
        raise GenreError("Pick at least one genre.")
    now = utc_now()
    to = (
        ", ".join(_called(conn, *targets))
        if kind == "genre"
        else {"ignore": "nothing"}.get(kind, "a label")
    )
    with step(conn, f"“{raw.strip()}” ({source}) means {to}"):
        for g in targets:
            _genre(conn, g)
        conn.execute("DELETE FROM genre_map WHERE source = ? AND raw_norm = ?", (source, norm))
        if kind == "genre":
            conn.executemany(
                "INSERT INTO genre_map (source, raw_norm, raw_example, target_kind, target_id,"
                " created_at) VALUES (?, ?, ?, 'genre', ?, ?)",
                [(source, norm, raw.strip(), g, now) for g in dict.fromkeys(targets)],
            )
        else:
            conn.execute(
                "INSERT INTO genre_map (source, raw_norm, raw_example, target_kind, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (source, norm, raw.strip(), kind, now),
            )
        return recompute(conn)


def remove_mapping(conn: sqlite3.Connection, source: str, raw: str) -> int:
    with step(conn, f"“{raw.strip()}” ({source}) has no meaning of its own any more"):
        conn.execute(
            "DELETE FROM genre_map WHERE source = ? AND raw_norm = ?", (source, normalize(raw))
        )
        return recompute(conn)


def mappings(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT m.id, m.source, m.raw_norm, m.raw_example, m.target_kind, m.target_id,
                  g.name AS target_name, m.created_by
           FROM genre_map m LEFT JOIN genres g ON g.id = m.target_id
           ORDER BY m.source, m.raw_norm, g.name"""
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------- recompute


def _evidence(conn: sqlite3.Connection, ids: Sequence[int] | None) -> list[sqlite3.Row]:
    sql = (
        "SELECT id, genre_tag, bpm, (SELECT json_extract(r.extra, '$.styles') FROM analysis_runs r"
        " WHERE r.track_id = tracks.id AND r.analyzer = 'sound' AND r.status = 'ok') AS styles,"
        " (SELECT json_extract(d.data, '$.styles') FROM discogs_matches d"
        " WHERE d.track_id = tracks.id) AS discogs FROM tracks"
    )
    if ids is None:
        return conn.execute(sql).fetchall()
    out: list[sqlite3.Row] = []
    for i in range(0, len(ids), 500):
        chunk = list(ids[i : i + 500])
        out += conn.execute(f"{sql} WHERE id IN ({','.join('?' * len(chunk))})", chunk).fetchall()
    return out


def _tempo_suggestions(
    tree: Tree, shown: set[int], blocked: set[int], bpm: float | None
) -> set[int]:
    """Genres with a tempo hint that fit the BPM and sit next to a genre the track has:
    its child, sibling, or a sibling of its parent."""
    if bpm is None or not _BPM_RANGE[0] <= bpm <= _BPM_RANGE[1] or not shown:
        return set()
    out = set()
    for g, (lo, hi) in tree.hints.items():
        if not lo <= bpm <= hi or g in blocked:
            continue
        if any(tree.is_ancestor(g, s) or tree.is_ancestor(s, g) for s in shown):
            continue  # already this genre, or something above / below it
        gp = tree.parents.get(g, set())
        grand = set().union(*(tree.parents.get(p, set()) for p in gp)) if gp else set()
        for s in shown:
            sp = tree.parents.get(s, set())
            if s in gp or sp & gp or (sp & grand and s not in grand):
                out.add(g)
                break
    return out


def too_general(tree: Tree, shown: Iterable[int]) -> bool:
    """No genre, or only a top one like "Electronic" that says next to nothing."""
    return all(not tree.parents.get(g) and tree.children.get(g) for g in shown)


def _model_suggestions(
    tree: Tree, mapper: Mapper, shown: set[int], blocked: set[int], styles: str | None
) -> dict[int, tuple[str, float]]:
    """genre -> (style, how sure): the strongest style the sound models heard, when the
    track has no genre yet or the style is a finer one below a genre it has. One question
    per track, never an answer: the models are often right, not always."""
    for style, sure in json.loads(styles or "[]"):
        if sure < MIN_MODEL:
            break
        for g in mapper.resolve(MODEL, style).genres:
            if g in shown or g in blocked:
                return {}
            if not shown or any(tree.is_ancestor(s, g) for s in shown):
                return {g: (style, float(sure))}
    if not too_general(tree, shown):
        return {}
    total: dict[int, float] = defaultdict(float)
    for style, sure in json.loads(styles or "[]"):
        targets = mapper.resolve(MODEL, style).genres
        for g in {a for t in targets for a in (t, *tree.ancestors.get(t, ()))}:
            total[g] += sure
    wide = [
        g for g, sure in total.items()
        if sure >= MIN_MODEL_SUM and tree.parents.get(g) and g not in blocked | shown
        and (not shown or any(tree.is_ancestor(s, g) for s in shown))
    ]  # fmt: skip
    if not wide:
        return {}
    best = max(wide, key=lambda g: (len(tree.ancestors.get(g, ())), total[g]))
    return {best: (tree.names[best], min(1.0, round(total[best], 3)))}


def _second_opinion(
    tree: Tree, mapper: Mapper, own: set[int], blocked: set[int], styles: Sequence[str]
) -> dict[int, str]:
    """genre -> style: the file names one branch of the tree and Discogs only others. That is a
    question for the user (D-118), not something to decide or to show side by side."""
    if len(styles) > MAX_STYLES or too_general(tree, own):
        return {}
    said: dict[int, str] = {}
    for raw in styles:
        for g in mapper.resolve(DISCOGS, raw).genres:
            if not too_general(tree, [g]):
                said.setdefault(g, raw)
    if any(tree.is_ancestor(g, h) or tree.is_ancestor(h, g) for g in said for h in own):
        return {}  # they agree on something
    open_ = [g for g in said if g not in blocked]
    if not open_:
        return {}
    best = max(open_, key=lambda g: (len(tree.ancestors.get(g, ())), -styles.index(said[g])))
    return {best: said[best]}


def _finest(tree: Tree, some: Iterable[int]) -> set[int]:
    """Most specific only: without those that are an ancestor of another one (3.1.4)."""
    all_ = set(some)
    return {g for g in all_ if not any(h != g and tree.is_ancestor(g, h) for h in all_)}


def _found(
    tree: Tree, mapper: Mapper, tag: str | None, styles: Sequence[str], blocked: set[int]
) -> dict[int, tuple[str, str, float]]:
    """genre -> (source, raw, confidence): what the file and Discogs call the song."""
    found: dict[int, tuple[str, str, float]] = {}
    for raw in split_values(tag):
        for g in mapper.resolve(TAG, raw).genres:
            if g not in blocked and g not in found:
                found[g] = (TAG, raw, CONFIDENCE[TAG])
    # Discogs fills gaps: a genre for a track without one, or a finer one than its tag.
    had = set(found)
    for raw in styles if len(styles) <= MAX_STYLES else []:
        for g in mapper.resolve(DISCOGS, raw).genres:
            if g in blocked or g in had:
                continue
            if not had or any(tree.is_ancestor(h, g) for h in had):
                found.setdefault(g, (DISCOGS, raw, CONFIDENCE[DISCOGS]))
    return found


def ensure_layers(conn: sqlite3.Connection) -> None:
    """Once after the update that brought the two layers (D-128): work both out for every song."""
    ids = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE genre_own IS NULL")]
    with transaction(conn):
        recompute(conn, ids)


def recompute(conn: sqlite3.Connection, track_ids: Iterable[int] | None = None) -> int:
    """Recompute source rows and `genre_names` (all tracks if None). Idempotent; never
    touches user rows. Returns how many tracks changed. Runs in the caller's
    transaction when there is one."""
    ids = None if track_ids is None else sorted(set(track_ids))
    if ids is not None and not ids:
        return 0
    tree = load_tree(conn)
    mapper = Mapper(conn, tree)
    tracks = _evidence(conn, ids)
    if not tracks:
        return 0
    existing: dict[int, dict[tuple[int, str], sqlite3.Row]] = defaultdict(dict)
    names_now: dict[int, tuple[Any, ...]] = {}
    for i in range(0, len(tracks), 500):
        chunk = [t["id"] for t in tracks[i : i + 500]]
        marks = ",".join("?" * len(chunk))
        for r in conn.execute(f"SELECT * FROM track_genres WHERE track_id IN ({marks})", chunk):
            existing[r["track_id"]][(r["genre_id"], r["source"])] = r
        for tid, *texts in conn.execute(
            f"SELECT id, genre_names, genre_own, genre_public FROM tracks WHERE id IN ({marks})",
            chunk,
        ):
            names_now[tid] = tuple(texts)
    now = utc_now()
    changed = 0
    for t in tracks:
        tid = t["id"]
        old = existing.get(tid, {})
        user_ok = {g for (g, s), r in old.items() if s == USER and r["status"] == "accepted"}
        user_no = {g for (g, s), r in old.items() if s == USER and r["status"] == "rejected"}
        # A "not this genre" also blocks everything below it (3.1.5).
        blocked = (
            {g for g in tree.names if any(tree.is_ancestor(n, g) for n in user_no)}
            if user_no
            else set()
        )
        styles = json.loads(t["discogs"] or "[]")
        public = _found(tree, mapper, t["genre_tag"], styles, set())
        found = _found(tree, mapper, t["genre_tag"], styles, blocked) if blocked else public
        had = {g for g, f in found.items() if f[0] == TAG}
        if user_ok:
            # The user's own word replaces what is borrowed. Only the file may still be finer
            # ("House" and a tag "Deep House"), unless the song was put between two genres.
            between = any(old[(g, USER)]["share"] for g in user_ok)
            borrowed = {g for g in had if any(tree.is_ancestor(u, g) for u in user_ok - {g})}
            borrowed = set() if between else borrowed
        else:
            borrowed = set(found)
        shown = _finest(tree, (borrowed | user_ok) & set(tree.names))
        world = _finest(tree, public)
        hints = _tempo_suggestions(tree, shown, blocked | user_ok, t["bpm"])
        want: dict[tuple[int, str], tuple[str | None, float, str, int]] = {}
        for g, (src, raw, conf) in (public | found).items():
            want[(g, src)] = (raw, conf, "auto", int(g in shown and g not in user_ok))
        # One question per track: the user's own library knows best.
        library = {
            g: r for (g, s), r in old.items()
            if s == LIBRARY and not user_ok and g not in blocked | shown
            and too_general(tree, shown)
            and (not shown or any(tree.is_ancestor(h, g) for h in shown))
        }  # fmt: skip
        for g, r in library.items():
            want[(g, LIBRARY)] = (r["raw_name"], r["confidence"], "review", 0)
        heard = (
            {}
            if library
            else _model_suggestions(tree, mapper, shown, blocked | user_ok, t["styles"])
        )
        for g, (style, sure) in heard.items():
            want[(g, MODEL)] = (style, sure, "review", 0)
        clash = {} if user_ok or not had else _second_opinion(tree, mapper, had, blocked, styles)
        if clash:  # one question per track, and this one first
            heard, hints = {}, set()
            want = {k: v for k, v in want.items() if v[2] != "review"}
        for g, raw in clash.items():
            want[(g, DISCOGS)] = (raw, CONFIDENCE[DISCOGS], "review", 0)
        for g in set() if library else hints - set(heard):
            want[(g, TEMPO)] = (None, CONFIDENCE[TEMPO], "review", 0)
        for (g, s), r in old.items():  # waits until the user has said something about the song
            if s == ASSISTANT and not user_ok and g not in blocked | shown:
                want[(g, s)] = (r["raw_name"], r["confidence"], "review", 0)
        dirty = False
        for key, r in old.items():
            if key[1] == USER:
                flag = int(key[0] in shown and r["status"] == "accepted")
                if r["shown"] != flag:
                    conn.execute(
                        "UPDATE track_genres SET shown = ? WHERE track_id = ? AND genre_id = ?"
                        " AND source = ?",
                        (flag, tid, *key),
                    )
                    dirty = True
            elif key not in want:
                conn.execute(
                    "DELETE FROM track_genres WHERE track_id = ? AND genre_id = ? AND source = ?",
                    (tid, *key),
                )
                dirty = True
        for key, (raw_name, conf, status, flag) in want.items():
            r = old.get(key)
            pub = int(status == "auto" and key[0] in world)
            row = (raw_name, conf, status, flag, pub)
            if r is not None and row == tuple(
                r[k] for k in ("raw_name", "confidence", "status", "shown", "public")
            ):
                continue
            conn.execute(
                "INSERT OR REPLACE INTO track_genres (track_id, genre_id, source, raw_name,"
                " confidence, status, shown, public, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tid, key[0], key[1], raw_name, conf, status, flag, pub,
                 r["created_at"] if r is not None else now),
            )  # fmt: skip
            dirty = True
        order = sorted(
            shown,
            key=lambda g: (
                g not in user_ok,
                -(old[(g, USER)]["share"] or 0) if g in user_ok else 0,
                -(found[g][2] if g in found else 1.0),
                tree.names[g],
            ),
        )
        names = ", ".join(tree.names[g] for g in order) or None
        by_name = sorted(world, key=lambda g: (-public[g][2], tree.names[g]))
        called = ", ".join(tree.names[g] for g in by_name) or None
        now_is = (names, int(bool(shown & user_ok)), called)
        if now_is != names_now.get(tid):
            conn.execute(
                "UPDATE tracks SET genre_names = ?, genre_own = ?, genre_public = ? WHERE id = ?",
                (*now_is, tid),
            )
            dirty = True
        changed += dirty
    return changed


# ---------------------------------------------------------------------- per track


FITS = {"core": "accepted", "borderline": "accepted", "near": "rejected"}


def set_track_genre(
    conn: sqlite3.Connection,
    track_ids: Iterable[int],
    genre_id: int,
    verdict: str | None,
    fit: str | None = None,
    share: float | None = None,
) -> int:
    """The user says a track is (accepted) / isn't (rejected) this genre, or takes their
    word back (None). `fit`: a typical example ('core') or just about ('borderline') of it,
    or close but not it ('near'). `share`: only from `set_between`. Returns how many tracks
    changed."""
    if fit is not None and FITS.get(fit) != verdict:
        raise GenreError(f"{fit!r} doesn't go with this answer.")
    if verdict not in ("accepted", "rejected", None):
        raise GenreError("verdict must be 'accepted', 'rejected' or empty")
    ids = sorted(set(track_ids))
    with transaction(conn):
        _genre(conn, genre_id)
        now = utc_now()
        for tid in ids:
            if share is None:  # a new word about one of two genres: the place between them is old
                conn.execute(
                    "UPDATE track_genres SET share = NULL WHERE track_id = ?1 AND source = ?3"
                    " AND EXISTS (SELECT 1 FROM track_genres x WHERE x.track_id = ?1"
                    " AND x.genre_id = ?2 AND x.source = ?3 AND x.share IS NOT NULL)",
                    (tid, genre_id, USER),
                )
            conn.execute(
                "DELETE FROM track_genres WHERE track_id = ? AND genre_id = ? AND source = ?",
                (tid, genre_id, USER),
            )
            if verdict == "accepted":
                # Saying "Deep House" also takes back an earlier "not House".
                conn.execute(
                    "DELETE FROM track_genres WHERE track_id = ? AND source = ? AND status ="
                    " 'rejected' AND genre_id IN (SELECT ancestor_id FROM genre_closure WHERE"
                    " descendant_id = ?)",
                    (tid, USER, genre_id),
                )
            if verdict == "rejected":
                # ... and "not House" takes back an earlier "Deep House".
                conn.execute(
                    "DELETE FROM track_genres WHERE track_id = ? AND source = ? AND status ="
                    " 'accepted' AND genre_id IN (SELECT descendant_id FROM genre_closure WHERE"
                    " ancestor_id = ?)",
                    (tid, USER, genre_id),
                )
            if verdict is not None:
                conn.execute(
                    "INSERT INTO track_genres (track_id, genre_id, source, confidence, status,"
                    " created_at, fit, share) SELECT id, ?, ?, 1.0, ?, ?, ?, ? FROM tracks"
                    " WHERE id = ?",
                    (genre_id, USER, verdict, now, fit, share, tid),
                )
        return recompute(conn, ids)


def set_between(
    conn: sqlite3.Connection, track_ids: Iterable[int], genre: int, other: int, share: float
) -> int:
    """The user puts a track between two genres: `share` of it (above 0, below 1) is `genre`, the
    rest is `other`. Returns how many tracks changed."""
    if genre == other or not 0 < share < 1:
        raise GenreError("A place between two genres needs two genres.")
    ids = sorted(set(track_ids))
    with transaction(conn):
        for tid in ids:
            conn.execute(
                "UPDATE track_genres SET share = NULL WHERE track_id = ? AND source = ?",
                (tid, USER),
            )
        changed = set_track_genre(conn, ids, genre, "accepted", share=round(share, 3))
        return max(
            changed, set_track_genre(conn, ids, other, "accepted", share=round(1 - share, 3))
        )


def track_genres(conn: sqlite3.Connection, track_id: int) -> dict[str, Any]:
    rows = conn.execute(
        """SELECT tg.genre_id, g.name, tg.source, tg.raw_name, tg.confidence, tg.status,
                  tg.shown, tg.fit, tg.share
           FROM track_genres tg JOIN genres g ON g.id = tg.genre_id
           WHERE tg.track_id = ?
           ORDER BY tg.shown DESC, tg.confidence DESC, tg.share DESC, g.name""",
        (track_id,),
    ).fetchall()
    tree = load_tree(conn)
    said = next(iter(_evidence(conn, [track_id])), None)
    shown: dict[int, dict[str, Any]] = {}
    for r in rows:
        if r["shown"]:
            entry = shown.setdefault(
                r["genre_id"],
                {"id": r["genre_id"], "name": r["name"], "sources": [],
                 "path": _first_path(tree, r["genre_id"])},
            )  # fmt: skip
            entry["sources"].append(
                {k: r[k] for k in ("source", "raw_name", "confidence", "status")}
            )
            if r["source"] == USER:
                entry |= {"fit": r["fit"], "share": r["share"]}
    between = [e for e in shown.values() if e.get("share")]
    if len(between) != 2:  # one of the two went another way
        for entry in between:
            entry["share"] = None
    return {
        "genres": list(shown.values()),
        "suggestions": [
            {
                "id": r["genre_id"],
                "name": r["name"],
                "source": r["source"],
                "raw_name": r["raw_name"],
                "confidence": r["confidence"],
            }
            for r in rows
            if r["status"] == "review"
        ],
        "rejected": [
            {"id": r["genre_id"], "name": r["name"], "fit": r["fit"]}
            for r in rows
            if r["status"] == "rejected"
        ],
        "tag": said["genre_tag"] if said else None,
        "public": _claims(conn, tree, said) if said else [],
    }


def _claims(conn: sqlite3.Connection, tree: Tree, said: sqlite3.Row) -> list[dict[str, Any]]:
    """What the world calls the song, word for word, with the genres of the tree it means."""
    mapper = Mapper(conn, tree)
    words = [(TAG, raw) for raw in split_values(said["genre_tag"])]
    words += [(DISCOGS, raw) for raw in json.loads(said["discogs"] or "[]")]
    return [
        {"source": source, "raw": raw, "genres": [
            {"id": g, "name": tree.names[g]} for g in mapper.resolve(source, raw).genres]}
        for source, raw in words
    ]  # fmt: skip


def _first_path(tree: Tree, gid: int) -> list[str]:
    """One path from a top-level genre down to this one (for breadcrumbs)."""
    path = [gid]
    while ps := tree.parents.get(path[-1]):
        path.append(min(ps, key=lambda p: tree.names[p]))
        if len(path) > 50:
            break
    return [tree.names[g] for g in reversed(path)]


# ---------------------------------------------------------------------- reading


Layer = Literal["shown", "public"]


def tree_payload(conn: sqlite3.Connection, layer: Layer = "shown") -> dict[str, Any]:
    """Nodes with counts (in and below / directly), edges, aliases, mappings count. `own`: how
    many of them are there by the user's word. `layer`: what songs are called, or what the world
    calls them."""
    from cratewise.core.genre_address import public_name

    # Never from outside as text: it goes into the SQL.
    flag = "public" if layer == "public" else "shown"
    tree = load_tree(conn)
    below = dict(
        conn.execute(
            f"""SELECT c.ancestor_id, COUNT(DISTINCT tg.track_id) FROM genre_closure c
               JOIN track_genres tg ON tg.genre_id = c.descendant_id AND tg.{flag} = 1
               JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
               GROUP BY c.ancestor_id"""
        ).fetchall()
    )
    direct = dict(
        conn.execute(
            f"""SELECT tg.genre_id, COUNT(DISTINCT tg.track_id) FROM track_genres tg
               JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
               WHERE tg.{flag} = 1 GROUP BY tg.genre_id"""
        ).fetchall()
    )
    own = dict(
        conn.execute(
            f"""SELECT c.ancestor_id, COUNT(DISTINCT tg.track_id) FROM genre_closure c
               JOIN track_genres tg ON tg.genre_id = c.descendant_id AND tg.{flag} = 1
               AND tg.source = 'user'
               JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
               GROUP BY c.ancestor_id"""
        ).fetchall()
    )
    aliases: dict[int, list[str]] = defaultdict(list)
    for gid, alias in conn.execute("SELECT genre_id, alias FROM genre_aliases ORDER BY alias"):
        aliases[gid].append(alias)
    nodes = []
    for r in conn.execute("SELECT * FROM genres ORDER BY name COLLATE NOCASE"):
        gid = r["id"]
        parents = sorted(tree.parents.get(gid, ()), key=lambda p: tree.names[p])
        # An edge is redundant when the parent is also reachable through another parent.
        redundant = [
            p for p in parents
            if any(p in tree.ancestors[q] for q in parents if q != p)
        ]  # fmt: skip
        nodes.append({
            "id": gid, "name": r["name"], "description": r["description"],
            "parents": parents, "redundant_parents": redundant,
            "children": sorted(tree.children.get(gid, ()), key=lambda c: tree.names[c]),
            "aliases": aliases.get(gid, []),
            "known": public_name([r["name"], *aliases.get(gid, [])]) is not None,
            "bpm_hint": [r["bpm_hint_min"], r["bpm_hint_max"]]
            if r["bpm_hint_min"] is not None else None,
            "tracks": below.get(gid, 0), "direct": direct.get(gid, 0),
            "own": own.get(gid, 0),
            "created_by": r["created_by"], "bag": bool(r["bag"]),
        })  # fmt: skip
    total, none = conn.execute(
        f"""SELECT COUNT(*), SUM(NOT EXISTS (SELECT 1 FROM track_genres tg WHERE
             tg.track_id = t.id AND tg.{flag} = 1)) FROM tracks t WHERE t.status = 'present'"""
    ).fetchone()
    return {"nodes": nodes, "total": total or 0, "no_genre": none or 0}


def genre_detail(conn: sqlite3.Connection, gid: int) -> dict[str, Any]:
    from cratewise.core import genre_address, genre_reference

    g = _genre(conn, gid)
    tree = load_tree(conn)
    sources = conn.execute(
        """SELECT tg.source, COUNT(DISTINCT tg.track_id) FROM genre_closure c
           JOIN track_genres tg ON tg.genre_id = c.descendant_id AND tg.shown = 1
           JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
           WHERE c.ancestor_id = ? GROUP BY tg.source""",
        (gid,),
    ).fetchall()
    paths = []
    for p in sorted(tree.parents.get(gid, ())):
        paths.append([*_first_path(tree, p), g["name"]])
    return {
        "id": gid, "name": g["name"], "description": g["description"],
        "paths": paths or [[g["name"]]],
        "aliases": [r[0] for r in conn.execute(
            "SELECT alias FROM genre_aliases WHERE genre_id = ? ORDER BY alias", (gid,))],
        "links": _links(conn, gid),
        "address": genre_address.address(conn, gid),
        "reference": genre_reference.facts([g["name"]]),
        "fits": dict(conn.execute(
            "SELECT tg.fit, COUNT(*) FROM track_genres tg JOIN tracks t ON t.id = tg.track_id"
            " AND t.status = 'present' WHERE tg.genre_id = ? AND tg.fit IS NOT NULL"
            " GROUP BY tg.fit", (gid,)).fetchall()),
        "sources": {s: n for s, n in sources},
        "mapped_from": [dict(r) for r in conn.execute(
            "SELECT source, raw_example FROM genre_map WHERE target_id = ? ORDER BY raw_example",
            (gid,))],
    }  # fmt: skip


# ---------------------------------------------------------------------- unmapped


def unmapped(
    conn: sqlite3.Connection, source: str = TAG, examples: int = 3
) -> list[dict[str, Any]]:
    """Outside names that map to nothing, most tracks first, with suggestions."""
    from cratewise.core import genre_reference

    tree = load_tree(conn)
    mapper = Mapper(conn, tree)
    groups: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        "SELECT id, genre_tag, artist, title, mix, duration_s, has_artwork"
        " FROM tracks WHERE status = 'present'"
        " AND genre_tag IS NOT NULL AND genre_tag != ''"
    ):
        for raw in split_values(r["genre_tag"]):
            if mapper.resolve(source, raw).kind != "unmapped":
                continue
            norm = normalize(raw)
            grp = groups.setdefault(
                norm, {"raw": raw, "source": source, "tracks": 0, "examples": []}
            )
            grp["tracks"] += 1
            if len(grp["examples"]) < examples:
                grp["examples"].append({k: r[k] for k in r.keys() if k != "genre_tag"})  # noqa: SIM118
    names = {norm: gid for norm, gid in tree.by_norm.items()}
    out = []
    for norm, grp in groups.items():
        sugg: list[dict[str, Any]] = []
        parts = [p for p in _SPLIT_COMPOUND.split(grp["raw"]) if p.strip()]
        if len(parts) > 1:
            ids = [mapper.resolve(source, p).genres for p in parts]
            if all(ids):
                flat = list(dict.fromkeys(g for gs in ids for g in gs))
                sugg.append({"kind": "split", "ids": flat, "names": [tree.names[g] for g in flat]})
        for close in difflib.get_close_matches(norm, list(names), n=3, cutoff=0.75):
            gid = names[close]
            if not any(s["ids"] == [gid] for s in sugg):
                sugg.append({"kind": "similar", "ids": [gid], "names": [tree.names[gid]]})
        if not sugg:  # looks like none of them: what is it a kind of? (D-121)
            whole = genre_reference.wider(grp["raw"], names)
            each = [genre_reference.wider(p, names) for p in parts] if not whole else []
            for gid in whole or dict.fromkeys(g for gs in each for g in gs):
                sugg.append({"kind": "wider", "ids": [gid], "names": [tree.names[gid]]})
        out.append({**grp, "norm": norm, "suggestions": sugg})
    out.sort(key=lambda g: (-g["tracks"], g["raw"].casefold()))
    return out


def preview_mapping(
    conn: sqlite3.Connection, source: str, raw: str, targets: Sequence[int], kind: str = "genre"
) -> int:
    """How many tracks would change genre with this mapping (nothing is saved)."""
    conn.execute("SAVEPOINT preview")
    try:
        norm = normalize(raw)
        conn.execute("DELETE FROM genre_map WHERE source = ? AND raw_norm = ?", (source, norm))
        if kind == "genre":
            conn.executemany(
                "INSERT INTO genre_map (source, raw_norm, raw_example, target_kind, target_id,"
                " created_at) VALUES (?, ?, ?, 'genre', ?, '')",
                [(source, norm, raw, g) for g in dict.fromkeys(targets)],
            )
        else:
            conn.execute(
                "INSERT INTO genre_map (source, raw_norm, raw_example, target_kind, created_at)"
                " VALUES (?, ?, ?, ?, '')",
                (source, norm, raw, kind),
            )
        ids = [
            r[0]
            for r in conn.execute("SELECT id, genre_tag FROM tracks WHERE genre_tag IS NOT NULL")
            if norm in {normalize(v) for v in split_values(r[1])}
        ]
        return recompute(conn, ids)
    finally:
        conn.execute("ROLLBACK TO preview")
        conn.execute("RELEASE preview")


# ---------------------------------------------------------------------- my word and the world's


def _pairs(conn: sqlite3.Connection, tree: Tree) -> tuple[dict[tuple[int, int], list[int]], int]:
    """(my genre, the world's) -> songs, for every song with the user's own word. Of several public
    genres the one nearest to mine counts. And how many songs the world says nothing about."""
    mine: dict[int, list[int]] = defaultdict(list)
    world: dict[int, list[int]] = defaultdict(list)
    for tid, g, own in conn.execute(
        "SELECT x.track_id, x.genre_id, x.source = 'user' FROM track_genres x JOIN tracks t"
        " ON t.id = x.track_id AND t.status = 'present'"
        " WHERE (x.source = 'user' AND x.shown = 1 OR x.public = 1) AND x.track_id IN"
        " (SELECT track_id FROM track_genres WHERE source = 'user' AND shown = 1)"
        " ORDER BY x.track_id, x.genre_id"
    ):
        (mine if own else world)[tid].append(g)
    out: dict[tuple[int, int], list[int]] = defaultdict(list)
    for tid, some in mine.items():
        for g in some:
            if tid in world:
                near = min(world[tid], key=lambda w: (_apart(tree, g, w), w))
                out[(g, near)].append(tid)
    return out, sum(t not in world for t in mine)


KINDS = ("same", "close", "different")


def _apart(tree: Tree, a: int, b: int) -> int:
    """0: the same genre, 1: one is a kind of the other, 2: something else."""
    return 0 if a == b else 1 if tree.is_ancestor(a, b) or tree.is_ancestor(b, a) else 2


def compare_layers(conn: sqlite3.Connection) -> dict[str, Any]:
    """Where the user's ears and the world's labels part ways (D-128), the biggest first."""
    tree = load_tree(conn)
    pairs, alone = _pairs(conn, tree)
    best: dict[int, int] = {}  # a song counts once, where the two are nearest
    flows: list[dict[str, Any]] = []
    for (g, w), songs in pairs.items():
        far = _apart(tree, g, w)
        for t in songs:
            best[t] = min(far, best.get(t, 2))
        flows.append({
            "mine": {"id": g, "name": tree.names[g]}, "world": {"id": w, "name": tree.names[w]},
            "songs": len(songs), "kind": KINDS[far],
        })  # fmt: skip
    flows.sort(key=lambda f: (-f["songs"], f["mine"]["name"], f["world"]["name"]))
    return {
        **{k: sum(v == n for v in best.values()) for n, k in enumerate(KINDS)},
        "only_mine": alone,
        "flows": flows,
    }


def compare_songs(conn: sqlite3.Connection, mine: int, world: int) -> list[int]:
    """The songs the user calls `mine` and the world `world`."""
    return _pairs(conn, load_tree(conn))[0].get((mine, world), [])


# ---------------------------------------------------------------------- filters


def filter_sql(
    include: Sequence[int],
    only: Sequence[int],
    exclude: Sequence[int],
    none: bool,
    layer: Layer = "shown",
) -> tuple[list[str], list[Any]]:
    """WHERE parts for the track list (t = tracks)."""
    flag = "public" if layer == "public" else "shown"
    where: list[str] = []
    args: list[Any] = []
    # The songs of a genre are looked up once, not the genres of every song: several times
    # faster to count, and a page of a sorted list stays far below the limit.
    below = (
        f"SELECT tg.track_id FROM track_genres tg WHERE tg.{flag} = 1 AND tg.genre_id IN"
        " (SELECT descendant_id FROM genre_closure WHERE ancestor_id IN ({}))"
    )

    def marks(ids: Sequence[int]) -> str:
        return ",".join("?" * len(ids))

    if include:
        where.append(f"t.id IN ({below.format(marks(include))})")
        args += list(include)
    if only:
        where.append(
            f"EXISTS (SELECT 1 FROM track_genres tg WHERE tg.track_id = t.id AND tg.{flag} = 1"
            f" AND tg.genre_id IN ({','.join('?' * len(only))}))"
        )
        args += list(only)
    if exclude:
        where.append(f"t.id NOT IN ({below.format(marks(exclude))})")
        args += list(exclude)
    if none:
        where.append(
            f"NOT EXISTS (SELECT 1 FROM track_genres tg WHERE tg.track_id = t.id AND tg.{flag} = 1)"
        )
    return where, args


def top_level_counts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Top-level genres with tracks in or below (each track once), for the Overview."""
    rows = conn.execute(
        """SELECT g.id, g.name, COUNT(DISTINCT tg.track_id) AS n FROM genres g
           JOIN genre_closure c ON c.ancestor_id = g.id
           JOIN track_genres tg ON tg.genre_id = c.descendant_id AND tg.shown = 1
           JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
           WHERE NOT EXISTS (SELECT 1 FROM genre_parents p WHERE p.child_id = g.id)
           GROUP BY g.id ORDER BY n DESC, g.name"""
    ).fetchall()
    return [dict(r) for r in rows]


def genre_stats(
    conn: sqlite3.Connection, gid: int, only: bool = False, layer: Layer = "shown"
) -> dict[str, Any]:
    """Charts for the genre page: BPM, keys, years, top artists and labels, energy."""
    _genre(conn, gid)
    where, args = filter_sql([] if only else [gid], [gid] if only else [], [], False, layer)
    base = f"FROM tracks t WHERE t.status = 'present' AND {' AND '.join(where)}"

    def pairs(sql: str, n: int = 0) -> list[dict[str, Any]]:
        rows = conn.execute(sql + (f" LIMIT {n}" if n else ""), args).fetchall()
        return [{"value": r[0], "n": r[1]} for r in rows]

    return {
        "tracks": conn.execute(f"SELECT COUNT(*) {base}", args).fetchone()[0],
        "bpm": pairs(
            f"SELECT CAST(ROUND(t.bpm) AS INTEGER) AS b, COUNT(*) {base} AND t.bpm BETWEEN 60"
            " AND 200 GROUP BY b ORDER BY b"
        ),
        "keys": pairs(
            f"SELECT t.key_camelot, COUNT(*) {base} AND t.key_camelot IS NOT NULL GROUP BY 1"
        ),
        "years": pairs(f"SELECT t.year, COUNT(*) {base} AND t.year > 1900 GROUP BY 1 ORDER BY 1"),
        "artists": pairs(
            f"SELECT t.artist, COUNT(*) AS n {base} AND COALESCE(t.artist, '') != ''"
            " GROUP BY t.artist COLLATE NOCASE ORDER BY n DESC, t.artist",
            8,
        ),
        "labels": pairs(
            f"SELECT t.label, COUNT(*) AS n {base} AND COALESCE(t.label, '') != ''"
            " GROUP BY t.label COLLATE NOCASE ORDER BY n DESC, t.label",
            8,
        ),
        "energy": pairs(
            f"SELECT CAST(ROUND(t.energy) AS INTEGER) AS e, COUNT(*) {base} AND t.energy IS NOT"
            " NULL GROUP BY e ORDER BY e"
        ),
    }


def suggestion_groups(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Genres with open suggestions and their number of tracks, most first."""
    rows = conn.execute(
        """SELECT g.id AS genre_id, g.name, COUNT(DISTINCT tg.track_id) AS tracks
           FROM track_genres tg JOIN genres g ON g.id = tg.genre_id
           JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
           WHERE tg.status = 'review' GROUP BY g.id ORDER BY tracks DESC, g.name"""
    )
    return [dict(r) for r in rows]


def suggestion_items(
    conn: sqlite3.Connection, genre_id: int | None = None, limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    """Genre suggestions waiting for the user, the surest first. `total` counts tracks: all
    of them, or those of one genre (then `ids` names them all, to answer in one go)."""
    # One row per track and genre: MAX() also picks the row the other columns come from.
    rows = conn.execute(
        """SELECT tg.track_id, tg.genre_id, g.name, tg.source, tg.raw_name,
                  MAX(tg.confidence) AS confidence, t.artist, t.title, t.mix, t.bpm,
                  t.genre_names, t.duration_s, t.has_artwork, t.filename
           FROM track_genres tg JOIN genres g ON g.id = tg.genre_id
           JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
           WHERE tg.status = 'review' AND (:genre IS NULL OR tg.genre_id = :genre)
           GROUP BY tg.track_id, tg.genre_id
           ORDER BY g.name, confidence DESC, t.bpm, tg.track_id LIMIT :limit OFFSET :offset""",
        {"genre": genre_id, "limit": limit, "offset": offset},
    ).fetchall()
    out: dict[str, Any] = {"items": [dict(r) for r in rows]}
    if genre_id is None:
        return {**out, "total": suggestion_count(conn)}
    ids = conn.execute(
        """SELECT DISTINCT tg.track_id FROM track_genres tg
           JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
           WHERE tg.status = 'review' AND tg.genre_id = ?""",
        (genre_id,),
    ).fetchall()
    return {**out, "total": len(ids), "ids": [r[0] for r in ids]}


def suggestion_count(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute(
            "SELECT COUNT(DISTINCT tg.track_id) FROM track_genres tg JOIN tracks t ON t.id ="
            " tg.track_id AND t.status = 'present' WHERE tg.status = 'review'"
        ).fetchone()[0]
    )


UNIVERSE_LIMIT = 8000


def universe(
    conn: sqlite3.Connection, limit: int = UNIVERSE_LIMIT, layer: Layer = "shown"
) -> dict[str, Any]:
    """Every track for the genre universe (the map's stars), once per shown genre;
    genre 0 = no genre. Over `limit` rows, an even sample (`sampled` says so).
    Columns: id, genre, energy (0-1), bpm, key, artist, title, mix, duration, artwork,
    whether the genre is the user's own word. `layer` as in `tree_payload`."""
    flag = "public" if layer == "public" else "shown"
    rows = conn.execute(
        f"""SELECT t.id, COALESCE(tg.genre_id, 0) AS g, t.energy, t.bpm, t.key_camelot,
                  t.artist, t.title, t.mix, t.duration_s, t.has_artwork, t.filename,
                  tg.source = 'user' AS own
           FROM tracks t
           LEFT JOIN track_genres tg ON tg.track_id = t.id AND tg.{flag} = 1
           WHERE t.status = 'present'
           ORDER BY g, t.energy, t.id"""
    ).fetchall()
    total = len(rows)
    if total > limit:
        step = total / limit
        rows = [rows[int(i * step)] for i in range(limit)]
    tracks = [
        [r["id"], r["g"],
         None if r["energy"] is None else round(r["energy"], 3),
         None if r["bpm"] is None else round(r["bpm"], 1),
         r["key_camelot"], r["artist"] or "", r["title"] or r["filename"] or "", r["mix"] or "",
         r["duration_s"], bool(r["has_artwork"]), bool(r["own"])]
        for r in rows
    ]  # fmt: skip
    return {"tracks": tracks, "total": total, "sampled": total > limit}
