"""What a genre game decided is in the file for another library (D-114, D-142)."""

from __future__ import annotations

import sqlite3
from typing import Any

from cratewise.core import answers, games
from tests.test_genre_split import two  # noqa: F401 (fixture)
from tests.test_genres import conn, gid, music  # noqa: F401 (fixtures)


def _said(conn: sqlite3.Connection) -> dict[str, set[Any]]:  # noqa: F811
    doc = answers.export(conn)
    out: dict[str, set[Any]] = {"yes": set(), "no": set(), "genres": set()}
    out["genres"] = {g["name"] for g in doc["genres"]}
    for n, s in enumerate(doc["songs"]):
        for a in s["answers"]:
            if "genre" in a:
                out["yes" if a["yes"] else "no"].add((n, a["genre"]))
    return out


def test_decisions_of_games_travel(
    conn: sqlite3.Connection,  # noqa: F811
    two: dict[int, int],  # noqa: F811
) -> None:
    techno = gid(conn, "Techno")
    assert not _said(conn)["yes"]

    game = games.begin(conn, "vibe", None, song=next(iter(two)))
    some = list(two)[:4]
    games.settle_vibe(conn, game, "Night Bus", techno, some)
    said = _said(conn)
    assert "Night Bus" in said["genres"]
    assert len([x for x in said["yes"] if x[1] == "Night Bus"]) == len(some)

    game = games.begin(conn, "wander", techno)
    song = games.state(conn, game)["round"]["songs"][0]["id"]
    games.answer(conn, game, 0, {"what": "fits"})
    games.settle_wander(conn, game, [song])
    assert len([x for x in _said(conn)["yes"] if x[1] == "Techno"]) == 1

    game = games.begin(conn, "odd", techno)
    r = games.state(conn, game)["round"]
    stranger = r["songs"][0]["id"]
    games.answer(conn, game, r["place"], {"what": "odd", "song": stranger})
    games.settle(conn, game, [{"song": stranger, "do": "out", "genres": []}])
    assert [g for _, g in _said(conn)["no"]] == ["Techno"]
