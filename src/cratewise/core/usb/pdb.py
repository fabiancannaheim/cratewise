"""Write (and read back) `PIONEER/rekordbox/export.pdb`, the device library that Pioneer
players such as the XDJ-1000MK2 browse (M18, docs/PLAN_USB.md, D-039).

The format is Pioneer's "DeviceSQL" database, reverse-engineered by Deep Symmetry
(crate-digger, "Rekordbox Export Structure Analysis"). Little-endian, 4096-byte pages:

- page 0: the file header and one pointer entry per table (20 tables, types 0 to 19);
- per table: an index page (no deleted rows → an empty index), then data pages;
- a data page: a 0x28-byte header, rows packed from 0x28 on (4-byte steps), and the row
  index built backwards from the page end in groups of 16 (offsets, presence bits,
  "last transaction" bits).

The writer behaves like a fresh Rekordbox export with nothing ever deleted: for an
empty library it produces a file byte-identical to an empty export made by Rekordbox
(checked during development). Tables Rekordbox always fills (colours, the browse menu
columns, two unknown tables, one history row) are written with the same contents.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

PAGE = 4096
HEAP = 0x28
NUM_TABLES = 20

# Table types (crate-digger page_type)
TRACKS, GENRES, ARTISTS, ALBUMS, LABELS, KEYS, COLORS = 0, 1, 2, 3, 4, 5, 6
PLAYLIST_TREE, PLAYLIST_ENTRIES = 7, 8
HISTORY_PLAYLISTS, HISTORY_ENTRIES, ARTWORK = 11, 12, 13
COLUMNS, UNKNOWN_17, UNKNOWN_18, HISTORY = 16, 17, 18, 19
FIXED = (HISTORY, COLORS, COLUMNS, UNKNOWN_17, UNKNOWN_18)  # the same on every stick

# File types in the track row
FILE_TYPES = {"mp3": 0x01, "m4a": 0x04, "aac": 0x04, "flac": 0x05, "wav": 0x0B, "aif": 0x0C,
              "aiff": 0x0C}  # fmt: skip

MAX_SHORT = 126  # ASCII; Rekordbox writes longer ones in the long form
MAX_NAME = 48  # letters of a file or folder name, ending included: Rekordbox cuts longer ones

COLOR_NAMES = ("Pink", "Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple")

# The player's browse menu (table 16) as Rekordbox writes it: (id, number, name).
COLUMNS_ROWS = (
    (1, 128, "GENRE"), (2, 129, "ARTIST"), (3, 130, "ALBUM"), (4, 131, "TRACK"),
    (5, 133, "BPM"), (6, 134, "RATING"), (7, 135, "YEAR"), (8, 136, "REMIXER"),
    (9, 137, "LABEL"), (10, 138, "ORIGINAL ARTIST"), (11, 139, "KEY"), (12, 141, "CUE"),
    (13, 142, "COLOR"), (14, 146, "TIME"), (15, 147, "BITRATE"), (16, 148, "FILE NAME"),
    (17, 132, "PLAYLIST"), (18, 152, "HOT CUE BANK"), (19, 149, "HISTORY"),
    (20, 145, "SEARCH"), (21, 150, "COMMENTS"), (22, 140, "DATE ADDED"),
    (23, 151, "DJ PLAY COUNT"), (24, 144, "FOLDER"), (25, 161, "DEFAULT"),
    (26, 162, "ALPHABET"), (27, 170, "MATCHING"),
)  # fmt: skip
# Tables 17 and 18 (meaning unknown; menu configuration), four u16 per row.
UNKNOWN_17_ROWS = (
    (1, 1, 355, 0), (5, 6, 261, 0), (6, 7, 355, 0), (7, 8, 355, 0), (8, 9, 355, 0),
    (9, 10, 355, 0), (10, 11, 355, 0), (13, 15, 355, 0), (14, 19, 260, 0), (15, 20, 262, 0),
    (16, 21, 355, 0), (18, 23, 355, 0), (2, 2, 2, 1), (3, 3, 3, 2), (4, 4, 1, 3),
    (11, 12, 99, 4), (17, 5, 99, 5), (19, 22, 99, 6), (20, 18, 99, 7), (27, 26, 611, 8),
    (24, 17, 99, 9), (22, 27, 99, 10),
)  # fmt: skip
UNKNOWN_18_ROWS = (
    (1, 6, 1, 0), (21, 7, 1, 0), (14, 8, 1, 0), (8, 9, 1, 0), (9, 10, 1, 0), (10, 11, 1, 0),
    (15, 13, 1, 0), (13, 15, 1, 0), (23, 16, 1, 0), (22, 17, 1, 0), (25, 0, 256, 0),
    (26, 1, 512, 0), (2, 2, 768, 0), (3, 3, 1024, 0), (5, 4, 1280, 0), (6, 5, 1536, 0),
    (11, 12, 1792, 0),
)  # fmt: skip


# ---------------------------------------------------------------------- strings


def dsql(text: str | None) -> bytes:
    """A DeviceSQL string: short ASCII, long ASCII or UTF-16LE, as Rekordbox chooses."""
    s = text or ""
    if s.isascii():
        if len(s) <= MAX_SHORT:
            return bytes([((len(s) + 1) << 1) | 1]) + s.encode("ascii")
        return struct.pack("<BHB", 0x40, len(s) + 4, 0) + s.encode("ascii")
    data = s.encode("utf-16-le")
    return struct.pack("<BHB", 0x90, len(data) + 4, 0) + data


def read_dsql(b: bytes, o: int) -> str:
    kind = b[o]
    if kind == 0x40:
        n = struct.unpack_from("<H", b, o + 1)[0]
        return b[o + 4 : o + n].decode("ascii", "replace")
    if kind == 0x90:
        n = struct.unpack_from("<H", b, o + 1)[0]
        return b[o + 4 : o + n].decode("utf-16-le", "replace")
    return b[o + 1 : o + (kind >> 1)].decode("ascii", "replace")


def _pad4(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


LONG = (0x40, 0x90)  # first byte of the long forms


def aligned(at: int, string: bytes) -> bytes:
    """The string with the zeros that go before it when it follows `at` bytes of its row. A
    long string (over 126 letters, or any letter outside ASCII) has to start on a multiple of
    4: players read it in steps of 4 bytes and freeze on others (D-060). Rows start on one."""
    return b"\0" * (-at % 4) + string if string[0] in LONG else string


def row_room(fixed: int, strings: Sequence[bytes]) -> int:
    """How many bytes a track, artist or album row takes at least: the fixed part and every
    string in steps of 4, and 4 more. True for all 7,000 such rows of the real exports looked
    at. A track without any text gets 224, and shorter ones are known to crash players."""
    return _up4(fixed) + sum(_up4(len(s)) for s in strings) + 4


def _up4(n: int) -> int:
    return n + (-n % 4)


# ---------------------------------------------------------------------- rows

# A row is built when its place in the page is known (some rows store their index).
RowFn = Callable[[int], bytes]


@dataclass
class Track:
    id: int
    title: str
    file_path: str  # on the stick, e.g. "/Contents/Artist/Album/file.mp3"
    filename: str
    analyze_path: str  # "/PIONEER/USBANLZ/P0xx/xxxxxxxx/ANLZ0000.DAT"
    artist_id: int = 0
    album_id: int = 0
    genre_id: int = 0
    label_id: int = 0
    key_id: int = 0
    remixer_id: int = 0
    original_artist_id: int = 0
    composer_id: int = 0
    artwork_id: int = 0
    color_id: int = 0
    rating: int = 0
    sample_rate: int = 0
    sample_depth: int = 0
    bitrate: int = 0
    file_size: int = 0
    duration_s: int = 0
    tempo: float = 0.0
    year: int = 0
    track_number: int = 0
    disc_number: int = 0
    file_type: int = 0
    mix_name: str = ""
    comment: str = ""
    isrc: str = ""
    date_added: str = ""
    release_date: str = ""
    analyze_date: str = ""


def track_row(t: Track) -> RowFn:
    def build(index: int) -> bytes:
        strings = [
            "",  # 0 isrc (written in a mangled form by Rekordbox; left empty)
            "",  # 1 lyricist
            "2",  # 2 unknown (Rekordbox writes a small number, nearly always 2)
            "2",  # 3 unknown
            "",  # 4
            "",  # 5 message
            "ON",  # 6 kuvo / publish track info
            "ON",  # 7 autoload hot cues
            "",  # 8
            "",  # 9
            t.date_added,  # 10
            t.release_date,  # 11
            t.mix_name,  # 12
            "",  # 13
            t.analyze_path,  # 14
            t.analyze_date,  # 15
            t.comment,  # 16
            t.title,  # 17
            "",  # 18
            t.filename,  # 19
            t.file_path,  # 20
        ]
        head = struct.pack(
            "<HHIIIIIHHIIIIIIIIIIIIHHHHHHBBHH",
            0x24, index * 0x20, 0xC0700, t.sample_rate, t.composer_id, t.file_size,
            zlib.crc32(t.file_path.encode("utf-8")) or 1, 0xFA80, 0x05E7, t.artwork_id,
            t.key_id, t.original_artist_id, t.label_id,
            t.remixer_id, t.bitrate, t.track_number, round(t.tempo * 100), t.genre_id,
            t.album_id, t.artist_id, t.id, t.disc_number, 0, t.year, t.sample_depth,
            min(t.duration_s, 0xFFFF), 0x29, t.color_id, t.rating, t.file_type, 3,
        )  # fmt: skip
        assert len(head) == 0x5E
        body = b""
        offsets = []
        base = 0x5E + 2 * len(strings)
        for s in strings:
            string = aligned(base + len(body), dsql(s))
            body += string
            offsets.append(base + len(body) - len(dsql(s)))
        row = head + struct.pack("<21H", *offsets) + body
        return row.ljust(row_room(base, [dsql(s) for s in strings]), b"\0")

    return build


def artist_row(id_: int, name: str) -> RowFn:
    s = aligned(10, dsql(name))
    at = 10 + len(s) - len(dsql(name))
    room = row_room(10, [dsql(name)])
    return lambda index: (struct.pack("<HHIBB", 0x60, index * 0x20, id_, 3, at) + s).ljust(
        room, b"\0"
    )


def album_row(id_: int, name: str, artist_id: int = 0) -> RowFn:
    s = aligned(0x16, dsql(name))
    at = 0x16 + len(s) - len(dsql(name))
    room = row_room(0x16, [dsql(name)])
    return lambda index: (
        struct.pack("<HHIIIIBB", 0x80, index * 0x20, 0, artist_id, id_, 0, 3, at) + s
    ).ljust(room, b"\0")


def named_row(id_: int, name: str) -> RowFn:
    """Genres, labels, history playlists: id + name."""
    return lambda _index: struct.pack("<I", id_) + dsql(name)


def key_row(id_: int, name: str) -> RowFn:
    return lambda _index: struct.pack("<II", id_, id_) + dsql(name)


def color_row(id_: int, name: str) -> RowFn:
    return lambda _index: b"\0\0\0\0" + struct.pack("<BHB", id_, id_, 0) + dsql(name)


def artwork_row(id_: int, path: str) -> RowFn:
    return lambda _index: struct.pack("<I", id_) + dsql(path)


def playlist_row(
    id_: int, name: str, parent_id: int = 0, sort: int = 0, folder: bool = False
) -> RowFn:
    return lambda _index: struct.pack("<IIIII", parent_id, 0, sort, id_, int(folder)) + dsql(name)


def entry_row(position: int, track_id: int, playlist_id: int) -> RowFn:
    return lambda _index: struct.pack("<III", position, track_id, playlist_id)


def column_row(id_: int, number: int, name: str) -> RowFn:
    text = ("￺" + name + "￻").encode("utf-16-le")
    return lambda _index: struct.pack("<HHBHB", id_, number, 0x90, len(text) + 4, 0) + text


def u16_row(values: Sequence[int]) -> RowFn:
    return lambda _index: struct.pack("<4H", *values)


def history_row(day: date, tracks: int) -> RowFn:
    """The sync record in table 19: how many tracks are on the stick, the export date and
    "1000". (Once always 0 here, and wrongly blamed for the frozen XDJ-1000MK2: D-058, D-060.)"""
    text = day.strftime("%Y-%m-%d")
    return lambda _index: (
        struct.pack("<HHII", 0x280, 0, tracks, 0) + dsql(text) + bytes.fromhex("191e")
        + dsql("1000") + dsql("") + b"\0" * 9
    )  # fmt: skip


# ---------------------------------------------------------------------- pages


@dataclass
class _Page:
    rows: list[bytes] = field(default_factory=list)
    offsets: list[int] = field(default_factory=list)
    used: int = 0

    def fits(self, size: int) -> bool:
        n = len(self.rows) + 1
        index = ((n - 1) // 16 + 1) * 0x24
        return HEAP + self.used + size <= PAGE - index

    def add(self, row: bytes) -> None:
        self.offsets.append(self.used)
        self.rows.append(row)
        self.used += len(row)


def _fill(rows: Sequence[RowFn]) -> list[_Page]:
    pages: list[_Page] = []
    page = _Page()
    for fn in rows:
        row = _pad4(fn(len(page.rows)))
        if not page.fits(len(row)):
            if not page.rows:
                raise ValueError("a row is larger than a page")
            pages.append(page)
            page = _Page()
            row = _pad4(fn(0))
        page.add(row)
    if page.rows:
        pages.append(page)
    return pages


def _header(index: int, type_: int, next_page: int, seq: int, flags: int) -> bytearray:
    p = bytearray(PAGE)
    struct.pack_into("<IIIIII", p, 0, 0, index, type_, next_page, seq, 0)
    p[0x1B] = flags
    return p


def _data_page(
    index: int, type_: int, next_page: int, seq: int, page: _Page, at_once: bool
) -> bytes:
    """Rekordbox notes which rows of a page it wrote last: how many, the first one's number,
    and a bit for each. The fixed tables were written in one go, the others row by row."""
    p = _header(index, type_, next_page, seq, 0x24)
    n = len(page.rows)
    rc = n | (n << 13)
    p[0x18:0x1B] = rc.to_bytes(3, "little")
    free = PAGE - HEAP - page.used - (((n - 1) // 16 + 1) * 4 + 2 * n)
    first_new = 0 if at_once else n - 1
    struct.pack_into("<HHHHHH", p, 0x1C, free, page.used, n - first_new, first_new, 0, 0)
    pos = HEAP
    for row in page.rows:
        p[pos : pos + len(row)] = row
        pos += len(row)
    for g in range((n - 1) // 16 + 1):
        base = PAGE - g * 0x24
        members = range(g * 16, min(n, g * 16 + 16))
        bits = (1 << len(members)) - 1
        new = sum(1 << r for r, i in enumerate(members) if i >= first_new)
        struct.pack_into("<HH", p, base - 4, bits, new)
        for r, i in enumerate(members):
            struct.pack_into("<H", p, base - 6 - 2 * r, page.offsets[i])
    return bytes(p)


def _index_page(index: int, type_: int, next_page: int, first_data: int | None) -> bytes:
    p = _header(index, type_, next_page, 1, 0x64)
    struct.pack_into("<HHHH", p, 0x20, 0x1FFF, 0x1FFF, 0x03EC, 0)
    struct.pack_into(
        "<IIIIHH", p, 0x28, index, first_data if first_data is not None else 0x03FFFFFF,
        0x03FFFFFF, 0, 0, 0x1FFF,
    )  # fmt: skip
    for k in range(0x03EC):
        struct.pack_into("<I", p, 0x3C + 4 * k, 0x1FFFFFF8)
    return bytes(p)


# ---------------------------------------------------------------------- the database


def build(count: int, rows: dict[int, Sequence[RowFn]], fixed: Sequence[int]) -> bytes:
    """A database file with tables 0 to `count` - 1. The `fixed` ones are written first."""
    filled = {t: _fill(rows.get(t, ())) for t in range(count)}
    # Pages 2t+1 (index) and 2t+2 (first data page, or the table's empty page). The fixed
    # tables come first, as in Rekordbox: they get the empty pages 41 to 45 and the lowest
    # sequence numbers. Everything else goes after that.
    nxt = 2 * count + 1
    data_pages: dict[int, list[int]] = {}
    empty: dict[int, int] = {}
    order = [*fixed, *(t for t in range(count) if t not in fixed)]
    for t in order:
        data_pages[t] = []
        empty[t] = 2 * t + 2
        for k in range(len(filled[t])):
            data_pages[t].append(nxt if k else 2 * t + 2)
            nxt += bool(k)
        if filled[t]:
            empty[t] = nxt
            nxt += 1
    file_pages = max([2 * count - 1] + [p for ps in data_pages.values() for p in ps]) + 1
    out = [bytes(PAGE)] * file_pages
    seq = 0
    for t in order:
        idx = 2 * t + 1
        dps = data_pages[t]
        out[idx] = _index_page(idx, t, dps[0] if dps else empty[t], dps[0] if dps else None)
        for k, (pno, page) in enumerate(zip(dps, filled[t], strict=True)):
            follow = dps[k + 1] if k + 1 < len(dps) else empty[t]
            seq += 1
            out[pno] = _data_page(pno, t, follow, seq, page, t in fixed)
    header = bytearray(PAGE)
    struct.pack_into("<IIIIIII", header, 0, 0, PAGE, count, nxt, 5, seq + 4, 0)
    for t in range(count):
        dps = data_pages[t]
        last = dps[-1] if dps else 2 * t + 1
        struct.pack_into("<IIII", header, 0x1C + 16 * t, t, empty[t], 2 * t + 1, last)
    out[0] = bytes(header)
    return b"".join(out)


@dataclass
class Database:
    tracks: list[RowFn] = field(default_factory=list)
    genres: list[RowFn] = field(default_factory=list)
    artists: list[RowFn] = field(default_factory=list)
    albums: list[RowFn] = field(default_factory=list)
    labels: list[RowFn] = field(default_factory=list)
    keys: list[RowFn] = field(default_factory=list)
    artwork: list[RowFn] = field(default_factory=list)
    playlists: list[RowFn] = field(default_factory=list)
    entries: list[RowFn] = field(default_factory=list)
    day: date = field(default_factory=date.today)

    def tables(self) -> dict[int, Sequence[RowFn]]:
        return {
            TRACKS: self.tracks,
            GENRES: self.genres,
            ARTISTS: self.artists,
            ALBUMS: self.albums,
            LABELS: self.labels,
            KEYS: self.keys,
            COLORS: [color_row(i + 1, n) for i, n in enumerate(COLOR_NAMES)],
            PLAYLIST_TREE: self.playlists,
            PLAYLIST_ENTRIES: self.entries,
            ARTWORK: self.artwork,
            COLUMNS: [column_row(*c) for c in COLUMNS_ROWS],
            UNKNOWN_17: [u16_row(r) for r in UNKNOWN_17_ROWS],
            UNKNOWN_18: [u16_row(r) for r in UNKNOWN_18_ROWS],
            HISTORY: [history_row(self.day, len(self.tracks))],
        }

    def build(self) -> bytes:
        return build(NUM_TABLES, self.tables(), FIXED)


# ---------------------------------------------------------------------- reading


def read_rows(data: bytes) -> dict[int, list[tuple[int, bytes]]]:
    """Every present row per table type: (offset of the row in the file, page bytes
    from the row on). For tests and for checking a stick."""
    page_len, num = struct.unpack_from("<II", data, 4)
    out: dict[int, list[tuple[int, bytes]]] = {}
    for t in range(num):
        type_, _empty, first, last = struct.unpack_from("<IIII", data, 0x1C + 16 * t)
        rows: list[tuple[int, bytes]] = []
        idx, seen = first, 0
        while seen < 100_000:
            p = data[idx * page_len : (idx + 1) * page_len]
            if len(p) < page_len:
                break
            nxt = struct.unpack_from("<I", p, 12)[0]
            rc = int.from_bytes(p[0x18:0x1B], "little")
            nofs = rc & 0x1FFF
            if p[0x1B] & 0x40 == 0:
                for i in range(nofs):
                    g, r = divmod(i, 16)
                    base = page_len - g * 0x24
                    present = struct.unpack_from("<H", p, base - 4)[0]
                    if present >> r & 1:
                        ofs = struct.unpack_from("<H", p, base - 6 - 2 * r)[0]
                        rows.append((idx * page_len + HEAP + ofs, p[HEAP + ofs :]))
            seen += 1
            if idx == last:
                break
            idx = nxt
        out[type_] = rows
    return out


def playlist_names(data: bytes) -> set[str]:
    return {read_dsql(r, 0x14) for _pos, r in read_rows(data).get(PLAYLIST_TREE, [])}


def read_history(data: bytes) -> list[tuple[str, list[dict[str, object]]]]:
    """What a player has noted: (its name for the list, the tracks in the order played)."""
    rows = read_rows(data)
    tracks = {struct.unpack_from("<I", r, 0x48)[0]: r for _pos, r in rows.get(TRACKS, [])}
    played: dict[int, list[tuple[int, int]]] = {}
    for _pos, r in rows.get(HISTORY_ENTRIES, []):
        track, listed, place = struct.unpack_from("<III", r)
        played.setdefault(listed, []).append((place, track))
    out = []
    for _pos, r in rows.get(HISTORY_PLAYLISTS, []):
        songs = [
            read_track(tracks[t]) for _n, t in sorted(played.get(_first_u32(r), [])) if t in tracks
        ]
        if songs:
            out.append((read_dsql(r, 4), songs))
    return out


def _first_u32(row: bytes) -> int:
    return int(struct.unpack_from("<I", row)[0])


def _strings_at(table: int, row: bytes) -> tuple[int, ...]:
    """Where a row's strings start."""
    if table == TRACKS:
        return struct.unpack_from("<21H", row, 0x5E)
    if table in (ARTISTS, ALBUMS):
        near = 9 if table == ARTISTS else 0x15
        far = row[0] & 4  # rows with a two-byte offset; Rekordbox seldom needs them
        return (struct.unpack_from("<H", row, near + 1)[0] if far else row[near],)
    simple = {GENRES: 4, LABELS: 4, HISTORY_PLAYLISTS: 4, ARTWORK: 4, KEYS: 8, COLORS: 8,
              PLAYLIST_TREE: 0x14, COLUMNS: 4}  # fmt: skip
    return (simple[table],) if table in simple else ()


def _string_size(row: bytes, at: int) -> int:
    return int(struct.unpack_from("<H", row, at + 1)[0]) if row[at] in LONG else row[at] >> 1


def _cramped(data: bytes) -> list[int]:
    """The tables with a row that has less room than Rekordbox gives it."""
    out = []
    for t, fixed in ((TRACKS, 0x5E + 42), (ARTISTS, 10), (ALBUMS, 0x16)):
        starts = sorted(read_rows(data)[t], key=lambda r: r[0])
        for n, (pos, row) in enumerate(starts):
            page = pos // PAGE * PAGE
            end = page + HEAP + struct.unpack_from("<H", data, page + 0x1E)[0]
            if n + 1 < len(starts):
                end = min(end, starts[n + 1][0])
            sizes = [bytes(_string_size(row, at)) for at in _strings_at(t, row)]
            if end - pos < row_room(fixed, sizes):
                out.append(t)
                break
    return out


def page_problems(data: bytes, count: int) -> list[str]:
    """Faults in how the pages hang together, for either database."""
    out: list[str] = []
    page_len, num = struct.unpack_from("<II", data, 4)
    if page_len != PAGE or num != count or len(data) % PAGE:
        return ["wrong page size or number of tables"]
    next_unused = struct.unpack_from("<I", data, 12)[0]
    for t in range(num):
        type_, empty, first, last = struct.unpack_from("<IIII", data, 0x1C + 16 * t)
        if type_ != t:
            out.append(f"table {t} is in the wrong place")
        index, seen = first, set()
        while True:
            if index in seen or (index + 1) * PAGE > len(data):
                out.append(f"table {t}: broken chain of pages")
                break
            seen.add(index)
            p = data[index * PAGE : (index + 1) * PAGE]
            own, page_type, follow = struct.unpack_from("<III", p, 4)
            if own != index or page_type != t:
                out.append(f"table {t}: page {index} belongs elsewhere")
            if not p[0x1B] & 0x40:
                n = int.from_bytes(p[0x18:0x1B], "little") & 0x1FFF
                free, used = struct.unpack_from("<HH", p, 0x1C)
                groups = (n + 15) // 16
                if HEAP + used + groups * 4 + 2 * n + free != PAGE:
                    out.append(f"table {t}: page {index} counts its space wrong")
            if index == last:
                if follow != empty or empty >= next_unused:
                    out.append(f"table {t}: no room to go on")
                break
            index = follow
    return out


def problems(data: bytes) -> list[str]:
    """What in a finished database breaks the rules that real Rekordbox exports keep. Players
    don't check, they crash. Calibrated on real exports (scripts/check_export.py)."""
    if out := page_problems(data, NUM_TABLES):
        return out
    rows = {t: [r for _pos, r in found] for t, found in read_rows(data).items()}
    for t, places in read_rows(data).items():
        for pos, row in places:
            if any(row[at] in LONG and (pos + at) % 4 for at in _strings_at(t, row)):
                out.append(f"table {t}: a long text doesn't start on a multiple of 4")
                break
    out += [f"table {t}: a row has less room than Rekordbox gives it" for t in _cramped(data)]
    ids = {
        t: {struct.unpack_from("<I", r, at)[0] for r in rows[t]}
        for t, at in ((GENRES, 0), (ARTISTS, 4), (ALBUMS, 12), (LABELS, 0), (KEYS, 0), (ARTWORK, 0))
    }
    tracks = [read_track(r) for r in rows[TRACKS]]
    counted = [struct.unpack_from("<I", r, 4)[0] for r in rows[HISTORY]]
    if counted != [len(tracks)]:
        out.append(f"the sync record says {counted} tracks, there are {len(tracks)}")
    for f, t in (("genre_id", GENRES), ("artist_id", ARTISTS), ("album_id", ALBUMS),
                 ("label_id", LABELS), ("key_id", KEYS), ("artwork_id", ARTWORK)):  # fmt: skip
        if missing := {r[f] for r in tracks} - ids[t] - {0}:
            out.append(f"tracks name a {f} that isn't there: {sorted(map(str, missing))[:3]}")
    known = {r["id"] for r in tracks}
    if len(known) != len(tracks):
        out.append("two tracks have the same id")
    if any(struct.unpack_from("<I", r, 4)[0] not in known for r in rows[PLAYLIST_ENTRIES]):
        out.append("a playlist has a track that isn't there")
    if long := [r["file_path"] for r in tracks if not names_fit(str(r["file_path"]))]:
        out.append(
            f"{len(long)} files or folders have a longer name than Rekordbox gives: {long[0]}"
        )
    for r in tracks:
        # Only the folders count: some exports say ".PIONEER".
        folders = analyze_path(str(r["file_path"])).split("/")[2:5]
        if str(r["analyze_path"]).split("/")[2:5] != folders:
            out.append(f"the player would look elsewhere for the analysis of {r['file_path']}")
    return out


def names_fit(stick_path: str) -> bool:
    return all(len(n.encode("utf-16-le")) <= 2 * MAX_NAME for n in stick_path.split("/"))


def analyze_path(stick_path: str) -> str:
    """Where a track's analysis lives on the stick. Players work the folder out themselves
    from the track's path, so it has to be Rekordbox's own rule (found by rekordlib; right for
    all 3,900 tracks of the real exports looked at)."""
    h = 0
    for c in stick_path:
        unit = ord(c) & 0xFFFF
        h = ((h * 0x5BC9 + unit) * 0x93B5 + unit) & 0xFFFFFFFF
    h %= 200_003
    p = sum((h >> bit & 1) << i for i, bit in enumerate((0, 2, 6, 7, 9, 13, 16)))
    return f"/PIONEER/USBANLZ/P{p:03X}/{h:08X}/ANLZ0000.DAT"


def read_track(row: bytes) -> dict[str, object]:
    f = struct.unpack_from("<HHIIIIIHHIIIIIIIIIIIIHHHHHHBBHH", row, 0)
    offs = struct.unpack_from("<21H", row, 0x5E)
    s = [read_dsql(row, o) for o in offs]
    return {
        "id": f[20], "title": s[17], "file_path": s[20], "filename": s[19],
        "analyze_path": s[14], "mix_name": s[12], "comment": s[16], "date_added": s[10],
        "artist_id": f[19], "album_id": f[18], "genre_id": f[17], "label_id": f[12],
        "key_id": f[10], "artwork_id": f[9], "tempo": f[16] / 100, "bitrate": f[14],
        "duration_s": f[25], "year": f[23], "file_type": f[29], "sample_rate": f[3],
        "file_size": f[5],
    }  # fmt: skip
