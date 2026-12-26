"""export.pdb writer (M18): what's written reads back the same; pages, row index and
strings follow the DeviceSQL layout (crate-digger). During development the writer
was checked byte for byte against real Rekordbox exports (an empty one, and the track,
artist, label and key rows of a two-track one)."""

from __future__ import annotations

import struct
from datetime import date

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


def test_many_tracks_span_pages_and_read_back() -> None:
    db = pdb.Database()
    names = ["Strobe", "Jóga (Ø Remix)", "東京", "A" * 300]
    for i in range(1, 401):
        title = f"{names[i % 4]} {i}"
        db.tracks.append(pdb.track_row(pdb.Track(
            id=i, title=title, file_path=f"/Contents/a/{i}.mp3", filename=f"{i}.mp3",
            analyze_path=f"/PIONEER/USBANLZ/P000/{i:08X}/ANLZ0000.DAT", artist_id=1 + i % 3,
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
