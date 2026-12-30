"""Where the user's own genres are found in the world's words (D-128). Only generated data."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cratewise.core import answers, genre_address, genre_history, genres
from tests.test_genres import add, client, conn, gid, music  # noqa: F401 (fixtures)

WRITE = {"X-Cratewise": "1"}


def own(c: sqlite3.Connection, name: str, parent: str = "House") -> int:
    return genres.create(c, name, [gid(c, parent)])


def test_a_public_name_is_its_own_address(conn: sqlite3.Connection) -> None:  # noqa: F811
    here = genre_address.address(conn, gid(conn, "Deep House"))
    assert (here["kind"], here["names"], here["by"]) == ("same", ["Deep House"], "name")
    # Called something else, the old name is still how others find it.
    genres.update(conn, gid(conn, "Deep House"), name="Velvet")
    genres.add_alias(conn, gid(conn, "Velvet"), "Deep House")
    assert genre_address.words(conn, gid(conn, "Velvet")) == ["Deep House"]
    known = {n["name"]: n["known"] for n in genres.tree_payload(conn)["nodes"]}
    own(conn, "Morning Fog")
    assert known["Techno"]
    assert not next(
        n["known"] for n in genres.tree_payload(conn)["nodes"] if n["name"] == "Morning Fog"
    )


def test_suggested_from_what_the_world_calls_its_songs(
    conn: sqlite3.Connection,  # noqa: F811
    music: Path,  # noqa: F811
) -> None:
    fog = own(conn, "Morning Fog")
    assert genre_address.address(conn, fog)["hint"] == {
        "kind": "kind_of", "names": ["House"], "songs": 0, "of": 0,
    }  # fmt: skip
    for tag in ["Deep House"] * 4 + ["Techno"]:
        genres.set_track_genre(conn, [add(conn, music, tag)], fog, "accepted")
    said = genre_address.address(conn, fog)
    assert said["hint"] == {"kind": "kind_of", "names": ["Deep House"], "songs": 4, "of": 5}
    assert said["kind"] is None and genre_address.words(conn, fog) == []  # only suggested
    assert [(w["name"], w["songs"]) for w in said["world"]] == [("Deep House", 4), ("Techno", 1)]
    for _ in range(3):
        genres.set_track_genre(conn, [add(conn, music, "Techno")], fog, "accepted")
    hint = genre_address.address(conn, fog)["hint"]
    assert hint == {"kind": "mix", "names": ["Deep House", "Techno"], "songs": 8, "of": 8}


def test_said_undone_and_gone_with_its_genre(conn: sqlite3.Connection) -> None:  # noqa: F811
    fog = own(conn, "Morning Fog")
    genre_address.set_address(conn, fog, "mix", ["deep house", "Techno"])
    said = genre_address.address(conn, fog)
    assert (said["by"], said["names"]) == ("you", ["Deep House", "Techno"])
    genre_address.set_address(conn, fog, "mine")
    assert genre_address.address(conn, fog)["kind"] == "mine"
    genre_history.undo(conn, genre_history.latest(conn))
    assert genre_address.address(conn, fog)["kind"] == "mix"
    genres.delete(conn, fog)
    assert conn.execute("SELECT COUNT(*) FROM genre_addresses").fetchone()[0] == 0
    genre_history.undo(conn, genre_history.latest(conn))
    assert genre_address.words(conn, fog) == ["Deep House", "Techno"]
    genre_address.remove(conn, fog)
    assert genre_address.address(conn, fog)["by"] is None


@pytest.mark.parametrize(
    ("kind", "names"),
    [
        ("same", []),
        ("mine", ["House"]),
        ("mix", ["House"]),
        ("mix", ["House", "house"]),
        ("kind_of", ["Morning Fog"]),  # nobody else knows that one
        ("cousin", ["House"]),
    ],
)
def test_what_is_no_address(conn: sqlite3.Connection, kind: str, names: list[str]) -> None:  # noqa: F811
    fog = own(conn, "Morning Fog")
    with pytest.raises(genres.GenreError):
        genre_address.set_address(conn, fog, kind, names)
    assert genre_address.address(conn, fog)["by"] is None


def test_in_the_answers_file(conn: sqlite3.Connection) -> None:  # noqa: F811
    fog = own(conn, "Morning Fog")
    genre_address.set_address(conn, fog, "kind_of", ["Deep House"])
    doc = answers.export(conn)
    conn.execute("DELETE FROM genre_addresses")
    answers.load(conn, json.dumps(doc).encode())
    assert genre_address.words(conn, fog) == ["Deep House"]
    # What is said here is not overwritten by a file.
    genre_address.set_address(conn, fog, "mine")
    answers.load(conn, json.dumps(doc).encode())
    assert genre_address.address(conn, fog)["kind"] == "mine"
    doc["addresses"][0]["names"] = []
    with pytest.raises(answers.AnswersError):
        answers.parse(json.dumps(doc).encode())


def test_api(client: tuple[TestClient, int]) -> None:  # noqa: F811
    web, _ = client
    nodes = {n["name"]: n["id"] for n in web.get("/api/genres").json()["nodes"]}
    made = web.post(
        "/api/genres", json={"name": "Morning Fog", "parents": [nodes["House"]]}, headers=WRITE
    )
    fog = made.json()["id"]
    url = f"/api/genres/{fog}/address"
    assert (
        web.put(url, json={"kind": "kind_of", "names": ["Nonsense"]}, headers=WRITE).status_code
        == 400
    )
    assert (
        web.put(url, json={"kind": "kind_of", "names": ["House"]}, headers=WRITE).status_code == 200
    )
    assert web.get(f"/api/genres/{fog}").json()["address"]["names"] == ["House"]
    assert web.delete(url, headers=WRITE).status_code == 200
    assert (
        web.put("/api/genres/99999/address", json={"kind": "mine"}, headers=WRITE).status_code
        == 404
    )
