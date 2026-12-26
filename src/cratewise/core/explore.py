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

from cratewise.core.tracks import TrackQuery, build_where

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
    return out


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
          AND (tg.source = 'model' AND tg.status = 'review' OR tg.shown = 1 AND NOT EXISTS (
            SELECT 1 FROM track_genres m WHERE m.track_id = t.id AND m.source = 'model'
              AND m.status = 'review'))
          AND EXISTS (SELECT 1 FROM genre_parents p WHERE p.child_id = g.id)
        GROUP BY g.id ORDER BY COUNT(DISTINCT t.id) DESC, g.id LIMIT ?
        """,
        (count,),
    ).fetchall()
    return sorted(r[0] for r in rows)


def song_map(conn: sqlite3.Connection, query: TrackQuery, limit: int = MAP_LIMIT) -> dict[str, Any]:
    """Tracks as dots for the song map, by tempo and energy or by sound; an even sample when
    there are too many. Tempo, energy and sound area filters are left out: they are the map's
    own axes, and the map shows them as a selection."""
    own = {**_CHARTS["bpm"][1], **_CHARTS["energy"][1], "sound_box": None}
    where, args = build_where(replace(query, **own))
    known = "t.bpm IS NOT NULL AND t.energy IS NOT NULL"
    where = f"{where} AND {known}" if where else f" WHERE {known}"
    ids = [r[0] for r in conn.execute(f"SELECT t.id FROM tracks AS t{where} ORDER BY t.id", args)]
    total = len(ids)
    if total > limit:
        ids = [ids[int(i * total / limit)] for i in range(limit)]
    rows = conn.execute(
        "SELECT id, bpm, energy, key_camelot, artist, title, mix, duration_s, has_artwork,"
        f" filename, genre_names, sound_x, sound_y,"
        " (SELECT g.name FROM track_genres tg JOIN genres g ON g.id = tg.genre_id"
        "  WHERE tg.track_id = tracks.id AND tg.source = 'model' AND tg.status = 'review'"
        "  LIMIT 1) AS sounds_like FROM tracks"
        f" WHERE id IN ({', '.join('?' * len(ids))}) ORDER BY id",
        ids,
    )
    dots = [
        {
            "id": r["id"],
            "bpm": round(r["bpm"], 1),
            "energy": round(r["energy"], 3),
            "key_camelot": r["key_camelot"],
            "artist": r["artist"],
            "title": r["title"] or r["filename"],
            "mix": r["mix"],
            "duration_s": r["duration_s"],
            "has_artwork": r["has_artwork"],
            "genre": (r["genre_names"] or "").split(", ")[0] or None,
            # A finer genre the sound models heard, not confirmed by the user.
            "sounds_like": r["sounds_like"],
            "x": r["sound_x"],
            "y": r["sound_y"],
        }
        for r in rows
    ]
    return {"dots": dots, "total": total, "sampled": total > limit, "kinds": _kinds(conn)}
