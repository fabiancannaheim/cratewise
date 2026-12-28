"""Genre questions from the library, and "what got filled" (M24)."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.sound import pack
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import genre_hints, genres, values
from cratewise.core.library import add_root
from cratewise.core.sound import COLUMNS, Sound
from cratewise.core.stats import library_filled
from cratewise.db import open_database, transaction
from tests.cleanup_helpers import insert_track, write_file

_n = 0


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "db.sqlite3")
    (tmp_path / "Music").mkdir()
    add_root(c, tmp_path / "Music")
    genres.ensure_seeded(c)
    return c


def add(conn: sqlite3.Connection, tag: str | None, **fields: Any) -> int:
    global _n
    _n += 1
    root = Path(conn.execute("SELECT path FROM library_roots").fetchone()[0])
    fields = {"title": f"Song {_n}", "artist": f"Artist {_n}", **fields}
    tid = insert_track(conn, 1, write_file(root / f"{_n}.mp3", b"x"), root=root, genre_tag=tag,
                       **fields)  # fmt: skip
    with transaction(conn):
        genres.recompute(conn, [tid])
    return tid


def asked(conn: sqlite3.Connection, tid: int) -> list[tuple[str, str]]:
    return [(s["name"], s["raw_name"]) for s in genres.track_genres(conn, tid)["suggestions"]]


def gid(conn: sqlite3.Connection, name: str) -> int:
    return int(conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()[0])


def hear(conn: sqlite3.Connection, tid: int, direction: int, styles: str = "[]") -> None:
    e = np.full(1280, 0.01, np.float32)
    e[direction] = 1.0
    e[100 + tid % 1000] = 0.05
    blob = pack(Sound(embedding=e, styles=np.zeros(400, np.float32),
                      themes=np.zeros(56, np.float32),
                      values=dict.fromkeys(COLUMNS, 0.5)))  # fmt: skip
    conn.execute("INSERT INTO track_blobs VALUES (?, 'sound', ?)", (tid, blob))
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at, extra)"
        " VALUES (?, 'sound', 1, 'ok', ?, ?)",
        (tid, f"2026-01-01T{tid:06}", f'{{"styles": {styles}}}'),
    )


def test_the_surest_reason_comes_first(conn: sqlite3.Connection) -> None:
    add(conn, "Deep House", title="Same", artist="A", mix="Dub")
    for _ in range(2):
        add(conn, "Techno", artist="A")
        add(conn, "Tech House", label="Kiez")
    add(conn, "Afro House", album="Sun", label="Kiez")
    copy = add(conn, "Electronic", title="Same", artist="A", mix="Dub", label="Kiez")
    album = add(conn, None, album="Sun", label="Kiez")
    artist = add(conn, "Electronic", artist="A")
    label = add(conn, "Electronic", label="Kiez")
    alone = add(conn, "Electronic", artist="Nobody")
    known = add(conn, "House", label="Kiez 2")
    assert genre_hints.suggest(conn) == 4
    assert asked(conn, copy) == [("Deep House", "copy")]
    assert asked(conn, album) == [("Afro House", "album")]
    assert asked(conn, artist) == [("Techno", "artist")]
    assert asked(conn, label) == [("Tech House", "label")]
    assert asked(conn, alone) == asked(conn, known) == []
    # Only questions: nothing is shown before a yes.
    assert conn.execute("SELECT genre_names FROM tracks WHERE id=?", (artist,)).fetchone()[0] == (
        "Electronic"
    )
    assert genre_hints.suggest(conn) == 4  # again: the same


def test_one_song_is_no_majority(conn: sqlite3.Connection) -> None:
    """Two files of one song, or an even split, say nothing about the artist."""
    for _ in range(2):
        add(conn, "Techno", artist="B", title="Twice")
    one = add(conn, "Electronic", artist="B")
    add(conn, "Techno", artist="C")
    add(conn, "Deep House", artist="C")
    split = add(conn, "Electronic", artist="C")
    add(conn, "Techno", artist="Unknown Artist")
    add(conn, "Techno", artist="Unknown Artist")
    junk = add(conn, "Electronic", artist="Unknown Artist")
    assert genre_hints.suggest(conn) == 0
    assert asked(conn, one) == asked(conn, split) == asked(conn, junk) == []


def test_answers_are_kept(conn: sqlite3.Connection) -> None:
    for _ in range(3):
        add(conn, "Deep House", artist="A")
    yes, no = add(conn, "Electronic", artist="A"), add(conn, "Electronic", artist="A")
    genre_hints.suggest(conn)
    genres.set_track_genre(conn, [yes], gid(conn, "Deep House"), "accepted")
    genres.set_track_genre(conn, [no], gid(conn, "House"), "rejected")  # and all below it
    assert asked(conn, yes) == asked(conn, no) == []
    assert genre_hints.suggest(conn) == 0
    assert asked(conn, no) == []
    # A normal recompute (after an analysis) keeps open questions.
    third = add(conn, "Electronic", artist="A")
    genre_hints.suggest(conn)
    genres.recompute(conn)
    assert asked(conn, third) == [("Deep House", "artist")]
    conn.execute("UPDATE tracks SET genre_tag = 'Techno' WHERE id = ?", (third,))
    genres.recompute(conn)
    assert asked(conn, third) == []


def test_sounds_like_the_users_own(conn: sqlite3.Connection) -> None:
    for i in range(12):
        hear(conn, add(conn, "Deep House"), 1)
        hear(conn, add(conn, "Techno"), 2)
        if i < 2:
            hear(conn, add(conn, "Electronic"), 1)
    mine = add(conn, "Electronic")
    hear(conn, mine, 2, '[["Trance", 0.4]]')
    with transaction(conn):
        genres.recompute(conn)
    assert asked(conn, mine) == [("Trance", "Trance")]
    genre_hints.suggest(conn)
    assert asked(conn, mine) == [("Techno", "sound")]  # one question, the better one


def test_a_wider_genre_when_no_style_is_clear(conn: sqlite3.Connection) -> None:
    styles = '[["Deep House", 0.28], ["Tech House", 0.26], ["Techno", 0.1]]'
    vague, known = add(conn, "Electronic"), add(conn, "House")
    for t in (vague, known):
        hear(conn, t, 1, styles)
    with transaction(conn):
        genres.recompute(conn)
    assert asked(conn, vague) == [("House", "House")]
    assert asked(conn, known) == []


def test_filled(conn: sqlite3.Connection) -> None:
    def track(**tags: Any) -> int:
        return add(conn, tags.pop("genre", None), **{f"tag_{k}": v for k, v in tags.items()})

    a = track(artist="A", title="T", label="Kompakt", genre="Techno")
    b = track(artist="Unknown Artist", title="T2", genre="Electronic")
    c = track(artist="C", title="T3")
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra) VALUES"
        " (?, 'tags', 1, 'ok', ?)",
        (c, '{"from_filename": ["artist", "title"]}'),
    )
    values.add_found(conn, b, "label", "Ostgut", "discogs", "auto")
    values.add_found(conn, c, "label", "Maybe", "copy", "review")
    values.set_user_value(conn, [a], "label", "Kompakt Extra")  # a correction, not a gap
    values.set_user_value(conn, [b], "year", "2012")
    values.refresh_shown(conn)
    genres.set_track_genre(conn, [c], gid(conn, "Deep House"), "accepted")
    rows = {r["field"]: r for r in library_filled(conn)}

    def row(f: str) -> tuple[Any, ...]:
        r = rows[f]
        assert r["file"] + sum(r["filled"].values()) + r["missing"] == r["total"] == 3
        return r["file"], r["filled"], r["missing"], r["waiting"]

    assert row("artist") == (1, {"filename": 1}, 1, 0)
    assert row("label") == (1, {"discogs": 1}, 1, 1)
    assert row("year") == (0, {"user": 1}, 2, 0)
    assert row("genre") == (1, {"user": 1}, 1, 0)


def test_api(isolated_app_home: Path, tmp_path: Path) -> None:
    paths = AppPaths.default()
    conn = open_database(paths.db_file)
    (tmp_path / "M").mkdir()
    add_root(conn, tmp_path / "M")
    genres.ensure_seeded(conn)
    for _ in range(2):
        add(conn, "Techno", artist="A")
    add(conn, "Electronic", artist="A")
    conn.close()
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1:8765") as c:
        job = c.post("/api/jobs", headers={"X-Cratewise": "1"}, json={"kind": "genre_hints"}).json()
        for _ in range(200):
            j = c.get(f"/api/jobs/{job['id']}").json()
            if j["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        assert (j["status"], j["result"]) == ("completed", {"genre_questions": 1})
        assert c.get("/api/genres/suggestions").json()["items"][0]["raw_name"] == "artist"
        genre = c.get("/api/stats/filled").json()[-1]
        assert (genre["file"], genre["missing"], genre["waiting"]) == (2, 1, 1)


def test_the_overview_counts_every_spelling_once() -> None:
    from cratewise.core.stats import _top

    assert _top(["Techno", "techno", "Techno", "ÉLAN", "élan", "", None]) == [
        {"value": "Techno", "n": 3}, {"value": "ÉLAN", "n": 2},
    ]  # fmt: skip
