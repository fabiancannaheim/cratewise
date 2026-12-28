"""The shared folder: my file kept up to date, friends' files read, nothing else touched (M35)."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import friends, share
from cratewise.core import share_folder as sf
from cratewise.db import open_database

from .test_share import add


class Person:
    def __init__(self, home: Path, name: str) -> None:
        self.data = home / "data"
        self.data.mkdir(parents=True)
        (home / "music").mkdir()
        self.name = name
        self.conn: sqlite3.Connection = open_database(self.data / "a.sqlite3")
        self.conn.execute(
            "INSERT INTO library_roots (path, path_key, added_at) VALUES (?, ?, 'x')",
            (str(home / "music"), str(home / "music")),
        )
        self.song("One")

    def song(self, title: str) -> None:
        add(self.conn, f"{title}.mp3", self.name, title)
        self.conn.commit()

    def share(self, folder: Path) -> None:
        shown = share.collect(self.conn)
        file = f"{self.name}{share.SUFFIX}"
        sf.start(self.conn, folder, self.data, shown, self.name, file, True, [])

    def known(self) -> dict[str, int]:
        return {f["name"]: f["songs"] for f in friends.overview(self.conn)}

    def status(self) -> dict[str, Any]:
        return sf.status(self.conn)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "cloud").mkdir()
    return tmp_path / "cloud"


@pytest.fixture
def mira(tmp_path: Path) -> Person:
    return Person(tmp_path / "mira", "Mira")


@pytest.fixture
def oru(tmp_path: Path) -> Person:
    return Person(tmp_path / "oru", "Oru")


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def test_two_people_share_update_and_stop(mira: Person, oru: Person, folder: Path) -> None:
    (folder / "notes.txt").write_text("not ours", encoding="utf-8")
    mira.share(folder)
    oru.share(folder)
    assert names(folder) == ["Mira.cratewise-share", "Oru.cratewise-share", "notes.txt"]
    (found,) = oru.status()["found"]
    assert (found["name"], found["songs"]) == ("Mira", 1) and oru.known() == {}  # not by itself
    sf.add(oru.conn, found["file"])
    assert oru.known() == {"Mira": 1} and oru.status()["found"] == []

    mira.song("Two")
    sf.update(mira.conn)
    sf.look(oru.conn)
    assert oru.known() == {"Mira": 2}

    assert sf.stop(mira.conn) == "removed"
    assert names(folder) == ["Oru.cratewise-share", "notes.txt"]
    assert mira.status()["folder"] is None
    sf.look(oru.conn)
    assert oru.known() == {"Mira": 2}  # the last version stays
    assert oru.status()["gone"] == [friends.overview(oru.conn)[0]["id"]]


def test_my_file_is_written_only_when_something_changed(mira: Person, folder: Path) -> None:
    mira.share(folder)
    file = folder / "Mira.cratewise-share"
    before = file.read_bytes()
    sf.update(mira.conn)
    assert file.read_bytes() == before
    file.unlink()  # somebody cleaned up the folder
    sf.update(mira.conn)
    assert share.read(file)[0].serial == 2


def test_somebody_elses_file_is_never_written_over_or_removed(
    mira: Person, oru: Person, folder: Path
) -> None:
    oru.name = "Mira"
    oru.share(folder)
    theirs = (folder / "Mira.cratewise-share").read_bytes()
    mira.share(folder)
    assert (folder / "Mira.cratewise-share").read_bytes() == theirs and len(names(folder)) == 2
    mine = folder / mira.status()["file"]
    mine.write_bytes(theirs)
    assert sf.stop(mira.conn) == "kept" and mine.exists()


def test_damaged_and_doubled_files(mira: Person, oru: Person, folder: Path) -> None:
    mira.share(folder)
    file = folder / "Mira.cratewise-share"
    oru.share(folder)
    sf.add(oru.conn, file.name)
    old = file.read_bytes()
    mira.song("Two")
    sf.update(mira.conn)
    new = file.read_bytes()
    file.write_bytes(new[:-30])  # half synced
    sf.look(oru.conn)
    (problem,) = oru.status()["problems"]
    assert "damaged" in problem["why"] and problem["friend"] is not None
    assert oru.known() == {"Mira": 1} and oru.status()["gone"] == []
    file.write_bytes(new)
    (folder / "Mira (conflicted copy).cratewise-share").write_bytes(old)
    sf.look(oru.conn)
    assert oru.known() == {"Mira": 2}
    assert oru.status()["problems"] == [] and oru.status()["found"] == []


def test_a_folder_that_is_away(mira: Person, folder: Path) -> None:
    mira.share(folder)
    away = folder.with_name("away")
    folder.rename(away)
    sf.look(mira.conn)
    assert "can't be reached" in mira.status()["error"]
    sf.update(mira.conn)
    assert not folder.exists()  # never made anew
    assert sf.stop(mira.conn) == "later" and mira.status()["remove_later"] == 1
    away.rename(folder)
    sf.look(mira.conn)
    assert names(folder) == [] and mira.status()["remove_later"] == 0


def test_shared_again_before_the_old_file_was_removed(mira: Person, folder: Path) -> None:
    mira.share(folder)
    away = folder.with_name("away")
    folder.rename(away)
    assert sf.stop(mira.conn) == "later"
    away.rename(folder)
    mira.share(folder)
    sf.look(mira.conn)
    assert names(folder) == ["Mira.cratewise-share"]


def test_folders_that_are_refused(mira: Person, tmp_path: Path) -> None:
    for bad in (tmp_path / "mira" / "music", mira.data, tmp_path / "nowhere", Path("here")):
        with pytest.raises(share.ShareError):
            mira.share(bad)
    assert mira.status()["folder"] is None
    assert names(tmp_path / "mira" / "music") == []


def test_links_are_not_followed(mira: Person, oru: Person, folder: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    oru.share(other)
    try:
        (folder / "Oru.cratewise-share").symlink_to(other / "Oru.cratewise-share")
    except OSError:
        pytest.skip("this computer allows no links")
    mira.share(folder)
    assert mira.status()["found"] == []


def test_the_round_in_the_background(mira: Person, oru: Person, folder: Path) -> None:
    mira.share(folder)
    oru.share(folder)
    sf.add(oru.conn, "Mira.cratewise-share")
    mira.song("Two")
    db = Path(str(mira.conn.execute("PRAGMA database_list").fetchone()[2]))
    stopping = threading.Event()
    t = threading.Thread(target=sf.rounds, args=(db, stopping))
    t.start()
    for _ in range(100):
        if len(share.read(folder / "Mira.cratewise-share")[1].songs) == 2:
            break
        time.sleep(0.05)
    stopping.set()
    t.join(10)
    assert not t.is_alive()
    sf.look(oru.conn)
    assert oru.known() == {"Mira": 2}


def test_my_file_is_open_elsewhere_for_a_moment(mira: Person, folder: Path) -> None:
    """A sync program reads it: on Windows it can't be replaced until that is done."""
    mira.share(folder)
    mira.song("Two")
    file = folder / "Mira.cratewise-share"
    held = file.open("rb")
    timer = threading.Timer(0.4, held.close)
    timer.start()
    sf.update(mira.conn)
    timer.join()
    assert sf.status(mira.conn)["error"] is None
    assert len(share.read(file)[1].songs) == 2
    assert [p.name for p in folder.iterdir()] == [file.name]


def _locked(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Another program has the file: it is there, but can't be read."""
    real = share.read

    def read(file: Path) -> Any:
        if file.name == name:
            raise PermissionError(13, "in use")
        return real(file)

    monkeypatch.setattr(share, "read", read)


def test_sharing_ends_while_my_file_is_in_use(
    mira: Person, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mira.share(folder)
    with monkeypatch.context() as m:
        _locked(m, "Mira.cratewise-share")
        assert sf.stop(mira.conn) == "later"
        sf.look(mira.conn)  # still in use
        assert mira.status()["remove_later"] == 1 and len(names(folder)) == 1
    sf.look(mira.conn)
    assert mira.status()["remove_later"] == 0 and names(folder) == []


def test_a_friends_file_in_use_is_read_the_next_time(
    mira: Person, oru: Person, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mira.share(folder)
    oru.share(folder)
    sf.add(oru.conn, "Mira.cratewise-share")
    mira.song("Two")
    sf.update(mira.conn)
    with monkeypatch.context() as m:
        _locked(m, "Mira.cratewise-share")
        sf.look(oru.conn)
        assert oru.known() == {"Mira": 1} and len(oru.status()["problems"]) == 1
    sf.look(oru.conn)  # the file itself hasn't changed
    assert oru.known() == {"Mira": 2} and oru.status()["problems"] == []


def test_a_write_that_failed_is_said_and_tried_again(
    mira: Person, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mira.share(folder)
    mira.song("Two")
    tries: list[bool] = []
    seen: list[str | None] = []
    real, look = share.write, sf.look

    def write(*a: Any) -> None:
        tries.append(True)
        if len(tries) == 1:
            raise PermissionError(13, "in use")
        real(*a)

    def looked(conn: sqlite3.Connection) -> None:
        look(conn)
        seen.append(sf.status(conn)["error"])

    monkeypatch.setattr(share, "write", write)
    monkeypatch.setattr(sf, "look", looked)
    monkeypatch.setattr(sf, "LOOK_S", 0.02)
    db = Path(str(mira.conn.execute("PRAGMA database_list").fetchone()[2]))
    stopping = threading.Event()
    t = threading.Thread(target=sf.rounds, args=(db, stopping))
    t.start()
    for _ in range(200):
        if len(tries) > 1 and len(seen) > 3:
            break
        time.sleep(0.05)
    stopping.set()
    t.join(10)
    assert len(tries) == 2 and "tries again" in str(seen[1])  # the look after it keeps it
    assert mira.status()["error"] is None
    assert len(share.read(folder / "Mira.cratewise-share")[1].songs) == 2
