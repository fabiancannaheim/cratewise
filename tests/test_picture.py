"""The landscape for others: what is in the page, and above all what isn't."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import dimensions, picture
from cratewise.core.tracks import TrackQuery
from cratewise.db import open_database

SECRET = "Geheim"


@pytest.fixture
def conn(isolated_app_home: Path) -> Iterator[sqlite3.Connection]:
    c = open_database(AppPaths.default().db_file)
    c.execute(
        "INSERT INTO library_roots (id, path, path_key, added_at) VALUES (1, ?, 'm', '')",
        (f"D:/{SECRET}",),
    )
    c.execute("DELETE FROM genre_parents")
    c.execute("DELETE FROM genres")
    c.executemany(
        "INSERT INTO genres (id, name, name_norm, created_at) VALUES (?, ?, lower(?), '')",
        [(1, "Techno", "Techno"), (2, "Dub Techno", "Dub Techno"), (3, "House", "House")],
    )
    c.execute("INSERT INTO genre_parents (child_id, parent_id) VALUES (2, 1)")
    for n in range(1, 61):
        genre = ("Dub Techno, House", "House", None)[n % 3]
        mood = (120 + n % 10, (n % 10) / 10)
        c.execute(
            "INSERT INTO tracks (id, root_id, path, path_key, filename, status, artist, title,"
            " album, comment, bpm, energy, genre_names) VALUES (?, 1, ?, ?, ?, 'present', ?, ?, ?,"
            " ?, ?, ?, ?)",
            (n, f"D:/{SECRET}/{n}", f"m/{n}", f"{SECRET}{n}.mp3", *([SECRET] * 4), *mood, genre),
        )
    c.commit()
    yield c
    c.close()


FAMILIES = ((1, 4), (3, 0))


@pytest.fixture
def static(tmp_path: Path) -> Path:
    (tmp_path / "share").mkdir()
    (tmp_path / "share" / "viewer.js").write_text("go('</script><!--')", encoding="utf-8")
    return tmp_path


def test_the_same_land_as_in_the_app(conn: sqlite3.Connection) -> None:
    got = picture.collect(conn, picture.Wish())
    own = dimensions.land(conn, TrackQuery(), "bpm", "energy")
    (view,) = got["views"]  # nothing else is known about these songs
    assert (view["x"], view["y"]) == (own["x"], own["y"])

    def summed(cells: list[list[int]]) -> dict[tuple[int, int], int]:
        out: dict[tuple[int, int], int] = {}
        for i, j, n, _ in cells:
            out[i, j] = out.get((i, j), 0) + n
        return out

    assert summed(view["cells"]) == summed(own["cells"])
    assert got["songs"] == 60
    assert got["genres"] == []


def test_songs_belong_to_the_chosen_genre_above_theirs(conn: sqlite3.Connection) -> None:
    got = picture.collect(conn, picture.Wish(families=FAMILIES))
    assert got["genres"] == [{"name": "Techno", "color": 4}, {"name": "House", "color": 0}]
    of = [0, 0, 0]
    for _, _, n, g in got["views"][0]["cells"]:
        of[g] += n
    assert of == [20, 20, 20]


def test_without_numbers_nobody_can_count_the_songs(conn: sqlite3.Connection) -> None:
    got = picture.collect(conn, picture.Wish(numbers=False))
    assert got["songs"] is None
    assert max(c[2] for c in got["views"][0]["cells"]) == picture.FULL


def test_nothing_about_a_song_is_in_the_page(conn: sqlite3.Connection, static: Path) -> None:
    got = picture.collect(conn, picture.Wish(title="Mine", families=FAMILIES))
    text = picture.page(got, static).decode()
    assert SECRET not in text and ".mp3" not in text and "D:/" not in text
    inside = json.loads(_between(text, 'id="data">', "</script>"))
    # Something new in the page has to be decided, not to happen.
    assert set(inside) == {"version", "title", "light", "songs", "genres", "dims", "views"}
    assert set(inside["views"][0]) == {"key", "name", "x", "y", "cells"}
    assert all(set(d) == {"key", "name", "low", "high", "unit", "place"} for d in inside["dims"])


def _between(text: str, a: str, b: str) -> str:
    return text.split(a, 1)[1].split(b, 1)[0]


def test_a_title_cannot_break_out_of_the_page(conn: sqlite3.Connection, static: Path) -> None:
    bad = "</script><script>alert(1)</script>\n<!-- é ø 日本"
    text = picture.page(picture.collect(conn, picture.Wish(title=bad)), static).decode()
    assert "<script>alert" not in text
    assert text.count("<script") == 2 and text.count("</script>") == 2
    assert json.loads(_between(text, 'id="data">', "</script>"))["title"].startswith("</script>")


def test_the_page_forbids_the_internet_and_other_scripts(
    conn: sqlite3.Connection, static: Path
) -> None:
    text = picture.page(picture.collect(conn, picture.Wish()), static).decode()
    script = text.rsplit("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = _between(text, 'Policy" content="', '"')
    assert "default-src 'none'" in policy and f"script-src 'sha256-{digest}'" in policy
    assert "http" not in policy and "connect-src" not in policy


def test_few_songs_make_no_view(conn: sqlite3.Connection, static: Path) -> None:
    conn.execute("DELETE FROM tracks WHERE id > 5")
    got = picture.collect(conn, picture.Wish())
    assert got["views"] == got["offered"] == []
    with pytest.raises(picture.PictureError):
        picture.page(got, static)


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("My crate: 2026/27", "cratewise-my-crate-2026-27.html"),
        ("Zürich Nächte", "cratewise-zurich-nachte.html"),
        ("日本", "cratewise-library.html"),
        ("../../x", "cratewise-x.html"),
    ],
)
def test_file_names(title: str, name: str) -> None:
    assert picture.file_name(title) == name


def test_titles_are_one_short_line() -> None:
    assert picture.clean_title(" a\n\tb\x00\u202ec ") == "a b c"
    assert len(picture.clean_title("x" * 500)) == picture.MOST_TITLE


def test_the_api(conn: sqlite3.Connection, static: Path) -> None:
    (static / "index.html").write_text("<p>", encoding="utf-8")
    app = create_app(paths=AppPaths.default(), static_dir=static)
    client = TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"})
    body: dict[str, Any] = {"title": "Mine", "families": [{"id": 3, "color": 2}]}
    shown = client.post("/api/picture", json=body).json()
    assert [v["key"] for v in shown["offered"]] == ["tempo"]
    got = client.post("/api/picture/file", json=body)
    assert got.status_code == 200
    assert got.headers["content-disposition"] == 'attachment; filename="cratewise-mine.html"'
    assert re.search(r"<title>Mine</title>", got.text)
    none = client.post("/api/picture/file", json={**body, "views": []})
    assert none.status_code == 400 and "view" in none.json()["detail"]
    assert client.post("/api/picture", json={"paths": True}).status_code == 422
