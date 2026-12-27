"""Switching from one music folder to others: answers move along, files are only read."""

from __future__ import annotations

import random
import shutil
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths, Config
from cratewise.core import genres
from cratewise.core.jobs import JobCancelled, create_job, get_job, run_job
from cratewise.core.library import RootError, add_root, check_switch, list_roots
from cratewise.core.scanner import scan
from cratewise.db import open_database

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}
NAMES = ["a.mp3", "bé.flac", "only here.mp3"]


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def conn(paths: AppPaths) -> Iterator[sqlite3.Connection]:
    c = open_database(paths.db_file)
    yield c
    c.close()


@pytest.fixture
def test_copy(tmp_path: Path) -> Path:
    rng = random.Random(3)
    folder = tmp_path / "test copy"
    folder.mkdir()
    for name in NAMES:
        (folder / name).write_bytes(rng.randbytes(3000))
    return folder


@pytest.fixture
def real(tmp_path: Path, test_copy: Path) -> Path:
    """Two of the three files, elsewhere and one renamed, plus one the test copy hasn't."""
    folder = tmp_path / "Real"
    (folder / "House").mkdir(parents=True)
    shutil.copy2(test_copy / "a.mp3", folder / "House" / "renamed.mp3")
    shutil.copy2(test_copy / "bé.flac", folder / "bé.flac")
    (folder / "new.mp3").write_bytes(b"new" * 900)
    return folder


def tracks(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {r["filename"]: dict(r) for r in conn.execute("SELECT * FROM tracks")}


def switch(conn: sqlite3.Connection, old: int, *to: Path) -> dict[str, Any]:
    job = create_job(conn, "switch", {"replace": old, "paths": [str(p) for p in to]})
    run_job(conn, job, Config())
    out = get_job(conn, job)
    assert out is not None
    return out


def snapshot(*folders: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p): (p.read_bytes(), p.stat().st_mtime_ns)
        for f in folders
        for p in f.rglob("*")
        if p.is_file()
    }


def database(conn: sqlite3.Connection) -> list[Any]:
    return [
        [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")]
        for t in ("tracks", "library_roots")
    ]


def test_answers_move_along(conn: sqlite3.Connection, test_copy: Path, real: Path) -> None:
    old = add_root(conn, test_copy)
    scan(conn)
    genres.ensure_seeded(conn)
    before = tracks(conn)
    genre = conn.execute("SELECT id FROM genres WHERE name = 'Deep House'").fetchone()[0]
    genres.set_track_genre(conn, [before["a.mp3"]["id"]], genre, "accepted")
    files = snapshot(test_copy, real)

    job = switch(conn, old.id, real)

    assert job["status"] == "completed", job["message"]
    res = job["result"]
    assert (res["moved"], res["new"], res["left_behind"]) == (2, 1, 1)
    now = tracks(conn)
    assert now["renamed.mp3"]["id"] == before["a.mp3"]["id"]
    assert now["renamed.mp3"]["genre_names"] == "Deep House"
    assert now["bé.flac"]["id"] == before["bé.flac"]["id"]
    assert now["only here.mp3"]["status"] == "missing"
    assert sum(t["status"] == "present" for t in now.values()) == 3
    assert {r.path: r.enabled for r in list_roots(conn)} == {
        str(test_copy): False,
        str(real): True,
    }
    assert snapshot(test_copy, real) == files
    # An ordinary scan afterwards finds nothing to do.
    again = scan(conn)
    assert (again.new, again.moved, again.now_missing, again.unchanged) == (0, 0, 0, 3)


def test_and_back_again(conn: sqlite3.Connection, test_copy: Path, real: Path) -> None:
    old = add_root(conn, test_copy)
    scan(conn)
    ids = {n: t["id"] for n, t in tracks(conn).items()}
    switch(conn, old.id, real)
    new = next(r for r in list_roots(conn) if r.enabled)
    assert switch(conn, new.id, test_copy)["status"] == "completed"
    now = {n: t["id"] for n, t in tracks(conn).items() if t["status"] == "present"}
    assert now == ids


def test_several_new_folders(conn: sqlite3.Connection, test_copy: Path, real: Path) -> None:
    old = add_root(conn, test_copy)
    scan(conn)
    more = real.parent / "More"
    more.mkdir()
    shutil.copy2(test_copy / "only here.mp3", more / "x.mp3")
    res = switch(conn, old.id, real, more)["result"]
    assert (res["moved"], res["new"], res["left_behind"]) == (3, 1, 0)


def test_other_music_folders_are_left_alone(
    conn: sqlite3.Connection, tmp_path: Path, test_copy: Path, real: Path
) -> None:
    other = tmp_path / "Other"
    other.mkdir()
    shutil.copy2(real / "new.mp3", other / "same.mp3")
    old = add_root(conn, test_copy)
    add_root(conn, other)
    scan(conn)
    before = tracks(conn)["same.mp3"]
    assert switch(conn, old.id, real)["result"]["new"] == 1
    assert tracks(conn)["same.mp3"] == before


def test_quarantined_and_planned_files_stay(
    conn: sqlite3.Connection, test_copy: Path, real: Path
) -> None:
    old = add_root(conn, test_copy)
    scan(conn)
    t = tracks(conn)
    conn.execute("UPDATE tracks SET status='quarantined' WHERE id=?", (t["a.mp3"]["id"],))
    conn.execute(
        "INSERT INTO action_log (batch_id, action, track_id, src_path, dst_path, status,"
        " size_bytes, created_at) VALUES ('b', 'quarantine', ?, 'x', 'y', 'planned', 1, 'now')",
        (t["bé.flac"]["id"],),
    )
    res = switch(conn, old.id, real)["result"]
    assert (res["moved"], res["new"]) == (0, 3)
    kept = {r["id"]: r["path"] for r in conn.execute("SELECT id, path FROM tracks")}
    for name in ("a.mp3", "bé.flac"):
        assert kept[t[name]["id"]] == str(test_copy / name)


@pytest.mark.parametrize("how", ["cancelled", "empty", "crash"])
def test_a_switch_that_fails_changes_nothing(
    conn: sqlite3.Connection,
    test_copy: Path,
    real: Path,
    how: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cratewise.core import scanner

    old = add_root(conn, test_copy)
    scan(conn)
    before = database(conn)
    monkeypatch.setattr(scanner, "WRITE_BATCH", 1)
    target = real
    if how == "empty":
        target = real.parent / "Empty"
        target.mkdir()
    else:
        calls = 0
        whole = scanner.quick_hash

        def stop(path: Path, size: int) -> str:
            nonlocal calls
            calls += 1
            if calls == 3:
                raise JobCancelled if how == "cancelled" else RuntimeError("boom")
            return whole(path, size)

        monkeypatch.setattr(scanner, "quick_hash", stop)
    job = switch(conn, old.id, target)
    assert job["status"] == ("cancelled" if how == "cancelled" else "failed")
    assert database(conn) == before


def test_refusals(conn: sqlite3.Connection, tmp_path: Path, test_copy: Path, real: Path) -> None:
    old = add_root(conn, test_copy)
    scan(conn)

    def refused(match: str, *to: Path) -> None:
        with pytest.raises(RootError, match=match):
            check_switch(conn, old.id, to)

    refused("Choose the new")
    refused("not found", tmp_path / "nope")
    refused("Already", test_copy)
    refused("Choose only one", real, real / "House")
    refused("twice", tmp_path)
    (test_copy / "sub").mkdir()
    refused("is inside the library folder", test_copy / "sub")
    # Once the old folder was moved away, the folder around it is fine.
    shutil.move(test_copy, tmp_path.parent / f"{tmp_path.name}-away")
    assert check_switch(conn, old.id, [tmp_path]) == [str(tmp_path)]
    res = switch(conn, old.id, tmp_path)["result"]
    assert res["moved"] == 2
    with pytest.raises(RootError, match="switched off"):
        check_switch(conn, old.id, [real])


def test_switch_api(isolated_app_home: Path, test_copy: Path, real: Path) -> None:
    with TestClient(create_app(), base_url=BASE) as client:
        root = client.post("/api/roots", json={"path": str(test_copy)}, headers=WRITE).json()
        url = f"/api/roots/{root['id']}/switch"
        bad = client.post(url, json={"paths": [str(test_copy)]}, headers=WRITE)
        assert bad.status_code == 400 and "Already" in bad.json()["detail"]
        assert client.post(url, json={"paths": []}, headers=WRITE).status_code == 422
        resp = client.post(url, json={"paths": [str(real)]}, headers=WRITE)
        assert resp.status_code == 202
        deadline = time.monotonic() + 20
        while True:
            job = client.get(f"/api/jobs/{resp.json()['job_id']}").json()
            if job["status"] not in ("queued", "running"):
                break
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert job["status"] == "completed", job["message"]
        assert job["result"]["new"] == 3  # never scanned, so nothing to carry over
