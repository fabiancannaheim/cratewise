"""Read-only parser for RIFF INFO tags in WAV files (IART, INAM, ...).

mutagen only reads ID3 in WAV files, but many WAVs (e.g. older Beatport downloads, files
from DAWs) only carry the classic RIFF INFO list.
"""

from __future__ import annotations

import struct
from pathlib import Path

INFO_FIELDS = {
    "IART": "artist",
    "INAM": "title",
    "IPRD": "album",
    "IGNR": "genre",
    "ICMT": "comment",
    "ICRD": "date",
    "ISRC": "source",  # "source", not the ISRC code; kept for completeness
    "IPUB": "label",
}
_MAX_CHUNKS = 256
_MAX_LIST_BYTES = 1 << 20


def _decode(raw: bytes) -> str:
    raw = raw.split(b"\x00", 1)[0]
    for enc in ("utf-8", "cp1252"):
        try:
            return raw.decode(enc).strip()
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1").strip()


def read_riff_info(path: Path) -> dict[str, str]:
    """Return {field: value} from the LIST/INFO chunk, or {} if there is none."""
    out: dict[str, str] = {}
    with path.open("rb") as f:
        header = f.read(12)
        if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            return out
        pos = 12
        for _ in range(_MAX_CHUNKS):
            f.seek(pos)
            head = f.read(8)
            if len(head) < 8:
                break
            cid, size = struct.unpack("<4sI", head)
            if cid == b"LIST" and size >= 4:
                body = f.read(min(size, _MAX_LIST_BYTES))
                if body[:4] == b"INFO":
                    i = 4
                    while i + 8 <= len(body):
                        key, length = struct.unpack("<4sI", body[i : i + 8])
                        name = INFO_FIELDS.get(key.decode("latin-1"))
                        value = _decode(body[i + 8 : i + 8 + length])
                        if name and value:
                            out[name] = value
                        i += 8 + length + (length & 1)
            pos += 8 + size + (size & 1)
    return out
