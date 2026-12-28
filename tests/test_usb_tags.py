"""Tags on the stick, for the player's Track Filter (M33)."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from cratewise.core import genres
from cratewise.core.usb import library, pdb, tags
from cratewise.core.usb.export import ExportError, export
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track
from tests.test_usb_export import _track, _wav

COLUMNS = ("Genre", "Mood", "Time of day", "Set role")


def test_tags_columns_and_links() -> None:
    data = tags.build(
        COLUMNS,
        {
            2: [("Genre", "Techno"), ("Mood", "Dark"), ("Genre", "Acid"), ("Nothing", "x")],
            1: [("Genre", "Techno")],
            3: [],
        },
    )
    assert tags.problems(data, {1, 2, 3}) == []
    found, links = tags.read(data)
    assert [found[n] for n in (1, 2, 3, 4)] == [(0, c) for c in COLUMNS]
    names = {i: name for i, (parent, name) in found.items() if parent}
    assert sorted(names.values()) == ["Acid", "Dark", "Techno"]  # only the ones in use
    assert [(t, names[g]) for t, g in links] == [
        (1, "Techno"), (2, "Acid"), (2, "Techno"), (2, "Dark"),
    ]  # fmt: skip
    assert tags.tag_id("Genre", "Dark") != tags.tag_id("Mood", "Dark")
    assert "track that isn't there" in tags.problems(data, {1})[0]


def test_a_link_page_as_in_a_real_tagged_export() -> None:
    """The bytes rbxport's authors published from a stick with 572 links (222 to a page)."""
    data = tags.build(["Genre"], {n: [("Genre", "Techno")] for n in range(1, 351)})
    pages = sorted({pos // pdb.PAGE for pos, _row in pdb.read_rows(data)[tags.LINKS]})
    heads = [data[p * pdb.PAGE + 0x18 : p * pdb.PAGE + 0x24].hex(" ") for p in pages]
    assert heads == ["de c0 1b 24 04 00 e0 0d 01 00 dd 00", "80 00 10 24 b8 06 00 08 01 00 7f 00"]
    pos, row = pdb.read_rows(data)[tags.LINKS][1]
    assert row[:16] == struct.pack("<IIII", 0, 2, tags.tag_id("Genre", "Techno"), 3)
    assert pos % 4 == 0


@pytest.mark.parametrize("name", ["Ü", "Früh am Morgen", "x" * 60, "深夜", " spaces  inside "])
def test_names(name: str) -> None:
    data = tags.build(["Stimmung é"], {1: [("Stimmung é", name)]})
    assert tags.problems(data, {1}) == []
    assert " ".join(name.split()) in [n for _p, n in tags.read(data)[0].values()]


def test_many_tags_and_too_many_columns() -> None:
    data = tags.build(["Genre"], {n: [("Genre", f"Genre {n}")] for n in range(1, 401)})
    assert tags.problems(data, set(range(1, 401))) == []
    assert len(tags.read(data)[0]) == 401
    with pytest.raises(ValueError):
        tags.build([*COLUMNS, "Fifth"], {})


def test_tags_go_on_the_stick_and_off_again(tmp_path: Path) -> None:
    stick = tmp_path / "stick"
    stick.mkdir()
    one, two = (_track(_wav(tmp_path / f"{n}.wav", freq=200 * n), f"T{n}", "A") for n in (1, 2))
    two.tags = [("Mood", "Dark")]
    file = stick / "PIONEER" / "rekordbox" / tags.FILE
    export(stick, [one, two], [("p", [0, 1])], tag_columns=COLUMNS)
    found, links = tags.read(file.read_bytes())
    assert [(t, found[g][1]) for t, g in links] == [(2, "Dark")] and tags.is_ours(file)

    assert export(stick, [two], [("p", [0])], tag_columns=COLUMNS).copied == 0
    assert [t for t, _g in tags.read(file.read_bytes())[1]] == [1]  # its new number
    export(stick, [two], [("p", [0])])
    assert not file.exists()

    file.write_bytes(b"Rekordbox was here")
    with pytest.raises(ExportError, match="Rekordbox already exported"):
        export(stick, [two], [("p", [0])], tag_columns=COLUMNS)
    assert file.read_bytes() == b"Rekordbox was here"


@pytest.mark.parametrize(
    ("own", "on_stick"),
    [
        (["Deep House"], ["Deep House", "House"]),
        (["Deep House", "Tech House"], ["Deep House", "House", "Tech House"]),  # House once
        (["Melodic Techno"], ["Melodic House & Techno", "Melodic Techno", "House", "Techno"]),
        (["Techno"], ["Techno"]),  # not "Electronic": nearly every song would have it
        (["Electronic"], ["Electronic"]),  # but if it is all that is known
        (["Dance Pop"], ["Dance Pop", "Pop"]),
        ([], []),
    ],
)
def test_wider_genres_are_tags_too(tmp_path: Path, own: list[str], on_stick: list[str]) -> None:
    conn = open_database(tmp_path / "a.sqlite3")
    genres.ensure_seeded(conn)
    conn.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    tid = insert_track(conn, 1, _wav(tmp_path / "a.wav"), title="A")
    ids = genres.load_tree(conn).by_norm
    for name in own:
        genres.set_track_genre(conn, [tid], ids[genres.normalize(name)], "accepted")
    assert sorted(n for _c, n in library._tags(conn, tid)) == sorted(on_stick)
    conn.close()
