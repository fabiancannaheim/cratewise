"""Write the per-track analysis files Pioneer players read from the stick (M18):
`PIONEER/USBANLZ/Pxxx/xxxxxxxx/ANLZ0000.DAT` and `.EXT` (big-endian tagged sections,
crate-digger `rekordbox_anlz.ksy`, Deep Symmetry "Analysis Files").

What's written, in the tag order Rekordbox uses:
- DAT: PPTH (path), PVBR (seek index; Rekordbox writes zeros for the files we checked),
  PQTZ (beat grid), PWAV (blue overview, 400 columns), PWV2 (tiny overview, 100),
  PCOB x2 (empty hot cue and memory cue lists).
- EXT: PPTH, PWV3 (blue detail, 150 columns per second), PCOB x2, PCO2 x2 (empty),
  PWV5 (colour detail), PWV4 (colour overview, 1200 columns).

The XDJ-1000MK2 predates the 3-band waveforms (.2EX) and song structure (PSSI), so
those aren't written. Waveform colours are Cratewise's own approximation of
Rekordbox's (low = red, mid = green, high = blue); the beat grid is what matters.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from cratewise.core.lazy import load

DETAIL_PER_S = 150  # PWV3 / PWV5 columns per second (half frames of 1/75 s)


@dataclass(frozen=True)
class Beat:
    time_s: float
    bpm: float
    beat_in_bar: int  # 1..4, 1 = downbeat


# ---------------------------------------------------------------------- tags


def _tag(fourcc: bytes, header: bytes, body: bytes = b"") -> bytes:
    len_header = 12 + len(header)
    return fourcc + struct.pack(">II", len_header, len_header + len(body)) + header + body


def _file(tags: Sequence[bytes]) -> bytes:
    body = b"".join(tags)
    head = struct.pack(">II", 0x1C, 0x1C + len(body)) + bytes.fromhex(
        "00000001000100000001000000000000"
    )
    return b"PMAI" + head + body


def path_tag(stick_path: str) -> bytes:
    text = (stick_path + "\0").encode("utf-16-be")
    return _tag(b"PPTH", struct.pack(">I", len(text)), text)


def vbr_tag(total_samples: int) -> bytes:
    """Rekordbox leaves the seek index empty for the files we checked and stores only the
    track's length in samples (per channel, at the file's own rate) at the end."""
    return _tag(b"PVBR", b"\0" * 4, b"\0" * 1600 + struct.pack(">I", total_samples))


def beat_grid_tag(beats: Sequence[Beat]) -> bytes:
    body = b"".join(
        struct.pack(">HHI", b.beat_in_bar, round(b.bpm * 100), max(0, round(b.time_s * 1000)))
        for b in beats
    )
    return _tag(b"PQTZ", struct.pack(">III", 0, 0x80000, len(beats)), body)


@dataclass(frozen=True)
class Cue:
    """A hot cue (`slot` 0 to 7 for A to H) or a memory point (None); with an end it is a loop."""

    time_ms: int
    slot: int | None = None
    end_ms: int | None = None
    beats: float | None = None  # a loop's length, if it is one of the usual ones
    name: str = ""
    color: tuple[int, int, int, int] = (0, 0, 0, 0)  # number in Rekordbox's palette, r, g, b


NONE = 0xFFFFFFFF
ALWAYS_1000 = 1000


def _loop_length(c: Cue) -> tuple[int, int]:
    """In beats as a fraction, 4/1 or 1/2; 0/0 for anything but a power of two."""
    if c.end_ms is None or not c.beats:
        return 0, 0
    top, bottom = c.beats.as_integer_ratio() if isinstance(c.beats, float) else (c.beats, 1)
    usual = max(top, bottom) <= 512 and min(top, bottom) == 1 and (top * bottom).bit_count() == 1
    return (top, bottom) if usual else (0, 0)


def _old_cue(c: Cue, before: int, after: int) -> bytes:
    body = struct.pack(
        ">BBHII16x", 2 if c.end_ms else 1, 0, ALWAYS_1000, c.time_ms, c.end_ms or NONE
    )
    slot = 0 if c.slot is None else c.slot + 1
    return _tag(b"PCPT", struct.pack(">IIIHH", slot, 0, 0x10000, before, after), body)


def _new_cue(c: Cue) -> bytes:
    name = (c.name + "\0").encode("utf-16-be") if c.name else b""
    slot = 0 if c.slot is None else c.slot + 1
    return _tag(
        b"PCP2", struct.pack(">I", slot),
        struct.pack(">BBHIIBB6x", 2 if c.end_ms else 1, 0, ALWAYS_1000, c.time_ms,
                    c.end_ms or NONE, 0, 1)
        + struct.pack(">HHI", *_loop_length(c), len(name)) + name
        + struct.pack(">4B40x", *c.color),
    )  # fmt: skip


def _old_list(kind: int, cues: Sequence[Cue]) -> bytes:
    """Memory points are chained: each names the one before and after it, the list names the
    first. Hot cues are not, they have their button."""
    chained, last = kind == 0, len(cues) - 1
    entries = [
        _old_cue(
            c,
            n - 1 if chained and n else 0xFFFF,
            n + 1 if chained and n < last else 0xFFFF,
        )
        for n, c in enumerate(cues)
    ]
    head = 0 if chained and cues else NONE
    return _tag(b"PCOB", struct.pack(">IHHI", kind, 0, len(cues), head), b"".join(entries))


def _new_list(kind: int, cues: Sequence[Cue]) -> bytes:
    return _tag(
        b"PCO2", struct.pack(">IHH", kind, len(cues), 0), b"".join(_new_cue(c) for c in cues)
    )


def cue_tags(cues: Sequence[Cue] = ()) -> tuple[list[bytes], list[bytes]]:
    """The cue lists of the .DAT and of the .EXT file, as Rekordbox divides them: the older
    form has A to C and the memory points in .DAT and D to H in .EXT; the newer one, with names
    and colours, has everything in .EXT. Rekordbox lists hot cues from H to A."""
    hot = sorted((c for c in cues if c.slot is not None), key=lambda c: -(c.slot or 0))
    memory = sorted((c for c in cues if c.slot is None), key=lambda c: c.time_ms)
    first = [c for c in hot if (c.slot or 0) < 3]
    dat = [_old_list(1, first), _old_list(0, memory)]
    ext = [_old_list(1, [c for c in hot if c not in first]), _old_list(0, []),
           _new_list(1, hot), _new_list(0, memory)]  # fmt: skip
    return dat, ext


def only_cues(tags: Sequence[bytes]) -> bytes:
    """A file with nothing but cue lists, to read them back."""
    return _file(tags)


def with_cues(files: AnalysisFiles, cues: Sequence[Cue]) -> AnalysisFiles:
    """The same files with other cues; grid and waveforms stay as they are."""
    dat, ext = cue_tags(cues)

    def swap(data: bytes, new: list[bytes]) -> bytes:
        tags = read_tags(data)
        old = [t for k, t in tags if k in ("PCOB", "PCO2")]
        if [t[:8] + t[12:16] for t in old] != [t[:8] + t[12:16] for t in new]:
            raise ValueError("other cue lists than expected")
        left = iter(new)
        return _file([next(left) if k in ("PCOB", "PCO2") else t for k, t in tags])

    return AnalysisFiles(swap(files.dat, dat), swap(files.ext, ext))


def read_cues(dat: bytes, ext: bytes) -> list[Cue]:
    """The cues in both files, A to H and then the memory points. Raises ValueError when the
    older and the newer lists don't say the same: a player uses either."""
    old: list[tuple[int, int, int]] = []
    new: list[Cue] = []
    for data in (dat, ext):
        for kind, tag in read_tags(data):
            if kind not in ("PCOB", "PCO2"):
                continue
            (listed, count) = struct.unpack_from(">I2xH" if kind == "PCOB" else ">IH", tag, 12)
            o, n = 24 if kind == "PCOB" else 20, 0
            while o < len(tag):
                name, _h, length, slot = struct.unpack_from(">4sIII", tag, o)
                if name != (b"PCPT" if kind == "PCOB" else b"PCP2") or length < 44:
                    raise ValueError("a broken cue")
                if (slot > 0) != (listed == 1) or slot > 8 or o + length > len(tag):
                    raise ValueError("a cue in the wrong list")
                at = o + (28 if kind == "PCOB" else 16)
                type_, _z, _k, ms, end = struct.unpack_from(">BBHII", tag, at)
                if (type_ == 2) != (end != NONE) or type_ not in (1, 2) or end <= ms:
                    raise ValueError("a broken loop")
                if kind == "PCOB":
                    old.append((slot, ms, end))
                else:
                    top, bottom, size = struct.unpack_from(">HHI", tag, o + 36)
                    text = tag[o + 44 : o + 44 + size].decode("utf-16-be")
                    color = struct.unpack_from(">4B", tag, o + 44 + size)
                    new.append(Cue(ms, slot - 1 if slot else None, None if end == NONE else end,
                                   top / bottom if bottom else None, text[:-1], color))  # fmt: skip
                o += length
                n += 1
            if n != count:
                raise ValueError("a wrong number of cues")
    key = [((c.slot + 1) if c.slot is not None else 0, c.time_ms, c.end_ms or NONE) for c in new]
    if sorted(old) != sorted(key) or len({c.slot for c in new if c.slot is not None}) != sum(
        c.slot is not None for c in new
    ):
        raise ValueError("the two lists of cues differ")
    return sorted(new, key=lambda c: (c.slot is None, c.slot or 0, c.time_ms))


# ---------------------------------------------------------------------- waveforms


Floats = NDArray[np.float64]


@dataclass
class Bands:
    """Per-column levels, each 0..1 relative to the loudest column of the track."""

    peak: Floats
    low: Floats
    mid: Floats
    high: Floats


BLOCK = 1 << 20  # samples worked on at once: a long song would need gigabytes otherwise


def _level(x: NDArray[np.float32], n: int, rms: bool) -> Floats:
    """The signal in n equal columns (the end padded with silence), the loudest one = 1."""
    size = max(1, -(-len(x) // n))
    v = np.zeros(n)
    rows = max(1, BLOCK // size)
    for a in range(0, n, rows):
        b = min(n, a + rows)
        part = x[a * size : b * size]
        if len(part) == 0:
            break
        if len(part) < (b - a) * size:
            part = np.concatenate([part, np.zeros((b - a) * size - len(part), np.float32)])
        c = part.reshape(b - a, size)
        v[a:b] = np.sqrt((c.astype(np.float64) ** 2).mean(1)) if rms else np.abs(c).max(1)
    top = float(v.max())
    return v / top if top > 0 else np.zeros(n)


def bands(samples: NDArray[np.float32], rate: int, *columns: int) -> list[Bands]:
    """The levels, once for every number of columns."""
    if min(columns) <= 0:
        raise ValueError("no columns")
    load("scipy.signal")
    from scipy.signal import butter, sosfilt  # over a second to load: not when the app starts

    x = np.asarray(samples, dtype=np.float32)
    low, mid, high = (np.zeros(len(x), np.float32) for _ in range(3))
    low_sos = butter(2, 200, "lowpass", fs=rate, output="sos")
    high_sos = butter(2, 2500, "highpass", fs=rate, output="sos")
    low_z, high_z = np.zeros((len(low_sos), 2)), np.zeros((len(high_sos), 2))
    for a in range(0, len(x), BLOCK):
        part = x[a : a + BLOCK]
        lo, low_z = sosfilt(low_sos, part, zi=low_z)
        hi, high_z = sosfilt(high_sos, part, zi=high_z)
        low[a : a + BLOCK], high[a : a + BLOCK] = lo, hi
        mid[a : a + BLOCK] = part - lo - hi
    return [
        Bands(_level(x, n, False), *(_level(band, n, True) for band in (low, mid, high)))
        for n in columns
    ]


def _q(v: Floats, top: int) -> NDArray[np.int64]:
    return np.clip(np.rint(v * top), 0, top).astype(np.int64)


def _whiteness(b: Bands) -> NDArray[np.int64]:
    """0..7: brighter where the highs dominate (Rekordbox's lighter blue)."""
    total = b.low + b.mid + b.high
    share = np.divide(b.high, total, out=np.zeros_like(total), where=total > 0)
    return _q(np.clip(share * 2.0, 0, 1), 7)


def blue_bytes(b: Bands, max_height: int) -> bytes:
    data = _q(b.peak, max_height) | (_whiteness(b) << 5)
    return bytes(data.astype(np.uint8))


def preview_tag(b: Bands) -> bytes:
    data = blue_bytes(b, 25)
    return _tag(b"PWAV", struct.pack(">II", len(data), 0x10000), data)


def tiny_tag(b: Bands) -> bytes:
    data = bytes(_q(b.peak, 15).astype(np.uint8))
    return _tag(b"PWV2", struct.pack(">II", len(data), 0x10000), data)


def detail_tag(b: Bands) -> bytes:
    data = blue_bytes(b, 31)
    return _tag(b"PWV3", struct.pack(">III", 1, len(data), 0x960000), data)


def color_detail_tag(b: Bands) -> bytes:
    top = np.maximum(np.maximum(b.low, b.mid), b.high)
    safe = np.where(top > 0, top, 1)
    r, g, bl = _q(b.low / safe, 7), _q(b.mid / safe, 7), _q(b.high / safe, 7)
    v = (r << 13) | (g << 10) | (bl << 7) | (_q(b.peak, 31) << 2)
    data = v.astype(">u2").tobytes()
    return _tag(b"PWV5", struct.pack(">III", 2, len(v), 0x960305), data)


def color_preview_tag(b: Bands) -> bytes:
    """1200 columns x 6 bytes. Players draw bytes 3, 4, 5 (low, mid, high; byte 5 also
    sets the front height); bytes 0..2 are filled with peak, brightness and level in
    the ranges Rekordbox uses."""
    n = len(b.peak)
    cols = np.zeros((n, 6), dtype=np.int64)
    cols[:, 0] = _q(b.peak, 120)
    cols[:, 1] = 255 - _q(b.peak, 120)
    cols[:, 2] = _q((b.low + b.mid + b.high) / 3, 120)
    cols[:, 3] = _q(b.low, 110)
    cols[:, 4] = _q(b.mid, 72)
    cols[:, 5] = _q(b.high, 40)
    data = bytes(cols.astype(np.uint8).ravel())
    return _tag(b"PWV4", struct.pack(">III", 6, n, 0), data)


# ---------------------------------------------------------------------- the files


@dataclass(frozen=True)
class AnalysisFiles:
    dat: bytes
    ext: bytes


def build(
    stick_path: str,
    samples: NDArray[np.float32],
    rate: int,
    beats: Sequence[Beat],
    total_samples: int,
    cues: Sequence[Cue] = (),
) -> AnalysisFiles:
    """Both files for one track. `stick_path` is the audio file's path on the stick
    ("/Contents/…"); `samples` the whole track, mono; `total_samples` its length at the
    file's own sample rate."""
    seconds = len(samples) / rate if rate else 0.0
    detail_n = max(1, round(seconds * DETAIL_PER_S))
    path = path_tag(stick_path)
    cues_dat, cues_ext = cue_tags(cues)
    overview, tiny, detail, color = bands(samples, rate, 400, 100, detail_n, 1200)
    dat = _file(
        [path, vbr_tag(total_samples), beat_grid_tag(beats), preview_tag(overview),
         tiny_tag(tiny), *cues_dat]
    )  # fmt: skip
    ext = _file(
        [path, detail_tag(detail), *cues_ext, color_detail_tag(detail),
         color_preview_tag(color)]
    )  # fmt: skip
    return AnalysisFiles(dat, ext)


# ---------------------------------------------------------------------- reading


def read_tags(data: bytes) -> list[tuple[str, bytes]]:
    """(fourcc, whole tag) in file order. For tests and for checking a stick."""
    if data[:4] != b"PMAI":
        raise ValueError("not an analysis file")
    len_header, len_file = struct.unpack_from(">II", data, 4)
    if len_file != len(data):
        raise ValueError("length mismatch")
    out: list[tuple[str, bytes]] = []
    o = len_header
    while o < len(data):
        fourcc, _h, length = struct.unpack_from(">4sII", data, o)
        if length < 12:
            raise ValueError("broken tag")
        out.append((fourcc.decode("ascii"), data[o : o + length]))
        o += length
    return out


def read_beats(tag: bytes) -> list[Beat]:
    n = struct.unpack_from(">I", tag, 20)[0]
    beats = []
    for i in range(n):
        bar, tempo, ms = struct.unpack_from(">HHI", tag, 24 + 8 * i)
        beats.append(Beat(ms / 1000, tempo / 100, bar))
    return beats
