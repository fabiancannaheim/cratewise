"""Turn a stored raw Chromaprint fingerprint into the compressed string AcoustID wants.

The compressed form is a lossless re-encoding of the raw values (Chromaprint's
fingerprint_compressor.cpp), so no audio has to be decoded again (PLAN_ENRICH.md 4):

- header: 1 byte algorithm (fpcalc's default is 1), 3 bytes value count (big-endian);
- every value is XOR-ed with the one before; for each, the gaps between its set bits
  are written as 3-bit numbers followed by a 0. Gaps of 7 or more are written as 7, and
  the rest (gap - 7) goes into a second list of 5-bit numbers;
- both lists are packed LSB-first, one after the other; then URL-safe base64 without
  padding.
"""

from __future__ import annotations

import base64
from collections.abc import Iterable, Sequence

ALGORITHM = 1  # CHROMAPRINT_ALGORITHM_TEST2, fpcalc's default
_MAX_NORMAL = 7


def _pack(values: Sequence[int], bits: int) -> bytes:
    acc = 0
    for i, v in enumerate(values):
        acc |= (v & ((1 << bits) - 1)) << (i * bits)
    size = (len(values) * bits + 7) // 8
    return acc.to_bytes(size, "little") if size else b""


def _gaps(x: int) -> list[int]:
    out: list[int] = []
    bit, last = 1, 0
    while x:
        if x & 1:
            out.append(bit - last)
            last = bit
        x >>= 1
        bit += 1
    out.append(0)
    return out


def compress(values: Iterable[int], algorithm: int = ALGORITHM) -> str:
    raw = [int(v) & 0xFFFFFFFF for v in values]
    normal: list[int] = []
    prev = 0
    for i, v in enumerate(raw):
        normal.extend(_gaps(v if i == 0 else v ^ prev))
        prev = v
    exceptional = [g - _MAX_NORMAL for g in normal if g >= _MAX_NORMAL]
    n = len(raw)
    header = bytes([algorithm & 0xFF, (n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF])
    data = header + _pack([min(g, _MAX_NORMAL) for g in normal], 3) + _pack(exceptional, 5)
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decompress(text: str) -> tuple[int, list[int]]:
    """(algorithm, raw values): the inverse of `compress` (used by tests)."""
    data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    algorithm, n = data[0], int.from_bytes(data[1:4], "big")
    body = int.from_bytes(data[4:], "little")
    normal: list[int] = []
    pos, zeros = 0, 0
    while zeros < n:
        g = (body >> pos) & 7
        pos += 3
        normal.append(g)
        if g == 0:
            zeros += 1
    pos = ((pos + 7) // 8) * 8
    full: list[int] = []
    for g in normal:
        if g == _MAX_NORMAL:
            g += (body >> pos) & 31
            pos += 5
        full.append(g)
    values: list[int] = []
    x, last, prev = 0, 0, 0
    for g in full:
        if g == 0:
            v = x if not values else x ^ prev
            values.append(v)
            prev = v
            x, last = 0, 0
        else:
            last += g
            x |= 1 << (last - 1)
    return algorithm, values
