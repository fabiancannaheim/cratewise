"""Querying the track list: search, filters, sorting, paging (the Library view), plus
the full detail of one track. Read-only."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from cratewise.core.genres import filter_sql as genre_filter_sql
from cratewise.core.keys import compatible
from cratewise.core.labels import filter_sql as label_filter_sql

# Columns shown in the Library table (the fingerprint blob and internal keys stay out).
LIST_COLUMNS = (
    "id", "root_id", "path", "rel_path", "filename", "ext", "size_bytes", "status",
    "first_seen_at", "mtime_ns", "codec", "is_lossless", "bitrate_kbps", "bitrate_mode",
    "sample_rate", "bit_depth", "duration_s", "artist", "title", "mix", "album",
    "label", "year", "genre_tag", "genre_names", "genre_own", "genre_public",
    "tag_bpm", "tag_key", "has_artwork", "bpm",
    "key_camelot", "energy", "lufs", "quality_verdict", "cutoff_hz",
    "intro_bars", "bass_in_bars", "breaks", "outro_bars", "kick_hz", "kick_ms", "tuning",
)  # fmt: skip

# User-facing sort name -> SQL expression. Text sorts ignore case.
SORTS: dict[str, str] = {
    "artist": "t.artist COLLATE NOCASE",
    "title": "t.title COLLATE NOCASE",
    "mix": "t.mix COLLATE NOCASE",
    "album": "t.album COLLATE NOCASE",
    "label": "t.label COLLATE NOCASE",
    "genre": "t.genre_names COLLATE NOCASE",
    "genre_tag": "t.genre_tag COLLATE NOCASE",
    "genre_public": "t.genre_public COLLATE NOCASE",
    "filename": "t.filename COLLATE NOCASE",
    "path": "t.path COLLATE NOCASE",
    "bpm": "t.bpm",
    "key": "CAST(t.key_camelot AS INTEGER) * 2 + (substr(t.key_camelot, -1) = 'B')",
    "energy": "t.energy",
    "lufs": "t.lufs",
    "duration": "t.duration_s",
    "format": "t.ext",
    "bitrate": "t.bitrate_kbps",
    "size": "t.size_bytes",
    "quality": "t.quality_verdict",
    "cutoff": "t.cutoff_hz",
    "year": "t.year",
    "arousal": "t.arousal",
    "valence": "t.valence",
    "voice": "t.voice",
    "added": "t.mtime_ns",  # file date on disk (see stats.year_added)
    "cues": "nullif((SELECT count(*) FROM cues c WHERE c.track_id = t.id), 0)",
    "intro": "t.intro_bars",
    "bass_in": "t.bass_in_bars",
    "breaks": "t.breaks",
    "outro": "t.outro_bars",
    "id": "t.id",
}

# What a song can be measured by (core/dimensions.py), as SQL for `tracks t` joined with
# `track_traits x`; everything without a "t." is a column of that table.
DIMENSION_SQL: dict[str, str] = {
    "bpm": "t.bpm",
    "energy": "t.energy",
    "year": "t.year",
    "length": "(t.duration_s / 60.0)",
    "breaks": "t.breaks",
    "intro": "t.intro_bars",
    "kick": "t.kick_hz",
    "kick_length": "t.kick_ms",
    "tuning": "t.tuning",
    "outro": "t.outro_bars",
    "sound_x": "t.sound_x",
    "sound_y": "t.sound_y",
    **{
        k: f"x.{k}"
        for k in (
            "danceability", "valence", "arousal", "party", "happy", "sad", "relaxed",
            "aggressive", "dark", "dreamy", "emotional", "groovy", "voice", "acoustic",
            "loudness", "bass", "contrast", "busy", "bright",
            "swing", "straight", "clap", "off_beat_hats", "sixteenths", "triplets",
            "density", "pumping", "sub", "bass_fill", "bass_notes", "off_beat_bass",
            "melodic", "fast_notes", "acid", "harmony", "major", "tension",
            "warmth", "presence", "air", "noise", "punch", "width", "change",
            "filter", "drop_jump", "without_bass", "peak_at",
            "syncope", "loop", "gate", "kick_weight", "height", "pitched", "riser",
            "break_level", "loudness_range",
        )
    },
}  # fmt: skip
_EAR_RE = re.compile(r"^(?:peak_time|ear_([a-z]+[0-9]*))\Z")


def dimension_sql(key: str) -> str | None:
    """Also for what was learned from the user's ear (core/ear.py): "ear_dark", "peak_time"."""
    if own := _EAR_RE.match(key):  # nothing but letters and digits gets into the SQL
        return (
            "(SELECT e.place FROM track_ears e"
            f" WHERE e.scale = '{own[1] or 'peak'}' AND e.track_id = t.id)"
        )
    return DIMENSION_SQL.get(key)


ALL_KEYS = tuple(f"{n}{letter}" for n in range(1, 13) for letter in "AB")
_CAMELOT_RE = re.compile(r"^(1[0-2]|[1-9])[AB]$")
_WORD_RE = re.compile(r"\w+", re.UNICODE)


class QueryError(ValueError):
    """A filter value that makes no sense (unknown sort column, bad key code …)."""

    user_facing = True


@dataclass
class TrackQuery:
    q: str = ""
    bpm_min: float | None = None
    bpm_max: float | None = None
    energy_min: float | None = None  # 0-1, as stored
    energy_max: float | None = None
    keys: list[str] = field(default_factory=list)
    # Camelot codes; adds each one's compatible keys: same, ±1, relative major/minor.
    compatible_with: list[str] = field(default_factory=list)
    formats: list[str] = field(default_factory=list)  # file extensions without dot
    lossless: bool | None = None
    verdicts: list[str] = field(default_factory=list)
    has_issues: bool | None = None
    in_duplicates: bool | None = None
    not_analyzed: bool | None = None
    has_cues: bool | None = None
    # How a song is built (S1), in bars. Songs without known parts never match.
    intro_min: int | None = None
    bass_in_min: int | None = None
    outro_min: int | None = None
    breaks_min: int | None = None
    breaks_max: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    label: str | None = None
    genre_tag: str | None = None  # the raw tag text (before M15 this was `genre`)
    # Own genres: in or below any of these / exactly these / not in or below.
    genres: list[int] = field(default_factory=list)
    genres_only: list[int] = field(default_factory=list)
    genres_not: list[int] = field(default_factory=list)
    genre_none: bool = False
    feel: list[int] = field(default_factory=list)  # labels: mood, time of day, set role, tags
    feel_all: bool = False  # own tags: all of the chosen ones, not any
    root_id: int | None = None
    ids: list[int] = field(default_factory=list)  # only these tracks (e.g. a selection)
    like: list[int] | None = None  # tracks that sound like one, closest first
    sound_box: tuple[float, float, float, float] | None = None  # part of the sound map
    # Dimensions: from, and up to but not including (core/dimensions.py).
    dims: list[tuple[str, float | None, float | None]] = field(default_factory=list)
    statuses: list[str] = field(default_factory=lambda: ["present"])
    sort: str = "artist"  # a name from SORTS, or "dim_dark" for what songs are measured by
    show: list[str] = field(default_factory=list)  # measured values to send along with the rows
    desc: bool = False
    limit: int = 100
    offset: int = 0


def fts_expression(text: str) -> str | None:
    """User search text -> FTS5 query: every word must match as a word prefix.

    Words are quoted, so characters like `-`, `"` or `AND` can't break the query.
    """
    words = _WORD_RE.findall(text)
    if not words:
        return None
    return " ".join(f'"{w}"*' for w in words)


def _check_key(code: str) -> str:
    c = code.strip().upper()
    if not _CAMELOT_RE.match(c):
        raise QueryError(f"'{code}' is not a Camelot key like 8A or 11B.")
    return c


def build_where(query: TrackQuery) -> tuple[str, list[Any]]:
    """WHERE clause (for `tracks AS t`) and its parameters."""
    where: list[str] = []
    args: list[Any] = []

    def in_list(column: str, values: list[Any]) -> None:
        where.append(f"{column} IN ({', '.join('?' * len(values))})")
        args.extend(values)

    if query.statuses:
        in_list("t.status", query.statuses)
    if query.q and (expr := fts_expression(query.q)):
        where.append("t.id IN (SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH ?)")
        args.append(expr)
    if query.bpm_min is not None:
        where.append("t.bpm >= ?")
        args.append(query.bpm_min)
    if query.bpm_max is not None:
        where.append("t.bpm <= ?")
        args.append(query.bpm_max)
    if query.energy_min is not None:
        where.append("t.energy >= ?")
        args.append(query.energy_min)
    if query.energy_max is not None:
        where.append("t.energy <= ?")
        args.append(query.energy_max)
    keys = {_check_key(k) for k in query.keys}
    for base in map(_check_key, query.compatible_with):
        keys |= {k for k in ALL_KEYS if compatible(base, k)}
    if keys:
        in_list("t.key_camelot", sorted(keys))
    if query.formats:
        in_list("lower(t.ext)", [f.lower().lstrip(".") for f in query.formats])
    if query.lossless is not None:
        where.append("t.is_lossless = ?")
        args.append(int(query.lossless))
    if query.verdicts:
        in_list("t.quality_verdict", query.verdicts)
    if query.has_issues is not None:
        where.append(
            ("" if query.has_issues else "NOT ")
            + "EXISTS (SELECT 1 FROM issues i WHERE i.track_id = t.id AND i.status = 'open')"
        )
    if query.in_duplicates is not None:
        where.append(
            ("" if query.in_duplicates else "NOT ")
            + "EXISTS (SELECT 1 FROM duplicate_members m JOIN duplicate_groups g"
            " ON g.id = m.group_id WHERE m.track_id = t.id AND g.status = 'open')"
        )
    if query.not_analyzed is not None:
        where.append(
            ("NOT " if query.not_analyzed else "")
            + "EXISTS (SELECT 1 FROM analysis_runs r WHERE r.track_id = t.id"
            " AND r.analyzer = 'tempo_key' AND r.status = 'ok')"
        )
    if query.has_cues is not None:
        where.append(
            ("" if query.has_cues else "NOT ")
            + "EXISTS (SELECT 1 FROM cues c WHERE c.track_id = t.id)"
        )
    for sql, value in (
        ("t.intro_bars >= ?", query.intro_min),
        ("t.bass_in_bars >= ?", query.bass_in_min),
        ("t.outro_bars >= ?", query.outro_min),
        ("t.breaks >= ?", query.breaks_min),
        ("t.breaks <= ?", query.breaks_max),
    ):
        if value is not None:
            where.append(sql)
            args.append(value)
    if query.year_min is not None:
        where.append("t.year >= ?")
        args.append(query.year_min)
    if query.year_max is not None:
        where.append("t.year <= ?")
        args.append(query.year_max)
    if query.label:
        where.append("t.label = ? COLLATE NOCASE")
        args.append(query.label)
    if query.genre_tag:
        where.append("t.genre_tag = ? COLLATE NOCASE")
        args.append(query.genre_tag)
    g_where, g_args = genre_filter_sql(
        query.genres, query.genres_only, query.genres_not, query.genre_none
    )
    where += g_where
    args += g_args
    l_where, l_args = label_filter_sql(query.feel, query.feel_all)
    where += l_where
    args += l_args
    if query.ids:
        in_list("t.id", query.ids)
    if query.like is not None:
        in_list("t.id", query.like or [-1])
    if query.sound_box is not None:
        where.append("t.sound_x BETWEEN ? AND ? AND t.sound_y BETWEEN ? AND ?")
        x0, y0, x1, y1 = query.sound_box
        args += [x0, x1, y0, y1]
    for key, lo, hi in query.dims:
        sql = _measure(key, inside=True)
        # Half a thousandth of tolerance: 0.1 * 3 isn't quite 0.3.
        ends = [(f"{sql} >= ?", lo), (f"{sql} < ?", hi)]
        tests = [f"{sql} IS NOT NULL", *(test for test, v in ends if v is not None)]
        args += [v - 1e-6 for _, v in ends if v is not None]
        test = " AND ".join(tests)
        where.append(
            f"t.id IN (SELECT x.track_id FROM track_traits x WHERE {test})"
            if sql.startswith("x.")
            else f"({test})"
        )
    if query.root_id is not None:
        where.append("t.root_id = ?")
        args.append(query.root_id)
    return (" WHERE " + " AND ".join(where)) if where else "", args


def _measure(name: str, inside: bool = False) -> str:
    """`inside`: for a filter, where the sound map's two directions make sense too."""
    sql = dimension_sql(name)
    if sql is None or (name.startswith("sound_") and not inside):
        raise QueryError(f"There is no '{name}' to measure songs by.")
    return sql


def _from(query: TrackQuery) -> str:
    """The table, with the measured values if the list is sorted by one."""
    if query.sort.startswith("dim_") and _measure(query.sort[4:]).startswith("x."):
        return "tracks AS t LEFT JOIN track_traits x ON x.track_id = t.id"
    return "tracks AS t"


def _order(query: TrackQuery) -> str:
    dim = query.sort.startswith("dim_")
    if query.sort not in SORTS and query.sort != "like" and not dim:
        raise QueryError(f"Can't sort by '{query.sort}' (known: {', '.join(SORTS)}).")
    if query.sort == "like":  # the order of `like`
        ranks = " ".join(f"WHEN {int(i)} THEN {n}" for n, i in enumerate(query.like or []))
        expr = f"CASE t.id {ranks} END" if ranks else "t.id"
    else:
        expr = _measure(query.sort[4:]) if dim else SORTS[query.sort]
    direction = "DESC" if query.desc else "ASC"
    # Empty values always go last, whichever direction; id keeps the order stable.
    return f"({expr}) IS NULL, {expr} {direction}, t.id {direction}"


def parts_known(conn: sqlite3.Connection) -> dict[str, int]:
    """In how many songs parts (S1), kick and character were looked for, the way it is done now."""
    from cratewise.core import character, kick, parts  # numpy: not needed to start the program

    songs, done = conn.execute(
        "SELECT count(*), count(r.track_id) FROM tracks t LEFT JOIN analysis_runs r"
        " ON r.track_id = t.id AND r.analyzer = 'parts' AND r.version = ?"
        "   AND EXISTS (SELECT 1 FROM analysis_runs k WHERE k.track_id = t.id"
        "     AND k.analyzer = 'kick' AND k.version = ?)"
        "   AND EXISTS (SELECT 1 FROM analysis_runs c WHERE c.track_id = t.id"
        "     AND c.analyzer = 'character' AND c.version = ?)"
        " WHERE t.status = 'present'",
        (parts.VERSION, kick.VERSION, character.VERSION),
    ).fetchone()
    return {"songs": int(songs), "done": int(done)}


def track_ids(conn: sqlite3.Connection, query: TrackQuery) -> list[int]:
    """All matching tracks in list order, whatever `limit` says."""
    where, args = build_where(query)
    sql = f"SELECT t.id FROM {_from(query)}{where} ORDER BY {_order(query)}"
    return [int(r[0]) for r in conn.execute(sql, args)]


def search_tracks(conn: sqlite3.Connection, query: TrackQuery) -> tuple[list[dict[str, Any]], int]:
    """One page of matching tracks and the total number of matches."""
    where, args = build_where(query)
    order = _order(query)
    (total,) = conn.execute(f"SELECT COUNT(*) FROM tracks AS t{where}", args).fetchone()
    # Sort only ids first, then fetch the page's columns: sorting narrow rows keeps
    # deep pages of a big library fast.
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT t.id FROM {_from(query)}{where} ORDER BY {order} LIMIT ? OFFSET ?",
            [*args, query.limit, query.offset],
        )
    ]
    if not ids:
        return [], int(total)
    cols = ", ".join(LIST_COLUMNS)
    rows = conn.execute(
        f"SELECT {cols} FROM tracks WHERE id IN ({', '.join('?' * len(ids))})", ids
    ).fetchall()
    by_id = {r["id"]: dict(r) for r in rows}
    if query.show:
        shown = ", ".join(_measure(k) for k in query.show)
        for r in conn.execute(
            f"SELECT t.id, {shown} FROM tracks t LEFT JOIN track_traits x ON x.track_id = t.id"
            f" WHERE t.id IN ({', '.join('?' * len(ids))})",
            ids,
        ):
            by_id[r[0]]["dims"] = dict(zip(query.show, tuple(r)[1:], strict=True))
    return [by_id[i] for i in ids if i in by_id], int(total)


def _loads(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text


def track_detail(conn: sqlite3.Connection, track_id: int) -> dict[str, Any] | None:
    """Everything about one track: all columns, analysis runs, issues, duplicates."""
    row = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None:
        return None
    track = dict(row)
    track["has_fingerprint"] = track.pop("fingerprint") is not None
    runs = conn.execute(
        "SELECT analyzer, version, status, error, ran_at, duration_ms, extra"
        " FROM analysis_runs WHERE track_id = ? ORDER BY analyzer",
        (track_id,),
    ).fetchall()
    track["analysis_runs"] = [{**dict(r), "extra": _loads(r["extra"])} for r in runs]
    issues = conn.execute(
        "SELECT id, kind, severity, details, status, created_at FROM issues"
        " WHERE track_id = ? ORDER BY id",
        (track_id,),
    ).fetchall()
    track["issues"] = [{**dict(r), "details": _loads(r["details"])} for r in issues]
    groups = []
    for g in conn.execute(
        "SELECT g.id, g.kind, g.confidence, g.keeper_track_id, g.status FROM duplicate_groups g"
        " JOIN duplicate_members m ON m.group_id = g.id WHERE m.track_id = ? ORDER BY g.id",
        (track_id,),
    ).fetchall():
        members = conn.execute(
            "SELECT t.id, t.path, t.artist, t.title, t.mix, t.ext, t.bitrate_kbps, t.bitrate_mode,"
            " t.bit_depth, t.size_bytes, t.status,"
            " t.is_lossless, t.duration_s, t.quality_verdict, m.score, m.reasons"
            " FROM duplicate_members m JOIN tracks t ON t.id = m.track_id"
            " WHERE m.group_id = ? ORDER BY m.score DESC, t.id",
            (g["id"],),
        ).fetchall()
        groups.append(
            {**dict(g), "members": [{**dict(m), "reasons": _loads(m["reasons"])} for m in members]}
        )
    track["duplicate_groups"] = groups
    return track


def facet_values(conn: sqlite3.Connection, column: str, limit: int = 500) -> list[dict[str, Any]]:
    """Distinct values with counts for a filter dropdown (format, label, genre …)."""
    allowed = {"ext": "lower(ext)", "label": "label", "genre_tag": "genre_tag"}
    if column not in allowed:
        raise QueryError(f"No value list for '{column}'.")
    expr = allowed[column]
    rows = conn.execute(
        f"SELECT {expr} AS value, COUNT(*) AS n FROM tracks"
        f" WHERE status = 'present' AND {expr} IS NOT NULL AND {expr} != ''"
        f" GROUP BY {expr} COLLATE NOCASE ORDER BY n DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]
