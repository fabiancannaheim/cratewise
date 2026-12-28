"""Playlist matching (M9): the user's version rule, tricky names, decisions."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import playlist_match as pm
from cratewise.core import playlists
from cratewise.core.library import add_root
from cratewise.core.spotify import ItemInfo, PlaylistInfo
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file


@pytest.mark.parametrize(
    ("mix", "version"),
    [
        (None, ""),
        ("Original Mix", ""),
        ("Radio Edit", ""),
        ("Extended Mix", ""),
        ("Club Mix", ""),
        ("2012 Remaster", ""),
        ("Extended Version", ""),
        ("Dennis Ferrer Remix", "dennis ferrer remix"),
        ("Dennis Ferrer Extended Remix", "dennis ferrer remix"),
        ("Dennis Ferrer Remix - Radio Edit", "dennis ferrer remix"),
        ("Dennis Ferrer RMX", "dennis ferrer remix"),
        ("Extended Dub", "dub"),
        ("Instrumental", "instrumental"),
        ("A Cappella", "acapella"),
        ("VIP Mix", "vip"),
        ("Live", "live"),
        ("Todd Terje Edit", "todd terje"),
        ("Todd Terje Re-Edit", "todd terje reedit"),
    ],
)
def test_version_of(mix: str | None, version: str) -> None:
    assert pm.version_of(mix) == version


def test_durations_agree() -> None:
    assert pm.durations_agree(300, 302.5)
    assert pm.durations_agree(600, 611)  # 2 %
    assert not pm.durations_agree(214, 637)
    assert pm.durations_agree(None, 300)


# ---------------------------------------------------------------------- library


LIBRARY: list[dict[str, Any]] = [
    dict(name="strobe", artist="deadmau5", title="Strobe", mix="Original Mix", duration_s=637.0),
    dict(name="opus_ext", artist="Eric Prydz", title="Opus", mix="Extended Mix", duration_s=543.0),
    dict(name="heyhey_orig", artist="Dennis Ferrer", title="Hey Hey", mix=None, duration_s=420.0),
    dict(name="cola", artist="CamelPhat & Elderbrook", title="Cola", mix="Original Mix",
         duration_s=226.0),
    dict(name="joga", artist="Björk", title="Jóga", mix=None, duration_s=305.0,
         isrc="GBAAA9700001"),
    dict(name="glue_mp3", artist="Bicep", title="Glue", mix="Original Mix", duration_s=269.0,
         ext="mp3", is_lossless=0, bitrate_kbps=320),
    dict(name="glue_flac", artist="Bicep", title="Glue", mix="Original Mix", duration_s=269.0,
         ext="flac", is_lossless=1),
    dict(name="losing_dub", artist="Fisher", title="Losing It", mix="Dub", duration_s=380.0),
    dict(name="typo", artist="Fred again..", title="Marea (Weve Lost Dancing)", mix=None,
         duration_s=290.0),
    dict(name="feat", artist="Purple Disco Machine feat. Sophie and the Giants",
         title="In The Dark", mix="Extended Mix", duration_s=390.0),
    dict(name="radio_in_title", artist="Meduza", title="Piece Of Your Heart - Radio Edit",
         mix=None, duration_s=152.0),
]  # fmt: skip


IDS: dict[str, int] = {}  # file name -> track id of the current test's library


@pytest.fixture
def conn(tmp_path: Path) -> Any:
    music = tmp_path / "Music"
    music.mkdir()
    c = open_database(tmp_path / "db.sqlite3")
    root = add_root(c, music)
    ids = {}
    for spec in LIBRARY:
        spec = dict(spec)
        name = spec.pop("name")
        ext = spec.pop("ext", "flac")
        path = write_file(music / f"{name}.{ext}", name.encode())
        ids[name] = insert_track(c, root.id, path, root=music, ext=ext, **spec)
    IDS.clear()
    IDS.update(ids)
    return c


def item(artists: list[str], name: str, isrc: str | None = None, dur: float | None = None,
         sid: str | None = None) -> ItemInfo:  # fmt: skip
    from cratewise.core.spotify import split_spotify_title

    title, mix = split_spotify_title(name)
    return ItemInfo(sid, artists, title, mix, None, isrc, dur, None, None)


def run(conn: Any, items: list[ItemInfo]) -> list[dict[str, Any]]:
    pid = playlists.save_playlist(conn, "spotify", PlaylistInfo("p", "P", None, 0), items)
    return [it["match"] for it in pm.match_playlist(conn, pid)]


def name_of(conn: Any, match: dict[str, Any]) -> str | None:
    if match["track"] is None:
        return None
    return next(k for k, v in IDS.items() if v == match["track"]["id"])


CASES = [
    # (spotify artists, spotify name, duration, expected status, expected file)
    (["deadmau5"], "Strobe - Original Mix", 637.0, "owned", "strobe"),
    (["deadmau5"], "Strobe - Radio Edit", 214.0, "owned_edit", "strobe"),  # user's rule
    (["deadmau5"], "Strobe", 214.0, "owned_edit", "strobe"),  # unlabeled short version
    (["Eric Prydz"], "Opus - Radio Edit", 250.0, "owned_edit", "opus_ext"),
    (["Eric Prydz"], "Opus - Extended Mix", 543.0, "owned", "opus_ext"),
    (["Dennis Ferrer"], "Hey Hey - Dennis Ferrer Remix", 400.0, "missing", None),
    (["Dennis Ferrer", "Fisher"], "Hey Hey - Fisher Remix", 400.0, "missing", None),
    (["CamelPhat", "Elderbrook"], "Cola", 226.0, "owned", "cola"),
    (["CamelPhat", "Elderbrook"], "Cola - Extended Mix", 400.0, "owned_edit", "cola"),
    (["Bjork"], "Joga", 305.0, "owned", "joga"),
    (["Bicep"], "Glue", 269.0, "owned", "glue_flac"),  # the better copy
    (["Fisher"], "Losing It", 380.0, "missing", None),  # only the Dub is owned
    (["Fisher"], "Losing It - Dub", 380.0, "owned", "losing_dub"),
    (["Fred again.."], "Marea (We've Lost Dancing)", 290.0, "uncertain", "typo"),
    (["Purple Disco Machine", "Sophie and the Giants"], "In The Dark - Extended Mix", 390.0,
     "owned", "feat"),
    (["Purple Disco Machine"], "In The Dark - Radio Edit", 180.0, "owned_edit", "feat"),
    (["Meduza", "Goodboys"], "Piece Of Your Heart - Radio Edit", 152.0, "owned", "radio_in_title"),
    (["Somebody Else"], "Strobe", 637.0, "missing", None),  # same title, other artist
    (["Nobody"], "Unknown Song", 200.0, "missing", None),
]  # fmt: skip


@pytest.mark.parametrize(("artists", "name", "dur", "status", "file"), CASES)
def test_match(conn: Any, artists: list[str], name: str, dur: float, status: str,
               file: str | None) -> None:  # fmt: skip
    (m,) = run(conn, [item(artists, name, dur=dur)])
    assert (m["status"], name_of(conn, m)) == (status, file), m["reason"]


def test_isrc_wins_even_with_other_names(conn: Any) -> None:
    (m,) = run(conn, [item(["Bjork"], "Joga - Live at Somewhere", isrc="gbaaa9700001")])
    assert (m["status"], name_of(conn, m)) == ("owned", "joga")
    assert "ISRC" in m["reason"]


def test_missing_lists_other_versions(conn: Any) -> None:
    (m,) = run(conn, [item(["Fisher"], "Losing It - Extended Mix", dur=400)])
    assert m["status"] == "missing"
    assert [(o["id"], o["relation"]) for o in m["others"]] == [(IDS["losing_dub"], "Dub")]


def test_better_copy_is_preferred_and_duplicates_not_listed(conn: Any) -> None:
    (m,) = run(conn, [item(["Bicep"], "Glue - Original Mix", dur=269)])
    assert name_of(conn, m) == "glue_flac"
    assert m["others"] == []  # the MP3 is the same version: a duplicate, not a hint


def test_of_equally_good_files_always_the_same(conn: Any) -> None:
    """The candidates come from sets, whose order changes with every start of the program."""
    idx = pm.build_index(conn)
    spec: dict[str, Any] = {"mix": None, "duration_s": 300.0, "ext": "flac", "is_lossless": 1}
    root_id, folder = conn.execute("SELECT id, path FROM library_roots").fetchone()
    ids = [
        insert_track(conn, root_id, write_file(Path(folder) / f"{n}.flac", n.encode()),
                     root=Path(folder), artist="Robag", title=title, **spec)
        for n, title in (("one", "Wruhme Song A"), ("two", "Wruhme Song B"))
    ]  # fmt: skip
    idx = pm.build_index(conn, idx)
    want = pm.want_of({"title": "Wruhme Song C", "artist": "Robag"})
    for turned in (False, True):
        idx.by_artist["robag"].sort(key=lambda t: t.id, reverse=turned)
        found = pm.match_item(want, idx, {})
        assert found.track is not None
        assert (found.status, found.track.id) == ("uncertain", min(ids))


def test_decisions_win_and_can_be_undone(conn: Any) -> None:
    pid = playlists.save_playlist(
        conn, "spotify", PlaylistInfo("p", "P", None, 0),
        [item(["Fred again.."], "Marea (We've Lost Dancing)", sid="sp1", dur=290)],
    )  # fmt: skip
    it = pm.get_item(conn, pid, 0)
    assert it is not None
    typo = IDS["typo"]

    pm.decide(conn, it, typo, "same")
    (m,) = (x["match"] for x in pm.match_playlist(conn, pid))
    assert (m["status"], m["source"], m["track"]["id"]) == ("owned", "user", typo)

    pm.decide(conn, it, typo, "not")
    (m,) = (x["match"] for x in pm.match_playlist(conn, pid))
    assert m["status"] == "missing"

    pm.decide(conn, it, typo, "clear")
    (m,) = (x["match"] for x in pm.match_playlist(conn, pid))
    assert m["status"] == "uncertain"

    # A missing song can be pointed at any file ("I have it, it's this one").
    pm.decide(conn, it, IDS["strobe"], "same")
    (m,) = (x["match"] for x in pm.match_playlist(conn, pid))
    assert (m["status"], name_of(conn, m)) == ("owned", "strobe")


def test_decision_applies_in_other_playlists_and_after_reimport(conn: Any) -> None:
    song = item(["Fred again.."], "Marea (We've Lost Dancing)", sid="sp1", dur=290)
    first = playlists.save_playlist(conn, "spotify", PlaylistInfo("a", "A", None, 0), [song])
    it = pm.get_item(conn, first, 0)
    assert it is not None
    pm.decide(conn, it, IDS["typo"], "same")
    other = playlists.save_playlist(conn, "csv", PlaylistInfo("", "B", None, 0), [song])
    assert pm.match_playlist(conn, other)[0]["match"]["source"] == "user"


def test_quarantined_file_no_longer_counts(conn: Any) -> None:
    conn.execute("UPDATE tracks SET status = 'quarantined' WHERE id = ?", (IDS["strobe"],))
    (m,) = run(conn, [item(["deadmau5"], "Strobe - Original Mix", dur=637)])
    assert m["status"] == "missing"


def test_index_cache_notices_changes(conn: Any) -> None:
    first = pm.library_index(conn)
    assert pm.library_index(conn) is first
    conn.execute("UPDATE tracks SET title = 'Strobe 2' WHERE id = ?", (IDS["strobe"],))
    assert pm.library_index(conn) is not first


def test_summaries(conn: Any) -> None:
    run(conn, [item(["deadmau5"], "Strobe", dur=637), item(["Nobody"], "Nothing", dur=1)])
    (counts,) = pm.summaries(conn).values()
    assert counts == {"owned": 1, "owned_edit": 0, "uncertain": 0, "missing": 1}


def test_overviews_covers_and_flow_fields(conn: Any) -> None:
    conn.execute(
        "UPDATE tracks SET has_artwork = 1, bpm = 128.0, key_camelot = '8A', energy = 0.7"
        " WHERE id = ?",
        (IDS["strobe"],),
    )
    run(conn, [item(["deadmau5"], "Strobe", dur=637), item(["Nobody"], "Nothing", dur=1)])
    (info,) = pm.overviews(conn).values()
    assert info["covers"] == [IDS["strobe"]]
    assert info["counts"]["owned"] == 1
    assert (info["shape"], info["seconds"]) == ([0.7], 637)
    pid = conn.execute("SELECT id FROM playlists").fetchone()[0]
    pub = pm.match_playlist(conn, pid)[0]["match"]["track"]
    assert (pub["bpm"], pub["key_camelot"], pub["energy"], pub["has_artwork"]) == (
        128.0, "8A", 0.7, 1,
    )  # fmt: skip


def test_shape_of_a_playlist() -> None:
    assert pm.shape([]) == []
    assert pm.shape([0.1, 0.9]) == [0.1, 0.9]
    assert pm.shape([0.0, 0.2, 0.8, 1.0], parts=2) == [0.1, 0.9]
    assert len(pm.shape([0.5] * 900)) == pm.SHAPE


def test_overviews_are_kept_until_something_changes(
    conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(conn, [item(["Moderat"], "A New Error"), item(["Nobody"], "Nothing")])
    worked: list[int] = []
    real = pm._overview

    def counted(c: Any, pid: int, idx: Any, decisions: Any) -> Any:
        worked.append(pid)
        return real(c, pid, idx, decisions)

    monkeypatch.setattr(pm, "_overview", counted)
    (first,) = pm.overviews(conn).values()
    assert pm.overviews(conn) == pm.overviews(conn) and len(worked) == 1
    pid = conn.execute("SELECT id FROM playlists").fetchone()[0]
    missing = pm.get_item(conn, pid, 1)
    assert missing is not None
    track = conn.execute("SELECT id FROM tracks WHERE status = 'present' LIMIT 1").fetchone()[0]
    pm.decide(conn, missing, track, "same")  # an answer
    (second,) = pm.overviews(conn).values()
    assert second["counts"]["missing"] == first["counts"]["missing"] - 1
    conn.execute("DELETE FROM playlist_items WHERE position = 1")  # the playlist
    (third,) = pm.overviews(conn).values()
    assert sum(third["counts"].values()) == 1
    conn.execute("UPDATE tracks SET status = 'quarantined'")  # the library
    (fourth,) = pm.overviews(conn).values()
    assert fourth["counts"]["missing"] == 1
    assert len(worked) == 4


def test_playlists_with_track(conn: Any) -> None:
    pid = playlists.save_playlist(
        conn, "spotify", PlaylistInfo("p", "Peak", None, 0),
        [item(["Nobody"], "Nothing", dur=1), item(["deadmau5"], "Strobe - Radio Edit", dur=214)],
    )  # fmt: skip
    (hit,) = pm.playlists_with_track(conn, IDS["strobe"])
    assert (hit["id"], hit["name"], hit["positions"], hit["status"]) == (
        pid, "Peak", [1], "owned_edit",
    )  # fmt: skip
    assert pm.playlists_with_track(conn, IDS["cola"]) == []
    assert pm.playlists_with_track(conn, 99999) == []


def test_quick_title_check_says_what_difflib_says() -> None:
    from difflib import SequenceMatcher

    rng = random.Random(5)
    titles = ["paper lanterns", "strobe", "jóga", "夜明けの電車", "one more time again", "aa", "ab"]
    close = 0
    for _ in range(4000):
        a = rng.choice(titles)
        b = list(a)
        for _ in range(rng.randrange(4)):
            i = rng.randrange(len(b) + 1)
            if rng.random() < 0.5:
                b.insert(i, rng.choice("ab 電1"))
            else:
                del b[i : i + 1]
        other = "".join(b)
        want = bool(other) and (
            SequenceMatcher(None, a, other, autojunk=False).ratio() >= pm.TITLE_CLOSE
        )
        assert pm._title_close(a, other) == want, (a, other)
        close += want
    assert 500 < close < 3500


def test_the_index_takes_over_what_is_unchanged(conn: Any) -> None:
    one, two = [r[0] for r in conn.execute("SELECT id FROM tracks ORDER BY id LIMIT 2")]
    before = pm.build_index(conn)
    conn.execute("UPDATE tracks SET title = 'Other' WHERE id = ?", (two,))
    after = pm.build_index(conn, before)
    assert after.tracks[one] is before.tracks[one]
    assert after.tracks == pm.build_index(conn).tracks
    assert [t.id for t in after.by_title["other"]] == [two]
    conn.execute("DELETE FROM tracks WHERE id = ?", (one,))
    assert one not in pm.build_index(conn, after).tracks


def test_every_change_is_noticed_and_nothing_else(conn: Any) -> None:
    """Also one that leaves all lengths and sums as they were, e.g. "Bjork" to "Björk"."""
    tid = IDS["joga"]
    first = pm.library_index(conn)
    assert pm.library_index(conn) is first
    conn.execute("UPDATE tracks SET last_seen_at = 'later', title = title")  # a scan, nothing new
    assert pm.library_index(conn) is first
    title = first.tracks[tid].title
    conn.execute("UPDATE tracks SET title = ? WHERE id = ?", (title[::-1], tid))
    assert pm.library_index(conn).tracks[tid].title == title[::-1]
    conn.execute("UPDATE library_roots SET enabled = 0")
    assert not pm.library_index(conn).tracks
    conn.execute("UPDATE library_roots SET enabled = 1")
    conn.execute(
        "INSERT INTO track_values (track_id, field, value, source, status, fetched_at)"
        " VALUES (?, 'isrc', 'GBAYE0601498', 'user', 'accepted', 'x')", (tid,),
    )  # fmt: skip
    assert pm.library_index(conn).tracks[tid].isrcs == {"GBAYE0601498"}
    conn.execute("DELETE FROM tracks WHERE id = ?", (tid,))
    assert tid not in pm.library_index(conn).tracks


def test_what_is_taken_back_is_never_remembered(conn: Any) -> None:
    tid = IDS["joga"]
    was = pm.library_index(conn).tracks[tid].title
    conn.execute("BEGIN")
    conn.execute("UPDATE tracks SET title = 'Other' WHERE id = ?", (tid,))
    assert pm.library_index(conn).tracks[tid].title == "Other"
    conn.execute("ROLLBACK")
    conn.execute("UPDATE tracks SET energy = 5 WHERE id != ?", (tid,))
    assert pm.library_index(conn).tracks[tid].title == was
