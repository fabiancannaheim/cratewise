"""Issue finder: every v1 rule, and recomputing without losing "ignore"."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import issues
from cratewise.core.library import add_root
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track


def row(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 1, "status": "present", "is_lossless": 0, "bitrate_kbps": 320, "cutoff_hz": 20000,
        "quality_verdict": "ok", "artist": "A", "title": "T", "clipping_ratio": 0.01,
        "duration_s": 400.0, "tag_bpm": None, "bpm": 124.0, "fileinfo_status": "ok",
        "fileinfo_error": None, "tags_status": "ok", "tag_bpm_agrees": None,
        "truncated": None, "club": None, "lufs": -9.0,
    }  # fmt: skip
    return base | kw


def kinds(r: dict[str, Any]) -> list[str]:
    return [f.kind for f in issues.detect(r)]


def test_clean_track_has_no_issues() -> None:
    assert kinds(row()) == []


@pytest.mark.parametrize(
    ("changes", "expected", "words"),
    [
        ({"status": "missing"}, ["missing_file"], "Not found"),
        ({"status": "unreadable", "fileinfo_error": "bad header"}, ["unreadable"], "bad header"),
        ({"fileinfo_status": "failed"}, ["unreadable"], "Can't be read"),
        ({"is_lossless": 1, "quality_verdict": "fake_lossless", "cutoff_hz": 16100},
         ["fake_lossless"], "16.1 kHz (typical of a 128 kbps MP3)"),
        ({"is_lossless": 1, "quality_verdict": "suspicious", "cutoff_hz": 20100},
         ["suspicious_lossless"], "20.1 kHz"),
        ({"quality_verdict": "low_bitrate", "bitrate_kbps": 128, "cutoff_hz": 16000},
         ["low_bitrate"], "128 kbps, sound up to 16.0 kHz"),
        ({"quality_verdict": "low_bitrate", "bitrate_kbps": 320, "cutoff_hz": 16000},
         ["low_bitrate"], "Says 320 kbps"),
        ({"artist": "", "title": None}, ["missing_tags"], "No artist and no title tag"),
        ({"clipping_ratio": 0.15}, ["clipping"], "15%"),
        ({"tag_bpm": 150.0, "bpm": 120.0, "tag_bpm_agrees": 0}, ["bpm_mismatch"], "150"),
        ({"duration_s": 12.0}, ["tiny_file"], "12 seconds"),
        ({"truncated": 1}, ["truncated"], "stops early"),
    ],
)  # fmt: skip
def test_rules(changes: dict[str, Any], expected: list[str], words: str) -> None:
    found = issues.detect(row(**changes))
    assert [f.kind for f in found] == expected
    assert words in found[0].details["text"]


def test_tags_not_read_yet_are_not_missing() -> None:
    assert kinds(row(artist=None, title=None, tags_status=None)) == []


def test_tag_bpm_that_agrees_is_fine() -> None:
    assert kinds(row(tag_bpm=62.0, bpm=124.0, tag_bpm_agrees=1)) == []


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "db.sqlite3")
    music = tmp_path / "Music"
    music.mkdir()
    add_root(c, music)
    return c


def test_find_issues_recompute_keeps_ignored(conn: sqlite3.Connection) -> None:
    a = insert_track(conn, 1, Path("/m/a.mp3"), artist="", title="T", duration_s=300.0)
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status)"
        " VALUES (?, 'tags', 1, 'ok')",
        (a,),
    )
    b = insert_track(
        conn, 1, Path("/m/b.flac"), artist="B", title="T", duration_s=300.0, is_lossless=1,
        quality_verdict="fake_lossless", cutoff_hz=16000,
    )  # fmt: skip
    insert_track(conn, 1, Path("/m/q.mp3"), artist="", title="", status="quarantined")
    res = issues.find_issues(conn)
    assert (res.added, res.open) == (2, 2)
    assert res.by_kind == {"missing_tags": 1, "fake_lossless": 1}

    (issue_a,) = conn.execute("SELECT id FROM issues WHERE track_id=?", (a,)).fetchone()
    assert issues.set_issue_status(conn, [issue_a], "ignored") == 1
    res = issues.find_issues(conn)
    assert (res.added, res.open, res.ignored) == (0, 1, 1)
    status = conn.execute("SELECT status FROM issues WHERE id=?", (issue_a,)).fetchone()[0]
    assert status == "ignored"

    # Fixed outside Cratewise: the open issue goes away.
    conn.execute("UPDATE tracks SET quality_verdict='ok' WHERE id=?", (b,))
    res = issues.find_issues(conn)
    assert (res.removed, res.open) == (1, 0)

    counts = issues.issue_counts(conn)
    assert counts["missing_tags"] == {"open": 0, "ignored": 1}
    with pytest.raises(ValueError):
        issues.set_issue_status(conn, [issue_a], "resolved")


def test_bpm_mismatch_from_analysis_runs(conn: sqlite3.Connection) -> None:
    t = insert_track(conn, 1, Path("/m/a.mp3"), artist="A", title="T", tag_bpm=150.0, bpm=120.0)
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
        " VALUES (?, 'tempo_key', 4, 'ok', ?)",
        (t, json.dumps({"tag_bpm_agrees": False})),
    )
    issues.find_issues(conn)
    items, total = issues.list_issues(conn, kind="bpm_mismatch")
    assert total == 1
    assert items[0]["details"]["text"] == "Tag says 150 BPM, detected 120.0 BPM."
    assert items[0]["artist"] == "A"


def test_missing_tags_suggestions(conn: sqlite3.Connection) -> None:
    def tags_read(t: int) -> None:
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status)"
            " VALUES (?, 'tags', 1, 'ok')",
            (t,),
        )

    bp = insert_track(
        conn, 1, Path("/m/10612098_Marmara_(Original Mix).wav"), artist="", title="Marmara"
    )
    tags_read(bp)
    copy = insert_track(
        conn, 1, Path("/m/Ry X - Marmara.mp3"), artist="Ry X", title="Marmara", mix="Original Mix"
    )
    plain = insert_track(conn, 1, Path("/m/untitled.mp3"), artist="", title="untitled")
    tags_read(plain)
    other = insert_track(conn, 1, Path("/m/x.mp3"), artist="", title="X")
    tags_read(other)
    g = conn.execute(
        "INSERT INTO duplicate_groups (kind, status, confidence, created_at, updated_at)"
        " VALUES ('same_audio', 'open', 0.99, 'now', 'now')"
    ).lastrowid
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id) VALUES (?, ?)", [(g, bp), (g, copy)]
    )
    issues.find_issues(conn)
    items, _ = issues.list_issues(conn, kind="missing_tags")
    by_track = {i["track_id"]: i.get("suggestion") for i in items}
    assert by_track[bp] == {
        "from_copy": {
            "track_id": copy,
            "artist": "Ry X",
            "title": "Marmara",
            "mix": "Original Mix",
        },
        "beatport_id": "10612098",
    }
    assert by_track[plain] is None and by_track[other] is None


def test_quiet_tracks_are_compared_with_the_library(conn: sqlite3.Connection) -> None:
    def add(name: str, lufs: float | None, **kw: Any) -> int:
        return insert_track(
            conn, 1, Path(f"/m/{name}.mp3"), artist="A", title=name, lufs=lufs, **kw
        )

    quiet = add("quiet", -16.4)
    add("nearly", -14.9)
    for i in range(10):
        add(f"n{i}", -9.0)
    issues.find_issues(conn)
    assert issues.list_issues(conn, kind="quiet")[1] == 0  # too few tracks to compare with
    for i in range(10, 30):
        add(f"n{i}", -9.0)
    add("unheard", None)
    for i in range(60):  # what's gone doesn't move the middle
        add(f"gone{i}", -30.0, status="missing")
    issues.find_issues(conn)
    items, total = issues.list_issues(conn, kind="quiet")
    assert total == 1 and items[0]["track_id"] == quiet
    assert "+7 dB" in items[0]["details"]["text"] and items[0]["severity"] == "warning"


def test_a_cut_off_file_is_found_from_the_analysis(conn: sqlite3.Connection) -> None:
    t = insert_track(conn, 1, Path("/m/cut.mp3"), artist="A", title="T", duration_s=300.0)
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
        " VALUES (?, 'quality', 2, 'ok', ?)",
        (t, json.dumps({"truncated": True})),
    )
    issues.find_issues(conn)
    items, total = issues.list_issues(conn, kind="truncated")
    assert total == 1 and items[0]["severity"] == "problem"
