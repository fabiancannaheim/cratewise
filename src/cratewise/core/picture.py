"""The landscape of the library as a picture for others (D-109): one page that turns in any
browser, without Cratewise and without the internet.

What gets into it is written down by hand in `collect`: for each view how many songs lie on which
step, the names of the steps, up to eight genre names, a title. Never a song, a file or a folder.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cratewise.core import dimensions

VERSION = 1
MOST_TITLE = 60
MOST_GENRES = 8
FEWEST = 10  # fewer songs than this make no land
SHARE = 0.25  # a view is only offered if so many songs have both numbers
FULL = 99  # without numbers: the fullest step of a view, all others in proportion


@dataclass(frozen=True)
class View:
    key: str
    name: str
    x: str
    y: str


VIEWS = (
    View("tempo", "Tempo and energy", "bpm", "energy"),
    View("mood", "Mood", "valence", "arousal"),
    View("dance", "Dance floor", "danceability", "dark"),
    View("voice", "Voice and bass", "voice", "bass"),
    View("groove", "Groove", "swing", "pumping"),
    View("breaks", "Breaks and drops", "without_bass", "drop_jump"),
    View("melodic", "Hypnotic or melodic", "change", "melodic"),
    View("years", "Through the years", "year", "energy"),
)


class PictureError(ValueError):
    """The text is for the user."""


@dataclass(frozen=True)
class Wish:
    title: str = ""
    views: tuple[str, ...] | None = None  # None: all there are
    families: tuple[tuple[int, int], ...] = ()  # genre and its colour, as in the app
    numbers: bool = True
    light: bool = False


def collect(conn: sqlite3.Connection, wish: Wish) -> dict[str, Any]:
    """Everything that is in the picture, and nothing else is."""
    keys = sorted({k for v in VIEWS for k in (v.x, v.y)})
    dims = {k: dimensions.get(k) for k in keys}
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        f"SELECT t.genre_names, {', '.join(dims[k].sql for k in keys)} FROM tracks t"
        " LEFT JOIN track_traits x ON x.track_id = t.id WHERE t.status = 'present'"
    ).fetchall()
    at = {k: i + 1 for i, k in enumerate(keys)}
    colours, member = _families(conn, wish.families, {r[0] for r in rows})
    axes: dict[str, dimensions.Axis] = {}

    def steps(key: str) -> list[int | None]:
        a = axes[key] = dimensions.axis(conn, dims[key])
        return [
            None
            if r[at[key]] is None
            else min(a.steps - 1, max(0, int((r[at[key]] - a.lo) / a.step + 1e-6)))
            for r in rows
        ]

    views: list[dict[str, Any]] = []
    offered: list[dict[str, str]] = []
    placed: dict[str, list[int | None]] = {}
    for v in VIEWS:
        for k in (v.x, v.y):
            if k not in placed:
                placed[k] = steps(k)
        cells = Counter(
            (i, j, member[r[0]])
            for i, j, r in zip(placed[v.x], placed[v.y], rows, strict=True)
            if i is not None and j is not None
        )
        if cells.total() < max(FEWEST, SHARE * len(rows)):
            continue
        offered.append({"key": v.key, "name": v.name})
        if wish.views is not None and v.key not in wish.views:
            continue
        views.append(
            {
                "key": v.key, "name": v.name, "x": axes[v.x].dict(), "y": axes[v.y].dict(),
                "cells": _cells(cells, wish.numbers),
            }
        )  # fmt: skip
    used = {a[side]["key"] for a in views for side in ("x", "y")}
    return {
        "offered": offered,  # for the dialog; `page` leaves it out
        "version": VERSION,
        "title": clean_title(wish.title),
        "light": wish.light,
        "songs": len(rows) if wish.numbers else None,
        "genres": colours,
        "dims": [
            {"key": d.key, "name": d.name, "low": d.low, "high": d.high, "unit": d.unit}
            | {"place": d.place}
            for k, d in dims.items()
            if k in used
        ],
        "views": views,
    }


def _cells(cells: Counter[tuple[int, int, int]], numbers: bool) -> list[list[float]]:
    if numbers:
        return [[i, j, n, g] for (i, j, g), n in sorted(cells.items())]
    top = max(cells.values())
    return [[i, j, max(1, round(FULL * n / top)), g] for (i, j, g), n in sorted(cells.items())]


def _families(
    conn: sqlite3.Connection, wanted: Sequence[tuple[int, int]], names: set[str | None]
) -> tuple[list[dict[str, Any]], dict[str | None, int]]:
    """The chosen genres, and for every spelling of a song's genres which one it is (0 = none).
    A song counts once, for its first genre, and belongs to the nearest one above it."""
    known = {int(r[0]): str(r[1]) for r in conn.execute("SELECT id, name FROM genres")}
    ids = {name: i for i, name in known.items()}
    chosen = [(i, slot) for i, slot in wanted if i in known][:MOST_GENRES]
    place = {i: n for n, (i, _) in enumerate(chosen, 1)}
    parents: dict[int, list[int]] = {}
    for child, parent in conn.execute(
        "SELECT child_id, parent_id FROM genre_parents ORDER BY parent_id"
    ):
        parents.setdefault(child, []).append(parent)

    def above(genre: int | None) -> int:
        level = [genre] if genre is not None else []
        seen: set[int] = set()
        while level:
            for g in level:
                if g in place:
                    return place[g]
            seen.update(level)
            level = [p for g in level for p in parents.get(g, []) if p not in seen]
        return 0

    member = {n: above(ids.get((n or "").split(", ")[0])) for n in names}
    return [{"name": known[i], "color": slot} for i, slot in chosen], member


def clean_title(text: str) -> str:
    """One line of readable characters."""
    flat = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in text)
    return " ".join(flat.split())[:MOST_TITLE].strip()


def page(data: dict[str, Any], static: Path) -> bytes:
    """The one file: the viewer (ui/src/share, with its style and font) and the data."""
    try:
        script = (static / "share" / "viewer.js").read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise PictureError("This copy of Cratewise is missing the viewer for pictures.") from e
    if not data["views"]:
        raise PictureError("Choose at least one view.")
    script = re.sub(r"</(script)", r"<\\/\1", script, flags=re.IGNORECASE)
    script = script.replace("<!--", "<\\!--")
    inside = {k: v for k, v in data.items() if k != "offered"}
    # "<" can't be in the text of the data: nothing in it can end the element it stands in.
    text = json.dumps(inside, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    title = html.escape(data["title"] or "A music library")
    allowed = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    # The page itself forbids every connection, and every script but this one.
    policy = (
        f"default-src 'none'; script-src 'sha256-{allowed}'; style-src 'unsafe-inline';"
        " font-src data:; img-src data:; base-uri 'none'; form-action 'none'"
    )
    theme = "light" if data["light"] else "dark"
    return (
        f'<!doctype html>\n<html lang="en" data-theme="{theme}">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n</head>\n<body>\n"
        '<div id="app"></div>\n'
        f'<script type="application/json" id="data">{text}</script>\n'
        f"<script>{script}</script>\n</body>\n</html>\n"
    ).encode()


def file_name(title: str) -> str:
    """A name every computer accepts."""
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40].strip("-")
    return f"cratewise-{slug or 'library'}.html"
