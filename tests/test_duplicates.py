"""Duplicate finder: pairs, grouping, keeper choice, keeping the user's decisions."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from cratewise.core import duplicates as d
from cratewise.core.library import add_root
from cratewise.core.matching import match_key
from cratewise.db import open_database
from cratewise.paths import path_key
from tests.cleanup_helpers import insert_track, make_fp, noisy


def cand(id: int, **kw: Any) -> d.Candidate:
    base: dict[str, Any] = {
        "id": id, "path": f"/music/{id}.mp3", "root_path": "/music", "filename": f"{id}.mp3",
        "ext": "mp3", "size_bytes": 1000 + id, "content_hash": f"h{id}", "status": "present",
        "is_lossless": 0, "bitrate_kbps": 320, "sample_rate": 44100, "duration_s": 400.0,
        "artist": None, "title": None, "mix": None, "label": None, "year": None,
        "has_artwork": 0, "cutoff_hz": 20000, "quality_verdict": "ok", "match_key": None,
    }  # fmt: skip
    base.update(kw)
    if base["artist"] and base["title"] and "match_key" not in kw:
        base["match_key"] = match_key(base["artist"], base["title"], base["mix"])
    return d.Candidate(**base)


def groups_of(tracks: list[d.Candidate]) -> list[tuple[list[int], str]]:
    return [(g.members, g.kind) for g in d.find_groups(tracks)]


# ---------------------------------------------------------------------- similarity


def test_similarity_identical_noisy_and_random() -> None:
    fp = make_fp(1)
    assert d.fingerprint_similarity(fp, fp)[0] == 1.0
    assert 0.93 < d.fingerprint_similarity(fp, noisy(fp, 0.05))[0] < 0.97
    assert d.fingerprint_similarity(fp, make_fp(2))[0] < 0.6


def test_similarity_finds_the_offset() -> None:
    fp = make_fp(3)
    shifted = np.concatenate([make_fp(4, 5), fp])[: len(fp)]  # 5 extra frames of intro
    sim, off = d.fingerprint_similarity(fp, shifted)
    assert sim > 0.99
    assert off == -5


def test_durations_close() -> None:
    assert d.durations_close(400, 402.9)
    assert not d.durations_close(200, 205)
    assert d.durations_close(500, 509)  # 2 % of long tracks
    assert not d.durations_close(None, 400)


# ---------------------------------------------------------------------- pairs/groups


def test_exact_copies_are_grouped() -> None:
    a = cand(1, content_hash="same", size_bytes=5)
    b = cand(2, content_hash="same", size_bytes=5)
    c = cand(3, content_hash="same", size_bytes=6)  # same hash, other size: not exact
    assert groups_of([a, b, c]) == [([1, 2], "exact")]


def test_same_audio_other_encoding_is_found() -> None:
    fp = make_fp(10)
    tracks = [
        cand(1, fingerprint=fp, duration_s=400.0),
        cand(2, fingerprint=noisy(fp, 0.04), duration_s=401.5),
        cand(3, fingerprint=make_fp(11), duration_s=400.5),  # other song, same length
    ]
    groups = d.find_groups(tracks)
    assert [(g.members, g.kind) for g in groups] == [([1, 2], "same_audio")]
    assert 0.8 <= groups[0].confidence <= 0.99


def test_same_audio_with_extra_silence_is_found() -> None:
    fp = make_fp(12)
    padded = np.concatenate([make_fp(13, 20), noisy(fp, 0.03)])[: len(fp)]
    tracks = [cand(1, fingerprint=fp), cand(2, fingerprint=padded, duration_s=401.0)]
    assert groups_of(tracks) == [([1, 2], "same_audio")]


def test_same_audio_needs_similar_length() -> None:
    fp = make_fp(14)
    tracks = [
        cand(1, fingerprint=fp, duration_s=400.0),
        cand(2, fingerprint=noisy(fp, 0.02), duration_s=380.0),
    ]
    assert groups_of(tracks) == []


def test_too_different_audio_is_not_a_duplicate() -> None:
    fp = make_fp(15)
    tracks = [cand(1, fingerprint=fp), cand(2, fingerprint=noisy(fp, 0.15))]  # ~0.85
    assert groups_of(tracks) == []


def test_original_mix_vs_radio_edit_are_not_duplicates() -> None:
    fp = make_fp(16)
    original = cand(1, artist="Artist", title="Song", mix="Original Mix", fingerprint=fp)
    # Radio edit: the same beginning, but much shorter.
    edit = cand(
        2, artist="Artist", title="Song", mix="Radio Edit", duration_s=210.0,
        fingerprint=noisy(fp, 0.01),
    )  # fmt: skip
    assert groups_of([original, edit]) == []
    # Same length but different mix names: similar intros (0.93) are not enough ...
    extended = cand(
        3, artist="Artist", title="Song", mix="Extended Mix", fingerprint=noisy(fp, 0.07)
    )
    assert groups_of([original, extended]) == []
    # ... only (near) identical audio is, e.g. the same file tagged differently.
    retagged = cand(
        4, artist="Artist", title="Song", mix="Extended Mix", fingerprint=noisy(fp, 0.01)
    )
    assert groups_of([original, retagged]) == [([1, 4], "same_audio")]


def test_same_metadata_without_fingerprints() -> None:
    a = cand(1, artist="Björk", title="Jóga", mix="Original Mix", duration_s=300.0)
    b = cand(2, artist="bjork feat. X", title="Joga", duration_s=302.0)
    far = cand(3, artist="Bjork", title="Joga", duration_s=280.0)
    groups = d.find_groups([a, b, far])
    assert [(g.members, g.kind) for g in groups] == [([1, 2], "same_metadata")]
    assert groups[0].confidence == 0.7


def test_same_metadata_with_disagreeing_audio_gets_low_confidence() -> None:
    a = cand(1, artist="A", title="T", fingerprint=make_fp(20))
    b = cand(2, artist="A", title="T", fingerprint=make_fp(21))
    groups = d.find_groups([a, b])
    assert [(g.members, g.kind) for g in groups] == [([1, 2], "same_metadata")]
    assert groups[0].confidence == pytest.approx(0.5)


def test_group_takes_its_weakest_needed_link() -> None:
    fp = make_fp(30)
    a = cand(1, content_hash="x", size_bytes=9, fingerprint=fp)
    b = cand(2, content_hash="x", size_bytes=9, fingerprint=fp)
    c = cand(3, fingerprint=noisy(fp, 0.04))
    groups = d.find_groups([a, b, c])
    assert len(groups) == 1
    assert groups[0].members == [1, 2, 3]
    assert groups[0].kind == "same_audio"
    assert groups[0].confidence < 1.0


def test_union_find_joins_chains() -> None:
    pairs = [
        d.Pair(1, 2, "exact", 1.0),
        d.Pair(3, 4, "exact", 1.0),
        d.Pair(2, 3, "same_metadata", 0.6),
    ]
    groups = d.group_pairs(pairs)
    assert [(g.members, g.kind, g.confidence) for g in groups] == [
        ([1, 2, 3, 4], "same_metadata", 0.6)
    ]


# ---------------------------------------------------------------------- keeper


def test_keeper_prefers_real_lossless() -> None:
    wav = cand(1, ext="wav", is_lossless=1, bitrate_kbps=1411, cutoff_hz=None)
    mp3 = cand(2, artist="A", title="T", mix="M", label="L", year=2020, has_artwork=1)
    scores = {t.id: d.score_track(t)[0] for t in (wav, mp3)}
    assert d.choose_keeper(scores, {1: wav, 2: mp3}) == 1


def test_fake_lossless_loses_to_an_honest_mp3() -> None:
    fake = cand(1, ext="flac", is_lossless=1, quality_verdict="fake_lossless", cutoff_hz=16000)
    mp3 = cand(2, bitrate_kbps=320, cutoff_hz=20000)
    s_fake, reasons = d.score_track(fake)
    s_mp3, _ = d.score_track(mp3)
    assert s_mp3 > s_fake
    assert any("fake lossless" in r.text for r in reasons)


def test_keeper_reasons_and_preferences() -> None:
    t = cand(
        1, ext="aiff", is_lossless=1, artist="A", title="T", mix="M", label="L", year=2020,
        has_artwork=1, filename="A - T (M).aiff", path="/music/Beatport/A - T (M).aiff",
        cutoff_hz=None,
    )  # fmt: skip
    score, reasons = d.score_track(t, preferred_folder_keys=[path_key("/music/Beatport")])
    texts = [r.text for r in reasons]
    assert texts == [
        "lossless", "sound up to 22.1 kHz", "AIFF (preferred format)", "complete tags",
        "artwork", "tidy filename", "in a preferred folder",
    ]  # fmt: skip
    assert score == pytest.approx(100 + 35.2 + 10 + 10 + 3 + 2 + 5)


def test_missing_file_is_never_the_keeper() -> None:
    gone = cand(1, ext="wav", is_lossless=1, status="missing")
    here = cand(2, bitrate_kbps=128, cutoff_hz=16000)
    scores = {t.id: d.score_track(t)[0] for t in (gone, here)}
    assert d.choose_keeper(scores, {1: gone, 2: here}) == 2


def test_copy_suffix_is_not_tidy_and_ties_prefer_shorter_paths() -> None:
    a = cand(1, filename="A - T (2).mp3", path="/music/a/b/A - T (2).mp3")
    b = cand(2, filename="A - T.mp3", path="/music/a/b/c/A - T.mp3")
    c = cand(3, filename="A - T.mp3", path="/music/A - T.mp3")
    scores = {t.id: d.score_track(t)[0] for t in (a, b, c)}
    assert scores[1] < scores[2] == scores[3]
    assert d.choose_keeper(scores, {1: a, 2: b, 3: c}) == 3


# ---------------------------------------------------------------------- database


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "db.sqlite3")
    music = tmp_path / "Music"
    music.mkdir()
    add_root(c, music)
    return c


def _add(conn: sqlite3.Connection, name: str, **kw: Any) -> int:
    return insert_track(conn, 1, Path("/music") / name, duration_s=400.0, **kw)


def test_find_duplicates_writes_groups_and_reasons(conn: sqlite3.Connection) -> None:
    a = _add(conn, "a.mp3", content_hash="h", size_bytes=10, bitrate_kbps=192)
    b = _add(conn, "b.mp3", content_hash="h", size_bytes=10, bitrate_kbps=320)
    _add(conn, "c.mp3", content_hash="other", size_bytes=10)
    res = d.find_duplicates(conn)
    assert res.groups == 1
    assert res.by_kind == {"exact": 1}
    g = conn.execute("SELECT * FROM duplicate_groups").fetchone()
    assert (g["kind"], g["confidence"], g["status"]) == ("exact", 1.0, "open")
    assert g["keeper_track_id"] == b
    members = conn.execute("SELECT * FROM duplicate_members ORDER BY track_id").fetchall()
    assert [m["track_id"] for m in members] == [a, b]
    assert json.loads(members[1]["reasons"])[0] == {"text": "320 kbps", "points": 32.0}


def test_the_suggested_copy_comes_first(conn: sqlite3.Connection) -> None:
    """Equally good copies: the order on screen follows the suggestion, not the scan."""
    _add(conn, "Old laptop/Downloads/Song.mp3", content_hash="same")
    keep = _add(conn, "House/Song.mp3", content_hash="same")
    d.find_duplicates(conn)
    (group,), _ = d.list_groups(conn)
    assert group["keeper_track_id"] == keep
    assert group["members"][0]["id"] == keep


def test_quarantined_and_disabled_tracks_are_ignored(conn: sqlite3.Connection) -> None:
    _add(conn, "a.mp3", content_hash="h", size_bytes=10)
    _add(conn, "b.mp3", content_hash="h", size_bytes=10, status="quarantined")
    assert d.find_duplicates(conn).groups == 0


def test_recompute_keeps_user_decisions(conn: sqlite3.Connection) -> None:
    a = _add(conn, "a.mp3", content_hash="h", size_bytes=10, bitrate_kbps=320)
    b = _add(conn, "b.mp3", content_hash="h", size_bytes=10, bitrate_kbps=192)
    c = _add(conn, "c.mp3", content_hash="k", size_bytes=11)
    e = _add(conn, "e.mp3", content_hash="k", size_bytes=11)
    d.find_duplicates(conn)
    g1, g2 = (r[0] for r in conn.execute("SELECT id FROM duplicate_groups ORDER BY id"))
    d.set_keeper(conn, g1, b)  # the user prefers the 192 kbps copy
    d.set_group_status(conn, g2, "ignored")  # "not duplicates"

    res = d.find_duplicates(conn)
    assert res.kept_decisions == 2
    rows = {r["id"]: r for r in conn.execute("SELECT * FROM duplicate_groups")}
    assert set(rows) == {g1, g2}
    assert (rows[g1]["keeper_track_id"], rows[g1]["keeper_source"]) == (b, "user")
    assert rows[g2]["status"] == "ignored"

    # A new copy changes the membership: a fresh open group, automatic keeper.
    f = _add(conn, "f.mp3", content_hash="k", size_bytes=11)
    d.find_duplicates(conn)
    rows = {r["id"]: r for r in conn.execute("SELECT * FROM duplicate_groups")}
    assert g2 not in rows
    new = [r for gid, r in rows.items() if gid != g1]
    assert len(new) == 1 and new[0]["status"] == "open"
    members = {
        r[0]
        for r in conn.execute(
            "SELECT track_id FROM duplicate_members WHERE group_id=?", (new[0]["id"],)
        )
    }
    assert members == {c, e, f}
    assert a  # keeps the linter quiet about the unused first copy


def test_resolved_groups_stay_as_a_record(conn: sqlite3.Connection) -> None:
    a = _add(conn, "a.mp3", content_hash="h", size_bytes=10)
    b = _add(conn, "b.mp3", content_hash="h", size_bytes=10)
    d.find_duplicates(conn)
    conn.execute("UPDATE duplicate_groups SET status='resolved'")
    conn.execute("UPDATE tracks SET status='quarantined' WHERE id=?", (b,))
    d.find_duplicates(conn)
    assert conn.execute("SELECT status FROM duplicate_groups").fetchall()[0][0] == "resolved"
    assert d.group_summary(conn)["freed_bytes"] == 10
    assert a


def test_review_helpers(conn: sqlite3.Connection) -> None:
    a = _add(conn, "a.mp3", content_hash="h", size_bytes=10, bitrate_kbps=320)
    b = _add(conn, "b.mp3", content_hash="h", size_bytes=10, bitrate_kbps=128)
    d.find_duplicates(conn)
    items, total = d.list_groups(conn)
    assert total == 1
    assert [m["id"] for m in items[0]["members"]] == [a, b]  # best first
    assert items[0]["reclaimable_bytes"] == 10
    summary = d.group_summary(conn)
    assert summary["counts"]["open"]["exact"] == 1
    assert summary["reclaimable_bytes"] == 10
    assert summary["freed_bytes"] == 0
    assert items[0]["members"][0]["rel_path"] == "a.mp3"
    groups, tracks = d.files_to_resolve(conn, kind="exact")
    assert (groups, tracks) == ([items[0]["id"]], [b])
    with pytest.raises(d.ReviewError):
        d.set_keeper(conn, items[0]["id"], 9999)
    with pytest.raises(d.ReviewError):
        d.set_group_status(conn, items[0]["id"], "resolved")
    with pytest.raises(d.ReviewError):
        d.list_groups(conn, status="nope")


def test_a_song_that_starts_with_silence_is_found() -> None:
    fp = make_fp(12)
    fp[:200] = fp[0]  # 25 seconds of the same
    other = make_fp(13)
    other[:200] = fp[0]
    tracks = [
        cand(1, fingerprint=fp),
        cand(2, fingerprint=noisy(fp, 0.02)),
        cand(3, fingerprint=other),
    ]
    assert [(p.a, p.b) for p in d.audio_pairs(tracks)] == [(1, 2)]
    assert [(p.a, p.b) for p in d.audio_pairs(tracks, wanted={2})] == [(1, 2)]
