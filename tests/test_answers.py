"""Answers outlive their songs, and move to another library (D-114). Generated data only."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import answers, ear, genres, labels, values
from cratewise.core.library import add_root, remove_root
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, make_fp, noisy

Rows = list[tuple[Any, ...]]


def library(folder: Path, name: str = "Music") -> sqlite3.Connection:
    (folder / name).mkdir(parents=True)
    conn = open_database(folder / "db.sqlite3")
    add_root(conn, folder / name)
    genres.ensure_seeded(conn)
    labels.ensure_seeded(conn)
    return conn


def song(conn: sqlite3.Connection, folder: Path, n: int, file: str = "", **extra: Any) -> int:
    """Song number n: always the same sound (a little differently encoded), never the same path."""
    kw: dict[str, Any] = {
        "title": f"Song {n}",
        "artist": f"Artist {n}",
        "content_hash": f"{folder.name}{n}",
        "duration_s": 300.0 + n,
        "fingerprint": noisy(make_fp(n), 0.02, seed=len(folder.name) + n),
    }
    (root,) = conn.execute("SELECT max(id) FROM library_roots").fetchone()
    path = folder / "Music" / (file or f"{n}.mp3")
    return insert_track(conn, root, path, **(kw | extra))


def gid(conn: sqlite3.Connection, name: str) -> int:
    return genres.load_tree(conn).by_norm[genres.normalize(name)]


def said(conn: sqlite3.Connection) -> dict[str, Rows]:
    """Everything the user said, by title: the same in any library."""
    t = "JOIN tracks t ON t.id = x.track_id"
    return {
        "genres": conn.execute(
            f"SELECT t.title, g.name, x.status, x.created_at FROM track_genres x {t}"
            " JOIN genres g ON g.id = x.genre_id WHERE x.source = 'user' ORDER BY 1, 2"
        ).fetchall(),
        "labels": conn.execute(
            f"SELECT t.title, l.name, x.status FROM track_labels x {t}"
            " JOIN labels l ON l.id = x.label_id WHERE x.source = 'user' ORDER BY 1, 2"
        ).fetchall(),
        "values": conn.execute(
            f"SELECT t.title, x.field, x.value FROM track_values x {t}"
            " WHERE x.source = 'user' ORDER BY 1, 2"
        ).fetchall(),
        "compared": conn.execute(
            "SELECT l.title, r.title, c.answer, c.again, coalesce(s.name, c.scale) FROM"
            " comparisons c JOIN tracks l ON l.id = c.left_id JOIN tracks r ON r.id = c.right_id"
            " LEFT JOIN ear_scales s ON s.key = c.scale ORDER BY c.id"
        ).fetchall(),
    }


def plain(d: dict[str, Rows]) -> dict[str, Rows]:
    return {k: [tuple(r) for r in v] for k, v in d.items()}


@pytest.fixture
def mine(tmp_path: Path) -> sqlite3.Connection:
    folder = tmp_path / "old"
    conn = library(folder)
    ids = [song(conn, folder, n) for n in range(1, 7)]
    mystic = genres.create(conn, "Mystic Dub", [gid(conn, "Techno")], ["Dub from beyond"])
    genres.set_track_genre(conn, ids[:2], mystic, "accepted")
    genres.set_track_genre(conn, ids[1:3], gid(conn, "House"), "rejected")
    (label,) = conn.execute("SELECT min(id) FROM labels").fetchone()
    labels.set_label(conn, ids[:1], label, "accepted")
    values.set_user_value(conn, ids[3:4], "year", "1997")
    values.set_user_value(conn, ids[3:4], "label", "")  # "has none" is an answer too
    foggy = ear.add(conn, "Foggy")
    ear.answer(conn, foggy, ids[0], ids[4], "left")
    ear.answer(conn, foggy, ids[4], ids[0], "same")
    ear.answer(conn, "peak", ids[4], ids[5], "right")
    return conn


def test_a_forgotten_folder_gives_everything_back(mine: sqlite3.Connection, tmp_path: Path) -> None:
    before = plain(said(mine))
    assert all(before.values())
    remove_root(mine, 1)
    assert not any(said(mine).values())
    assert answers.waiting(mine) == 6
    # The same music in another folder, with other names, tags and encoding.
    new = tmp_path / "new"
    (new / "Music").mkdir(parents=True)
    add_root(mine, new / "Music")
    for n in range(1, 5):
        song(mine, new, n, f"tidy/x{n}.flac")
    song(mine, new, 99)  # a stranger
    assert answers.bring_back(mine)["songs"] == 4
    now = plain(said(mine))
    assert now["genres"] == before["genres"]
    assert now["labels"] == before["labels"]
    assert now["values"] == before["values"]
    assert now["compared"] == []  # song 5 and 6 are still missing
    song(mine, new, 5)
    song(mine, new, 6)
    answers.bring_back(mine)
    assert plain(said(mine)) == before
    assert mine.execute("SELECT COUNT(*) FROM kept_songs").fetchone()[0] == 0


def test_unchanged_files_need_no_listening(mine: sqlite3.Connection, tmp_path: Path) -> None:
    before = plain(said(mine))
    remove_root(mine, 1)
    add_root(mine, tmp_path / "old" / "Music")
    for n in range(1, 7):
        t = song(mine, tmp_path / "old", n)
        mine.execute("UPDATE tracks SET fingerprint = NULL WHERE id = ?", (t,))
    answers.bring_back(mine, sound=False)
    assert plain(said(mine)) == before


def test_only_one_folder_goes(mine: sqlite3.Connection, tmp_path: Path) -> None:
    """A comparison between a song that goes and one that stays."""
    other = tmp_path / "other"
    (other / "Music").mkdir(parents=True)
    add_root(mine, other / "Music")
    stays = song(mine, other, 7)
    ear.answer(mine, "peak", 1, stays, "left")
    remove_root(mine, 1)
    song(mine, other, 1)
    answers.bring_back(mine)
    assert ("Song 1", "Song 7", "left", 0, "peak") in plain(said(mine))["compared"]


def test_a_newer_answer_wins(mine: sqlite3.Connection, tmp_path: Path) -> None:
    remove_root(mine, 1)
    add_root(mine, tmp_path / "old" / "Music")
    t = song(mine, tmp_path / "old", 1)
    genres.set_track_genre(mine, [t], gid(mine, "Mystic Dub"), "rejected")
    answers.bring_back(mine)
    assert [tuple(r)[1:3] for r in said(mine)["genres"]] == [("Mystic Dub", "rejected")]


def test_same_name_other_sound_is_another_song(mine: sqlite3.Connection, tmp_path: Path) -> None:
    remove_root(mine, 1)
    add_root(mine, tmp_path / "old" / "Music")
    song(mine, tmp_path / "old", 50, title="Song 1", artist="Artist 1", duration_s=301.0)
    assert answers.bring_back(mine) == {"songs": 0, "comparisons": 0}


def test_merged_while_waiting(mine: sqlite3.Connection, tmp_path: Path) -> None:
    remove_root(mine, 1)
    genres.merge(mine, gid(mine, "Mystic Dub"), gid(mine, "Techno"))
    add_root(mine, tmp_path / "old" / "Music")
    song(mine, tmp_path / "old", 1)
    answers.bring_back(mine)
    assert [tuple(r)[:3] for r in said(mine)["genres"]] == [("Song 1", "Techno", "accepted")]


def tree(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    t = genres.load_tree(conn)
    return {(t.names[c], t.names[p]) for c, ps in t.parents.items() for p in ps}


def test_a_file_moves_everything_to_an_empty_library(
    mine: sqlite3.Connection, tmp_path: Path
) -> None:
    genres.delete(mine, gid(mine, "Trance"))  # my tree has no Trance
    genres.set_mapping(mine, "tag", "weird tag", [gid(mine, "Mystic Dub")])
    before, was = plain(said(mine)), mine.total_changes
    raw = json.dumps(answers.export(mine)).encode()
    assert plain(said(mine)) == before and answers.waiting(mine) == 0
    assert mine.total_changes >= was and not mine.in_transaction
    assert str(tmp_path).encode() not in raw and b"1.mp3" not in raw  # no paths

    new = tmp_path / "new"
    conn = library(new)
    got = answers.load(conn, raw)  # before any song is there
    assert (got["tree"], got["songs"], got["found"], got["waiting"]) == ("taken", 6, 0, 6)
    assert tree(conn) == tree(mine)
    assert "trance" not in genres.load_tree(conn).by_norm
    for n in range(1, 7):
        song(conn, new, n, f"{n}/other.flac")
    answers.bring_back(conn)
    assert plain(said(conn)) == before
    # Again: nothing doubles, and nothing is thrown away.
    again = answers.load(conn, raw)
    assert again["tree"] == "added" and again["waiting"] == 0
    assert plain(said(conn)) == before
    assert json.loads(raw)["genres"] == answers.export(conn)["genres"]


def test_a_tree_somebody_worked_on_only_grows(mine: sqlite3.Connection, tmp_path: Path) -> None:
    raw = json.dumps(answers.export(mine)).encode()
    conn = library(tmp_path / "new")
    genres.create(conn, "Kitchen House", [gid(conn, "House")])
    before = tree(conn)
    assert answers.load(conn, raw)["tree"] == "added"
    assert tree(conn) == before | {("Mystic Dub", "Techno")}


def test_a_waiting_file_twice_waits_once(mine: sqlite3.Connection, tmp_path: Path) -> None:
    raw = json.dumps(answers.export(mine)).encode()
    conn = library(tmp_path / "new")
    answers.load(conn, raw)
    assert answers.load(conn, raw)["waiting"] == 6
    assert answers.export(conn)["comparisons"] == json.loads(raw)["comparisons"]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"format": "x"}, "not a file"),
        ({"version": 9}, "newer"),
        ({"songs": 3}, "damaged"),
        ({"genres": [{"name": "A", "parents": ["B"]}]}, "tree"),
        (
            {"genres": [{"name": "A", "parents": ["B"]}, {"name": "B", "parents": ["A"]}]},
            "circle",
        ),
        ({"songs": []}, "no song"),
    ],
)
def test_a_bad_file_changes_nothing(
    mine: sqlite3.Connection, tmp_path: Path, change: dict[str, Any], why: str
) -> None:
    raw = json.dumps(answers.export(mine) | change).encode()
    conn = library(tmp_path / "new")
    was = conn.total_changes
    with pytest.raises(answers.AnswersError, match=why):
        answers.load(conn, raw)
    assert conn.total_changes == was
    with pytest.raises(answers.AnswersError):
        answers.load(conn, b"\xff\x00 nonsense")


def test_api(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    app = create_app(paths=paths)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as c:
        assert c.get("/api/answers").json()["waiting"] == 0
        file = c.get("/api/answers/file")
        assert "attachment" in file.headers["content-disposition"]

        def take(body: bytes) -> dict[str, Any]:
            job = c.post("/api/answers/open", content=body).json()["job_id"]
            for _ in range(400):
                got = c.get(f"/api/jobs/{job}").json()
                if got["status"] not in ("queued", "running"):
                    return dict(got["result"])
                __import__("time").sleep(0.05)
            raise AssertionError("the job never ended")

        assert take(file.content)["tree"] == "taken"
        assert "not a file" in take(b"[]")["why"]
        assert (paths.data_dir / "backups" / "cratewise-before-answers.sqlite3").is_file()
        assert not list((paths.data_dir / "answers-inbox").iterdir())
