"""What the world says about genres (D-121)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from cratewise.core import genre_reference as ref
from cratewise.core import genres
from tests.test_genres import add, conn, gid, music  # noqa: F401 (fixtures)


def test_the_file_is_sound() -> None:
    known, _, _ = ref._load()
    assert len(known) > 5000
    for e in known.values():
        assert e["names"][0]
        assert all(g in known for k in ("up", "from") for g in e.get(k, ()))


@pytest.mark.parametrize(
    ("name", "kinds"),
    [
        ("Schranz", ["Hard Techno"]),
        ("jungle", ["Drum & Bass"]),
        ("Boom Bap", ["Hip-Hop"]),
        ("Latin House", ["House", "Latin"]),
        ("Kitchen Fog", []),
        ("", []),
    ],
)
def test_a_kind_of(conn: sqlite3.Connection, name: str, kinds: list[str]) -> None:  # noqa: F811
    tree = genres.load_tree(conn)
    assert sorted(tree.names[g] for g in ref.wider(name, tree.by_norm)) == kinds


def test_only_the_users_own_genres_are_named(conn: sqlite3.Connection) -> None:  # noqa: F811
    """Without Hard Techno in the tree, the next wider one is said."""
    genres.delete(conn, gid(conn, "Hard Techno"))
    tree = genres.load_tree(conn)
    assert [tree.names[g] for g in ref.wider("Schranz", tree.by_norm)] == ["Techno"]


def test_unknown_names_get_a_suggestion_and_nothing_else(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    song = add(conn, music, "Schranz")
    add(conn, music, "Conscious Hip-Hop/Boom Bap")
    genres.recompute(conn)
    got = {u["raw"]: u["suggestions"] for u in genres.unmapped(conn)}
    assert got["Schranz"] == [
        {"kind": "wider", "ids": [gid(conn, "Hard Techno")], "names": ["Hard Techno"]}
    ]
    assert [s["names"] for s in got["Conscious Hip-Hop/Boom Bap"]] == [["Hip-Hop"]]
    assert not conn.execute("SELECT 1 FROM track_genres WHERE track_id = ?", (song,)).fetchone()


def test_where_a_genre_comes_from(conn: sqlite3.Connection) -> None:  # noqa: F811
    r = genres.genre_detail(conn, gid(conn, "Trip-Hop"))["reference"]
    assert r["since"] == 1992 and r["country"] == ["United Kingdom"] and "hip-hop" in r["from"]
    assert r["url"].startswith("https://www.wikidata.org/wiki/Q")
    assert genres.genre_detail(conn, genres.create(conn, "My own thing"))["reference"] is None
