"""D-102: the structure of a song as a new, empty Ableton Live set."""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import live_set

EMPTY = Path(__file__).parents[1] / "ui" / "e2e" / "empty-set.xml"
PARTS = [
    {"kind": "intro", "bars": 16, "bass": False},
    {"kind": "drop", "bars": 32, "bass": True},
    {"kind": "break", "bars": 1, "bass": False},
]


def test_a_marker_at_each_part_and_the_tempo() -> None:
    empty = EMPTY.read_bytes()
    for given in (empty, gzip.compress(empty)):
        made = gzip.decompress(live_set.build(given, 124.5, live_set.markers(PARTS)))
        root = ET.fromstring(made)
        found = [
            (one.attrib["Id"], one.find("Time").attrib["Value"], one.find("Name").attrib["Value"])  # type: ignore[union-attr]
            for one in root.iter("Locator")
        ]
        assert found == [
            ("0", "0", "Intro, 16 bars, no bass"),
            ("1", "64", "Drop, 32 bars"),
            ("2", "192", "Break, 1 bar, no bass"),
            ("3", "196", "End"),
        ]
        values = [e.attrib["Value"] for e in root.iter("Manual")]
        assert values == ["1", "124.5"]  # the volume stays
        assert [e.attrib["Value"] for e in root.iter("FloatEvent")] == ["124.5"]
        assert [e.attrib["Value"] for e in root.iter("EnumEvent")] == ["201"]


def test_names_are_written_safely() -> None:
    made = gzip.decompress(live_set.build(EMPTY.read_bytes(), 120, [(0, 'A "b" <c> & \\1')]))
    assert [n.attrib["Value"] for n in ET.fromstring(made).iter("Name")] == ['A "b" <c> & \\1']


def test_an_unknown_kind_of_set_is_refused() -> None:
    empty = EMPTY.read_bytes()
    for bad in (
        b"<Ableton />", b"\x1f\x8bbroken", empty.replace(b"<Locators />", b"<Other />"),
        empty.replace(b"<Tempo>", b"<Speed>"),
    ):  # fmt: skip
        with pytest.raises(live_set.LiveSetError):
            live_set.build(bad, 120, [(0, "x")])
    with pytest.raises(live_set.LiveSetError):
        live_set.build(empty, 0, [])


def test_the_newest_live_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CRATEWISE_LIVE_SET", raising=False)
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    for name in ("Live 9 Suite", "Live 12 Suite", "Live 11 Standard"):
        file = tmp_path / "Ableton" / name / "Resources" / "Builtin" / live_set.EMPTY
        file.parent.mkdir(parents=True)
        file.write_bytes(b"x")
    found = live_set.empty_set()
    assert found is not None and "Live 12 Suite" in str(found)


def test_what_is_missing_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    built: dict[str, Any] = {"bpm": 120, "parts": PARTS}
    monkeypatch.setenv("CRATEWISE_LIVE_SET", "nowhere")
    with pytest.raises(live_set.LiveSetError, match="wasn't found"):
        live_set.of_song(built, "Song")
    monkeypatch.setenv("CRATEWISE_LIVE_SET", str(EMPTY))
    with pytest.raises(live_set.LiveSetError, match="No clear beat in Song"):
        live_set.of_song({"bpm": None, "parts": []}, "Song")
    name, data = live_set.of_song(built, "Where? A/B")
    assert name.endswith("structure.als") and not set(name) & set("?/\\:")
    assert data[:2] == b"\x1f\x8b"
