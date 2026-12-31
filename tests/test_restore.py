"""Copies of the database and bringing one back (D-149)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, backup, own_playlists, protection
from cratewise.core.instance import AlreadyRunning, InstanceLock
from cratewise.core.library import add_root
from cratewise.core.scanner import scan
from cratewise.db import connect, migrate, open_database
from cratewise.db.migrate import builtin_migrations

HEADERS = {"X-Cratewise": "1"}


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")


@pytest.fixture
def music(paths: AppPaths, tmp_path: Path) -> Path:
    """Three files, scanned; one playlist."""
    folder = tmp_path / "music"
    folder.mkdir()
    for n in "abc":
        (folder / f"{n}ü.mp3").write_bytes(n.encode() * 60)
    with closing(open_database(paths.db_file)) as conn:
        protection.switch(conn, False)
        add_root(conn, folder)
        scan(conn)
        own_playlists.create(conn, "Then")
    return folder


def lists(paths: AppPaths) -> list[str]:
    with closing(connect(paths.db_file)) as conn:
        return [r[0] for r in conn.execute("SELECT name FROM playlists ORDER BY id")]


def test_which_copies_stay() -> None:
    copies: list[Path] = []
    start = date(2026, 1, 1)
    for n in range(500):
        copies.append(Path(f"cratewise-{start + timedelta(n)}.sqlite3"))
        for p in backup.spare(copies):
            copies.remove(p)
    days = [backup._day(p) for p in copies]
    last = start + timedelta(499)
    assert days[-7:] == [last - timedelta(n) for n in range(6, -1, -1)]
    assert sum(d.day == 1 for d in days) == 12  # a year of months
    assert sum(d.weekday() == 0 and last - d < timedelta(35) for d in days) == 5
    assert len(days) <= 24


def test_forward_and_back(paths: AppPaths, music: Path) -> None:
    made = backup.daily(paths.db_file)
    assert made
    with closing(connect(paths.db_file)) as conn:
        own_playlists.create(conn, "Now")
        conn.execute("INSERT INTO jobs (kind, status, created_at) VALUES ('scan', 'running', '')")
    assert backup.restore(paths.db_file, made.name) == {"moves_kept": True}
    assert lists(paths) == ["Then"]
    found = {c["name"]: c for c in backup.listing(paths.db_file)}
    assert found[made.name]["songs"] == 3 and found[made.name]["why"] == "day"
    assert found["cratewise-before-restore.sqlite3"]["why"] == "restore"
    # The way back is a restore too, and it can be gone more than once.
    backup.restore(paths.db_file, "cratewise-before-restore.sqlite3")
    assert lists(paths) == ["Then", "Now"]
    with closing(connect(paths.db_file)) as conn:  # what was under way doesn't go on
        assert conn.execute("SELECT status FROM jobs").fetchone()[0] == "cancelled"
    backup.restore(paths.db_file, "cratewise-before-restore.sqlite3")
    assert lists(paths) == ["Then"]
    left = {p.name for p in (paths.data_dir / backup.FOLDER).iterdir()}
    before = {n for n in left if n.startswith("cratewise-before-restore")}
    assert left == {made.name, *before} and len(before) == 3  # nothing half done


def test_trying_several_copies_keeps_the_way_home(paths: AppPaths, music: Path) -> None:
    made = backup.daily(paths.db_file)
    assert made
    with closing(connect(paths.db_file)) as conn:
        own_playlists.create(conn, "Now")
    for _ in range(3):  # three tries: the last copy no longer holds "Now"
        backup.restore(paths.db_file, made.name)
    kept = [c for c in backup.listing(paths.db_file) if c["why"] == "restore"]
    assert kept[0]["name"] == "cratewise-before-restore.sqlite3" and len(kept) == 3
    backup.restore(paths.db_file, kept[-1]["name"])
    assert lists(paths) == ["Then", "Now"]
    for _ in range(6):
        backup.restore(paths.db_file, made.name)
    kept = [c for c in backup.listing(paths.db_file) if c["why"] == "restore"]
    assert len(kept) == backup.RETURNS


def test_moved_files_can_still_be_undone(paths: AppPaths, music: Path) -> None:
    made = backup.daily(paths.db_file)
    assert made
    with closing(connect(paths.db_file)) as conn:
        [tid] = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE filename = 'bü.mp3'")]
        plan = actions.plan_quarantine(conn, [tid], str(paths.data_dir / "quarantine"))
        actions.record_plan(conn, plan)
        assert actions.apply_batch(conn, plan.batch_id).done == 1
        protection.switch(conn, True)
    assert not (music / "bü.mp3").exists()
    backup.restore(paths.db_file, made.name)
    with closing(connect(paths.db_file)) as conn:
        sql = "SELECT status FROM tracks WHERE id = ?"
        assert conn.execute(sql, (tid,)).fetchone()[0] == "quarantined"
        assert protection.is_on(conn)  # the lock is today's, too
        protection.switch(conn, False)
        assert actions.undo(conn, plan.batch_id).done == 1
        assert conn.execute(sql, (tid,)).fetchone()[0] == "present"
    assert (music / "bü.mp3").read_bytes() == b"b" * 60


def _damage(file: Path, whole: bool) -> None:
    with closing(connect(file)) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    data = bytearray(file.read_bytes())
    data[0 if whole else 8192 :] = b"\x5a" * (len(data) - (0 if whole else 8192))
    file.write_bytes(data)


def test_damaged_copies_and_wrong_names(paths: AppPaths, music: Path) -> None:
    made = backup.daily(paths.db_file)
    assert made
    newer = made.with_name("cratewise-2030-01-01.sqlite3")
    newer.write_bytes(made.read_bytes())
    with closing(sqlite3.connect(newer)) as conn:
        conn.execute("INSERT INTO schema_migrations VALUES (9999, '')")
        conn.commit()
    other = made.with_name("cratewise-2030-01-02.sqlite3")
    with closing(sqlite3.connect(other)) as conn:
        conn.execute("CREATE TABLE x (y)")
    _damage(made, whole=False)
    was = lists(paths)
    for name, says in [
        (made.name, "damaged itself"),
        (newer.name, "newer Cratewise"),
        (other.name, "isn't a copy"),
        ("../cratewise.sqlite3", "isn't there"),
    ]:
        with pytest.raises(backup.RestoreError, match=says):
            backup.restore(paths.db_file, name)
    assert lists(paths) == was
    assert not list((paths.data_dir / backup.FOLDER).glob("restoring*"))


def test_a_damaged_database_pushes_no_good_copy_out(paths: AppPaths, music: Path) -> None:
    first = date(2026, 1, 1)
    for n in range(9):
        backup.daily(paths.db_file, first + timedelta(n))
    good = backup.existing(paths.data_dir)
    _damage(paths.db_file, whole=False)
    with pytest.raises(backup.DamagedError):
        backup.daily(paths.db_file, first + timedelta(9))
    assert backup.existing(paths.data_dir) == good


@pytest.mark.parametrize("whole", [True, False])
def test_the_app_starts_and_repairs_a_damaged_database(
    paths: AppPaths, music: Path, whole: bool
) -> None:
    made = backup.daily(paths.db_file)
    assert made
    _damage(paths.db_file, whole)
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS) as web:
        assert web.get("/api/health").status_code == 200
        r = web.get("/api/roots")
        assert r.status_code == 503 and r.json()["code"] == "resting"
        got: dict[str, Any] = web.get("/api/backups").json()
        assert got["damaged"] and got["closed"] and got["copies"][0]["name"] == made.name
        assert web.post("/api/backups/restore", json={"name": "x"}).status_code == 409
        r = web.post("/api/backups/restore", json={"name": made.name})
        assert r.status_code == 200, r.text
        assert len(web.get("/api/roots").json()) == 1
        assert not web.get("/api/backups").json()["damaged"]
        job = web.post("/api/jobs", json={"kind": "scan"})  # the jobs run again
        assert job.status_code in (200, 201, 202), job.text
    assert lists(paths) == ["Then"]
    assert list((paths.data_dir / backup.FOLDER).glob("damaged-*"))  # kept, not thrown away
    with closing(connect(paths.db_file)) as conn:
        assert protection.is_on(conn)  # nobody knows how it was: better on


def test_not_while_something_runs(paths: AppPaths, music: Path) -> None:
    made = backup.daily(paths.db_file)
    assert made
    app = create_app(paths=paths, start_jobs=False)
    with TestClient(app, base_url="http://127.0.0.1", headers=HEADERS) as web:
        with closing(connect(paths.db_file)) as conn:
            conn.execute(
                "INSERT INTO jobs (kind, status, created_at) VALUES ('scan', 'running', '')"
            )
        r = web.post("/api/backups/restore", json={"name": made.name})
        assert r.status_code == 409 and "still running" in r.json()["detail"]


def test_two_side_by_side(tmp_path: Path) -> None:
    """Two worlds at once: each has its own library, and stopping one leaves the other alone."""
    homes = [
        AppPaths(tmp_path / n / "config", tmp_path / n / "data", tmp_path / n / "logs")
        for n in ("real", "tryout")
    ]
    first, second = (create_app(paths=p) for p in homes)
    with TestClient(first, base_url="http://127.0.0.1", headers=HEADERS) as a:
        with TestClient(second, base_url="http://127.0.0.1", headers=HEADERS) as b:
            assert b.post("/api/playlists", json={"name": "Only here"}).status_code < 300
            assert a.get("/api/playlists").json() == []
            ids = [web.get("/api/health").json()["library"] for web in (a, b)]
            assert ids[0] != ids[1]
        assert a.post("/api/jobs", json={"kind": "scan"}).status_code < 300
    assert lists(homes[1]) == ["Only here"] and lists(homes[0]) == []


def test_no_update_while_another_works_on_it(paths: AppPaths) -> None:
    old = builtin_migrations()[:-1]
    with closing(connect(paths.db_file)) as conn:
        migrate(conn, old)
    lock = InstanceLock(paths.data_dir)
    lock.acquire()
    app = create_app(paths=paths)
    try:
        with pytest.raises(AlreadyRunning), TestClient(app, base_url="http://127.0.0.1"):
            pass
    finally:
        lock.release()
    assert "already working" in app.state.problem
    with closing(connect(paths.db_file)) as conn:
        version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
    assert version == old[-1].version
