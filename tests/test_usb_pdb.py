"""export.pdb writer (M18): what's written reads back the same; pages, row index and
strings follow the DeviceSQL layout (crate-digger). During development the writer
was checked byte for byte against real Rekordbox exports (an empty one, and the track,
artist, label and key rows of a two-track one)."""

from __future__ import annotations

import struct
from collections.abc import Callable
from datetime import date

import pytest

from cratewise.core.usb import pdb


def test_empty_database_has_rekordbox_layout() -> None:
    data = pdb.Database(day=date(2026, 12, 26)).build()
    assert len(data) == 41 * pdb.PAGE
    page_len, num_tables, next_unused = struct.unpack_from("<III", data, 4)
    assert (page_len, num_tables, next_unused) == (4096, 20, 46)
    rows = pdb.read_rows(data)
    assert len(rows[pdb.COLORS]) == 8 and len(rows[pdb.COLUMNS]) == 27
    assert rows[pdb.TRACKS] == [] and len(rows[pdb.HISTORY]) == 1
    assert b"2026-12-26" in rows[pdb.HISTORY][0][1][:40]


def test_strings() -> None:
    assert pdb.dsql("") == b"\x03"
    assert pdb.dsql("ON") == b"\x07ON"
    for s in ("", "Björk", "x" * 126, "y" * 127, "日本語 🎧"):
        assert pdb.read_dsql(pdb.dsql(s), 0) == s
    assert pdb.dsql("Björk")[0] == 0x90  # not ASCII: UTF-16LE
    # Long plain text has a form of its own in every real export.
    assert pdb.dsql("x" * 126)[0] == 0xFF and pdb.dsql("x" * 127)[:4] == b"\x40\x83\0\0"


def test_many_tracks_span_pages_and_read_back() -> None:
    db = pdb.Database()
    names = ["Strobe", "Jóga (Ø Remix)", "東京", "A" * 300]
    for i in range(1, 401):
        title = f"{names[i % 4]} {i}"
        db.tracks.append(pdb.track_row(pdb.Track(
            id=i, title=title, file_path=f"/Contents/a/{i}.mp3", filename=f"{i}.mp3",
            analyze_path=pdb.analyze_path(f"/Contents/a/{i}.mp3"), artist_id=1 + i % 3,
            tempo=124.5, duration_s=400, file_type=pdb.FILE_TYPES["mp3"], key_id=1,
        )))  # fmt: skip
    for i in range(1, 4):
        db.artists.append(pdb.artist_row(i, f"Artist {i} ü" if i == 2 else f"Artist {i}"))
    db.artists.append(pdb.artist_row(4, "N" * 300))  # a long name: the "far" row form
    db.playlists.append(pdb.playlist_row(1, "Sunset Selection"))
    db.entries.extend(pdb.entry_row(n, n, 1) for n in range(1, 401))
    data = db.build()
    assert len(data) % pdb.PAGE == 0
    rows = pdb.read_rows(data)
    tracks = [pdb.read_track(r) for _pos, r in rows[pdb.TRACKS]]
    assert len(tracks) == 400 and [t["id"] for t in tracks] == list(range(1, 401))
    assert tracks[0]["title"] == "Jóga (Ø Remix) 1"
    assert tracks[1]["title"] == "東京 2" and tracks[2]["title"] == "A" * 300 + " 3"
    assert tracks[0]["tempo"] == 124.5 and tracks[0]["file_type"] == 1
    # every page's free space and row index add up
    for i in range(1, len(data) // pdb.PAGE):
        p = data[i * pdb.PAGE : (i + 1) * pdb.PAGE]
        if p[0x1B] != 0x24:
            continue
        n = int.from_bytes(p[0x18:0x1B], "little") & 0x1FFF
        free, used = struct.unpack_from("<HH", p, 0x1C)
        groups = (n - 1) // 16 + 1
        assert free == pdb.PAGE - pdb.HEAP - used - (groups * 4 + 2 * n)
        assert pdb.HEAP + used <= pdb.PAGE - groups * 0x24
    names_read = sorted(
        pdb.read_dsql(r, struct.unpack_from("<H", r, 10)[0] if r[0] == 0x64 else r[9])
        for _p, r in rows[pdb.ARTISTS]
    )
    assert names_read[-1] == "N" * 300 and "Artist 2 ü" in names_read
    entries = [struct.unpack_from("<III", r) for _p, r in rows[pdb.PLAYLIST_ENTRIES]]
    assert len(entries) == 400 and entries[0] == (1, 1, 1)
    # the table header points at the right first and last pages
    for t in range(pdb.NUM_TABLES):
        type_, _empty, first, last = struct.unpack_from("<IIII", data, 0x1C + 16 * t)
        assert type_ == t and first == 2 * t + 1
        assert struct.unpack_from("<I", data, last * pdb.PAGE + 8)[0] == t


def _database(tracks: int) -> pdb.Database:
    db = pdb.Database(day=date(2026, 12, 27))
    db.artists = [pdb.artist_row(1, "A")]
    db.playlists = [pdb.playlist_row(1, "p")]
    for i in range(1, tracks + 1):
        path = f"/Contents/a/{i}.mp3"
        db.tracks.append(pdb.track_row(pdb.Track(
            id=i, title="t", file_path=path, filename=f"{i}.mp3",
            analyze_path=pdb.analyze_path(path), artist_id=1,
        )))  # fmt: skip
        db.entries.append(pdb.entry_row(i, i, 1))
    return db


@pytest.mark.parametrize("tracks", [0, 1, 2, 64, 500])
def test_the_sync_record_counts_the_tracks(tracks: int) -> None:
    """It said 0 for every stick, and an XDJ-1000MK2 froze when a stick with 64 tracks was
    plugged in. In real exports it is always the number of tracks."""
    data = _database(tracks).build()
    ((_pos, row),) = pdb.read_rows(data)[pdb.HISTORY]
    assert row[:12] == struct.pack("<HHII", 0x280, 0, tracks, 0)
    assert pdb.problems(data) == []


def test_track_rows_are_never_too_short() -> None:
    row = pdb.track_row(pdb.Track(1, "", "", "", ""))(0)
    assert len(row) >= 221  # shorter ones crash some players


def test_faults_are_found() -> None:
    def faults(change: Callable[[pdb.Database], object]) -> str:
        db = _database(3)
        change(db)
        return " ".join(pdb.problems(db.build()))

    assert "playlist" in faults(lambda db: db.entries.append(pdb.entry_row(4, 9, 1)))
    assert "artist_id" in faults(lambda db: db.artists.clear())
    assert "same id" in faults(lambda db: db.tracks.append(db.tracks[0]))
    good = _database(3).build()
    at = pdb.read_rows(good)[pdb.HISTORY][0][0]
    wrong = bytearray(good)
    wrong[at + 4] = 0
    assert "sync record says [0]" in pdb.problems(bytes(wrong))[0]
    wrong = bytearray(good)
    struct.pack_into("<I", wrong, 2 * pdb.PAGE + 12, 1)  # the page after the tracks
    assert "no room" in pdb.problems(bytes(wrong))[0]
    assert pdb.names_fit("/Contents/A/" + "x" * 48) and not pdb.names_fit("/Contents/A/" + "x" * 49)
    assert pdb.problems(good[: 20 * pdb.PAGE]) != []


def test_rows_get_the_room_rekordbox_gives_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every text in steps of 4 bytes, and 4 spare ones (D-060)."""
    assert len(pdb.artist_row(1, "Nora")(0)) == 12 + 8 + 4
    assert len(pdb.album_row(1, "Nora")(0)) == 24 + 8 + 4
    assert len(pdb.artist_row(1, "Ü")(0)) == 12 + 8 + 4
    empty = pdb.track_row(pdb.Track(1, "", "", "", ""))(0)
    assert len(empty) == 224  # shorter ones are known to crash players
    assert pdb.problems(_database(3).build()) == []
    monkeypatch.setattr(pdb, "row_room", lambda _fixed, _strings: 0)
    packed = _database(3).build()
    monkeypatch.undo()
    assert [p[:8] for p in pdb.problems(packed)] == ["table 0:", "table 2:"]  # no albums in it


LONG_TEXTS = ["Ü" * n for n in range(1, 9)] + ["x" * n for n in range(125, 133)]


@pytest.mark.parametrize("text", LONG_TEXTS)
def test_long_texts_start_on_a_multiple_of_four(text: str) -> None:
    """Players freeze on long texts that start anywhere else (D-060)."""
    # A name has 48 letters at most (D-060), so a long path is made of several folders.
    paths = [f"/Contents/{'a' * n}/" + "/".join([text[:40]] * 4) + ".mp3" for n in range(1, 6)]
    db = pdb.Database(
        tracks=[
            pdb.track_row(
                pdb.Track(n + 1, text, paths[n], f"{text[:40]}.mp3",
                          pdb.analyze_path(paths[n]), artist_id=1,
                          album_id=1, genre_id=1, label_id=1, key_id=1, comment="c" * n + text,
                          mix_name=text)
            )
            for n in range(5)
        ],
        artists=[pdb.artist_row(1, text), pdb.artist_row(2, "short")],
        albums=[pdb.album_row(1, text), pdb.album_row(2, "short")],
        genres=[pdb.named_row(1, text)],
        labels=[pdb.named_row(1, text)],
        keys=[pdb.key_row(1, "Am")],
        playlists=[pdb.playlist_row(1, text)],
    )  # fmt: skip
    data = db.build()
    assert pdb.problems(data) == []
    rows = pdb.read_rows(data)
    for n, (_pos, row) in enumerate(rows[pdb.TRACKS]):
        found = pdb.read_track(row)
        assert (found["title"], found["mix_name"], found["comment"]) == (text, text, "c" * n + text)
        assert found["file_path"] == paths[n]
    for table in (pdb.ARTISTS, pdb.ALBUMS, pdb.GENRES, pdb.PLAYLIST_TREE):
        pos, row = rows[table][0]
        (at,) = pdb._strings_at(table, row)
        assert pdb.read_dsql(row, at) == text
        assert row[at] not in pdb.LONG or (pos + at) % 4 == 0


def test_a_long_text_in_the_wrong_place_is_found() -> None:
    def crooked(index: int) -> bytes:  # as written until D-060: right behind the head
        return struct.pack("<HHIBB", 0x60, index * 0x20, 1, 3, 10) + pdb.dsql("Ü")

    assert "multiple of 4" in " ".join(pdb.problems(pdb.Database(artists=[crooked]).build()))


@pytest.mark.parametrize("n", [1, 15, 16, 17, 40])
def test_pages_note_the_row_written_last(n: int) -> None:
    data = pdb.Database(genres=[pdb.named_row(i + 1, "g") for i in range(n)]).build()
    page = data[4 * pdb.PAGE : 5 * pdb.PAGE]
    assert struct.unpack_from("<HH", page, 0x20) == (1, n - 1)
    groups = [
        struct.unpack_from("<H", page, pdb.PAGE - 0x24 * g - 2)[0] for g in range(-(-n // 16))
    ]
    assert groups == [0] * ((n - 1) // 16) + [1 << (n - 1) % 16]
