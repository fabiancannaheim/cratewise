"""The user's base vision of their music (D-132): which few bags would they pack it into?

A first draft is made from three things: the tree as it is, what is commonly known about genres
(core/genre_facts.py), and every name in the files and on Discogs. It starts with the mother genres
(House, Techno, Hip-Hop, Rock ...; D-152). Nothing changes until the user applies it, and then it is
one step that can be taken back. The user's own tree always wins over what is known."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import Any

from cratewise.core import ear, genre_facts, genres
from cratewise.core.genre_steps import step
from cratewise.db import utc_now

FEW = 5  # songs that make a name from outside a genre of its own; fewer count for the wider one
PART = 0.015  # of all songs with a genre: a finer genre smaller than this is no bag in a draft
PART_MOTHER = 0.005  # a mother genre may be smaller: it says more
SAME = 0.85
MOST_BAGS = 16
LEAST_BAGS = 3
EXAMPLES = 6


@lru_cache(maxsize=65536)
def _named(tag: str | None, discogs: str | None) -> list[tuple[str, str]]:
    """(source, name) as the file and Discogs say it. Many songs say the same: read it once."""
    styles = json.loads(discogs or "[]")
    return [(genres.TAG, r) for r in genres.split_values(tag)] + [
        (genres.DISCOGS, r) for r in (styles if len(styles) <= genres.MAX_STYLES else [])
    ]


class _World:
    """The tree with the names it doesn't know yet added, below what they are a kind of. New
    genres have negative numbers."""

    def __init__(self, conn: sqlite3.Connection):
        self.tree = genres.load_tree(conn)
        self.mapper = genres.Mapper(conn, self.tree)
        self.own = set(self.tree.names)
        self.songs = genres._evidence(
            conn, [r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present'")]
        )
        said: dict[tuple[str, str], set[int]] = defaultdict(set)
        for t in self.songs:
            for source, raw in self._names(t):
                said[(source, raw)].add(t["id"])
        # The same genre in all its spellings, from whichever source.
        self.new: dict[str, dict[tuple[str, str], set[int]]] = defaultdict(dict)
        self.no: Counter[str] = Counter()
        for (source, raw), ids in said.items():
            if self.mapper.resolve(source, raw).kind != "unmapped":
                continue
            if genre_facts.no_genre(raw):
                self.no[raw] += len(ids)
            else:
                name = genre_facts.written(raw) or genre_facts.part_of(raw) or raw
                self.new[name][(source, raw)] = ids
        self.small: list[dict[str, Any]] = []
        self.unknown: list[dict[str, Any]] = []
        self.spelled: dict[int, list[tuple[str, str]]] = {}
        self._add()

    def _names(self, t: sqlite3.Row) -> list[tuple[str, str]]:
        return _named(t["genre_tag"], t["discogs"])

    def _add(self) -> None:
        # The wider ones first, so that the finer ones find them.
        waiting = {
            n: len(set().union(*ids.values()))
            for n, ids in self.new.items()
        }  # fmt: skip
        many = [n for n, k in waiting.items() if k >= FEW]
        # "Indie Rock" and "Grunge" bring "Rock" along, even if no song is called just that.
        shelf: dict[str, set[int]] = defaultdict(set)
        for word, spelled in self.new.items():
            for m in genre_facts.mothers(word):
                shelf[m].update(*spelled.values())
        for m, found in shelf.items():
            if len(found) >= FEW and m not in many and genres.normalize(m) not in self.tree.by_norm:
                many.append(m)
                waiting.setdefault(m, 0)

        def deep(name: str) -> int:
            return sum(genre_facts.is_kind_of(name, o) for o in many if o != name)

        for name in sorted(many, key=lambda n: (deep(n), -waiting[n], n)):
            above = genre_facts.above(name, self.tree.by_norm)
            top = genre_facts.wider(name)
            if not above and not top and genre_facts.written(name) is None:
                self.unknown.append(self._word(name, waiting[name], None))
                continue
            if not above and top:  # its wider genre isn't there either: that comes along
                above = [self._genre(top[0], ())]
            gid = self._genre(name, above)
            self.spelled[gid] = list(self.new.get(name, ()))
            for source, raw in self.spelled[gid]:
                self.mapper.cache[(source, genres.normalize(raw))] = genres.Resolved([gid], "name")
        for name, n in sorted(waiting.items(), key=lambda w: (-w[1], w[0])):
            if name in many:
                continue
            above = genre_facts.above(name, self.tree.by_norm)
            if above:
                self.small.append(self._word(name, n, above[0]))
                for source, raw in self.new[name]:
                    self.mapper.cache[(source, genres.normalize(raw))] = genres.Resolved(
                        above[:1], "name"
                    )
            else:
                self.unknown.append(self._word(name, n, None))

    def _word(self, name: str, songs: int, to: int | None) -> dict[str, Any]:
        return {
            "name": name, "songs": songs, "to": to,
            "said": [{"source": s, "raw": r} for s, r in self.new[name]],
        }  # fmt: skip

    def _genre(self, name: str, above: Sequence[int]) -> int:
        t = self.tree
        gid = min(0, *t.names) - 1 if t.names else -1
        t.names[gid] = name
        t.by_norm.setdefault(genres.normalize(name), gid)
        for p in above:
            t.parents[gid].add(p)
            t.children[p].add(gid)
        t.ancestors[gid] = {gid}.union(*(t.ancestors.get(p, {p}) for p in above))
        return gid


def _levels(
    tree: genres.Tree, below: Mapping[int, set[int]], total: int, mothers: set[int]
) -> tuple[list[list[int]], int]:
    """Which genres could be the bags, from few to many, and with which to start: the mother
    genres. With fewer bags the biggest of them stay and the smallest go, into what is left of
    their world ("Other Electronic"); the worlds themselves would say nothing (D-159). With more,
    the biggest genre in the fullest bag gets a bag of its own, again and again. What is left stays
    in the wider one ("the rest of House")."""
    least = max(FEW, PART * total)
    small = max(FEW, PART_MOTHER * total)
    bags = {g for g in tree.names if not tree.parents.get(g) and len(below.get(g, ())) >= small}
    worlds = set(bags)

    def rest(g: int) -> set[int]:
        return below[g].difference(*(below[b] for b in bags if b != g and tree.is_ancestor(g, b)))

    def next_(g: int) -> int | None:
        # A genre that is nearly all of its bag would be the same bag again.
        kids = {
            c: len(below[c]) for c in tree.children.get(g, ())
            if c not in bags and least <= len(below.get(c, ())) < SAME * len(below[g])
        }  # fmt: skip
        return max(kids, key=lambda c: (kids[c], -c), default=None)

    bags |= {g for g in mothers if len(below.get(g, ())) >= small}
    for g in sorted(bags, key=lambda b: -len(tree.ancestors.get(b, ()))):  # the finer ones first
        if len(rest(g)) < small and any(b != g and tree.is_ancestor(g, b) for b in bags):
            bags.discard(g)
    out = [sorted(bags)]
    kept = set(bags)
    while len(bags) > LEAST_BAGS:
        # Not what is left of a world: it takes in the others.
        single = [g for g in bags if not any(b != g and tree.is_ancestor(g, b) for b in bags)]
        gone = min(single, key=lambda g: (len(below[g]), -g))
        bags.discard(gone)
        for w in worlds - bags - {gone}:  # so that its songs still have a place
            beside = any(tree.is_ancestor(w, b) for b in bags)
            if beside and tree.is_ancestor(w, gone) and len(rest(w)) >= small:
                bags.add(w)
        if len(bags) < len(out[0]):
            out.insert(0, sorted(bags))
    bags = kept
    start = len(out) - 1

    while len(bags) < MOST_BAGS:
        for g in sorted(bags, key=lambda b: (-len(rest(b)), b)):
            if (kid := next_(g)) is not None:
                bags.add(kid)
                if len(rest(g)) < least:
                    bags.discard(g)
                out.append(sorted(bags))
                break
        else:
            break
    return out, start


def _wider(w: _World, name: str) -> list[int]:
    gid = w.tree.by_norm.get(genres.normalize(name))
    if gid is not None and w.tree.parents.get(gid):
        return sorted(w.tree.parents[gid])
    return genre_facts.above(name, w.tree.by_norm)


def _mother(name: str) -> str | None:
    usual = genre_facts.written(name)
    return usual if usual in genre_facts.MOTHERS else None


def _doubtful(w: _World) -> list[dict[str, Any]]:
    """Words with two meanings that occur in the user's songs."""
    out = []
    wanted = {genres.normalize(word) for word in genre_facts.MEANINGS}
    spelled: dict[tuple[str, str], set[int]] = defaultdict(set)
    for t in w.songs:
        for name in w._names(t):
            spelled[name].add(t["id"])
    named: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for name in spelled:
        if (norm := genres.normalize(name[1])) in wanted:
            named[norm].append(name)
    for word, choices in genre_facts.MEANINGS.items():
        said = named[genres.normalize(word)]
        ids: set[int] = set().union(*(spelled[name] for name in said))
        if len(ids) < FEW:
            continue
        now = sorted({g for s, r in said for g in w.mapper.resolve(s, r).genres})
        out.append({
            "word": word, "songs": len(ids), "examples": sorted(ids)[:EXAMPLES], "now": now,
            "said": [{"source": s, "raw": r} for s, r in said],
            "choices": [
                {"name": n, "what": what, "key": w.tree.by_norm.get(genres.normalize(n)),
                 "in": _wider(w, n)}
                for n, what in choices
            ],
        })  # fmt: skip
    return sorted(out, key=lambda q: -int(q["songs"]))


def draft(conn: sqlite3.Connection) -> dict[str, Any]:
    """What to start from. Genres have their number, new ones a negative one."""
    w = _World(conn)
    tree = w.tree
    mine: dict[int, set[int]] = defaultdict(set)
    for tid, gid in conn.execute(
        "SELECT track_id, genre_id FROM track_genres WHERE source = 'user' AND status = 'accepted'"
    ):
        mine[tid].add(gid)
    direct: dict[int, set[int]] = defaultdict(set)
    sources: dict[int, Counter[str]] = defaultdict(Counter)
    sure: dict[int, list[int]] = defaultdict(list)  # songs both sources agree on
    for t in w.songs:
        found = genres._found(
            tree, w.mapper, t["genre_tag"], json.loads(t["discogs"] or "[]"), set()
        )
        for g in genres._finest(tree, mine.get(t["id"]) or found):
            direct[g].add(t["id"])
            if g in found:
                sources[g][found[g][0]] += 1
        said = {g for s, r in w._names(t) for g in w.mapper.resolve(s, r).genres}
        if len(said) == 1:
            sure[min(said)].append(t["id"])
    below: dict[int, set[int]] = defaultdict(set)
    for g, ids in direct.items():
        for a in tree.ancestors.get(g, {g}):
            below[a] |= ids
    placed = set().union(*direct.values()) if direct else set()
    bags = {r[0] for r in conn.execute("SELECT id FROM genres WHERE bag = 1")}
    shown = {g for g in tree.names if below.get(g)} | bags
    mothers = {g: m for g, n in tree.names.items() if (m := _mother(n))}
    levels, usual = _levels(tree, below, len(placed), set(mothers))
    created = dict(conn.execute("SELECT id, created_by FROM genres").fetchall())
    nodes = []
    for g in sorted(shown, key=lambda g: (-len(below.get(g, ())), tree.names[g])):
        few = list(dict.fromkeys([*sure.get(g, []), *sorted(direct.get(g) or below[g])]))
        nodes.append({
            "key": g, "name": tree.names[g], "new": g < 0, "songs": len(below.get(g, ())),
            "direct": sorted(direct.get(g, ())), "sources": dict(sources.get(g, {})),
            "examples": few[:EXAMPLES],
            "parents": sorted(tree.parents.get(g, ()), key=lambda p: tree.names[p]),
            "usual": list(genre_facts.wider(tree.names[g])),  # what most people would say
            "own": created.get(g) == genres.USER,
            "mother": g in mothers, "what": genre_facts.MOTHERS.get(mothers.get(g, "")),
        })  # fmt: skip
    doubtful = _doubtful(w)
    ids = {i for x in (*nodes, *doubtful) for i in x["examples"]}
    about = {d["id"]: d for d in ear._described(conn, sorted(ids))}
    for x in (*nodes, *doubtful):
        x["examples"] = [about[i] for i in x["examples"] if i in about]
    there = {genres.normalize(tree.names[g]) for g in shown}
    return {
        "nodes": nodes, "levels": levels, "level": usual,
        "bags": sorted(bags), "total": len(w.songs), "without": len(w.songs) - len(placed),
        "small": w.small, "unknown": w.unknown,
        "left_out": [{"name": n, "songs": k} for n, k in w.no.most_common()],
        "questions": doubtful,
        "names": [
            {"name": n, "what": genre_facts.MOTHERS.get(n),
             "in": [p for p in _wider(w, n) if p in shown]}
            for n in sorted(
                {n for n in (*genre_facts.names(), *(tree.names[g] for g in w.own))
                 if genres.normalize(n) not in there},
                key=str.casefold,
            )
        ],
    }  # fmt: skip


# ------------------------------------------------------------------------ applying


def apply(conn: sqlite3.Connection, plan: Mapping[str, Any]) -> dict[str, Any]:
    """Make the plan the tree. One step in the history, whatever it holds.

    genres: key, name, parents (keys), bag; a negative key is new, unless there is a genre of that
    name already. words: source, raw, to (a key, or None: not a genre). same: key -> key."""
    now = utc_now()
    count = sum(bool(g["bag"]) for g in plan["genres"])
    with step(conn, f"Packed the music into {count} {'bag' if count == 1 else 'bags'}"):
        tree = genres.load_tree(conn)
        ids: dict[int, int] = {}
        for g in plan["genres"]:
            text = genres._clean_name(g["name"])
            norm = genres.normalize(text)
            if (key := g["key"]) > 0:
                if key not in tree.names:
                    raise LookupError("Your genres changed meanwhile. Start again.")
                ids[key] = key
                if norm != genres.normalize(tree.names[key]) or text != tree.names[key]:
                    genres.update(conn, key, name=text)
                continue
            there = genres.load_tree(conn).by_norm.get(norm)
            if there is None:
                cur = conn.execute(
                    "INSERT INTO genres (name, name_norm, created_at) VALUES (?, ?, ?)",
                    (text, norm, now),
                )
                there = int(cur.lastrowid or 0)
                genres.rebuild_closure(conn)
            ids[key] = there
        if len(set(ids.values())) != len(ids):
            raise genres.GenreError("Two genres have the same name.")

        def of(key: int) -> int:
            if key not in ids and key in tree.names:
                return key  # not in the plan because no song is in it
            if key not in ids:
                raise genres.GenreError("The plan names a genre it doesn't hold.")
            return ids[key]

        # All old parents first: moved both ways, a genre could stand in a circle on the way.
        conn.executemany(
            "DELETE FROM genre_parents WHERE child_id = ?", [(i,) for i in ids.values()]
        )
        genres.rebuild_closure(conn)
        for g in plan["genres"]:
            for p in g["parents"]:
                genres._add_parent(conn, of(g["key"]), of(p))
                genres.rebuild_closure(conn)
        conn.execute("UPDATE genres SET bag = 0 WHERE bag = 1")
        conn.executemany(
            "UPDATE genres SET bag = 1 WHERE id = ?",
            [(of(g["key"]),) for g in plan["genres"] if g["bag"]],
        )
        for m in plan["words"]:
            norm = genres.normalize(m["raw"])
            conn.execute(
                "DELETE FROM genre_map WHERE source = ? AND raw_norm = ?", (m["source"], norm)
            )
            target = None if m["to"] is None else of(m["to"])
            conn.execute(
                "INSERT INTO genre_map (source, raw_norm, raw_example, target_kind, target_id,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (m["source"], norm, m["raw"], "ignore" if target is None else "genre", target, now),
            )
        for a, b in plan["same"]:
            genres.merge(conn, of(a), of(b))
        genres.recompute(conn)
    return {"bags": count, "genres": len(ids) - len(plan["same"])}


def status(conn: sqlite3.Connection) -> dict[str, Any]:
    """How far the way through the genres is, for the start of the genre page."""
    songs, none, own = conn.execute(
        "SELECT count(*), sum(genre_names IS NULL), sum(genre_own = 1) FROM tracks"
        " WHERE status = 'present'"
    ).fetchone()
    # A top-level genre with others below it, like "Electronic", says next to nothing by itself.
    wide = conn.execute(
        "SELECT x.genre_id AS id, count(DISTINCT x.track_id) AS songs FROM track_genres x"
        " JOIN tracks t ON t.id = x.track_id AND t.status = 'present' WHERE x.shown = 1"
        " AND x.genre_id NOT IN (SELECT child_id FROM genre_parents)"
        " AND x.genre_id IN (SELECT parent_id FROM genre_parents)"
        " GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1"
    ).fetchone()
    return {
        "songs": songs, "none": none or 0, "own": own or 0,
        "vague": dict(wide) if wide else None,
        "bags": conn.execute("SELECT count(*) FROM genres WHERE bag = 1").fetchone()[0],
        "listened": conn.execute(
            "SELECT count(*) FROM tracks WHERE status = 'present' AND bpm IS NOT NULL"
        ).fetchone()[0],
        "discogs": conn.execute(
            "SELECT 1 FROM settings WHERE key = 'discogs_dump'").fetchone() is not None,
    }  # fmt: skip
