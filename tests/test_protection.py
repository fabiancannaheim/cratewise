"""Protect my files, and development apart from the real data (docs/PLAN_GENRE_MAGIC.md, G0)."""

from __future__ import annotations

import ast
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import cratewise
from cratewise import config
from cratewise.api.app import create_app
from cratewise.config import AppPaths, RealDataError
from cratewise.core import actions, keystore, protection
from tests.test_actions import add_file, plan_and_record
from tests.test_actions import conn as conn
from tests.test_actions import music as music

SRC = Path(cratewise.__file__).parent


def _everything(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


# ---------------------------------------------------------------- the lock


def test_on_in_the_installed_app_off_in_a_run_from_source(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not protection.is_on(conn)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert protection.is_on(conn)
    protection.switch(conn, False)
    assert not protection.is_on(conn)
    protection.switch(conn, True)
    with pytest.raises(protection.ProtectedError):
        protection.permit(conn)


def test_no_step_moves_a_file(conn: sqlite3.Connection, music: Path) -> None:
    ids = [add_file(conn, music, f"House/{n}.mp3", n.encode()) for n in "abc"]
    first = plan_and_record(conn, ids[:1])
    actions.apply_batch(conn, first.batch_id)  # done before the switch: could be undone
    second = plan_and_record(conn, ids[1:2])
    before = _everything(music)

    protection.switch(conn, True)
    with pytest.raises(protection.ProtectedError):
        actions.apply_batch(conn, second.batch_id)
    with pytest.raises(protection.ProtectedError):
        actions.undo(conn, first.batch_id)
    third = actions.plan_quarantine(conn, ids[2:3])  # looking is allowed
    with pytest.raises(protection.ProtectedError):
        actions.record_plan(conn, third)
    assert _everything(music) == before
    waiting = "SELECT COUNT(*) FROM action_log WHERE status = 'planned'"
    assert conn.execute(waiting).fetchone()[0] == 0  # nothing starts by itself later

    protection.switch(conn, False)
    assert actions.undo(conn, first.batch_id).done == 1
    assert (music / "House" / "a.mp3").read_bytes() == b"a"


def test_repair_after_a_crash_waits(conn: sqlite3.Connection, music: Path) -> None:
    """A copy was finished, its original not yet removed: settling that would remove a file."""
    plan_and_record(conn, [add_file(conn, music, "a.mp3")])
    row = conn.execute("SELECT * FROM action_log").fetchone()
    src, dst = Path(row["src_path"]), Path(row["dst_path"])
    dst.parent.mkdir(parents=True)
    dst.write_bytes(src.read_bytes())
    conn.execute("UPDATE action_log SET status = 'moving'")
    conn.commit()
    protection.switch(conn, True)
    before = _everything(music)
    actions.recover_actions(conn)
    assert _everything(music) == before
    assert conn.execute("SELECT status FROM action_log").fetchone()[0] == "moving"
    protection.switch(conn, False)
    actions.recover_actions(conn)
    assert not src.exists() and dst.exists()


# Everything in Cratewise that can move, rename or remove a file, and what it is for. Only
# core/actions.py touches music. A new place has to be looked at and written down here.
OWN_FILES = {
    "api/routes/answers.py": "a file with answers on its way in",
    "api/routes/friends.py": "a friend's file on its way in",
    "api/routes/rekordbox.py": "our copy of Rekordbox's export file, on its way in",
    "config.py": "the settings file",
    "core/actions.py": "music, only with a Permit",
    "core/artwork.py": "cache of covers",
    "core/backup.py": "old copies of the database",
    "core/cues.py": "cache",
    "core/identify.py": "a downloaded cover",
    "core/jobs.py": "our copy of a friend's file, of answers or of Rekordbox's, after it was read",
    "core/keep.py": "cache",
    "core/loops.py": "a new WAV that didn't work out",
    "core/preview.py": "cache",
    "core/proof.py": "cache",
    "core/share.py": "the file for friends",
    "core/share_folder.py": "my own file for friends",
    "core/sound_models.py": "the sound models",
    "core/spotify.py": "the login",
    "core/usb/export.py": "the USB stick",
    "db/migrate.py": "copies of the database",
}
_NAMES = {"unlink", "rmtree", "rmdir", "removedirs", "renames"}
_OF_MODULES = {("os", "remove"), ("os", "rename"), ("os", "replace"), ("shutil", "move")}


def _touches(tree: ast.AST) -> bool:
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
            continue
        f = n.func
        if f.attr in _NAMES:
            return True
        if isinstance(f.value, ast.Name) and (f.value.id, f.attr) in _OF_MODULES:
            return True
        # Path.rename and Path.replace take one argument, str.replace takes two.
        if f.attr in ("rename", "replace") and len(n.args) == 1 and not n.keywords:
            return True
    return False


def test_no_way_around_the_lock() -> None:
    found = {
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.py")
        if _touches(ast.parse(p.read_text(encoding="utf-8")))
    }
    assert found == set(OWN_FILES)
    # In actions.py only functions that are given a Permit, or called by one, remove or rename.
    tree = ast.parse((SRC / "core/actions.py").read_text(encoding="utf-8"))
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    helpers = {
        "_rename_no_overwrite": {"move_file", "_copy_verify_remove"},
        "_copy_verify_remove": {"move_file"},
        "_remove_quietly": {"_copy_verify_remove", "_recover_move", "_recover_restore"},
        "_remove_empty_dirs": {"undo", "_leave_no_empty_dirs"},
        "_leave_no_empty_dirs": {"apply_batch"},
    }
    asks = {"apply_batch", "undo"}  # ... protection.permit for every file
    for name, f in functions.items():
        if _touches(f):
            given = any(a.arg == "permit" for a in f.args.args)
            assert given or name in helpers, name
        for call in ast.walk(f):
            if isinstance(call, ast.Name) and call.id in helpers and name != call.id:
                assert name in helpers[call.id], f"{name} uses {call.id}"
    for name in asks:
        assert "protection.permit(conn)" in ast.unparse(functions[name])


def test_api(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    app = create_app(paths=paths)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as c:
        assert c.get("/api/protection").json() == {"on": False}
        assert c.put("/api/protection", json={"on": True}).json() == {"on": True}
        assert c.get("/api/protection").json() == {"on": True}
        assert c.put("/api/protection", json={}).status_code == 422


# ---------------------------------------------------------------- two worlds


def test_a_run_from_source_never_opens_the_real_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CRATEWISE_HOME")
    monkeypatch.delenv(config.REAL_ENV, raising=False)
    with pytest.raises(RealDataError, match="CRATEWISE_HOME"):
        AppPaths.default()
    monkeypatch.setenv(config.REAL_ENV, "1")
    assert AppPaths.default().db_file.name == "cratewise.sqlite3"
    monkeypatch.delenv(config.REAL_ENV)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert AppPaths.default().db_file.name == "cratewise.sqlite3"


def test_keys_and_port_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    assert keystore._service() == "cratewise-dev"
    assert config.ServerConfig().port == 8766
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert config.ServerConfig().port == 8765
    assert keystore._service() == "cratewise-dev"  # still a folder of its own
    monkeypatch.delenv("CRATEWISE_HOME")
    assert keystore._service() == "cratewise"
