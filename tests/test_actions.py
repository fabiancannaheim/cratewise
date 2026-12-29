"""Quarantine and undo: plan/apply/undo, collisions, cross-drive moves, locked files and
crash recovery. Only generated files in temporary folders are moved."""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import actions
from cratewise.core.library import add_root
from cratewise.core.protection import Permit
from cratewise.core.scanner import scan
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file
from tests.conftest import long_path


@pytest.fixture
def music(tmp_path: Path) -> Path:
    m = tmp_path / "Music"
    m.mkdir()
    return m


@pytest.fixture
def conn(tmp_path: Path, music: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "db.sqlite3")
    add_root(c, music)
    return c


def no_links(*args: Any, **kwargs: Any) -> None:
    raise PermissionError(1, "no hard links on this drive")


def add_file(conn: sqlite3.Connection, music: Path, rel: str, content: bytes = b"x") -> int:
    path = write_file(music / rel, content)
    return insert_track(conn, 1, path, root=music)


def status(conn: sqlite3.Connection, track_id: int) -> str:
    return str(conn.execute("SELECT status FROM tracks WHERE id=?", (track_id,)).fetchone()[0])


def log_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM action_log ORDER BY id")]


def plan_and_record(conn: sqlite3.Connection, ids: list[int], **kw: Any) -> actions.Plan:
    plan = actions.plan_quarantine(conn, ids, **kw)
    actions.record_plan(conn, plan)
    return plan


# ---------------------------------------------------------------------- plan


def test_default_quarantine_folder(conn: sqlite3.Connection, music: Path, tmp_path: Path) -> None:
    assert actions.quarantine_dir(conn) == music / "_cratewise_quarantine"
    assert actions.quarantine_dir(conn, str(tmp_path / "Q")) == tmp_path / "Q"
    with pytest.raises(actions.ActionError):
        actions.quarantine_dir(conn, "relative/folder")


def test_plan_changes_nothing(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "House/A - Song.mp3", b"aaa")
    plan = actions.plan_quarantine(conn, [a], label="test", slug="manual")
    assert (music / "House" / "A - Song.mp3").is_file()
    assert log_rows(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM action_batches").fetchone()[0] == 0
    assert len(plan.moves) == 1
    move = plan.moves[0]
    assert (
        Path(move.dst) == music / "_cratewise_quarantine" / plan.batch_id / "House" / "A - Song.mp3"
    )
    assert plan.batch_id.endswith("_manual")
    assert move.size_bytes == 3
    assert not move.cross_volume
    assert plan.to_dict()["total_bytes"] == 3


def test_plan_skips_what_cant_move(conn: sqlite3.Connection, music: Path) -> None:
    gone = insert_track(conn, 1, music / "gone.mp3")
    q = add_file(conn, music, "q.mp3")
    conn.execute("UPDATE tracks SET status='quarantined' WHERE id=?", (q,))
    ok = add_file(conn, music, "ok.mp3")
    plan = actions.plan_quarantine(conn, [gone, q, ok, 999])
    assert [m.track_id for m in plan.moves] == [ok]
    reasons = {s["track_id"]: s["reason"] for s in plan.skipped}
    assert set(reasons) == {gone, q, 999}
    assert "isn't there" in reasons[gone]
    assert plan.warnings()


def test_plan_numbers_name_collisions(
    conn: sqlite3.Connection, music: Path, tmp_path: Path
) -> None:
    other = tmp_path / "Other"
    other.mkdir()
    root2 = add_root(conn, other)
    a = add_file(conn, music, "Song.mp3")
    b = insert_track(conn, root2.id, write_file(other / "Song.mp3", b"y"), root=other)
    plan = actions.plan_quarantine(conn, [a, b])
    names = sorted(Path(m.dst).name for m in plan.moves)
    assert names == ["Song (2).mp3", "Song.mp3"]
    assert sum(1 for m in plan.moves if m.note) == 1


def test_record_plan_refuses_files_already_moving(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3")
    plan_and_record(conn, [a])
    with pytest.raises(actions.ActionError):
        plan_and_record(conn, [a])


# ---------------------------------------------------------------------- apply / undo


def test_apply_and_undo_roundtrip(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "House/Björk - Jóga.mp3", b"first")
    b = add_file(conn, music, "Techno/日本 - 曲 🎵.flac", b"second")
    plan = plan_and_record(conn, [a, b], label="test")
    assert {r["status"] for r in log_rows(conn)} == {"planned"}

    res = actions.apply_batch(conn, plan.batch_id)
    assert (res.done, res.failed, res.bytes) == (2, 0, 11)
    batch_dir = music / "_cratewise_quarantine" / plan.batch_id
    assert (batch_dir / "House" / "Björk - Jóga.mp3").read_bytes() == b"first"
    assert (batch_dir / "Techno" / "日本 - 曲 🎵.flac").read_bytes() == b"second"
    assert not (music / "House" / "Björk - Jóga.mp3").exists()
    assert status(conn, a) == status(conn, b) == "quarantined"
    assert {r["status"] for r in log_rows(conn)} == {"applied"}
    batches = actions.list_batches(conn)
    assert (batches[0]["files"], batches[0]["applied"], batches[0]["bytes"]) == (2, 2, 11)

    res = actions.undo(conn, plan.batch_id)
    assert (res.done, res.failed) == (2, 0)
    assert (music / "House" / "Björk - Jóga.mp3").read_bytes() == b"first"
    assert (music / "Techno" / "日本 - 曲 🎵.flac").read_bytes() == b"second"
    assert status(conn, a) == status(conn, b) == "present"
    assert {r["status"] for r in log_rows(conn)} == {"undone"}
    assert not batch_dir.exists()  # empty folders are cleaned up
    assert (music / "_cratewise_quarantine").is_dir()


def test_undo_single_file(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3")
    b = add_file(conn, music, "b.mp3")
    plan = plan_and_record(conn, [a, b])
    actions.apply_batch(conn, plan.batch_id)
    first = next(r["id"] for r in log_rows(conn) if r["track_id"] == a)
    actions.undo(conn, plan.batch_id, [first])
    assert (status(conn, a), status(conn, b)) == ("present", "quarantined")
    assert (music / "a.mp3").is_file()


def test_undo_never_overwrites(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "Song.mp3", b"old")
    plan = plan_and_record(conn, [a])
    actions.apply_batch(conn, plan.batch_id)
    write_file(music / "Song.mp3", b"new download")  # the spot is taken meanwhile
    res = actions.undo(conn, plan.batch_id)
    assert res.done == 1
    assert (music / "Song.mp3").read_bytes() == b"new download"
    assert (music / "Song (restored).mp3").read_bytes() == b"old"
    row = conn.execute("SELECT status, path, filename FROM tracks WHERE id=?", (a,)).fetchone()
    assert tuple(row) == ("present", str(music / "Song (restored).mp3"), "Song (restored).mp3")
    assert log_rows(conn)[0]["restored_path"] == str(music / "Song (restored).mp3")


def test_undo_when_file_was_deleted_from_quarantine(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3")
    plan = plan_and_record(conn, [a])
    actions.apply_batch(conn, plan.batch_id)
    Path(plan.moves[0].dst).unlink()  # the user emptied the quarantine
    res = actions.undo(conn, plan.batch_id)
    assert (res.done, res.failed) == (0, 1)
    assert log_rows(conn)[0]["status"] == "applied"
    assert "Not in the quarantine" in log_rows(conn)[0]["error"]


def test_failure_of_one_file_doesnt_stop_the_batch(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3")
    b = add_file(conn, music, "b.mp3")
    plan = plan_and_record(conn, [a, b])
    (music / "a.mp3").unlink()  # vanished between plan and apply
    res = actions.apply_batch(conn, plan.batch_id)
    assert (res.done, res.failed) == (1, 1)
    rows = {r["track_id"]: r for r in log_rows(conn)}
    assert rows[a]["status"] == "failed" and rows[a]["error"]
    assert rows[b]["status"] == "applied"
    assert status(conn, a) == "present"


def test_cancel_leaves_the_rest_in_place(conn: sqlite3.Connection, music: Path) -> None:
    ids = [add_file(conn, music, f"{i}.mp3") for i in range(3)]
    plan = plan_and_record(conn, ids)
    calls = 0

    def checkpoint() -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        actions.apply_batch(conn, plan.batch_id, checkpoint=checkpoint)
    assert [r["status"] for r in log_rows(conn)] == ["applied", "failed", "failed"]
    assert (music / "1.mp3").is_file() and (music / "2.mp3").is_file()


def test_resolving_and_reopening_duplicate_groups(conn: sqlite3.Connection, music: Path) -> None:
    keep = add_file(conn, music, "keep.mp3")
    extra = add_file(conn, music, "extra.mp3")
    gid = conn.execute(
        "INSERT INTO duplicate_groups (kind, keeper_track_id, created_at)"
        " VALUES ('exact', ?, 'now')",
        (keep,),
    ).lastrowid
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id) VALUES (?, ?)",
        [(gid, keep), (gid, extra)],
    )
    assert gid is not None
    plan = plan_and_record(conn, [extra], groups=[gid])
    res = actions.apply_batch(conn, plan.batch_id)
    assert res.groups_resolved == 1
    group_status = "SELECT status FROM duplicate_groups WHERE id=?"
    assert conn.execute(group_status, (gid,)).fetchone()[0] == "resolved"
    actions.undo(conn, plan.batch_id)
    assert conn.execute(group_status, (gid,)).fetchone()[0] == "open"


# ---------------------------------------------------------------------- moves


def test_cross_drive_move_copies_checks_and_removes(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(actions, "same_volume", lambda a, b: False)
    a = add_file(conn, music, "a.wav", os.urandom(3 * 1024 * 1024 + 17))
    content = (music / "a.wav").read_bytes()
    plan = plan_and_record(conn, [a])
    assert plan.moves[0].cross_volume
    assert any("another drive" in w for w in plan.warnings())
    res = actions.apply_batch(conn, plan.batch_id)
    assert res.done == 1
    dst = Path(plan.moves[0].dst)
    assert dst.read_bytes() == content
    assert not (music / "a.wav").exists()
    assert not list(dst.parent.glob("*" + actions.PARTIAL_SUFFIX))
    actions.undo(conn, plan.batch_id)
    assert (music / "a.wav").read_bytes() == content


def test_cross_drive_move_after_exdev(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Same drive by the numbers, but the OS says otherwise: fall back to copying."""
    src = write_file(tmp_path / "src.mp3", b"data")
    real_rename = Path.rename
    calls: list[int] = []

    def rename(self: Path, target: Any) -> Any:
        if not calls and self.name == "src.mp3":
            calls.append(1)
            raise OSError(18, "Invalid cross-device link")  # errno.EXDEV
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(os, "link", no_links)
    actions.move_file(Permit(), src, tmp_path / "q" / "src.mp3", cross_volume=False)
    assert (tmp_path / "q" / "src.mp3").read_bytes() == b"data"
    assert not src.exists()


def test_bad_copy_keeps_the_original(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = write_file(tmp_path / "src.mp3", b"data")
    monkeypatch.setattr(actions, "same_content", lambda a, b: False)
    with pytest.raises(OSError):
        actions.move_file(Permit(), src, tmp_path / "q" / "src.mp3", cross_volume=True)
    assert src.read_bytes() == b"data"
    assert list((tmp_path / "q").iterdir()) == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' rename never overwrites")
def test_a_file_that_appears_at_the_last_moment_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = write_file(tmp_path / "a.mp3", b"a")
    dst = write_file(tmp_path / "b.mp3", b"just synced")
    monkeypatch.setattr(actions, "_exists", lambda p: False)
    with pytest.raises(FileExistsError):
        actions._rename_no_overwrite(src, dst)
    assert (src.read_bytes(), dst.read_bytes()) == (b"a", b"just synced")


def test_move_never_overwrites(tmp_path: Path) -> None:
    src = write_file(tmp_path / "a.mp3", b"a")
    dst = write_file(tmp_path / "q" / "a.mp3", b"existing")
    for cross in (False, True):
        with pytest.raises(FileExistsError):
            actions.move_file(Permit(), src, dst, cross_volume=cross)
    assert dst.read_bytes() == b"existing"
    assert src.read_bytes() == b"a"


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows locks open files")
def test_locked_file_is_reported_and_skipped(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(actions, "BUSY_WAIT_S", 0.3)  # it stays open the whole time
    a = add_file(conn, music, "open.mp3", b"in use")
    b = add_file(conn, music, "free.mp3")
    plan = plan_and_record(conn, [a, b])
    with (music / "open.mp3").open("rb"):  # like Rekordbox holding the file
        res = actions.apply_batch(conn, plan.batch_id)
    assert (res.done, res.failed) == (1, 1)
    row = next(r for r in log_rows(conn) if r["track_id"] == a)
    assert row["status"] == "failed"
    assert "in use" in row["error"]
    assert (music / "open.mp3").read_bytes() == b"in use"
    assert status(conn, a) == "present"


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows locks open files")
def test_locked_file_on_another_drive_is_left_alone(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(actions, "same_volume", lambda a, b: False)
    monkeypatch.setattr(actions, "BUSY_WAIT_S", 0.3)
    a = add_file(conn, music, "open.mp3", b"in use")
    plan = plan_and_record(conn, [a])
    with (music / "open.mp3").open("rb"):
        res = actions.apply_batch(conn, plan.batch_id)
    assert res.failed == 1
    assert (music / "open.mp3").read_bytes() == b"in use"
    assert not Path(plan.moves[0].dst).exists()  # the copy was taken back


def test_long_paths(conn: sqlite3.Connection, music: Path) -> None:
    deep = "/".join(["a very long folder name for testing"] * 8)
    rel = f"{deep}/Artist - A Track With A Long Name (Extended Mix).mp3"
    assert len(str(music / rel)) > 260
    path = music / rel
    long_path(path.parent).mkdir(parents=True)
    long_path(path).write_bytes(b"long")
    a = insert_track(conn, 1, path, root=music)
    plan = plan_and_record(conn, [a])
    assert actions.apply_batch(conn, plan.batch_id).done == 1
    assert long_path(Path(plan.moves[0].dst)).read_bytes() == b"long"
    assert actions.undo(conn, plan.batch_id).done == 1
    assert long_path(path).read_bytes() == b"long"


# ---------------------------------------------------------------------- crash recovery


def test_crash_between_planned_and_applied(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file moved, then Cratewise died before writing it down."""
    ids = [add_file(conn, music, f"{i}.mp3") for i in range(3)]
    plan = plan_and_record(conn, ids)
    real_move = actions.move_file
    moved = 0

    def crashing_move(
        permit: Permit, src: Path, dst: Path, cross_volume: bool | None = None
    ) -> None:
        nonlocal moved
        real_move(permit, src, dst, cross_volume)
        moved += 1
        if moved == 2:
            raise SystemExit("power cut")

    monkeypatch.setattr(actions, "move_file", crashing_move)
    with pytest.raises(SystemExit):
        actions.apply_batch(conn, plan.batch_id)
    assert [r["status"] for r in log_rows(conn)] == ["applied", "moving", "planned"]

    out = actions.recover_actions(conn)
    assert out == {"planned": 1, "moving": 1, "restoring": 0}
    rows = log_rows(conn)
    assert [r["status"] for r in rows] == ["applied", "applied", "failed"]
    assert [status(conn, i) for i in ids] == ["quarantined", "quarantined", "present"]
    assert (music / "2.mp3").is_file()
    assert Path(rows[1]["dst_path"]).is_file()


def test_recovery_when_the_move_didnt_happen(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3")
    plan = plan_and_record(conn, [a])
    conn.execute("UPDATE action_log SET status='moving'")
    dst = Path(plan.moves[0].dst)
    write_file(dst.with_name(dst.name + actions.PARTIAL_SUFFIX), b"half")  # unfinished copy
    actions.recover_actions(conn)
    row = log_rows(conn)[0]
    assert row["status"] == "failed" and "nothing changed" in row["error"]
    assert (music / "a.mp3").is_file()
    assert not dst.with_name(dst.name + actions.PARTIAL_SUFFIX).exists()


def test_recovery_finishes_a_checked_copy(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3", b"same")
    plan = plan_and_record(conn, [a])
    conn.execute("UPDATE action_log SET status='moving'")
    write_file(Path(plan.moves[0].dst), b"same")  # copied + checked, original not removed
    actions.recover_actions(conn)
    assert log_rows(conn)[0]["status"] == "applied"
    assert not (music / "a.mp3").exists()
    assert status(conn, a) == "quarantined"


def test_recovery_of_an_interrupted_restore(conn: sqlite3.Connection, music: Path) -> None:
    a = add_file(conn, music, "a.mp3")
    b = add_file(conn, music, "b.mp3")
    plan = plan_and_record(conn, [a, b])
    actions.apply_batch(conn, plan.batch_id)
    rows = log_rows(conn)
    # a: moved back, but not written down. b: restore never happened.
    Path(rows[0]["dst_path"]).rename(music / "a.mp3")
    conn.execute("UPDATE action_log SET status='restoring', restored_path=src_path")
    actions.recover_actions(conn)
    rows = log_rows(conn)
    assert [r["status"] for r in rows] == ["undone", "applied"]
    assert (status(conn, a), status(conn, b)) == ("present", "quarantined")
    assert "interrupted" in rows[1]["error"]


# ---------------------------------------------------------------------- scanning


def test_scan_ignores_the_quarantine(conn: sqlite3.Connection, music: Path, tmp_path: Path) -> None:
    write_file(music / "a.mp3", b"a")
    write_file(music / "_cratewise_quarantine" / "x" / "b.mp3", b"b")
    write_file(music / "My Quarantine" / "c.mp3", b"c")
    scan(conn, ["**/_cratewise_quarantine/**"], exclude_dirs=[str(music / "My Quarantine")])
    names = {r[0] for r in conn.execute("SELECT filename FROM tracks")}
    assert names == {"a.mp3"}


def test_scan_keeps_quarantined_tracks(conn: sqlite3.Connection, music: Path) -> None:
    write_file(music / "a.mp3", b"a")
    scan(conn, ["**/_cratewise_quarantine/**"])
    (track_id,) = conn.execute("SELECT id FROM tracks").fetchone()
    plan = plan_and_record(conn, [track_id])
    actions.apply_batch(conn, plan.batch_id)
    res = scan(conn, ["**/_cratewise_quarantine/**"])
    assert res.now_missing == 0
    assert status(conn, track_id) == "quarantined"


# ---------------------------------------------------------------------- jobs


def test_restart_cancels_file_jobs_that_never_started(
    conn: sqlite3.Connection, music: Path
) -> None:
    from cratewise.core.jobs import create_job, get_job, recover_file_actions

    a = add_file(conn, music, "a.mp3")
    plan = plan_and_record(conn, [a])
    job_id = create_job(conn, "apply_actions", {"batch_id": plan.batch_id})
    recover_file_actions(conn)
    job = get_job(conn, job_id)
    assert job is not None and job["status"] == "cancelled"
    assert log_rows(conn)[0]["status"] == "failed"
    assert (music / "a.mp3").is_file()


def test_file_actions_wait_for_a_running_scan(
    conn: sqlite3.Connection, music: Path, tmp_path: Path
) -> None:
    import threading

    from cratewise.config import Config
    from cratewise.core.jobs import LIBRARY_LOCK, create_job, run_job
    from cratewise.db import connect

    a = add_file(conn, music, "a.mp3")
    plan = plan_and_record(conn, [a])
    job_id = create_job(conn, "apply_actions", {"batch_id": plan.batch_id})
    LIBRARY_LOCK.acquire()  # a scan is running
    done: list[str] = []

    def worker() -> None:
        c = connect(tmp_path / "db.sqlite3", any_thread=True)
        done.append(run_job(c, job_id, Config()))
        c.close()

    t = threading.Thread(target=worker)
    t.start()
    t.join(1.0)
    try:
        assert not done and (music / "a.mp3").is_file()
        phase = conn.execute("SELECT message FROM jobs WHERE id=?", (job_id,)).fetchone()[0]
        assert phase and "scan" in phase
    finally:
        LIBRARY_LOCK.release()
    t.join(10)
    assert done == ["completed"]
    assert not (music / "a.mp3").exists()


# ---------------------------------------------------------------------- busy for a moment


def test_waits_for_a_file_that_is_only_read_for_a_moment(
    conn: sqlite3.Connection, music: Path
) -> None:
    """ "Hear the difference", a virus scanner or kDrive may be reading the file just now."""
    a = add_file(conn, music, "busy.mp3", b"music")
    plan = plan_and_record(conn, [a])
    reader = (music / "busy.mp3").open("rb")
    timer = threading.Timer(0.7, reader.close)
    timer.start()
    try:
        res = actions.apply_batch(conn, plan.batch_id)
    finally:
        timer.join()
    assert (res.done, res.failed) == (1, 0)
    assert not (music / "busy.mp3").exists()


@pytest.mark.parametrize("cross_volume", [False, True])
def test_tries_again_while_windows_says_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cross_volume: bool
) -> None:
    src, dst = tmp_path / "a.mp3", tmp_path / "q" / "a.mp3"
    src.write_bytes(b"music")
    left = [2]
    name = "unlink" if cross_volume else "rename"
    real = getattr(Path, name)

    def busy(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.name == "a.mp3" and left[0]:
            left[0] -= 1
            e = PermissionError(13, "in use")
            setattr(e, "winerror", 32)  # noqa: B010  (only Windows has it)
            raise e
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, name, busy)
    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(actions, "BUSY_STEP_S", 0.01)
    actions.move_file(Permit(), src, dst, cross_volume=cross_volume)
    assert left == [0]
    assert dst.read_bytes() == b"music" and not src.exists()


def test_a_missing_permission_is_not_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "a.mp3"
    src.write_bytes(b"music")
    tries: list[int] = []

    def denied(self: Path, *_args: Any) -> None:
        tries.append(1)
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(Path, "rename", denied)
    monkeypatch.setattr(os, "link", no_links)
    with pytest.raises(PermissionError):
        actions.move_file(Permit(), src, tmp_path / "b.mp3", cross_volume=False)
    assert len(tries) == 1 and src.read_bytes() == b"music"
