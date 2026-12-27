"""Write `PIONEER/rekordbox/exportExt.pdb`: the tags a player's Track Filter offers, called
"My Tag" by Rekordbox (M33, D-062).

The same kind of file as `export.pdb`, with nine tables. Three are used: the tags in up to
four columns (table 3), which track has which tag (table 4, with the track ids of
`export.pdb`), and one row that names the Rekordbox installation (table 7).

Tables 3 and 7 are compared with real exports. None of those has a tagged track, so table 4
follows rbxport's comparison with one that has (pull request 320).
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path

from cratewise.core.usb import pdb

NUM_TABLES = 9
TAGS, LINKS, OWNER = 3, 4, 7
MAX_COLUMNS = 4
MAX_NAME = 60
FILE = "exportExt.pdb"
# Rekordbox writes a number of its installation here. Any will do; ours is always the same.
OWNER_ID = 0x43574954

Tag = tuple[str, str]  # (column, name)


def tag_id(column: str, name: str) -> int:
    """The same at every export. 1 to 4 are the columns."""
    found = int.from_bytes(hashlib.sha256(f"{column}\0{name}".encode()).digest()[:4], "little")
    return found if found > 0xFF else found + 0x100


def _tag_row(id_: int, name: str, parent: int, place: int) -> pdb.RowFn:
    text = pdb.dsql(name)
    start = pdb.aligned(0x1F, text)
    at = 0x1F + len(start) - len(text)
    room = pdb.row_room(0x1F, [text, pdb.dsql("")])
    return lambda index: (
        struct.pack(
            "<HHIIIII3xBBBB", 0x680, index * 0x20, 0, 0, parent, place, id_, not parent, 3, at,
            at + len(text),
        )
        + start + pdb.dsql("")
    ).ljust(room, b"\0")  # fmt: skip


def _owner_row(_index: int) -> bytes:
    empty = pdb.dsql("")
    return (
        struct.pack("<HH20xIB5B", 0x700, 0, OWNER_ID, 3, 0x22, 0x23, 0x24, 0x25, 0x26) + empty * 5
    ).ljust(60, b"\0")


def build(columns: Sequence[str], tracks: Mapping[int, Sequence[Tag]]) -> bytes:
    """`tracks`: the tags of each track, by its id in `export.pdb`. Only tags in use are listed."""
    if len(columns) > MAX_COLUMNS:
        raise ValueError("a player shows four columns of tags")
    used = {(c, " ".join(n.split())[:MAX_NAME]) for tags in tracks.values() for c, n in tags}
    rows: list[pdb.RowFn] = []
    order: dict[Tag, int] = {}
    for number, column in enumerate(columns, start=1):
        rows.append(_tag_row(number, column, 0, number - 1))
        names = sorted((n for c, n in used if c == column and n), key=lambda n: (n.casefold(), n))
        for place, name in enumerate(names):
            order[column, name] = tag_id(column, name)
            rows.append(_tag_row(order[column, name], name, number, place))
    links: list[pdb.RowFn] = []
    for track, tags in sorted(tracks.items()):
        mine = {(c, " ".join(n.split())[:MAX_NAME]) for c, n in tags}
        for tag, id_ in order.items():
            if tag in mine:
                links.append(_link_row(track, id_))
    return pdb.build(
        NUM_TABLES, {TAGS: rows, LINKS: links, OWNER: [_owner_row]}, fixed=(OWNER, TAGS)
    )


def _link_row(track: int, tag: int) -> pdb.RowFn:
    return lambda _index: struct.pack("<IIIB3x", 0, track, tag, 3)


def read(data: bytes) -> tuple[dict[int, tuple[int, str]], list[tuple[int, int]]]:
    """(tag id -> (its column's id, 0 for a column; name), (track id, tag id) pairs)."""
    rows = pdb.read_rows(data)
    tags = {}
    for _pos, r in rows[TAGS]:
        parent, _place, id_ = struct.unpack_from("<III", r, 12)
        tags[id_] = (parent, pdb.read_dsql(r, r[0x1D]))
    return tags, [struct.unpack_from("<II", r, 4) for _pos, r in rows[LINKS]]


def is_ours(file: Path) -> bool:
    """Whether Cratewise wrote this file, not Rekordbox."""
    try:
        rows = pdb.read_rows(file.read_bytes())[OWNER]
        return [struct.unpack_from("<I", r, 0x18)[0] for _pos, r in rows] == [OWNER_ID]
    except (OSError, KeyError, struct.error, IndexError):
        return False


def problems(data: bytes, track_ids: set[int]) -> list[str]:
    """What would confuse a player, which doesn't complain but freezes (as `pdb.problems`)."""
    out = pdb.page_problems(data, NUM_TABLES)
    if out:
        return out
    tags, links = read(data)
    columns = {i for i, (parent, _name) in tags.items() if not parent}
    if len(tags) != len(pdb.read_rows(data)[TAGS]):
        out.append("two tags have the same id")
    if any(parent and parent not in columns for parent, _name in tags.values()):
        out.append("a tag's column isn't there")
    if any(track not in track_ids for track, _tag in links):
        out.append("a tag names a track that isn't there")
    if any(tag not in tags or tag in columns for _track, tag in links):
        out.append("a track has a tag that isn't there")
    for pos, r in pdb.read_rows(data)[TAGS]:
        if r[r[0x1D]] in pdb.LONG and (pos + r[0x1D]) % 4:
            out.append("a long text doesn't start on a multiple of 4")
            break
    return out
