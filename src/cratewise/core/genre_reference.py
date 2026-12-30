"""What the world says about genres (D-121): a file made from Wikidata (public domain, CC0).

It is knowledge in the background. It never gives a song a genre and never changes the user's
tree: it only helps to guess what an unknown name could mean, and says where a genre comes from.
Nothing is asked online; `scripts/make_genre_reference.py` makes the file.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from cratewise.core.genres import normalize

FILE = Path(__file__).parents[1] / "resources" / "genre_reference.json"
FAR = 3  # steps up at most: further away every genre is "popular music"
# "house music" is House, "bass music (EDM)" is Bass.
_MUSIC = re.compile(r"(?:\s+music)?(?:\s+\([^)]*\))?$", re.IGNORECASE)

Entry = dict[str, Any]


@lru_cache(maxsize=1)
def _load() -> tuple[dict[int, Entry], dict[str, list[int]], dict[str, list[int]]]:
    """The genres by number, and their numbers by name and by other name."""
    genres = {int(g): e for g, e in json.loads(FILE.read_text("utf-8"))["genres"].items()}
    main: dict[str, list[int]] = defaultdict(list)
    other: dict[str, list[int]] = defaultdict(list)
    for g, e in genres.items():
        for n, name in enumerate(e["names"]):
            for spelling in {normalize(name), normalize(_MUSIC.sub("", name))} - {""}:
                (main if n == 0 else other)[spelling].append(g)
    return genres, main, other


def _known(e: Entry) -> int:
    return sum(len(e.get(k, ())) for k in ("up", "from", "country")) + ("since" in e)


def find(names: Iterable[str]) -> int | None:
    """The genre that is called this. An other name only counts when it can mean just one."""
    genres, main, other = _load()
    spelled = [normalize(n) for n in names]
    for s in spelled:
        if main.get(s):  # several of one name: the one most is known about
            return max(main[s], key=lambda g: (_known(genres[g]), -g))
    for s in spelled:
        if len(set(other.get(s, ()))) == 1:
            return other[s][0]
    return None


def wider(raw: str, own: Mapping[str, int]) -> list[int]:
    """The closest of the user's genres that this name is a kind of. `own`: spelling -> genre."""
    genres, _, _ = _load()
    start = find([raw])
    level = [start] if start is not None else []
    seen = set(level)
    for step in range(FAR + 1):
        hits: list[int] = []
        for g in level:
            for n, name in enumerate(genres[g]["names"]):
                # Going up, only what a genre is mainly called: other names are often loose.
                if step and n:
                    break
                for spelling in (normalize(name), normalize(_MUSIC.sub("", name))):
                    if spelling in own and own[spelling] not in hits:
                        hits.append(own[spelling])
        if hits:
            return hits
        level = [u for g in level for u in genres[g].get("up", ()) if u not in seen]
        seen |= set(level)
    return []


def facts(names: Iterable[str]) -> dict[str, Any] | None:
    """Where a genre comes from, for its page. None: nothing worth saying."""
    genres, _, _ = _load()
    g = find(names)
    if g is None:
        return None
    e = genres[g]
    out = {
        "since": e.get("since"),
        "country": e.get("country", []),
        "from": [_MUSIC.sub("", genres[f]["names"][0]) for f in e.get("from", ())],
        "url": f"https://www.wikidata.org/wiki/Q{g}",
    }
    return out if out["since"] or out["country"] or out["from"] else None
