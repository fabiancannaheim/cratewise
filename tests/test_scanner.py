import os
import random
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import scanner
from cratewise.core.library import add_root
from cratewise.core.scanner import (
    HASH_CHUNK,
    ExcludeMatcher,
    ScanResult,
    glob_to_regex,
    quick_hash,
    scan,
)
from cratewise.db import open_database
from tests.conftest import long_path

DEFAULT_EXCLUDES = ["**/_cratewise_quarantine/**", "**/.Trash*/**", "**/$RECYCLE.BIN/**"]


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return open_database(tmp_path / "app" / "db.sqlite3")


@pytest.fixture
def music(tmp_path: Path) -> Path:
    d = tmp_path / "Music"
    d.mkdir()
    return d


_rng = random.Random(7)


def make(path: Path, size: int = 4096, data: bytes | None = None) -> Path:
    long_path(path.parent).mkdir(parents=True, exist_ok=True)
    long_path(path).write_bytes(data if data is not None else _rng.randbytes(size))
    return path


def rows(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Tracks by file name."""
    return {r["filename"]: dict(r) for r in conn.execute("SELECT * FROM tracks")}


def run(conn: sqlite3.Connection, **kw: Any) -> ScanResult:
    kw.setdefault("exclude_globs", DEFAULT_EXCLUDES)
    return scan(conn, **kw)


# ---------------------------------------------------------------------- basics


def test_first_scan_finds_audio_only(conn: sqlite3.Connection, music: Path) -> None:
    make(music / "House" / "a.mp3")
    make(music / "House" / "b.WAV")
    make(music / "Techno" / "deep" / "c.flac")
    make(music / "cover.jpg")
    make(music / "notes.txt")
    make(music / "House" / "._a.mp3")  # macOS sidecar
    make(music / "_cratewise_quarantine" / "old.mp3")
    make(music / "$RECYCLE.BIN" / "x.mp3")
    add_root(conn, music)

    res = run(conn)
    assert (res.files_seen, res.new, res.now_missing) == (3, 3, 0)
    assert res.roots_scanned == [str(music)]
    t = rows(conn)
    assert set(t) == {"a.mp3", "b.WAV", "c.flac"}
    b = t["b.WAV"]
    assert b["ext"] == "wav"
    assert b["status"] == "present"
    assert b["path"] == str(music / "House" / "b.WAV")
    assert b["rel_path"] == str(Path("House") / "b.WAV")
    assert b["size_bytes"] == 4096
    assert b["content_hash"].startswith("b2q1:")
    assert b["first_seen_at"] == b["last_seen_at"]


def test_rescan_is_idempotent(conn: sqlite3.Connection, music: Path) -> None:
    for i in range(30):
        make(music / f"dir{i % 4}" / f"t{i}.mp3")
    add_root(conn, music)
    run(conn)
    before = rows(conn)
    res = run(conn)
    assert (res.unchanged, res.new, res.changed, res.moved, res.now_missing) == (30, 0, 0, 0, 0)
    after = rows(conn)
    for name, row in before.items():
        row.pop("last_seen_at")
        after[name].pop("last_seen_at")
    assert after == before


def test_changed_file_is_rehashed(conn: sqlite3.Connection, music: Path) -> None:
    f = make(music / "a.mp3")
    add_root(conn, music)
    run(conn)
    old = rows(conn)["a.mp3"]
    make(f, size=5000)
    res = run(conn)
    assert (res.changed, res.unchanged, res.new) == (1, 0, 0)
    new = rows(conn)["a.mp3"]
    assert new["id"] == old["id"]
    assert new["size_bytes"] == 5000
    assert new["content_hash"] != old["content_hash"]


def test_touched_file_same_content_keeps_hash(conn: sqlite3.Connection, music: Path) -> None:
    f = make(music / "a.mp3")
    add_root(conn, music)
    run(conn)
    old = rows(conn)["a.mp3"]
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    res = run(conn)
    assert res.changed == 1
    assert rows(conn)["a.mp3"]["content_hash"] == old["content_hash"]


def test_missing_and_back_again(conn: sqlite3.Connection, music: Path) -> None:
    f = make(music / "a.mp3")
    make(music / "b.mp3")
    add_root(conn, music)
    run(conn)
    data = f.read_bytes()
    st = f.stat()
    f.unlink()
    res = run(conn)
    assert (res.now_missing, res.unchanged) == (1, 1)
    assert rows(conn)["a.mp3"]["status"] == "missing"
    # A second scan doesn't count it again.
    assert run(conn).now_missing == 0

    f.write_bytes(data)
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    res = run(conn)
    assert (res.returned, res.new) == (1, 0)
    assert rows(conn)["a.mp3"]["status"] == "present"


# ---------------------------------------------------------------------- moves


def test_moved_file_keeps_its_row(conn: sqlite3.Connection, music: Path) -> None:
    f = make(music / "Inbox" / "track.mp3")
    add_root(conn, music)
    run(conn)
    conn.execute("UPDATE tracks SET bpm = 124.0")  # stands in for analysis results
    old = rows(conn)["track.mp3"]

    target = music / "House" / "2024" / "Artist - Track.mp3"
    target.parent.mkdir(parents=True)
    f.rename(target)
    res = run(conn)
    assert (res.moved, res.new, res.now_missing) == (1, 0, 0)
    t = rows(conn)
    assert set(t) == {"Artist - Track.mp3"}
    moved = t["Artist - Track.mp3"]
    assert moved["id"] == old["id"]
    assert moved["path"] == str(target)
    assert moved["rel_path"] == str(Path("House", "2024", "Artist - Track.mp3"))
    assert moved["bpm"] == 124.0
    assert moved["first_seen_at"] == old["first_seen_at"]
    assert moved["status"] == "present"


def test_move_between_music_folders(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a, b = tmp_path / "A", tmp_path / "B"
    f = make(a / "x.flac")
    b.mkdir()
    root_a, root_b = add_root(conn, a), add_root(conn, b)
    run(conn)
    f.rename(b / "x.flac")
    res = run(conn)
    assert res.moved == 1
    assert rows(conn)["x.flac"]["root_id"] == root_b.id != root_a.id


def test_a_damaged_file_stays_marked_after_a_move(conn: sqlite3.Connection, music: Path) -> None:
    f = make(music / "bad.mp3")
    add_root(conn, music)
    run(conn)
    conn.execute("UPDATE tracks SET status = 'unreadable'")  # as the analysis does
    f.rename(music / "renamed.mp3")
    assert run(conn).moved == 1
    assert rows(conn)["renamed.mp3"]["status"] == "unreadable"


def test_copy_is_new_not_moved(conn: sqlite3.Connection, music: Path) -> None:
    f = make(music / "a.mp3")
    add_root(conn, music)
    run(conn)
    make(music / "copy" / "a.mp3", data=f.read_bytes())
    res = run(conn)
    assert (res.new, res.moved, res.unchanged) == (1, 0, 1)


def test_identical_duplicates_move_prefers_same_name(conn: sqlite3.Connection, music: Path) -> None:
    data = _rng.randbytes(2048)
    make(music / "one.mp3", data=data)
    make(music / "two.mp3", data=data)
    add_root(conn, music)
    run(conn)
    ids = {n: r["id"] for n, r in rows(conn).items()}
    (music / "one.mp3").unlink()
    (music / "sub").mkdir()
    (music / "two.mp3").rename(music / "sub" / "two.mp3")
    res = run(conn)
    assert (res.moved, res.now_missing) == (1, 1)
    t = rows(conn)
    assert t["two.mp3"]["id"] == ids["two.mp3"]
    assert t["one.mp3"]["status"] == "missing"


# ---------------------------------------------------------------------- awkward paths


def test_unicode_names_are_stored_exactly(conn: sqlite3.Connection, music: Path) -> None:
    names = [
        "Björk – Jóga.mp3",
        unicodedata.normalize("NFD", "Ø Remix — Café.flac"),
        "坂本龍一 - 戦場のメリークリスマス.wav",
        "Fire 🔥 Edit.m4a",
    ]
    for n in names:
        make(music / "Ünïcødé" / n)
    add_root(conn, music)
    res = run(conn)
    assert res.new == 4
    assert not res.problems
    stored = {r["filename"] for r in conn.execute("SELECT filename FROM tracks")}
    disk = {p.name for p in (music / "Ünïcødé").iterdir()}
    assert stored == disk  # exactly as the OS returns them (macOS may store NFD)
    assert run(conn).unchanged == 4


def test_long_paths(conn: sqlite3.Connection, music: Path) -> None:
    deep = music.joinpath(*[f"level_{i}_{'ü' * 40}" for i in range(7)])
    target = make(deep / "Jóga 🎧.mp3", size=HASH_CHUNK * 4)
    assert len(str(target)) > 260
    add_root(conn, music)
    res = run(conn)
    assert (res.new, res.unreadable, res.problems) == (1, 0, [])
    row = rows(conn)["Jóga 🎧.mp3"]
    assert row["path"] == str(target)
    assert row["content_hash"]
    assert run(conn).unchanged == 1


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need admin rights on Windows")
def test_symlinks_are_not_followed(conn: sqlite3.Connection, music: Path, tmp_path: Path) -> None:
    other = tmp_path / "Other"
    make(other / "x.mp3")
    make(music / "real.mp3")
    (music / "link").symlink_to(other, target_is_directory=True)
    (music / "loop").symlink_to(music, target_is_directory=True)
    (music / "file-link.mp3").symlink_to(other / "x.mp3")
    add_root(conn, music)
    assert run(conn).files_seen == 1


# ---------------------------------------------------------------------- safety


def test_offline_root_leaves_tracks_alone(conn: sqlite3.Connection, tmp_path: Path) -> None:
    nas = tmp_path / "NAS"
    make(nas / "a.mp3")
    add_root(conn, nas)
    run(conn)
    nas.rename(tmp_path / "NAS-unplugged")
    res = run(conn)
    assert res.roots_offline == [str(nas)]
    assert res.roots_scanned == []
    assert (res.now_missing, res.files_seen) == (0, 0)
    assert rows(conn)["a.mp3"]["status"] == "present"


def test_unreadable_folder_does_not_mark_tracks_missing(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(music / "Locked" / "a.mp3")
    make(music / "Open" / "b.mp3")
    add_root(conn, music)
    run(conn)

    real_scandir = os.scandir

    def flaky_scandir(path: Any) -> Any:
        if Path(path).name == "Locked":
            raise PermissionError(13, "Access is denied")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", flaky_scandir)
    res = run(conn)
    assert res.now_missing == 0
    assert any("Locked" in p.path and "not readable" in p.message for p in res.problems)
    assert rows(conn)["a.mp3"]["status"] == "present"


def test_unreadable_file_is_flagged_and_recovers(
    conn: sqlite3.Connection, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(music / "locked.wav")
    make(music / "ok.wav")
    add_root(conn, music)
    real_hash = scanner.quick_hash

    def hash_or_fail(path: Path, size: int) -> str:
        if path.name == "locked.wav":
            raise PermissionError(13, "in use")
        return real_hash(path, size)

    monkeypatch.setattr(scanner, "quick_hash", hash_or_fail)
    res = run(conn)
    assert (res.new, res.unreadable) == (2, 1)
    assert rows(conn)["locked.wav"]["status"] == "unreadable"
    assert "access denied" in res.problems[0].message

    monkeypatch.setattr(scanner, "quick_hash", real_hash)
    res = run(conn)
    assert (res.unchanged, res.unreadable) == (2, 0)
    row = rows(conn)["locked.wav"]
    assert row["status"] == "present"
    assert row["content_hash"]


def test_interrupted_scan_marks_nothing_missing(conn: sqlite3.Connection, music: Path) -> None:
    gone = make(music / "gone.mp3")
    add_root(conn, music)
    run(conn)
    gone.unlink()
    for i in range(10):
        make(music / f"new{i}.mp3")

    def stop(phase: str, done: int, total: int | None) -> None:
        if phase == scanner.PHASE_HASH and done > 0:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(conn, progress=stop)
    assert rows(conn)["gone.mp3"]["status"] == "present"
    # The next full scan sorts everything out.
    res = run(conn)
    assert res.now_missing + res.moved == 1
    assert len(rows(conn)) == 11


# ---------------------------------------------------------------------- cloud placeholders


@pytest.fixture
def fake_cloud(monkeypatch: pytest.MonkeyPatch) -> set[int]:
    """Files whose size is in this set look like online-only placeholders.

    Opening one in the scanner fails the test (it would trigger a download).
    """
    online_sizes: set[int] = set()
    real_hash = scanner.quick_hash

    def placeholder(st: Any, platform: str = sys.platform) -> bool:
        return getattr(st, "st_size", -1) in online_sizes

    def never_download(path: Path, size: int) -> str:
        assert size not in online_sizes, "an online-only file was opened"
        return real_hash(path, size)

    monkeypatch.setattr(scanner, "is_cloud_placeholder", placeholder)
    monkeypatch.setattr(scanner, "quick_hash", never_download)
    return online_sizes


def test_cloud_only_files_are_not_read(
    conn: sqlite3.Connection, music: Path, fake_cloud: set[int]
) -> None:
    make(music / "kDrive" / "cloud.mp3", size=7777)
    make(music / "local.mp3", size=1234)
    fake_cloud.add(7777)
    add_root(conn, music)
    res = run(conn)
    assert (res.new, res.cloud_only) == (2, 1)
    t = rows(conn)
    assert t["cloud.mp3"]["status"] == "cloud_only"
    assert t["cloud.mp3"]["content_hash"] is None
    assert t["local.mp3"]["status"] == "present"

    # Downloaded later (e.g. "keep on this device" in kDrive): now it gets hashed.
    fake_cloud.clear()
    res = run(conn)
    assert res.unchanged == 2
    assert rows(conn)["cloud.mp3"]["status"] == "present"
    assert rows(conn)["cloud.mp3"]["content_hash"]


def test_cloud_only_move_matches_by_name_and_size(
    conn: sqlite3.Connection, music: Path, fake_cloud: set[int]
) -> None:
    f = make(music / "a" / "cloud.mp3", size=7777)
    fake_cloud.add(7777)
    add_root(conn, music)
    run(conn)
    old_id = rows(conn)["cloud.mp3"]["id"]
    (music / "b").mkdir()
    target = music / "b" / "cloud.mp3"
    f.rename(target)
    res = run(conn)
    assert res.moved == 1
    assert rows(conn)["cloud.mp3"]["id"] == old_id


# ---------------------------------------------------------------------- selection


def test_only_selected_and_enabled_roots(conn: sqlite3.Connection, tmp_path: Path) -> None:
    a, b = tmp_path / "A", tmp_path / "B"
    make(a / "a.mp3")
    make(b / "b.mp3")
    ra, rb = add_root(conn, a), add_root(conn, b)
    res = run(conn, root_ids=[ra.id])
    assert res.roots_scanned == [str(a)]
    assert set(rows(conn)) == {"a.mp3"}
    conn.execute("UPDATE library_roots SET enabled = 0 WHERE id = ?", (rb.id,))
    res = run(conn)
    assert res.roots_scanned == [str(a)]
    # Unscanned roots are never touched.
    (a / "a.mp3").unlink()
    assert run(conn, root_ids=[rb.id]).now_missing == 0


# ---------------------------------------------------------------------- helpers


@pytest.mark.parametrize(
    ("pattern", "path", "match"),
    [
        ("**/_cratewise_quarantine/**", "_cratewise_quarantine/a.mp3", True),
        ("**/_cratewise_quarantine/**", "x/y/_cratewise_quarantine/a.mp3", True),
        ("**/_cratewise_quarantine/**", "x/_cratewise_quarantine2/a.mp3", False),
        ("**/.Trash*/**", ".Trash-1000/", True),
        ("**/$RECYCLE.BIN/**", "$RECYCLE.BIN/a", True),
        ("*.wav", "a.wav", True),
        ("*.wav", "dir/a.wav", False),
        ("**/*.wav", "dir/a.wav", True),
        ("Promo?/**", "Promo1/a.mp3", True),
        ("[!a]*.mp3", "b.mp3", True),
        ("[!a]*.mp3", "a.mp3", False),
    ],
)
def test_glob_to_regex(pattern: str, path: str, match: bool) -> None:
    import re

    assert bool(re.fullmatch(glob_to_regex(pattern), path)) is match


def test_exclude_matcher_case_and_absolute_patterns() -> None:
    win = ExcludeMatcher(["**/Promos/**", "D:/Music/Old/**"], platform="win32")
    assert win.excludes_dir("House/promos", "D:\\Music\\House\\promos")
    assert win.excludes_file("x.mp3", "d:\\music\\old\\x.mp3")
    linux = ExcludeMatcher(["**/Promos/**"], platform="linux")
    assert not linux.excludes_dir("House/promos", "/m/House/promos")
    assert linux.excludes_dir("House/Promos", "/m/House/Promos")


def test_quick_hash_reads_start_middle_and_end(tmp_path: Path) -> None:
    size = HASH_CHUNK * 10
    base = bytearray(_rng.randbytes(size))
    a = make(tmp_path / "a.bin", data=bytes(base))
    middle = bytearray(base)
    middle[size // 2] ^= 0xFF
    b = make(tmp_path / "b.bin", data=bytes(middle))
    unread = bytearray(base)
    unread[HASH_CHUNK * 2] ^= 0xFF  # between the sampled pieces
    c = make(tmp_path / "c.bin", data=bytes(unread))
    assert quick_hash(a, size) != quick_hash(b, size)
    assert quick_hash(a, size) == quick_hash(c, size)
    small = make(tmp_path / "s.bin", data=b"abc")
    assert quick_hash(small, 3) != quick_hash(small, 4)  # size is part of the hash


# ---------------------------------------------------------------------- generated fixtures


def test_scan_generated_fixtures(
    conn: sqlite3.Connection, fixtures_dir: Path, fixture_manifest: dict[str, Any]
) -> None:
    def mtimes() -> dict[Path, int]:
        return {p: p.stat().st_mtime_ns for p in long_path(fixtures_dir).rglob("*") if p.is_file()}

    before = mtimes()
    add_root(conn, fixtures_dir)
    res = run(conn)
    audio = [
        f
        for f in fixture_manifest["files"]
        if Path(f["path"]).suffix[1:].lower() in scanner.AUDIO_EXTENSIONS
    ]
    assert res.files_seen == len(audio)
    assert res.new == len(audio)
    assert run(conn).unchanged == len(audio)
    assert mtimes() == before  # scanning never changes a file
