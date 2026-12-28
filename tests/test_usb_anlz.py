"""Analysis files for the stick (M18). The fixed tags (header, path, seek index, beat
grid, empty cue lists) were checked byte for byte against real Rekordbox files during
development; here: structure, beat grid round trip and sane waveforms."""

from __future__ import annotations

import struct

import numpy as np
import pytest
from numpy.typing import NDArray

from cratewise.core.usb import anlz, pdb

RATE = 44100


def _signal(seconds: float) -> NDArray[np.float32]:
    t = np.arange(int(seconds * RATE)) / RATE
    kick = np.sin(2 * np.pi * 60 * t) * (np.mod(t, 0.5) < 0.1)  # loud lows on the beat
    hats = 0.2 * np.sin(2 * np.pi * 8000 * t) * (t > seconds / 2)  # highs in the 2nd half
    return np.asarray(0.8 * kick + hats, dtype=np.float32)


def test_files_have_the_rekordbox_tags_in_order() -> None:
    beats = [anlz.Beat(0.025 + i * 0.5, 120.0, i % 4 + 1) for i in range(40)]
    f = anlz.build("/Contents/Ä/Tëst 東京.wav", _signal(20), RATE, beats, 20 * RATE)
    dat = anlz.read_tags(f.dat)
    ext = anlz.read_tags(f.ext)
    assert [k for k, _ in dat] == ["PPTH", "PVBR", "PQTZ", "PWAV", "PWV2", "PCOB", "PCOB"]
    assert [k for k, _ in ext] == [
        "PPTH", "PWV3", "PCOB", "PCOB", "PCO2", "PCO2", "PWV5", "PWV4",
    ]  # fmt: skip
    tags = dict(dat)
    n = struct.unpack_from(">I", tags["PPTH"], 12)[0]
    assert tags["PPTH"][16 : 16 + n].decode("utf-16-be") == "/Contents/Ä/Tëst 東京.wav\0"
    assert anlz.read_beats(tags["PQTZ"]) == beats
    assert struct.unpack(">I", tags["PVBR"][-4:])[0] == 20 * RATE
    sizes = {k: len(v) for k, v in dat + ext}
    assert sizes["PWAV"] == 20 + 400 and sizes["PWV2"] == 20 + 100
    assert sizes["PWV3"] == 24 + 20 * 150 and sizes["PWV5"] == 24 + 2 * 20 * 150
    assert sizes["PWV4"] == 24 + 6 * 1200


def test_waveforms_follow_the_sound() -> None:
    sig = _signal(20)
    b, fine = anlz.bands(sig, RATE, 400, 3000)
    assert b.peak.max() == 1.0
    first, second = slice(0, 200), slice(200, 400)
    assert b.high[second].mean() > 5 * b.high[first].mean()  # hats only in the 2nd half
    tag = anlz.color_detail_tag(fine)
    v = np.frombuffer(tag[24:], dtype=">u2").astype(int)
    red, blue, height = v >> 13 & 7, v >> 7 & 7, v >> 2 & 31
    assert height.max() == 31 and red[:1500].mean() > blue[:1500].mean()
    blue_detail = np.frombuffer(anlz.detail_tag(b)[24:], dtype=np.uint8)
    assert (blue_detail & 31).max() == 31


def test_silence_and_tiny_files_dont_break() -> None:
    f = anlz.build("/Contents/x.mp3", np.zeros(10, dtype=np.float32), RATE, [], 10)
    assert dict(anlz.read_tags(f.ext))["PWV3"][16:20] == struct.pack(">I", 1)


def test_analysis_folder_follows_rekordboxs_rule() -> None:
    """Paths and folders from real exports: the player works the folder out by itself."""
    folder = "/Contents/Reboot/www.electronicfresh.com"
    for file, expected in (
        ("03. Reboot - Assign The Source (Remaster).mp3", "P002/0000D534"),
        ("01. Reboot - Bako (Original Mix).mp3", "P01F/00004BC5"),
    ):
        found = pdb.analyze_path(f"{folder}/{file}")
        assert found == f"/PIONEER/USBANLZ/{expected}/ANLZ0000.DAT"


def test_pieces_give_the_same_as_the_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    sig = _signal(20)
    whole = anlz.build("/Contents/x.mp3", sig, RATE, [], len(sig))
    monkeypatch.setattr(anlz, "BLOCK", 10_007)
    assert anlz.build("/Contents/x.mp3", sig, RATE, [], len(sig)) == whole
