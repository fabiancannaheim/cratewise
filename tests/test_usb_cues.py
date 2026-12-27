"""Hot cues, loops and memory points on the stick (M34), and what a stick may hold (D-075)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from cratewise.core import cues
from cratewise.core.usb import anlz, history, library, pdb
from cratewise.core.usb.export import Analysis, ExportError, ExportTrack, export
from cratewise.db import open_database

from .test_usb_export import _track, _wav

C = anlz.Cue
# One song as the user set it in Rekordbox 7, and what Rekordbox wrote for it on a stick.
REFERENCE = [
    C(194030, 0, name="Drop", color=(0, 255, 0, 23)),
    C(236030, 1, name="Release", color=(0, 0, 196, 255)),
    C(2030, 2, name="Start", color=(0, 51, 255, 0)),
    C(102030, 3, name="Break", color=(0, 77, 0, 255)),
    C(136030, 4, name="Tension", color=(0, 0, 255, 48)),
    C(296031, 5, name="End", color=(0, 255, 94, 0)),
    C(316031, 6, name="Middle", color=(0, 0, 0, 255)),
    C(128030, 7, 130030, 4.0, "Loop 1", (0, 255, 140, 0)),
    C(112030),
]
REKORDBOX_WROTE = ("b746b59d70d6ed2846d5a429a71a7d9d", "be501aada0af649f374d5b0f02f4b6a0")


def _files(some: list[anlz.Cue]) -> anlz.AnalysisFiles:
    beats = [anlz.Beat(i * 0.5, 120.0, i % 4 + 1) for i in range(8)]
    x = np.sin(np.arange(4 * 22050) / 20).astype(np.float32)
    return anlz.build("/Contents/a.wav", x, 22050, beats, 4 * 44100, some)


def test_the_same_bytes_as_rekordbox() -> None:
    made = [hashlib.sha256(b"".join(t)).hexdigest()[:32] for t in anlz.cue_tags(REFERENCE)]
    assert tuple(made) == REKORDBOX_WROTE


def test_cues_change_and_the_rest_stays() -> None:
    plain, full = _files([]), _files(REFERENCE)
    assert anlz.read_cues(full.dat, full.ext) == REFERENCE
    assert anlz.with_cues(plain, REFERENCE) == full
    assert anlz.with_cues(full, []) == plain
    assert anlz.read_cues(plain.dat, plain.ext) == []


def test_loops_names_and_many_memory_points() -> None:
    some = [
        C(1000, 0, 1250, 0.5, "Süße 東京 🎧"),
        C(2000, 1, 3500, 3.0),  # not a length a player offers: the times count
        *(C(100 * n) for n in range(10)),
    ]
    got = anlz.read_cues(*(lambda f: (f.dat, f.ext))(_files(some)))
    assert [(c.time_ms, c.end_ms, c.beats, c.name) for c in got[:2]] == [
        (1000, 1250, 0.5, "Süße 東京 🎧"), (2000, 3500, None, ""),
    ]  # fmt: skip
    assert [c.time_ms for c in got[2:]] == [100 * n for n in range(10)]


def test_faulty_lists_are_noticed() -> None:
    full, other = _files(REFERENCE), _files(REFERENCE[:3])
    with pytest.raises(ValueError, match="differ"):
        anlz.read_cues(other.dat, _files([*REFERENCE[:2], C(5, 2)]).ext)
    at = full.ext.index(b"PCP2")
    for broken in (full.ext[: at + 15] + b"\x09", full.ext[: at + 16] + b"\x07"):
        with pytest.raises(ValueError):
            anlz.read_cues(full.dat, broken + full.ext[len(broken) :])


def _cues_on(stick: Path) -> list[anlz.Cue]:
    (dat,) = stick.rglob("ANLZ0000.DAT")
    return anlz.read_cues(dat.read_bytes(), dat.with_suffix(".EXT").read_bytes())


def test_new_cues_need_no_new_analysis(tmp_path: Path) -> None:
    stick = tmp_path / "stick"
    stick.mkdir()
    t = _track(_wav(tmp_path / "a.wav"), "One", "A")
    export(stick, [t], [("p", [0])])
    assert _cues_on(stick) == []

    def never() -> Analysis:
        raise AssertionError("analysed again")

    mine = replace(t, cues=REFERENCE[2:3], analyse=never)
    report = export(stick, [mine], [("p", [0])])
    assert (report.with_cues, report.failed) == (1, [])
    assert _cues_on(stick) == REFERENCE[2:3]
    export(stick, [replace(mine, cues=[])], [("p", [0])])
    assert _cues_on(stick) == []
    # Damaged files on the stick are made anew, with the cues.
    (dat,) = stick.rglob("ANLZ0000.DAT")
    dat.write_bytes(b"PMAI broken")
    export(stick, [replace(t, cues=REFERENCE[2:3])], [("p", [0])])
    assert _cues_on(stick) == REFERENCE[2:3]


def test_the_users_cues_with_their_colours(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "a.sqlite3")
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    song = _wav(tmp_path / "a.wav")
    conn.execute(
        "INSERT INTO tracks (id, root_id, path, path_key, filename, ext, status, duration_s)"
        " VALUES (1, 1, ?, 'a', 'a.wav', 'wav', 'present', 3)",
        (str(song),),
    )
    one = {"kind": "hot", "slot": 3, "time_ms": 500, "end_ms": 1000, "beats": 1.0,
           "color": "red", "name": "In"}  # fmt: skip
    point = {"kind": "memory", "slot": None, "time_ms": 700, "color": "green", "name": ""}
    late = {**point, "time_ms": 9000}  # after the end of the song
    cues.save(conn, 1, [one, point, late])
    got = library._cues(conn, 1, song, 3.0)
    assert got == [C(500, 3, 1000, 1.0, "In", library.CUE_COLORS["red"]), C(700)]
    assert set(library.CUE_COLORS) == set(cues.COLORS)
    conn.close()


# ---------------------------------------------------------------------- the stick


def test_a_stick_that_rekordbox_only_opened_is_accepted(tmp_path: Path) -> None:
    stick, t = tmp_path / "stick", _track(_wav(tmp_path / "a.wav"), "One", "A")
    stick.mkdir()
    export(stick, [t], [("p", [0])])
    folder = stick / "PIONEER" / "rekordbox"
    for name in ("exportLibrary.db", "exportSyncCore.db"):
        (folder / name).write_bytes(b"made by Rekordbox")
    data = bytearray((folder / "export.pdb").read_bytes())
    data[20] += 4  # it also counts up here
    (folder / "export.pdb").write_bytes(data)
    export(stick, [t], [("q", [0])])
    assert not (folder / "exportLibrary.db").exists()  # out of date now
    assert (folder / "exportLibrary.db.old").read_bytes() == b"made by Rekordbox"


def test_a_playlist_added_by_rekordbox_is_never_lost(tmp_path: Path) -> None:
    stick, t = tmp_path / "stick", _track(_wav(tmp_path / "a.wav"), "One", "A")
    stick.mkdir()
    export(stick, [t], [("p", [0]), ("theirs", [0])])
    marker = stick / "PIONEER" / "cratewise-export.json"
    listed = json.loads(marker.read_text(encoding="utf-8"))
    marker.write_text(json.dumps({**listed, "playlists": ["p"]}), encoding="utf-8")
    with pytest.raises(ExportError, match="Rekordbox"):
        export(stick, [t], [("p", [0])])


def _played(stick: Path, lists: dict[str, list[int]]) -> None:
    """What a player adds: its lists, and the songs in them by number."""
    file = stick / "PIONEER" / "rekordbox" / "export.pdb"
    rows = pdb.read_rows(file.read_bytes())
    db = pdb.Database(day=date(2026, 12, 27))
    for _pos, r in rows[pdb.TRACKS]:
        t = pdb.read_track(r)
        keep = {f: t[f] for f in ("id", "title", "file_path", "filename", "analyze_path")}
        db.tracks.append(pdb.track_row(pdb.Track(**keep)))  # type: ignore[arg-type]
    db.playlists = [pdb.playlist_row(1, "p")]
    tables = {
        **db.tables(),
        pdb.HISTORY_PLAYLISTS: [pdb.named_row(n, x) for n, x in enumerate(lists, 1)],
        pdb.HISTORY_ENTRIES: [
            pdb.entry_row(song, n, place)
            for n, songs in enumerate(lists.values(), 1)
            for place, song in reversed(list(enumerate(songs, 1)))
        ],
    }
    file.write_bytes(pdb.build(pdb.NUM_TABLES, tables, pdb.FIXED))


def test_what_was_played_is_kept_before_an_export(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "a.sqlite3")
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    songs: list[ExportTrack] = []
    for n in (1, 2, 3):
        file = _wav(tmp_path / f"{n}.wav", freq=100.0 * n)
        songs.append(_track(file, f"Song {n}", "A"))
        conn.execute(
            "INSERT INTO tracks (id, root_id, path, path_key, filename, ext, status)"
            " VALUES (?, 1, ?, ?, ?, 'wav', 'present')",
            (n * 10, str(file), str(n), file.name),
        )
    stick = tmp_path / "stick"
    stick.mkdir()
    assert history.keep(conn, stick, "s") == 0
    export(stick, songs, [("p", [0, 1, 2])])
    assert history.keep(conn, stick, "s") == 0

    def kept() -> list[tuple[str, list[int]]]:
        rows = conn.execute("SELECT name, songs FROM played_lists ORDER BY id")
        return [(n, [s["track_id"] for s in json.loads(x)]) for n, x in rows]

    _played(stick, {"HISTORY 001": [3, 1]})
    assert history.keep(conn, stick, "s") == 1 and history.keep(conn, stick, "s") == 0
    _played(stick, {"HISTORY 001": [3, 1, 2], "HISTORY 002": [2]})
    assert history.keep(conn, stick, "s") == 2
    assert kept() == [("HISTORY 001", [30, 10, 20]), ("HISTORY 002", [20])]
    # After an export the player starts counting at 1 again: another evening.
    export(stick, songs, [("p", [0, 1, 2])])
    _played(stick, {"HISTORY 001": [2]})
    assert history.keep(conn, stick, "s") == 1
    assert kept()[-1] == ("HISTORY 001", [20]) and len(kept()) == 3

    (stick / "PIONEER" / "rekordbox" / "export.pdb").write_bytes(b"\0" * 9)
    with pytest.raises(ExportError, match="can't be read"):
        history.keep(conn, stick, "s")
    conn.close()
