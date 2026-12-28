"""Numbers for the Overview dashboard. Read-only; only tracks that are present count."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

from cratewise.core import genres
from cratewise.core.values import FIELDS, is_junk

BPM_RANGE = (70, 180)
EPOCH = date(1970, 1, 1)


def _counted(values: Iterable[Any]) -> list[dict[str, Any]]:
    """[{value, n}], the most common first; empty values don't count."""
    counts = Counter(v for v in values if v is not None)
    return [{"value": v, "n": n} for v, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def library_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    # One straight pass over the table (NOT INDEXED: no jumping between an index and the
    # rows), counted here. A query per chart would read all tracks eight times.
    cur = conn.cursor()
    cur.row_factory = None  # plain tuples: this reads every track
    rows = cur.execute(
        """SELECT size_bytes, duration_s, is_lossless = 1, bpm IS NOT NULL,
                  CASE WHEN bpm BETWEEN ? AND ? THEN CAST(round(bpm) AS INTEGER) END,
                  lower(ext), quality_verdict, key_camelot,
                  CASE WHEN year BETWEEN 1900 AND 2100 THEN year END,
                  mtime_ns / 86400000000000,
                  COALESCE(artist, '') = '' OR COALESCE(title, '') = ''
           FROM tracks NOT INDEXED WHERE status = 'present'""",
        BPM_RANGE,
    ).fetchall()
    columns: list[tuple[Any, ...]] = list(zip(*rows, strict=True)) if rows else [()] * 11
    sizes, durations, lossless, analyzed, bpms, exts, verdicts, keys, years, days, untagged = (
        columns
    )
    bpm = Counter(bpms)
    verdict = Counter(verdicts)
    # "Added" = the file's date on disk: the first scan sees every file at once, so the
    # scan date would put the whole library into one year.
    added: Counter[int] = Counter()
    for day, n in Counter(d for d in days if d is not None).items():
        added[(EPOCH + timedelta(days=day)).year] += n
    open_groups = "SELECT COUNT(*) FROM duplicate_groups WHERE status = 'open'"
    (groups,) = conn.execute(open_groups).fetchone()
    # Space freed if every open group kept only its keeper.
    reclaimable = conn.execute(
        """SELECT COALESCE(SUM(t.size_bytes), 0) FROM duplicate_members m
           JOIN duplicate_groups g ON g.id = m.group_id
           JOIN tracks t ON t.id = m.track_id
           WHERE g.status = 'open' AND t.status = 'present'
             AND m.track_id IS NOT g.keeper_track_id"""
    ).fetchone()[0]
    issues = conn.execute("SELECT COUNT(*) FROM issues WHERE status = 'open'").fetchone()[0]
    return {
        "totals": {
            "tracks": len(rows),
            "size_bytes": sum(s for s in sizes if s is not None),
            "duration_s": float(sum(d for d in durations if d is not None)),
            "lossless": sum(1 for x in lossless if x),
            "analyzed": sum(analyzed),
        },
        "formats": _counted(exts),
        "quality": _counted(verdicts),
        "bpm": [{"value": b, "n": bpm[b]} for b in range(BPM_RANGE[0], BPM_RANGE[1] + 1)],
        "keys": sorted(_counted(keys), key=lambda k: str(k["value"])),
        "year_released": sorted(_counted(years), key=lambda y: int(y["value"])),
        "year_added": [{"value": y, "n": added[y]} for y in sorted(added)],
        "problems": {
            "fake_lossless": verdict["fake_lossless"],
            "low_bitrate": verdict["low_bitrate"],
            "suspicious": verdict["suspicious"],
            "missing_tags": sum(untagged),
            "duplicate_groups": int(groups),
            "reclaimable_bytes": int(reclaimable),
            "open_issues": int(issues),
        },
    }


# Tracks that would be moved away if every open duplicate group kept only its keeper.
_EXTRA_COPIES = """
    SELECT m.track_id FROM duplicate_members m JOIN duplicate_groups g ON g.id = m.group_id
    WHERE g.status = 'open' AND m.track_id IS NOT g.keeper_track_id
"""


def library_insights(conn: sqlite3.Connection) -> dict[str, Any]:
    """The Overview's second layer (U4): library health, top genres and labels, and how
    the library grew. Separate from `library_stats` so the first numbers show at once."""
    # One straight pass, counted here, as in `library_stats`.
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        """SELECT id, COALESCE(quality_verdict, '') NOT IN
                      ('fake_lossless', 'low_bitrate', 'suspicious')
                  AND COALESCE(artist, '') != '' AND COALESCE(title, '') != '',
                  genre_tag, label, mtime_ns / 86400000000000, CAST(ROUND(bpm) AS INTEGER),
                  MIN(9, CAST(energy * 10 AS INTEGER)), genre_names, year
           FROM tracks NOT INDEXED WHERE status = 'present'"""
    ).fetchall()
    columns: list[tuple[Any, ...]] = list(zip(*rows, strict=True)) if rows else [()] * 9
    ids, good, tags, labels, days, bpms, energies, genre_names, years = columns
    extra = {r[0] for r in conn.execute(_EXTRA_COPIES)}
    months: Counter[str] = Counter()
    for day, n in Counter(d for d in days if d is not None).items():
        months[(EPOCH + timedelta(days=day)).strftime("%Y-%m")] += n
    genre_ids = {r[0]: int(r[1]) for r in conn.execute("SELECT name, id FROM genres")}
    main = {names: _main_genre(genre_ids, names) for names in set(genre_names)}
    tempo = [
        [*key, n]
        for key, n in Counter(
            (main[g], b, e)
            for g, b, e in zip(genre_names, bpms, energies, strict=True)
            if b is not None
        ).items()
    ]
    return {
        # "Clean": analyzed, no quality problem, has artist + title, not an extra copy.
        "health": {
            "tracks": len(rows),
            "clean": sum(
                1
                for i, ok, b in zip(ids, good, bpms, strict=True)
                if ok and b is not None and i not in extra
            ),
            "extra_copies": sum(1 for i in ids if i in extra),
            "not_analyzed": sum(1 for b in bpms if b is None),
        },
        "genres": _top(tags),
        "labels": _top(labels),
        # Files per month of their date on disk (see year_added), for the growth chart.
        "added_by_month": [{"value": m, "n": months[m]} for m in sorted(months)],
        # [genre id (0 = none), BPM, energy in ten steps (0-9, None = not known), tracks]
        "tempo": sorted(tempo, key=lambda r: (r[0], r[1], -1 if r[2] is None else r[2])),
        "year_genre": _per_genre(genre_ids, genre_names, years),
    }


def _top(values: Iterable[str | None], most: int = 12) -> list[dict[str, Any]]:
    """The most common, "techno" and "Techno" as one, spelled the way most files do."""
    spelled: dict[str, Counter[str]] = defaultdict(Counter)
    for value, n in Counter(v for v in values if v).items():
        spelled[value.lower()][value] += n
    counts = [(c.most_common(1)[0][0], c.total()) for c in spelled.values()]
    return [{"value": v, "n": n} for v, n in sorted(counts, key=lambda c: (-c[1], c[0]))[:most]]


def _main_genre(ids: dict[str, int], names: str | None) -> int:
    """A track counts once, for its strongest genre (the first in `genre_names`); 0 = none."""
    return ids.get((names or "").split(", ")[0], 0)


def _per_genre(
    ids: dict[str, int], names: Iterable[str | None], values: Iterable[int | None]
) -> list[list[int]]:
    """[genre id (0 = none), value, tracks]."""
    seen: Counter[tuple[int, int]] = Counter()
    for (name, value), n in Counter(zip(names, values, strict=True)).items():
        if value is not None:
            seen[_main_genre(ids, name), int(value)] += n
    return [[genre, value, n] for (genre, value), n in sorted(seen.items())]


FILLED_FIELDS = ("artist", "title", "album", "label", "catalog_no", "year")


def library_filled(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """What the files said themselves, what was filled in since and by whom, what is still
    missing and for how many of those a suggestion waits (M24). A detail that was only read
    from the file name, or is junk ("Unknown Artist"), was missing."""
    cols = ", ".join(f"t.tag_{f}, t.{f}" for f in FILLED_FIELDS)
    waiting = {
        (r[0], r[1])
        for r in conn.execute("SELECT track_id, field FROM track_values WHERE status = 'review'")
    }
    had: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    asked: Counter[str] = Counter()
    by: dict[str, Counter[str]] = defaultdict(Counter)
    total = 0
    cur = conn.cursor()
    cur.row_factory = None
    # The same artists, albums and labels come again and again.
    junk = lru_cache(maxsize=50_000)(is_junk)
    for tid, sources_json, guessed_json, *pairs in cur.execute(
        f"""SELECT t.id, t.value_sources, (SELECT json_extract(r.extra, '$.from_filename')
              FROM analysis_runs r WHERE r.track_id = t.id AND r.analyzer = 'tags'), {cols}
            FROM tracks t WHERE t.status = 'present'"""
    ):
        total += 1
        sources = json.loads(sources_json) if sources_json else {}
        guessed = json.loads(guessed_json) if guessed_json else ()
        for i, f in enumerate(FILLED_FIELDS):
            tag, shown = pairs[2 * i], pairs[2 * i + 1]
            if f not in guessed and not junk(f, tag):
                had[f] += 1
            elif not junk(f, shown):
                by[f][sources.get(f, "filename")] += 1
            else:
                missing[f] += 1
                asked[f] += (tid, f) in waiting
    out = [
        {
            "field": f,
            "label": FIELDS[f].label,
            "total": total,
            "file": had[f],
            "filled": dict(by[f].most_common()),
            "missing": missing[f],
            "waiting": asked[f],
        }
        for f in FILLED_FIELDS
    ]
    return [*out, _filled_genres(conn, total)]


def _filled_genres(conn: sqlite3.Connection, total: int) -> dict[str, Any]:
    """The same for the genre. "Electronic" alone counts as missing: it says too little."""
    tree = genres.load_tree(conn)
    file: set[int] = set()
    now: dict[int, str] = {}
    asked: set[int] = set()
    for tid, g, source, status, shown in conn.execute(
        """SELECT tg.track_id, tg.genre_id, tg.source, tg.status, tg.shown FROM track_genres tg
           JOIN tracks t ON t.id = tg.track_id AND t.status = 'present'
           ORDER BY tg.source != 'user'"""
    ):
        if status == "review":
            asked.add(tid)
        elif status != "rejected" and not genres.too_general(tree, [g]):
            if source == genres.TAG:
                file.add(tid)
            if shown:
                now.setdefault(tid, source)
    filled = Counter(source for tid, source in now.items() if tid not in file)
    done = file | set(now)
    return {
        "field": "genre",
        "label": "Genre",
        "total": total,
        "file": len(file),
        "filled": dict(filled.most_common()),
        "missing": total - len(done),
        "waiting": len(asked - done),
    }
