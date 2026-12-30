"""New from the user's artists and labels (G10, D-132), read in the same pass as core/discogs.py.

What comes first is what an artist or label the user has much of brought out, weighed against how
much that name brings out at all: a big label is no sign, a small one is. The weights are those of
the test on the past (docs/PLAN_GENRE_MAGIC.md, section 6). Nothing about the library is sent."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from html import unescape
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree

from cratewise.analyzers.titles import split_mix
from cratewise.core import ear, fit, wishlist
from cratewise.core.matching import artist_names, normalize_title
from cratewise.core.playlist_match import version_of
from cratewise.db import utc_now

if TYPE_CHECKING:
    from cratewise.core.discogs import Wanted

YEARS = 2  # the year of the data and the one before
KEEP = 300  # releases, about a thousand songs: as far as the test found anything
NOBODY = -1.5  # what an unknown artist or label counts
SHOWN = 3  # songs of the user's own that stand for a reason
_NUMBER = re.compile(r"\s\(\d+\)$")  # "Aurora (3)": the third artist of that name
_LABEL = re.compile(r'<label [^>]*?name="([^"]*)"')
_NAME = re.compile(r"<name>([^<]*)")
_YEAR = re.compile(r"<released>(\d{4})")
_VIDEO = re.compile(r"https://(?:www\.youtube\.com/watch\?v=|youtu\.be/)[\w-]{6,20}")
_NO_LABEL = {"", "unknown", "self-released", "white label"}


def _bare(name: str | None) -> str:
    return _NUMBER.sub("", (name or "").strip())


def _key(name: str | None) -> str:
    text = _bare(unescape(name or ""))
    for odd in (0x2019, 0x2018, 0xB4):
        text = text.replace(chr(odd), "'")
    return text.casefold()


def _known(raw: Iterable[str], own: dict[str, list[int]]) -> Iterator[str]:
    """The user's names among those in the file, which are in lower case already."""
    for n in raw:
        k = n if n.isascii() and n[-1:] != ")" and "&" not in n else _key(n)
        if k in own:
            yield k


class Collector:
    """Looks at every piece of the file on its way through."""

    def __init__(self, conn: sqlite3.Connection, w: Wanted, year: int):
        self.w, self.since = w, year - YEARS + 1
        self.artists: dict[str, list[int]] = defaultdict(list)
        self.labels: dict[str, list[int]] = defaultdict(list)
        seen: set[Any] = set()
        for r in conn.execute(
            "SELECT id, artist, mix, label, match_key FROM tracks WHERE status = 'present'"
            " ORDER BY id"
        ):
            if (copy := r["match_key"] or r["id"]) in seen:
                continue
            seen.add(copy)
            for p in fit.people(r["artist"], r["mix"]):
                self.artists[_key(p)].append(r["id"])
            if (label := _key(r["label"])) not in _NO_LABEL and not label.startswith("not on"):
                self.labels[label].append(r["id"])
        self.artists.pop("", None)
        self.much: tuple[Counter[str], Counter[str]] = (Counter(), Counter())
        self.found: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def see(self, text: str, low: str) -> None:
        """`low`: the same text in lower case, of the same length."""
        # How much each name brings out at all, over all years.
        self.much[0].update(_known(_NAME.findall(low), self.artists))
        self.much[1].update(_known(_LABEL.findall(low), self.labels))
        for m in _YEAR.finditer(low):
            if int(m[1]) < self.since:
                continue
            start = low.rfind("<release ", 0, m.start())
            end = low.find("</release>", m.start())
            if start < 0 or end < 0:
                continue
            end += len("</release>")
            if any(_known(_LABEL.findall(low, start, end), self.labels)) or any(
                _known(_NAME.findall(low, start, end), self.artists)
            ):
                self._read(text[start:end])

    def _read(self, text: str) -> None:
        try:
            rel = ElementTree.fromstring(text)
        except ElementTree.ParseError:
            return
        formats = {d.text or "" for d in rel.iterfind("formats/format/descriptions/description")}
        if "Unofficial Release" in formats or formats & {"Mixed", "Sampler"}:
            return
        heads = _credits(rel.find("artists"))
        various = any(_key(h) == "various" for h in heads)
        labels = [
            (_bare(x.get("name")), x.get("catno") or "") for x in rel.iterfind("labels/label")
        ]
        known = [n for n, _ in labels if _key(n) in self.labels]
        songs = []
        for node in rel.iterfind("tracklist/track"):
            title, mix = split_mix((node.findtext("title") or "").strip())
            who = _credits(node.find("artists")) or ([] if various else heads)
            if not normalize_title(title) or not who:
                continue
            by = [p for h in who for p in fit.people(h)] + fit.people("", mix)
            mine = list(dict.fromkeys(p for p in by if _key(p) in self.artists))
            if mine or known:
                songs.append({
                    "title": title, "mix": mix, "artist": ", ".join(who),
                    "length": node.findtext("duration") or "", "by": mine,
                })  # fmt: skip
        if not songs:
            return
        released = rel.findtext("released") or ""
        video = next(
            (v.get("src") or "" for v in rel.iterfind("videos/video")
             if _VIDEO.fullmatch(v.get("src") or "")), "",
        )  # fmt: skip
        label, number = labels[0] if labels else ("", "")
        data = {
            "id": int(rel.get("id") or 0), "title": (rel.findtext("title") or "").strip(),
            "artist": ", ".join(heads), "label": label,
            "catalog_no": "" if number.casefold() == "none" else number,
            "released": released.replace("-00", ""), "video": video,
            "styles": [s.text for s in rel.iterfind("styles/style") if s.text],
            "songs": songs, "labels": list(dict.fromkeys(known)),
        }  # fmt: skip
        whole = various or "Compilation" in formats
        self.found.append(((whole, released or "9999", data["id"]), data))

    def _owned(self, song: dict[str, Any]) -> bool:
        names = artist_names(song["artist"])[1]
        return any(
            t.version == version_of(song["mix"]) and names & t.artists
            for t in self.w.tracks.get(normalize_title(song["title"]), ())
        )

    def best(self) -> list[dict[str, Any]]:
        """The releases that fit best, each song once: on its first own release, not on a later
        compilation. Songs the user has are left out."""

        def weigh(name: str, own: dict[str, list[int]], n: int, usual: int, part: float) -> float:
            return math.log((len(own[name]) + 0.02) / (self.much[n][name] + usual) / part)

        artist = {a: weigh(a, self.artists, 0, 8, 0.0025) for a in self.artists}
        label = {x: weigh(x, self.labels, 1, 20, 0.001) for x in self.labels}
        seen: set[tuple[Any, ...]] = set()
        out = []
        for _, data in sorted(self.found, key=lambda f: f[0]):
            songs = []
            for s in data["songs"]:
                same = (
                    _key(s["artist"].split(", ")[0]),
                    normalize_title(s["title"]),
                    version_of(s["mix"]),
                )
                if same in seen or self._owned(s):
                    continue
                seen.add(same)
                songs.append(s)
            if not songs:
                continue
            people = {p for s in songs for p in s["by"]}
            by = max(people, key=lambda p: (artist[_key(p)], p), default=None)
            on = max(data["labels"], key=lambda x: (label[_key(x)], x), default=None)
            score = (artist[_key(by)] if by else NOBODY) + (label[_key(on)] if on else NOBODY)
            why = [
                {"kind": kind, "name": name, "songs": len(own[_key(name)]),
                 "mine": own[_key(name)][-SHOWN:]}
                for kind, name, own in (("artist", by, self.artists), ("label", on, self.labels))
                if name
            ]  # fmt: skip
            clean = [{k: v for k, v in s.items() if k != "by"} for s in songs]
            kept = {k: v for k, v in data.items() if k != "labels"} | {"songs": clean, "why": why}
            out.append((score, data["released"], data["id"], kept))
        out.sort(key=lambda x: x[:3], reverse=True)
        return [x[3] for x in out[:KEEP]]


def _credits(node: ElementTree.Element | None) -> list[str]:
    if node is None:
        return []
    names = [_bare(a.findtext("name")) for a in node.findall("artist")]
    return [n for n in names if n]


# ------------------------------------------------------------------------ kept and shown


def save(conn: sqlite3.Connection, releases: Iterable[dict[str, Any]], since: int) -> None:
    """Inside the transaction of core/discogs.py."""
    conn.execute("DELETE FROM new_releases")
    conn.executemany(
        "INSERT INTO new_releases (release_id, place, data) VALUES (?, ?, ?)",
        [(r["id"], n, json.dumps(r, ensure_ascii=False)) for n, r in enumerate(releases, 1)],
    )
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('new_since', ?)", (since,))


def forget(conn: sqlite3.Connection) -> None:
    """What was read goes; what the user said about it stays."""
    conn.execute("DELETE FROM new_releases")
    conn.execute("DELETE FROM settings WHERE key = 'new_since'")


def listing(conn: sqlite3.Connection, hidden: bool = False) -> dict[str, Any]:
    """The best first. Songs that came into the library since are left out; `wish`: the song's
    number on the shopping list."""
    no = {r[0] for r in conn.execute("SELECT release_id FROM releases_not_for_me")}
    rows = conn.execute("SELECT release_id, data FROM new_releases ORDER BY place").fetchall()
    have: dict[str, list[tuple[str, frozenset[str]]]] = defaultdict(list)
    for r in conn.execute(
        "SELECT artist, title, mix FROM tracks WHERE status = 'present' AND title IS NOT NULL"
    ):
        title, mix = (r["title"], r["mix"]) if r["mix"] else split_mix(r["title"])
        have[normalize_title(title)].append((version_of(mix), artist_names(r["artist"])[1]))
    wishes = wishlist.listed(conn)
    items = []
    away = 0
    for number, data in rows:
        r = json.loads(data)
        songs = []
        for n, s in enumerate(r["songs"]):
            names = artist_names(s["artist"])[1]
            if any(
                v == version_of(s["mix"]) and who & names
                for v, who in have.get(normalize_title(s["title"]), ())
            ):
                continue
            keys = wishlist.keys_of(s)
            songs.append(s | {"n": n, "wish": next((wishes[k] for k in keys if k in wishes), None)})
        if not songs:
            continue
        away += number in no
        if (number in no) == hidden:
            items.append(r | {"songs": songs})
    ids = {i for r in items for w in r["why"] for i in w["mine"]}
    about = {d["id"]: d for d in ear._described(conn, sorted(ids))}
    for r in items:
        for w in r["why"]:
            w["mine"] = [about[i] for i in w["mine"] if i in about]
    setting = dict(
        conn.execute(
            "SELECT key, value FROM settings WHERE key IN ('discogs_dump', 'new_since')"
        ).fetchall()
    )
    since = setting.get("new_since")
    return {
        "items": items, "hidden": away, "since": int(since) if since else None,
        "dump": setting.get("discogs_dump"),
    }  # fmt: skip


def hide(conn: sqlite3.Connection, release: int, hidden: bool) -> None:
    """Not for me, or take that back."""
    if hidden:
        conn.execute(
            "INSERT OR IGNORE INTO releases_not_for_me VALUES (?, ?)", (release, utc_now())
        )
    else:
        conn.execute("DELETE FROM releases_not_for_me WHERE release_id = ?", (release,))


def want(conn: sqlite3.Connection, release: int, songs: Iterable[int]) -> list[int] | None:
    """Put these songs on the shopping list. None: the release isn't in the list any more."""
    row = conn.execute("SELECT data FROM new_releases WHERE release_id = ?", (release,)).fetchone()
    if row is None:
        return None
    r = json.loads(row[0])
    if any(not 0 <= n < len(r["songs"]) for n in songs):
        return None
    return wishlist.add(
        conn,
        [
            {
                "artist": s["artist"], "title": s["title"], "mix": s["mix"], "album": r["title"],
                "label": r["label"] or None, "isrc": None, "duration_s": None, "bpm": None,
                "key_camelot": None,
            }
            for s in (r["songs"][n] for n in dict.fromkeys(songs))
        ],
    )  # fmt: skip
