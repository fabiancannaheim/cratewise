"""Make src/cratewise/resources/genre_reference.json: what Wikidata knows about genres (D-121).

    uv run scripts/make_genre_reference.py

Wikidata's data is public domain (CC0). Two questions about genres in general are sent, nothing
about anybody's library. The app never asks Wikidata itself; it only reads the file.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

URL = "https://query.wikidata.org/sparql"
OUT = Path(__file__).parents[1] / "src" / "cratewise" / "resources" / "genre_reference.json"
PAUSE_S = 65  # when busy, Wikidata allows one question a minute
GENRE = "?g wdt:P31 wd:Q188451"
LABELS = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". }'
NAMES = f"""SELECT ?g ?gLabel (GROUP_CONCAT(DISTINCT ?a; separator="|") AS ?alt) WHERE {{
  {GENRE} . OPTIONAL {{ ?g skos:altLabel ?a . FILTER(LANG(?a) = "en") }} {LABELS}
}} GROUP BY ?g ?gLabel"""
FACTS = f"""SELECT ?g ?p ?o ?oLabel WHERE {{
  VALUES ?p {{ wdt:P279 wdt:P737 wdt:P144 wdt:P495 wdt:P571 }} {GENRE} ; ?p ?o . {LABELS}
}}"""
# kind of; influenced by and based on; country; since
SAYS = {"P279": "up", "P737": "from", "P144": "from", "P495": "country", "P571": "since"}


def ask(query: str) -> list[dict[str, Any]]:
    request = urllib.request.Request(
        f"{URL}?{urllib.parse.urlencode({'query': query})}",
        headers={"User-Agent": "Cratewise (genre reference table)",
                 "Accept": "application/sparql-results+json"},
    )  # fmt: skip
    with urllib.request.urlopen(request, timeout=90) as r:
        found: list[dict[str, Any]] = json.load(r)["results"]["bindings"]
        return found


def number(uri: str) -> int:
    return int(uri.rsplit("/Q", 1)[1])


def main() -> None:
    names: dict[int, list[str]] = {}
    for r in ask(NAMES):
        g, label = number(r["g"]["value"]), r["gLabel"]["value"]
        if label != f"Q{g}":  # has no English name
            others = {a.strip() for a in r.get("alt", {}).get("value", "").split("|")} - {"", label}
            names[g] = [label, *sorted(others)]
    time.sleep(PAUSE_S)
    facts: dict[int, dict[str, set[Any]]] = defaultdict(lambda: defaultdict(set))
    for r in ask(FACTS):
        g, what = number(r["g"]["value"]), SAYS[r["p"]["value"].rsplit("/", 1)[1]]
        value = r["o"]["value"]
        if what in ("up", "from"):
            if "/entity/Q" in value and number(value) in names:
                facts[g][what].add(number(value))
        elif what == "country":
            if not r["oLabel"]["value"].startswith("Q"):
                facts[g][what].add(r["oLabel"]["value"])
        elif value[:4].isdigit():
            facts[g][what].add(int(value[:4]))
    genres: dict[str, dict[str, Any]] = {}
    for g in sorted(names):
        f = facts[g]
        entry: dict[str, Any] = {"names": names[g]}
        entry |= {k: sorted(f[k]) for k in ("up", "from", "country") if f[k]}
        if f["since"]:
            entry["since"] = min(f["since"])
        genres[str(g)] = entry
    head = {"source": "Wikidata", "licence": "CC0 1.0", "read": date.today().isoformat()}
    lines = ",\n".join(f'"{g}": {json.dumps(e, ensure_ascii=False)}' for g, e in genres.items())
    OUT.write_text(
        f'{{"about": {json.dumps(head)},\n"genres": {{\n{lines}\n}}}}\n',
        encoding="utf-8", newline="\n",
    )  # fmt: skip
    print(f"{len(genres):,} genres, {OUT.stat().st_size / 1e6:.1f} MB: {OUT}")


if __name__ == "__main__":
    main()
