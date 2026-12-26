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
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.signal import butter, sosfilt

DETAIL_PER_S = 150  # PWV3 / PWV5 columns per second (half frames of 1/75 s)


@dataclass(frozen=True)
class Beat:
    time_s: float
    bpm: float
    beat_in_bar: int  # 1..4, 1 = downbeat


def analyze_path(stick_path: str) -> str:
    """Where a track's analysis lives on the stick. Rekordbox derives the folder from a
    hash of the path; any unique folder works because the track row stores it."""
    h = zlib.crc32(stick_path.encode("utf-8"))
    return f"/PIONEER/USBANLZ/P{h >> 20 & 0xFFF:03X}/{h & 0xFFFFF:08X}/ANLZ0000.DAT"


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


def cue_tags() -> list[bytes]:
    """Empty hot cue and memory cue lists, in both the old and the nxs2 form."""
    old = [_tag(b"PCOB", struct.pack(">IHHI", kind, 0, 0, 0xFFFFFFFF)) for kind in (1, 0)]
    new = [_tag(b"PCO2", struct.pack(">IHH", kind, 0, 0)) for kind in (1, 0)]
    return old + new


# ---------------------------------------------------------------------- waveforms


Floats = NDArray[np.float64]


@dataclass
class Bands:
    """Per-column levels, each 0..1 relative to the loudest column of the track."""

    peak: Floats
    low: Floats
    mid: Floats
    high: Floats


def _columns(x: NDArray[np.float32], n: int) -> NDArray[np.float32]:
    """Split the signal into n equal columns (padding with silence)."""
    size = max(1, -(-len(x) // n))
    out = np.zeros(n * size, dtype=np.float32)
    out[: len(x)] = x[: n * size]
    return out.reshape(n, size)


def bands(samples: NDArray[np.float32], rate: int, n: int) -> Bands:
    if n <= 0:
        raise ValueError("no columns")
    x = np.asarray(samples, dtype=np.float32)
    low_f = sosfilt(butter(2, 200, "lowpass", fs=rate, output="sos"), x)
    high_f = sosfilt(butter(2, 2500, "highpass", fs=rate, output="sos"), x)
    mid_f = x - low_f - high_f

    def level(sig: NDArray[np.floating[Any]], rms: bool) -> Floats:
        c = _columns(np.asarray(sig, dtype=np.float32), n)
        v = np.sqrt((c.astype(np.float64) ** 2).mean(1)) if rms else np.abs(c).max(1)
        top = float(v.max()) if len(v) else 0.0
        return v / top if top > 0 else np.zeros(n)

    return Bands(level(x, False), level(low_f, True), level(mid_f, True), level(high_f, True))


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
) -> AnalysisFiles:
    """Both files for one track. `stick_path` is the audio file's path on the stick
    ("/Contents/…"); `samples` the whole track, mono; `total_samples` its length at the
    file's own sample rate."""
    seconds = len(samples) / rate if rate else 0.0
    detail_n = max(1, round(seconds * DETAIL_PER_S))
    path = path_tag(stick_path)
    overview = bands(samples, rate, 400)
    dat = _file(
        [path, vbr_tag(total_samples), beat_grid_tag(beats), preview_tag(overview),
         tiny_tag(bands(samples, rate, 100)), *cue_tags()[:2]]
    )  # fmt: skip
    detail = bands(samples, rate, detail_n)
    ext = _file(
        [path, detail_tag(detail), *cue_tags(), color_detail_tag(detail),
         color_preview_tag(bands(samples, rate, 1200))]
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
