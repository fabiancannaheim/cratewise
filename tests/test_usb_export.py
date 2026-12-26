"""USB export (M18): files copied unchanged, analysis + database written, Rekordbox
sticks refused, re-export doesn't copy again, FAT32-safe names, Unicode."""

from __future__ import annotations

import hashlib
import json
import struct
import wave
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from cratewise.core.usb import anlz, pdb
from cratewise.core.usb.export import ExportError, ExportTrack, export, safe_name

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


def _track(src: Path, title: str, artist: str, **kw: object) -> ExportTrack:
    def audio() -> tuple[np.ndarray, int]:
        with wave.open(str(src), "rb") as w:
            raw = w.readframes(w.getnframes())
        return (np.frombuffer(raw, "<i2").astype(np.float32) / 32768), R

    beats = [anlz.Beat(0.1 + i * 0.5, 120.0, i % 4 + 1) for i in range(6)]
    return ExportTrack(
        source=src, title=title, artist=artist, album="Album", bpm=120.0, duration_s=3.0,
        sample_rate=R, sample_depth=16, bitrate=705, total_samples=3 * R, beats=beats,
        audio=audio, **kw,  # type: ignore[arg-type]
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
    t1, t2 = _track(a, "One", "A"), _track(b, "Two", "A")
    t2.beats = ()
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
