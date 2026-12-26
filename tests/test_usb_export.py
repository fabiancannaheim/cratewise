"""USB export (M18): files copied unchanged, analysis + database written, Rekordbox
sticks refused, re-export doesn't copy again, FAT32-safe names, Unicode."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import wave
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from cratewise.core.usb import anlz, pdb
from cratewise.core.usb.export import Analysis, ExportError, ExportTrack, export, safe_name

R = 44100


def _wav(path: Path, seconds: float = 3.0, freq: float = 220.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    t = np.arange(int(seconds * R)) / R
    data = (np.sin(2 * np.pi * freq * t) * 12000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(R)
        w.writeframes(data.tobytes())
    return path


def _track(src: Path, title: str, artist: str, grid: str = "own", **kw: object) -> ExportTrack:
    beats = [anlz.Beat(0.1 + i * 0.5, 120.0, i % 4 + 1) for i in range(6)] if grid else []

    def analyse() -> Analysis:
        with wave.open(str(src), "rb") as w:
            raw = w.readframes(w.getnframes())
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
        return Analysis(x.astype(np.float32), R, beats, 120.0, grid)

    return ExportTrack(
        source=src, title=title, artist=artist, album="Album", bpm=120.0, duration_s=3.0,
        sample_rate=R, sample_depth=16, bitrate=705, total_samples=3 * R,
        analyse=analyse, analysis_key="1", **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def _digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_export_writes_a_stick(tmp_path: Path) -> None:
    lib = tmp_path / "library"
    a = _wav(lib / "Röyksopp - Ëple.wav")
    b = _wav(lib / "sub" / "東京.wav", freq=330)
    c = lib / "lossless.flac"
    c.write_bytes(b"fLaC not really")
    before = {p: _digest(p) for p in (a, b, c)}
    stick = tmp_path / "stick"
    stick.mkdir()
    tracks = [
        _track(a, "Ëple", "Röyksopp", genre="Electronic", key="Am", label="Wall of Sound"),
        _track(b, "東京", "Artist: B?", key="Am"),
        _track(c, "Lossless", "X"),
    ]
    report = export(stick, tracks, [("Sunset", [1, 0, 2]), ("Empty", [])], today=date(2026, 12, 26))
    assert report.tracks == 2 and report.copied == 2 and report.unplayable == ["X - Lossless"]
    assert {p: _digest(p) for p in (a, b, c)} == before  # the sources are untouched

    rows = pdb.read_rows((stick / "PIONEER" / "rekordbox" / "export.pdb").read_bytes())
    found = [pdb.read_track(r) for _p, r in rows[pdb.TRACKS]]
    assert [t["title"] for t in found] == ["Ëple", "東京"]
    first = found[0]
    assert first["file_path"] == "/Contents/Röyksopp/Album/Röyksopp - Ëple.wav"
    assert first["file_type"] == pdb.FILE_TYPES["wav"] and first["tempo"] == 120.0
    assert found[1]["file_path"] == "/Contents/Artist_ B_/Album/東京.wav"
    assert found[0]["key_id"] == found[1]["key_id"] == 1
    copied = stick.joinpath(*Path(str(first["file_path"])).parts[1:])
    assert _digest(copied) == before[a]
    entries = [struct.unpack_from("<III", r) for _p, r in rows[pdb.PLAYLIST_ENTRIES]]
    assert entries == [(1, 2, 1), (2, 1, 1)]  # playlist order kept; the FLAC left out
    names = [pdb.read_dsql(r, 20) for _p, r in rows[pdb.PLAYLIST_TREE]]
    assert names == ["Sunset", "Empty"]

    dat = stick.joinpath(*Path(str(first["analyze_path"])).parts[1:])
    tags = dict(anlz.read_tags(dat.read_bytes()))
    assert len(anlz.read_beats(tags["PQTZ"])) == 6
    assert dat.with_suffix(".EXT").exists()
    marker = json.loads((stick / "PIONEER" / "cratewise-export.json").read_text(encoding="utf-8"))
    assert marker["playlists"] == ["Sunset", "Empty"] and len(marker["tracks"]) == 2
    assert not list(stick.rglob("*.part"))

    again = export(stick, tracks[:2], [("Sunset", [0, 1])])
    assert again.copied == 0 and again.skipped_same == 2


def test_rekordbox_stick_is_refused(tmp_path: Path) -> None:
    (tmp_path / "PIONEER" / "rekordbox").mkdir(parents=True)
    (tmp_path / "PIONEER" / "rekordbox" / "export.pdb").write_bytes(b"theirs")
    with pytest.raises(ExportError, match="Rekordbox already exported"):
        export(tmp_path, [], [])
    assert (tmp_path / "PIONEER" / "rekordbox" / "export.pdb").read_bytes() == b"theirs"


def test_tracks_without_grid_and_copies_with_the_same_name(tmp_path: Path) -> None:
    a = _wav(tmp_path / "x" / "same.wav")
    b = _wav(tmp_path / "y" / "SAME.wav", freq=440)
    stick = tmp_path / "stick"
    stick.mkdir()
    t1, t2 = _track(a, "One", "A"), _track(b, "Two", "A", grid="")
    report = export(stick, [t1, t2], [("p", [0, 1])])
    assert report.without_grid == ["A - Two"]
    found = [pdb.read_track(r)["file_path"] for _p, r in pdb.read_rows(
        (stick / "PIONEER" / "rekordbox" / "export.pdb").read_bytes())[pdb.TRACKS]]  # fmt: skip
    assert found == ["/Contents/A/Album/same.wav", "/Contents/A/Album/SAME (2).wav"]


def test_safe_names() -> None:
    assert safe_name('AC/DC: "Live"?') == "AC_DC_ _Live__"
    assert safe_name("  ...  ") == "Unknown"
    assert safe_name("CON") == "_CON"
    assert safe_name("Name. ") == "Name"
    assert len(safe_name("x" * 300)) == 100
    assert safe_name("Björk") == "Björk"  # NFC on the stick


# ---------------------------------------------------------------------- re-export and safety


def _files(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): _digest(p) for p in root.rglob("*") if p.is_file()}


def _paths(stick: Path) -> list[object]:
    data = (stick / "PIONEER" / "rekordbox" / "export.pdb").read_bytes()
    return [pdb.read_track(r)["file_path"] for _p, r in pdb.read_rows(data)[pdb.TRACKS]]


@pytest.fixture
def stick(tmp_path: Path) -> Path:
    root = tmp_path / "stick"
    root.mkdir()
    return root


def test_dropped_tracks_leave_the_stick(tmp_path: Path, stick: Path) -> None:
    a, b = _wav(tmp_path / "a.wav"), _wav(tmp_path / "b.wav", freq=330)
    ta, tb = _track(a, "One", "A"), _track(b, "Two", "B")
    export(stick, [ta, tb], [("p", [0, 1])])
    assert (stick / "Contents" / "B" / "Album" / "b.wav").exists()
    report = export(stick, [ta], [("p", [0])])
    assert report.removed == 1 and report.skipped_same == 1
    assert _paths(stick) == ["/Contents/A/Album/a.wav"]
    assert not (stick / "Contents" / "B").exists()  # the empty folders too
    assert len(list(stick.rglob("*.DAT"))) == len(list(stick.rglob("*.EXT"))) == 1
    assert a.exists() and b.exists()


def test_files_of_the_user_are_never_touched(tmp_path: Path, stick: Path) -> None:
    mine = stick / "Contents" / "A" / "Album"
    mine.mkdir(parents=True)
    (mine / "a.wav").write_bytes(b"my own file")
    (mine / "notes.txt").write_text("hello", encoding="utf-8")
    a = _wav(tmp_path / "a.wav")
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    assert _paths(stick) == ["/Contents/A/Album/a (2).wav"]
    export(stick, [_track(_wav(tmp_path / "c.wav"), "C", "C")], [("p", [0])])
    assert (mine / "a.wav").read_bytes() == b"my own file"
    assert (mine / "notes.txt").exists() and not (mine / "a (2).wav").exists()


@pytest.mark.parametrize(
    "bad",
    ["/Contents/../../secret.txt", "/secret.txt", "/PIONEER/rekordbox/x", "/Contents/..\\x",
     "/Contents//x", "C:/secret.txt", "/PIONEER/USBANLZ/../../secret.txt"],
)  # fmt: skip
def test_a_tampered_list_cant_delete_other_files(tmp_path: Path, stick: Path, bad: str) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("keep", encoding="utf-8")
    (stick / "secret.txt").write_text("keep", encoding="utf-8")
    a = _wav(tmp_path / "a.wav")
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    marker = stick / "PIONEER" / "cratewise-export.json"
    data = json.loads(marker.read_text(encoding="utf-8"))
    data["files"].append(bad)
    data["tracks"].append({"id": "x", "on_stick": bad, "size": 4})
    marker.write_text(json.dumps(data), encoding="utf-8")
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    assert outside.exists() and (stick / "secret.txt").exists()


def test_unreadable_list_stops_the_export(tmp_path: Path, stick: Path) -> None:
    a = _wav(tmp_path / "a.wav")
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    (stick / "PIONEER" / "cratewise-export.json").write_text("{broken", encoding="utf-8")
    before = _files(stick)
    with pytest.raises(ExportError, match="can't be read"):
        export(stick, [], [])
    assert _files(stick) == before


class _Stop(Exception):
    pass


@pytest.mark.parametrize("stop_at", range(1, 16))
def test_stopping_anywhere_keeps_the_earlier_export(
    tmp_path: Path, stick: Path, stop_at: int
) -> None:
    a, b = _wav(tmp_path / "a.wav"), _wav(tmp_path / "b.wav", freq=330)
    export(stick, [_track(a, "One", "A")], [("old", [0])])
    database = stick / "PIONEER" / "rekordbox" / "export.pdb"
    before = _digest(database)
    calls = 0

    def checkpoint() -> None:
        nonlocal calls
        calls += 1
        if calls == stop_at:
            raise _Stop

    try:
        export(stick, [_track(b, "Two", "B")], [("new", [0])], checkpoint=checkpoint)
    except _Stop:
        assert _digest(database) == before  # still the old list, and its file is there
        assert (stick / "Contents" / "A" / "Album" / "a.wav").exists()
    assert not list(stick.rglob("*.part"))
    report = export(stick, [_track(b, "Two", "B")], [("new", [0])])
    assert report.tracks == 1 and _paths(stick) == ["/Contents/B/Album/b.wav"]
    assert not (stick / "Contents" / "A").exists()


def test_a_changed_file_is_copied_again(tmp_path: Path, stick: Path) -> None:
    a = _wav(tmp_path / "a.wav")
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    _wav(a, freq=500)  # same size, other content
    os.utime(a, ns=(1, 1))
    report = export(stick, [_track(a, "One", "Renamed")], [("p", [0])])
    assert report.copied == 1
    copy = stick / "Contents" / "A" / "Album" / "a.wav"  # stays in its folder
    assert _digest(copy) == _digest(a) and _paths(stick) == ["/Contents/A/Album/a.wav"]


def test_unchanged_tracks_arent_analysed_again(tmp_path: Path, stick: Path) -> None:
    a = _wav(tmp_path / "a.wav")
    t = _track(a, "One", "A")
    export(stick, [t], [("p", [0])])

    def boom() -> Analysis:
        raise AssertionError("analysed again")

    t.analyse = boom
    report = export(stick, [t], [("p", [0])])
    assert report.skipped_same == 1 and report.grids_own == 1 and not report.failed
    t.analysis_key = "2"  # e.g. the BPM was corrected
    assert export(stick, [t], [("p", [0])]).failed == ["A - One: analysed again"]


def test_music_drive_not_connected_keeps_the_copies(tmp_path: Path, stick: Path) -> None:
    a, b = _wav(tmp_path / "a.wav"), tmp_path / "never.wav"
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    a.rename(tmp_path / "elsewhere.wav")
    report = export(stick, [_track(a, "One", "A"), _track(b, "New", "B")], [("p", [0, 1])])
    assert report.tracks == 1 and report.failed == ["B - New: the file isn't there any more"]
    assert (stick / "Contents" / "A" / "Album" / "a.wav").exists()
    before = _files(stick)
    with pytest.raises(ExportError, match="None of these tracks"):
        export(stick, [_track(b, "New", "B")], [("p", [0])])
    assert _files(stick) == before


def test_drive_with_the_library_is_refused(tmp_path: Path) -> None:
    a = _wav(tmp_path / "Music" / "a.wav")
    for root in (tmp_path, tmp_path / "Music", a.parent / "sub"):
        root.mkdir(exist_ok=True)
        with pytest.raises(ExportError, match="music library"):
            export(root, [_track(a, "One", "A")], [("p", [0])], protected=[tmp_path / "Music"])
    assert not (tmp_path / "PIONEER").exists() and not (tmp_path / "Music" / "PIONEER").exists()


def test_no_room_writes_nothing(
    tmp_path: Path, stick: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = _wav(tmp_path / "a.wav")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(100, 90, 10))
    with pytest.raises(ExportError, match="Not enough room"):
        export(stick, [_track(a, "One", "A")], [("p", [0])])
    assert _files(stick) == {}


def test_covers_are_written_once(tmp_path: Path, stick: Path) -> None:
    a, b = _wav(tmp_path / "a.wav"), _wav(tmp_path / "b.wav")

    def cover(size: int) -> bytes:
        return b"jpeg" * size

    tracks = [_track(a, "One", "A", cover=cover), _track(b, "Two", "A", cover=cover)]
    export(stick, tracks, [("p", [0, 1])])
    assert len(list((stick / "PIONEER" / "Artwork").rglob("*.jpg"))) == 2  # small and large
    rows = pdb.read_rows((stick / "PIONEER" / "rekordbox" / "export.pdb").read_bytes())
    ((_p, art),) = rows[pdb.ARTWORK]
    path = pdb.read_dsql(art, 4)
    assert stick.joinpath(*Path(path).parts[1:]).read_bytes() == b"jpeg" * 80
    export(stick, [_track(a, "One", "A")], [("p", [0])])
    assert not list((stick / "PIONEER").rglob("*.jpg"))
