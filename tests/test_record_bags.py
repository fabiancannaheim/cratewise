"""Packing the music into a few record bags (D-132). Only generated data."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import genres, record_bags
from cratewise.core.library import add_root
from cratewise.db import open_database
from tests.test_genres import BASE, WRITE, add, conn, gid, music  # noqa: F401 (fixtures)

Row = dict[str, Any]


TAGS = {"Deep House": 20, "Tech House": 20, "Techno": 20, "Hip-Hop": 20, "Boom Bap": 8,
        "Minimal": 6, "Electronic": 10, "Instrumental": 3, "Zzyzx Core": 2}  # fmt: skip


@pytest.fixture
def lib(conn: sqlite3.Connection, music: Path) -> dict[str, list[int]]:  # noqa: F811
    return {tag: [add(conn, music, tag) for _ in range(n)] for tag, n in TAGS.items()}


@pytest.fixture
def app(isolated_app_home: Path, music: Path) -> Iterator[tuple[TestClient, sqlite3.Connection]]:  # noqa: F811
    """The same songs behind the API."""
    paths = AppPaths.default()
    c = open_database(paths.db_file)
    add_root(c, music)
    genres.ensure_seeded(c)
    for tag, n in TAGS.items():
        for _ in range(n):
            add(c, music, tag)
    with TestClient(create_app(paths=paths), base_url=BASE) as cl:
        yield cl, c
    c.close()


def shown(c: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in c.execute(
            "SELECT track_id, genre_id, shown FROM track_genres ORDER BY track_id, genre_id, shown"
        )
    ]


def tree(c: sqlite3.Connection) -> list[tuple[Any, ...]]:
    rows = c.execute("SELECT id, name, bag FROM genres ORDER BY id").fetchall()
    links = c.execute("SELECT * FROM genre_parents ORDER BY 1, 2").fetchall()
    return [tuple(r) for r in (*rows, *links)]


def plan_of(d: Row, bags: list[int] | None = None) -> Row:
    keys = d["levels"][d["level"]] if bags is None else bags
    return {
        "genres": [
            {"key": n["key"], "name": n["name"], "parents": n["parents"], "bag": n["key"] in keys}
            for n in d["nodes"]
        ],
        "words": [{**s, "to": w["to"]} for w in d["small"] for s in w["said"]],
        "same": [],
    }


def test_the_draft_knows_the_songs_and_the_facts(
    conn: sqlite3.Connection,  # noqa: F811
    lib: dict[str, list[int]],
) -> None:
    before = tree(conn), shown(conn)
    d = record_bags.draft(conn)
    assert (tree(conn), shown(conn)) == before  # a draft changes nothing
    nodes = {n["name"]: n for n in d["nodes"]}
    boom = nodes["Boom Bap"]
    assert boom["new"] and boom["parents"] == [gid(conn, "Hip-Hop")]
    assert boom["direct"] == sorted(lib["Boom Bap"])
    assert "Instrumental" in {w["name"] for w in d["left_out"]}
    assert "Zzyzx Core" in {w["name"] for w in d["unknown"]}
    assert [q["word"] for q in d["questions"]] == ["Minimal"]
    counts = [len(level) for level in d["levels"]]
    assert counts == sorted(counts) and 0 <= d["level"] < len(counts)


def test_packing_is_one_step_and_undo_is_exact(
    app: tuple[TestClient, sqlite3.Connection],
) -> None:
    client, db = app
    before = tree(db), shown(db)
    d = client.get("/api/record-bags").json()
    r = client.post("/api/record-bags", json=plan_of(d), headers=WRITE)
    assert r.status_code == 200, r.text
    assert r.json()["bags"] == len(d["levels"][d["level"]])
    boom = gid(db, "Boom Bap")
    with_it = {t for t, g, on in shown(db) if g == boom and on}
    assert len(with_it) == TAGS["Boom Bap"]
    assert client.get("/api/record-bags/status").json()["bags"] == r.json()["bags"]
    assert sorted(client.get("/api/record-bags").json()["bags"]) == sorted(
        row[0] for row in db.execute("SELECT id FROM genres WHERE bag = 1")
    )
    undone = client.post(f"/api/genres/history/{r.json()['step']}/undo", headers=WRITE)
    assert undone.status_code == 200, undone.text
    assert (tree(db), shown(db)) == before


def test_the_users_way_wins_over_what_is_usual(
    conn: sqlite3.Connection,  # noqa: F811
    lib: dict[str, list[int]],
) -> None:
    d = record_bags.draft(conn)
    plan = plan_of(d, [])
    for g in plan["genres"]:
        if g["name"] == "Tech House":
            g.update(parents=[gid(conn, "Techno")], bag=True)
    record_bags.apply(conn, plan)
    assert [
        r[0]
        for r in conn.execute(
            "SELECT parent_id FROM genre_parents WHERE child_id = ?", (gid(conn, "Tech House"),)
        )
    ] == [gid(conn, "Techno")]


@pytest.mark.parametrize(
    "bad",
    [
        {"genres": [{"key": 999999, "name": "X", "parents": [], "bag": True}]},
        {"genres": [{"key": -1, "name": "A", "parents": [-2], "bag": False},
                    {"key": -2, "name": "B", "parents": [-1], "bag": False}]},
    ],
)  # fmt: skip
def test_a_plan_that_makes_no_sense_changes_nothing(
    app: tuple[TestClient, sqlite3.Connection],
    bad: Row,
) -> None:
    client, db = app
    before = tree(db), shown(db)
    r = client.post("/api/record-bags", json={"words": [], "same": [], **bad}, headers=WRITE)
    assert r.status_code in (400, 404, 409, 422), r.text
    assert (tree(db), shown(db)) == before


def test_an_empty_library(conn: sqlite3.Connection) -> None:  # noqa: F811
    d = record_bags.draft(conn)
    assert d["total"] == 0 and not any(n["direct"] for n in d["nodes"])
    assert record_bags.status(conn)["songs"] == 0


def bags_of(d: Row, level: int | None = None) -> set[str]:
    name = {n["key"]: n["name"] for n in d["nodes"]}
    return {name[k] for k in d["levels"][d["level"] if level is None else level]}


def test_it_starts_with_the_mother_genres(
    conn: sqlite3.Connection,  # noqa: F811
    lib: dict[str, list[int]],
) -> None:
    """No song is called just "House", and there are more Deep House songs than anything (D-152)."""
    d = record_bags.draft(conn)
    assert bags_of(d) == {"House", "Techno", "Hip-Hop", "Electronic"}
    assert {"Deep House", "Tech House"} <= bags_of(d, -1)
    house = next(n for n in d["nodes"] if n["name"] == "House")
    assert house["mother"] and "Chicago" in house["what"]
    assert not next(n for n in d["nodes"] if n["name"] == "Deep House")["mother"]


def test_fewer_bags_keep_the_biggest_genres(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    """Not "Electronic" and "Hip-Hop & R&B", which say nothing (D-159)."""
    many = {"House": 40, "Techno": 30, "Hip-Hop": 25, "Trip-Hop": 15, "Trance": 8, "Pop": 6}
    for tag, n in many.items():
        for _ in range(n):
            add(conn, music, tag)
    d = record_bags.draft(conn)
    assert bags_of(d) == {"House", "Techno", "Hip-Hop", "Downtempo", "Trance", "Pop"}
    fewer = [bags_of(d, i) for i in range(d["level"])]
    assert fewer == [
        {"House", "Techno", "Electronic"},  # the rest of it: "Other Electronic"
        {"House", "Techno", "Hip-Hop", "Electronic"},
        {"House", "Techno", "Hip-Hop", "Downtempo", "Trance"},
    ]
    # Whatever the bags are, the wider genre stays above them in the tree.
    record_bags.apply(conn, plan_of(d))
    above = {(p, c) for p, c in conn.execute("SELECT parent_id, child_id FROM genre_parents")}
    for name in ("House", "Techno", "Downtempo"):
        assert (gid(conn, "Electronic"), gid(conn, name)) in above


def test_a_genre_the_user_does_not_use_becomes_part_of_its_bag(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    for tag in ("House", "Techno", "Melodic House & Techno"):
        songs = [add(conn, music, tag) for _ in range(12)]
    plan = plan_of(record_bags.draft(conn))
    house, melodic = gid(conn, "House"), gid(conn, "Melodic House & Techno")
    next(g for g in plan["genres"] if g["key"] == melodic)["parents"] = [house]
    record_bags.apply(conn, {**plan, "same": [(melodic, house)]})
    assert {g for t, g, on in shown(conn) if t in songs and on} == {house}
    above = conn.execute("SELECT parent_id FROM genre_parents WHERE child_id = ?", (house,))
    assert [r[0] for r in above] == [gid(conn, "Electronic")]  # not below Techno
    new = add(conn, music, "Melodic House & Techno")  # the next download, too
    genres.recompute(conn)
    assert {g for t, g, on in shown(conn) if t == new and on} == {house}


def test_mother_genres_nobody_named_come_along(conn: sqlite3.Connection, music: Path) -> None:  # noqa: F811
    """Three finer genres with too few songs each are still Rock, Metal and Jazz."""
    tags = ("Grunge", "Shoegaze", "Thrash Metal", "Black Metal", "Bebop", "Hard Bop")
    songs = {t: [add(conn, music, t) for _ in range(3)] for t in tags}
    d = record_bags.draft(conn)
    assert bags_of(d) == {"Rock", "Metal", "Jazz"}
    record_bags.apply(conn, plan_of(d))
    metal = gid(conn, "Metal")
    assert {t for t, g, on in shown(conn) if g == metal and on} == {
        *songs["Thrash Metal"], *songs["Black Metal"],
    }  # fmt: skip


def test_a_mother_genre_with_few_songs_waits_outside(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    for tag, n in {"Deep House": 20, "Trance": 2}.items():
        for _ in range(n):
            add(conn, music, tag)
    d = record_bags.draft(conn)
    assert bags_of(d) == {"House"}
    assert next(n for n in d["nodes"] if n["name"] == "Trance")["mother"]
