"""Numbers behind the Library's charts: how the tracks matching the current filters spread
over tempo, key, genre, year, energy, format and quality. Read-only.

Each chart ignores its own filter ("cross-filtering"): with 122-126 BPM selected, the tempo
chart still shows every tempo, while all other charts count only those tracks. That way a
chart is also a control: the user sees what else could be picked.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import replace
from typing import Any

from cratewise.core.tracks import QueryError, TrackQuery, build_where

# The song map draws one dot per track; more dots than this add no information.
MAP_LIMIT = 6000

# chart -> (SQL value, the query fields that chart itself controls)
_CHARTS: dict[str, tuple[str, dict[str, Any]]] = {
    "bpm": ("CAST(ROUND(t.bpm) AS INTEGER)", {"bpm_min": None, "bpm_max": None}),
    "key": ("t.key_camelot", {"keys": [], "compatible_with": []}),
    "year": ("CASE WHEN t.year > 1900 THEN t.year END", {"year_min": None, "year_max": None}),
    # Ten steps, 0-9; a full 1.0 belongs to the last one.
    "energy": (
        "MIN(9, CAST(t.energy * 10 AS INTEGER))",
        {"energy_min": None, "energy_max": None},
    ),
    "format": ("lower(t.ext)", {"formats": [], "lossless": None}),
    "quality": ("t.quality_verdict", {"verdicts": []}),
}
_GENRE_FIELDS: dict[str, Any] = {
    "genres": [], "genres_only": [], "genres_not": [], "genre_none": False,
}  # fmt: skip


def facets(conn: sqlite3.Connection, query: TrackQuery) -> dict[str, Any]:
    """Counts per value for every chart, plus the number of matching tracks."""
    # Charts whose own filter isn't set all look at the same tracks: read those once.
    groups: dict[tuple[str, tuple[Any, ...]], list[str]] = {}
    base = build_where(query)
    groups[base[0], tuple(base[1])] = []
    for name, (_, own) in _CHARTS.items():
        where, args = build_where(replace(query, **own))
        groups.setdefault((where, tuple(args)), []).append(name)

    out: dict[str, Any] = {}
    for (where, params), names in groups.items():
        columns = ", ".join([_CHARTS[n][0] for n in names] or ["1"])
        cur = conn.execute(f"SELECT {columns} FROM tracks AS t{where}", params)
        cur.row_factory = None  # plain tuples: many rows, no names needed
        rows = cur.fetchall()
        if (where, params) == (base[0], tuple(base[1])):
            out["total"] = len(rows)
        for name, values in zip(names, zip(*rows, strict=True), strict=False):
            seen = Counter(values)
            seen.pop(None, None)
            out[name] = [{"value": v, "n": seen[v]} for v in sorted(seen)]
        for name in names:
            out.setdefault(name, [])
    out["genre"] = _genre_counts(conn, replace(query, **_GENRE_FIELDS))
    out["feel"] = _label_counts(conn, query)
    return out


def _label_counts(conn: sqlite3.Connection, query: TrackQuery) -> list[dict[str, Any]]:
    """Tracks per label. Each list ignores its own chosen labels and keeps the others'."""
    set_of = dict(conn.execute("SELECT id, set_id FROM labels").fetchall())
    out = []
    sets = {set_of[x] for x in query.feel if x in set_of}
    if rest := sorted(set(set_of.values()) - sets):  # the lists nothing is chosen from
        out += _in_lists(conn, query, rest)
    for set_id in sorted(sets):
        others = [x for x in query.feel if set_of.get(x) != set_id]
        out += _in_lists(conn, replace(query, feel=others), [set_id])
    return out


def _in_lists(
    conn: sqlite3.Connection, query: TrackQuery, set_ids: list[int]
) -> list[dict[str, Any]]:
    where, args = build_where(query)
    rows = conn.execute(
        "SELECT tl.label_id, COUNT(*) FROM track_labels tl WHERE tl.shown = 1 AND tl.label_id IN"
        f" (SELECT id FROM labels WHERE set_id IN ({', '.join('?' * len(set_ids))}))"
        # "+": go through each label once, not through all tracks for every label (10x slower).
        f" AND +tl.track_id IN (SELECT t.id FROM tracks AS t{where}) GROUP BY tl.label_id",
        [*set_ids, *args],
    )
    return [{"value": r[0], "n": r[1]} for r in rows]


def _genre_counts(conn: sqlite3.Connection, query: TrackQuery) -> list[dict[str, Any]]:
    """Tracks in or below each genre. A track in House > Deep House counts once for each.

    `tracks.genre_names` lists a track's genres, so tracks with the same text have the same
    genres: there are only a few such sets, and one track of each tells which genres they are.
    """
    where, args = build_where(query)
    sets = conn.execute(
        f"SELECT MIN(t.id), COUNT(*) FROM tracks AS t{where} GROUP BY t.genre_names", args
    ).fetchall()
    counts: Counter[int] = Counter()
    for example, n in sets:
        for (genre,) in conn.execute(
            "SELECT DISTINCT c.ancestor_id FROM track_genres tg JOIN genre_closure c"
            " ON c.descendant_id = tg.genre_id WHERE tg.track_id = ? AND tg.shown = 1",
            (example,),
        ):
            counts[genre] += n
    return [{"value": g, "n": n} for g, n in sorted(counts.items())]


def _kinds(conn: sqlite3.Connection, count: int = 8) -> list[str]:
    """The genres that get a colour of their own on the sound map: the most common ones in
    the whole library, whatever is filtered, so a filter never repaints a dot. Top-level
    genres ("Electronic") say too little and stay neutral."""
    rows = conn.execute(
        """
        SELECT g.name FROM track_genres tg JOIN genres g ON g.id = tg.genre_id
        JOIN tracks t ON t.id = tg.track_id
        WHERE t.status = 'present' AND t.sound_x IS NOT NULL
          AND (tg.source IN ('model', 'library') AND tg.status = 'review'
            OR tg.shown = 1 AND NOT EXISTS (
            SELECT 1 FROM track_genres m WHERE m.track_id = t.id
              AND m.source IN ('model', 'library')
              AND m.status = 'review'))
          AND EXISTS (SELECT 1 FROM genre_parents p WHERE p.child_id = g.id)
        GROUP BY g.id ORDER BY COUNT(DISTINCT t.id) DESC, g.id LIMIT ?
        """,
        (count,),
    ).fetchall()
    return sorted(r[0] for r in rows)


def song_map(
    conn: sqlite3.Connection,
    query: TrackQuery,
    x: str = "bpm",
    y: str = "energy",
    z: str = "",
    c: str = "",
    limit: int = MAP_LIMIT,
) -> dict[str, Any]:
    """Tracks as dots in a space of two or three dimensions; an even sample when there are too
    many. `at` is the place, 0-1 in each direction (the third is None where it isn't known),
    `c` one more dimension for the colour. What the filters say about the directions is left
    out: the picture shows it as a selection."""
    from cratewise.core import dimensions

    keys = [x, y, *([z] if z else [])]
    if len(set(keys)) < len(keys):
        raise QueryError("Every direction has to be different.")
    places = [dimensions.get(k) for k in keys]
    axes = [dimensions.axis(conn, d) for d in places]
    tone = dimensions.get(c) if c else None
    tones = dimensions.axis(conn, tone) if tone else None
    where, args = build_where(dimensions.without(query, *keys))
    known = f"{places[0].sql} IS NOT NULL AND {places[1].sql} IS NOT NULL"
    where = f"{where} AND {known}" if where else f" WHERE {known}"
    source = f"FROM tracks t LEFT JOIN track_traits x ON x.track_id = t.id{where}"
    ids = [r[0] for r in conn.execute(f"SELECT t.id {source} ORDER BY t.id", args)]
    total = len(ids)
    if total > limit:
        ids = [ids[int(i * total / limit)] for i in range(limit)]
    values = "".join(f", {d.sql} AS v{i}" for i, d in enumerate(places))
    rows = conn.execute(
        "SELECT t.id, t.bpm, t.energy, t.key_camelot, t.artist, t.title, t.mix, t.duration_s,"
        f" t.has_artwork, t.filename, t.genre_names{values}, {tone.sql if tone else 'NULL'} AS vc,"
        " (SELECT g.name FROM track_genres tg JOIN genres g ON g.id = tg.genre_id"
        "  WHERE tg.track_id = t.id AND tg.source IN ('model', 'library')"
        "  AND tg.status = 'review'"
        "  LIMIT 1) AS sounds_like FROM tracks t"
        " LEFT JOIN track_traits x ON x.track_id = t.id"
        f" WHERE t.id IN ({', '.join('?' * len(ids))}) ORDER BY t.id",
        ids,
    )
    dots = [
        {
            "id": r["id"],
            "bpm": None if r["bpm"] is None else round(r["bpm"], 1),
            "energy": None if r["energy"] is None else round(r["energy"], 3),
            "key_camelot": r["key_camelot"],
            "artist": r["artist"],
            "title": r["title"] or r["filename"],
            "mix": r["mix"],
            "duration_s": r["duration_s"],
            "has_artwork": r["has_artwork"],
            "genre": (r["genre_names"] or "").split(", ")[0] or None,
            # A finer genre the sound models heard, not confirmed by the user.
            "sounds_like": r["sounds_like"],
            "at": [
                None if r[f"v{i}"] is None else round(a.at(r[f"v{i}"]), 4)
                for i, a in enumerate(axes)
            ],
            "tone": None if r["vc"] is None or not tones else round(tones.at(r["vc"]), 3),
        }
        for r in rows
    ]
    return {
        "dots": dots, "total": total, "sampled": total > limit, "kinds": _kinds(conn),
        "axes": [a.dict() for a in axes],
    }  # fmt: skip
