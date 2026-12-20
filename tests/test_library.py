import sqlite3
import sys
from pathlib import Path

import pytest

from cratewise.core.library import (
    RootError,
    add_root,
    find_root,
    library_status,
    list_roots,
    remove_root,
)
from cratewise.db import open_database, utc_now


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return open_database(tmp_path / "app" / "db.sqlite3")


@pytest.fixture
def music(tmp_path: Path) -> Path:
    d = tmp_path / "Music"
    d.mkdir()
    return d


def test_add_and_list(conn: sqlite3.Connection, music: Path) -> None:
    root = add_root(conn, music)
    assert root.path == str(music)
    assert [r.path for r in list_roots(conn)] == [str(music)]
    assert root.track_count == 0


def test_adding_never_touches_the_folder(conn: sqlite3.Connection, music: Path) -> None:
    (music / "a.mp3").write_bytes(b"x")
    before = sorted((p.name, p.stat().st_mtime_ns) for p in music.iterdir())
    add_root(conn, music)
    assert sorted((p.name, p.stat().st_mtime_ns) for p in music.iterdir()) == before


def test_unicode_folder(conn: sqlite3.Connection, tmp_path: Path) -> None:
    d = tmp_path / "Mùsik – Ø 坂本 🎧"
    d.mkdir()
    assert add_root(conn, d).path == str(d)


def test_missing_folder_is_refused(conn: sqlite3.Connection, tmp_path: Path) -> None:
    with pytest.raises(RootError, match="not found"):
        add_root(conn, tmp_path / "nope")


def test_file_is_refused(conn: sqlite3.Connection, tmp_path: Path) -> None:
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x")
    with pytest.raises(RootError, match="not a folder"):
        add_root(conn, f)


def test_same_folder_twice_is_refused(conn: sqlite3.Connection, music: Path) -> None:
    add_root(conn, music)
    with pytest.raises(RootError, match="Already"):
        add_root(conn, str(music) + "/")


@pytest.mark.skipif(sys.platform == "linux", reason="Linux paths are case-sensitive")
def test_same_folder_different_case_is_refused(conn: sqlite3.Connection, music: Path) -> None:
    add_root(conn, music)
    with pytest.raises(RootError, match="Already"):
        add_root(conn, str(music).upper())


def test_nested_folders_are_refused(conn: sqlite3.Connection, music: Path) -> None:
    sub = music / "House"
    sub.mkdir()
    add_root(conn, music)
    with pytest.raises(RootError, match="inside"):
        add_root(conn, sub)


def test_parent_of_existing_root_is_refused(conn: sqlite3.Connection, music: Path) -> None:
    sub = music / "House"
    sub.mkdir()
    add_root(conn, sub)
    with pytest.raises(RootError, match="contains"):
        add_root(conn, music)


def test_sibling_with_common_prefix_is_allowed(conn: sqlite3.Connection, tmp_path: Path) -> None:
    (tmp_path / "Music").mkdir()
    (tmp_path / "Music2").mkdir()
    add_root(conn, tmp_path / "Music")
    add_root(conn, tmp_path / "Music2")
    assert len(list_roots(conn)) == 2


def test_relative_path_is_made_absolute(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(music.parent)
    assert add_root(conn, "Music").path == str(music)


def test_find_and_remove(conn: sqlite3.Connection, music: Path) -> None:
    root = add_root(conn, music)
    conn.execute(
        "INSERT INTO tracks (root_id, path, path_key, status) VALUES (?, ?, ?, 'present')",
        (root.id, str(music / "a.mp3"), "k"),
    )
    found = find_root(conn, str(root.id))
    assert found is not None and found.track_count == 1
    assert find_root(conn, str(music)) == found
    assert find_root(conn, "999") is None
    assert remove_root(conn, root.id) == 1
    assert list_roots(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0


def test_remove_unknown_root(conn: sqlite3.Connection) -> None:
    with pytest.raises(RootError):
        remove_root(conn, 5)


def test_status_counts(conn: sqlite3.Connection, music: Path) -> None:
    assert library_status(conn).roots == 0
    root = add_root(conn, music)
    for i, status in enumerate(["present", "present", "missing", "cloud_only"]):
        conn.execute(
            "INSERT INTO tracks (root_id, path, path_key, status, first_seen_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (root.id, f"p{i}", f"k{i}", status, utc_now()),
        )
    st = library_status(conn)
    assert st.roots == 1
    assert st.tracks == 4
    assert st.tracks_by_status == {"cloud_only": 1, "missing": 1, "present": 2}
