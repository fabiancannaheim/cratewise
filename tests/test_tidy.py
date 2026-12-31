"""Tidy folders: the plan, the moves, undo and crash recovery. Only generated files in
temporary folders are moved."""

from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest

from cratewise.core import actions, own_playlists, tidy
from cratewise.core.library import add_root, list_roots, remove_root
from cratewise.core.scanner import scan
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "db.sqlite3")
    for name in ("Old", "Downloads"):
        (tmp_path / name).mkdir()
        add_root(c, tmp_path / name)
    return c


def add(conn: sqlite3.Connection, root: Path, rel: str, year: int, content: bytes = b"x") -> int:
    path = write_file(root / rel, content)
    at = datetime(year, 6, 1).timestamp()
    os.utime(path, (at, at))
    root_id = next(r.id for r in list_roots(conn) if Path(r.path) == root)
    return insert_track(conn, root_id, path, root=root)


def place(conn: sqlite3.Connection, tid: int) -> tuple[str, str, str, int]:
    r = conn.execute("SELECT path, rel_path, status, root_id FROM tracks WHERE id=?", (tid,))
    return tuple(r.fetchone())


def go(conn: sqlite3.Connection, plan: actions.Plan) -> actions.ActionResult:
    tidy.prepare(conn, plan)
    actions.record_plan(conn, plan)
    return actions.apply_batch(conn, plan.batch_id)


def files(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def test_plan_changes_nothing(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, tmp_path / "Old", "House/ä é 日本.mp3", 2019)
    before = files(tmp_path)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    assert [Path(m.dst) for m in plan.moves] == [tmp_path / "Library" / "2019" / "ä é 日本.mp3"]
    assert files(tmp_path) == before
    assert not (tmp_path / "Library").exists()
    assert len(list_roots(conn)) == 2


def test_gather_by_year_and_undo(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a = add(conn, tmp_path / "Old", "House/a.mp3", 2019, b"a")
    b = add(conn, tmp_path / "Downloads", "b.mp3", 2024, b"b")
    cover = write_file(tmp_path / "Old" / "Album" / "cover.jpg", b"img")
    c = add(conn, tmp_path / "Old", "Album/c.mp3", 2024, b"c")
    mine = own_playlists.create(conn, "Mine", [a, b])
    before = files(tmp_path)

    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    res = go(conn, plan)
    assert (res.done, res.failed) == (3, 0)
    lib = tmp_path / "Library"
    assert files(lib) == {"2019/a.mp3", "2024/b.mp3", "2024/c.mp3"}
    assert (lib / "2019" / "a.mp3").read_bytes() == b"a"
    root = next(r for r in list_roots(conn) if Path(r.path) == lib)
    assert place(conn, a) == (
        str(lib / "2019" / "a.mp3"),
        str(Path("2019/a.mp3")),
        "present",
        root.id,
    )
    # Emptied folders go, those with other things in them and the music folders stay.
    assert not (tmp_path / "Old" / "House").exists()
    assert cover.exists()
    assert (tmp_path / "Downloads").is_dir()
    # Same tracks, not new ones: a scan finds nothing to do, playlists still know them.
    result = scan(conn)
    assert (result.new, result.moved, result.now_missing) == (0, 0, 0)
    items = conn.execute(
        "SELECT track_id FROM playlist_items WHERE playlist_id=? ORDER BY position", (mine,)
    )
    assert [r[0] for r in items] == [a, b]
    # A second run has nothing to move.
    assert tidy.plan_tidy(conn, str(lib)).moves == []

    batch = actions.list_batches(conn)[0]
    assert (batch["action"], batch["bytes_in_quarantine"]) == ("tidy", 0)
    res = actions.undo(conn, plan.batch_id)
    assert (res.done, res.failed) == (3, 0)
    assert files(tmp_path) == before
    assert place(conn, a) == (
        str(tmp_path / "Old" / "House" / "a.mp3"), str(Path("House/a.mp3")), "present", 1,
    )  # fmt: skip
    assert place(conn, c)[2] == "present"
    assert not (lib / "2019").exists()


def test_same_names_never_overwrite(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, tmp_path / "Old", "x/same.mp3", 2020, b"1")
    add(conn, tmp_path / "Old", "y/same.mp3", 2020, b"2")
    write_file(tmp_path / "Library" / "2020" / "same.mp3", b"unknown to Cratewise")
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    assert all(m.note for m in plan.moves)
    assert go(conn, plan).done == 2
    year = tmp_path / "Library" / "2020"
    assert {p.name: p.read_bytes() for p in year.iterdir()} == {
        "same.mp3": b"unknown to Cratewise",
        "same (2).mp3": b"1",
        "same (3).mp3": b"2",
    }


def test_a_file_that_appears_meanwhile_is_not_overwritten(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020, b"mine")
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    other = write_file(tmp_path / "Library" / "2020" / "a.mp3", b"other")
    assert go(conn, plan).failed == 1
    assert other.read_bytes() == b"other"
    assert (tmp_path / "Old" / "a.mp3").read_bytes() == b"mine"
    assert place(conn, a)[0] == str(tmp_path / "Old" / "a.mp3")


def test_the_place_of_a_quarantined_file_stays_free(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    """A copy is in quarantine; tidying must not take the place it would return to."""
    lib = tmp_path / "Library"
    lib.mkdir()
    add_root(conn, lib)
    gone = add(conn, lib, "2020/a.mp3", 2020, b"removed")
    kept = add(conn, tmp_path / "Old", "a.mp3", 2020, b"kept")
    q = actions.plan_quarantine(conn, [gone])
    actions.record_plan(conn, q)
    actions.apply_batch(conn, q.batch_id)
    assert go(conn, tidy.plan_tidy(conn, str(lib))).done == 1
    assert place(conn, kept)[0] == str(lib / "2020" / "a (2).mp3")
    # The quarantined file itself wasn't touched, and still finds its way back.
    assert actions.undo(conn, q.batch_id).done == 1
    assert (lib / "2020" / "a.mp3").read_bytes() == b"removed"


def test_undo_next_to_a_new_file(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020, b"mine")
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    go(conn, plan)
    write_file(tmp_path / "Old" / "a.mp3", b"new")
    scan(conn)
    assert actions.undo(conn, plan.batch_id).done == 1
    assert (tmp_path / "Old" / "a.mp3").read_bytes() == b"new"
    assert (tmp_path / "Old" / "a (restored).mp3").read_bytes() == b"mine"
    assert place(conn, a)[0] == str(tmp_path / "Old" / "a (restored).mp3")


def test_undo_after_the_file_moved_on(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    go(conn, plan)
    q = actions.plan_quarantine(conn, [a])
    actions.record_plan(conn, q)
    actions.apply_batch(conn, q.batch_id)
    res = actions.undo(conn, plan.batch_id)
    assert (res.done, res.failed) == (0, 1)
    assert place(conn, a)[2] == "quarantined"
    assert actions.undo(conn, q.batch_id).done == 1
    assert actions.undo(conn, plan.batch_id).done == 1
    assert (tmp_path / "Old" / "a.mp3").exists()


def test_undo_never_moves_another_track(conn: sqlite3.Connection, tmp_path: Path) -> None:
    """a goes Old -> B -> C, then x takes a's place in B. Undoing the first move must not
    carry x away."""
    a = add(conn, tmp_path / "Old", "a.mp3", 2020, b"a")
    first = tidy.plan_tidy(conn, str(tmp_path / "B"))
    go(conn, first)
    second = tidy.plan_tidy(conn, str(tmp_path / "C"))
    go(conn, second)
    x = add(conn, tmp_path / "Downloads", "a.mp3", 2020, b"x")
    third = tidy.plan_tidy(conn, str(tmp_path / "B"), root_ids=[2])
    go(conn, third)
    assert place(conn, x)[0] == str(tmp_path / "B" / "2020" / "a.mp3")
    before = files(tmp_path)
    res = actions.undo(conn, first.batch_id)
    assert (res.done, res.failed) == (0, 1)
    assert "later move" in res.errors[0]["error"]
    assert files(tmp_path) == before
    # Latest first, everything finds its way back.
    assert actions.undo(conn, third.batch_id).done == 1
    assert actions.undo(conn, second.batch_id).done == 1
    assert actions.undo(conn, first.batch_id).done == 1
    assert (tmp_path / "Old" / "a.mp3").read_bytes() == b"a"
    assert place(conn, a)[0] == str(tmp_path / "Old" / "a.mp3")


def test_undo_needs_the_old_music_folder(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, tmp_path / "Old", "a.mp3", 2020)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    go(conn, plan)
    remove_root(conn, 1)
    before = files(tmp_path)
    assert actions.undo(conn, plan.batch_id).failed == 1
    assert files(tmp_path) == before
    add_root(conn, tmp_path / "Old")
    assert actions.undo(conn, plan.batch_id).done == 1


def test_an_old_plan_moves_nothing_else(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, tmp_path / "Old", "a.mp3", 2020, b"a")
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    stale = tidy.plan_tidy(conn, str(tmp_path / "Other"))
    go(conn, plan)
    write_file(tmp_path / "Old" / "a.mp3", b"new")
    with pytest.raises(actions.ActionError, match="check again"):
        stale.batch_id = plan.batch_id
        actions.record_plan(conn, stale)
    stale.batch_id = "later"
    assert go(conn, stale).failed == 1
    assert (tmp_path / "Old" / "a.mp3").read_bytes() == b"new"


def test_recovery_keeps_an_equal_file_of_the_user(conn: sqlite3.Connection, tmp_path: Path) -> None:
    """The same song appears at the new place just before a crash: both files stay."""
    a = add(conn, tmp_path / "Old", "a.mp3", 2020, b"same")
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    tidy.prepare(conn, plan)
    actions.record_plan(conn, plan)
    conn.execute("UPDATE action_log SET status='moving'")
    write_file(Path(plan.moves[0].dst), b"same")
    actions.recover_actions(conn)
    assert (tmp_path / "Old" / "a.mp3").exists() and Path(plan.moves[0].dst).exists()
    assert place(conn, a)[0] == str(tmp_path / "Old" / "a.mp3")


def test_recovery_goes_on_after_a_conflict(conn: sqlite3.Connection, tmp_path: Path) -> None:
    for n in "ab":
        add(conn, tmp_path / "Old", f"{n}.mp3", 2020)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    tidy.prepare(conn, plan)
    actions.record_plan(conn, plan)
    conn.execute("UPDATE action_log SET status='moving'")
    for m in plan.moves:
        Path(m.dst).parent.mkdir(exist_ok=True)
        Path(m.src).rename(m.dst)
    insert_track(conn, 3, Path(plan.moves[0].dst), root=tmp_path / "Library")
    actions.recover_actions(conn)
    states = [r[0] for r in conn.execute("SELECT status FROM action_log ORDER BY id")]
    assert states == ["failed", "applied"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows moves in one step")
def test_recovery_between_the_two_names(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    tidy.prepare(conn, plan)
    actions.record_plan(conn, plan)
    conn.execute("UPDATE action_log SET status='moving'")
    dst = Path(plan.moves[0].dst)
    dst.parent.mkdir()
    os.link(tmp_path / "Old" / "a.mp3", dst)
    actions.recover_actions(conn)
    assert dst.exists() and not (tmp_path / "Old" / "a.mp3").exists()
    assert place(conn, a)[0] == str(dst)


def test_folders_that_scans_skip_are_refused(conn: sqlite3.Connection, tmp_path: Path) -> None:
    for globs, target in [(["**/Skip/**"], "Skip"), (["Sub/**"], "Old/Sub"), (["20*/**"], "New")]:
        with pytest.raises(actions.ActionError, match="Scans skip"):
            tidy.plan_tidy(conn, str(tmp_path / target), exclude_globs=globs)


def test_a_link_into_a_music_folder_is_refused(conn: sqlite3.Connection, tmp_path: Path) -> None:
    link = tmp_path / "Link"
    try:
        link.symlink_to(tmp_path / "Old", target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make links")
    with pytest.raises(actions.ActionError, match="is a link"):
        tidy.plan_tidy(conn, str(link))


def test_a_cue_sheet_is_mentioned(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, tmp_path / "Old", "mix.wav", 2020)
    write_file(tmp_path / "Old" / "mix.cue", b"")
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    assert any("cue sheet" in w for w in plan.warnings())


@pytest.mark.parametrize("moved", [True, False])
def test_crash_in_the_middle(conn: sqlite3.Connection, tmp_path: Path, moved: bool) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    tidy.prepare(conn, plan)
    actions.record_plan(conn, plan)
    conn.execute("UPDATE action_log SET status='moving'")
    conn.commit()
    src, dst = tmp_path / "Old" / "a.mp3", Path(plan.moves[0].dst)
    if moved:
        dst.parent.mkdir(parents=True)
        src.rename(dst)
    actions.recover_actions(conn)
    assert place(conn, a)[0] == str(dst if moved else src)
    assert place(conn, a)[2] == "present"
    state = conn.execute("SELECT status FROM action_log").fetchone()[0]
    assert state == ("applied" if moved else "failed")


def test_another_drive(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020, b"abc")
    monkeypatch.setattr(actions, "same_volume", lambda *_: False)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    assert plan.moves[0].cross_volume
    assert go(conn, plan).done == 1
    assert files(tmp_path / "Library") == {"2020/a.mp3"}
    assert place(conn, a)[0] == plan.moves[0].dst

    class Full:
        free = 0

    add(conn, tmp_path / "Old", "b.mp3", 2020, b"abc")
    monkeypatch.setattr("shutil.disk_usage", lambda *_: Full)
    with pytest.raises(actions.ActionError, match="Not enough room"):
        tidy.plan_tidy(conn, str(tmp_path / "Library"))


def test_only_some_folders_and_one_flat_folder(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, tmp_path / "Old", "a.mp3", 2020)
    add(conn, tmp_path / "Downloads", "b.mp3", 2021)
    plan = tidy.plan_tidy(conn, str(tmp_path / "Old"), "single", root_ids=[2])
    assert [Path(m.dst) for m in plan.moves] == [tmp_path / "Old" / "b.mp3"]
    assert tidy.plan_tidy(conn, str(tmp_path / "Old"), root_ids=[]).moves == []


def test_refused_targets(conn: sqlite3.Connection, tmp_path: Path) -> None:
    write_file(tmp_path / "file", b"x")
    for target, why in [
        ("", "choose"),
        ("relative", "full path"),
        (tmp_path.anchor, "whole drive"),
        (str(tmp_path), "contains your music folder"),
        (str(tmp_path / "file"), "is a file"),
        (str(tmp_path / "Old" / "_cratewise_quarantine" / "x"), "quarantine"),
    ]:
        with pytest.raises(actions.ActionError, match=why):
            tidy.plan_tidy(conn, target)


def test_missing_and_cloud_only_stay(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a = add(conn, tmp_path / "Old", "a.mp3", 2020)
    b = add(conn, tmp_path / "Old", "b.mp3", 2020)
    conn.execute("UPDATE tracks SET status='cloud_only' WHERE id=?", (a,))
    (tmp_path / "Old" / "b.mp3").unlink()
    plan = tidy.plan_tidy(conn, str(tmp_path / "Library"))
    assert plan.moves == []
    assert {s["track_id"] for s in plan.skipped} == {a, b}


def test_year_ignores_broken_clocks() -> None:
    class St:
        st_mtime = 0.0
        st_birthtime = datetime(2021, 5, 1).timestamp()

    assert tidy.year_got(St()) == 2021  # type: ignore[arg-type]
    St.st_birthtime = 0.0
    assert tidy.year_got(St()) == datetime.now().year  # type: ignore[arg-type]
