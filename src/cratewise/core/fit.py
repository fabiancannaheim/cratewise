"""How well a song I don't have fits my library, from facts alone, and why (D-125).

A friend's file holds no sound, so this looks at what the songs of my library have more often
than theirs: artists, labels, genres, tempo and years. What both libraries are full of says
nothing. The reasons are counts anyone can check in the library.
"""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

SHRINK = 5.0  # so many songs of the ordinary mixture are added to mine: one song proves little
LEAST, MOST = -1.0, 3.0  # what one fact can take away or add
WEIGHTS = {"artist": 1.0, "label": 0.5, "genre": 1.0, "bpm": 0.5, "year": 0.5}
ENOUGH = {"artist": 1, "label": 2, "genre": 3}  # songs of mine that make a reason
_SPLIT = re.compile(r"\s*(?:,|;|/|\s&\s|\s\+\s|\bfeat\.?\s|\bft\.?\s|\bvs\.?\s|\s[xX]\s)\s*")
_REMIX = re.compile(
    r"^(.*?)(?:['\u2019]s)?\s+(?:\w+\s+)?(?:remix|rework|edit|dub|mix|version)$", re.I
)
_NOBODY = {"", "various", "various artists", "va", "unknown", "unknown artist"}
_PLAIN = {"original", "extended", "radio", "club", "dub", "vocal", "instrumental", "long", "short"}


def people(artist: str | None, mix: str | None = None) -> list[str]:
    """Everyone a song is by, whoever remixed it included."""
    names = _SPLIT.split(artist or "")
    if (m := _REMIX.match(mix or "")) and m[1].casefold() not in _PLAIN:
        names += _SPLIT.split(m[1])
    seen = {n.casefold(): n for n in reversed([n.strip() for n in names])}
    return [n for k, n in reversed(seen.items()) if k not in _NOBODY]


def values(song: Mapping[str, Any]) -> dict[str, list[Any]]:
    """What is counted of a song. Tempo in steps of 4 BPM, years in steps of 3."""
    genres = song["genres"] or ""
    names = genres if isinstance(genres, list) else genres.split(", ")
    bpm, year = song["bpm"], song["year"]
    return {
        "artist": [n.casefold() for n in people(song["artist"], song["mix"])],
        "label": [song["label"].strip().casefold()] if (song["label"] or "").strip() else [],
        "genre": [n.strip().casefold() for n in names if n.strip()],
        "bpm": [int(bpm // 4)] if bpm else [],
        "year": [int(year) // 3] if year else [],
    }


class Taste:
    """Counts of my songs, and of mine and theirs together."""

    def __init__(self, mine: Iterable[Mapping[str, Any]], theirs: Iterable[Mapping[str, Any]]):
        self.mine: dict[str, Counter[Any]] = {k: Counter() for k in WEIGHTS}
        self.all: dict[str, Counter[Any]] = {k: Counter() for k in WEIGHTS}
        self.n_mine: Counter[str] = Counter()
        self.n_all: Counter[str] = Counter()
        for songs, own in ((mine, True), (theirs, False)):
            for song in songs:
                for kind, found in values(song).items():
                    if not found:
                        continue
                    self.all[kind].update(found)
                    self.n_all[kind] += 1
                    if own:
                        self.mine[kind].update(found)
                        self.n_mine[kind] += 1

    def _lift(self, kind: str, value: Any) -> float:
        """How much more often this is found with me than in both libraries together."""
        usual = self.all[kind][value] / max(1, self.n_all[kind])
        if not usual:
            return 0.0
        here = (self.mine[kind][value] + SHRINK * usual) / (self.n_mine[kind] + SHRINK)
        return max(LEAST, min(MOST, math.log(here / usual)))

    def score(self, song: Mapping[str, Any], kinds: Sequence[str] = tuple(WEIGHTS)) -> float:
        total = 0.0
        for kind, found in values(song).items():
            if found and kind in kinds:
                lifts = [self._lift(kind, v) for v in found]
                # One known artist is enough; several genres speak together.
                one = max(lifts) if kind == "artist" else sum(lifts) / len(lifts)
                total += WEIGHTS[kind] * one
        return total

    def why(self, song: Mapping[str, Any]) -> list[dict[str, Any]]:
        """The two strongest reasons that can be counted: who, which label, which genre."""
        named = {
            "artist": people(song["artist"], song["mix"]),
            "label": [(song["label"] or "").strip()],
            "genre": [n.strip() for n in (song["genres"] or "").split(", ")],
        }
        out: list[tuple[str, float, dict[str, Any]]] = []
        for kind, names in named.items():
            for name in names:
                n, lift = self.mine[kind][name.casefold()], self._lift(kind, name.casefold())
                if n >= ENOUGH[kind] and lift > 0:
                    out.append(
                        (kind, WEIGHTS[kind] * lift, {"kind": kind, "name": name, "songs": n})
                    )
        # The best of each kind, the strongest first.
        best: dict[str, tuple[float, dict[str, Any]]] = {}
        for kind, strength, reason in out:
            if strength > best.get(kind, (0.0, {}))[0]:
                best[kind] = (strength, reason)
        return [r for _, r in sorted(best.values(), key=lambda b: -b[0])[:2]]


def my_songs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every song of mine once, whatever the number of copies."""
    rows = conn.execute(
        "SELECT t.id, t.artist, t.mix, t.label, t.year, t.bpm, t.match_key,"
        " (SELECT group_concat(g.name, ', ') FROM track_genres tg JOIN genres g"
        " ON g.id = tg.genre_id WHERE tg.track_id = t.id AND tg.shown = 1) AS genres"
        " FROM tracks t JOIN library_roots r ON r.id = t.root_id AND r.enabled = 1"
        " WHERE t.status = 'present' ORDER BY t.id"
    )
    return list({r["match_key"] or r["id"]: dict(r) for r in rows}.values())
