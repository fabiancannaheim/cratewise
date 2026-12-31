"""M18 hardware spike: write a few tracks and one playlist to a USB stick for the
XDJ-1000MK2, using Cratewise's own export.pdb, analysis files and beat grid.

The audio files are only read (copied to the stick unchanged). The stick must be empty
or one Cratewise wrote to before; a stick Rekordbox exported to is refused.

Usage (PowerShell):
    uv run scripts/usb_spike.py --out E:\\ "C:\\path\\track1.mp3" "C:\\path\\track2.wav" ...
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import mutagen
import numpy as np

from cratewise.analyzers.tags import parse_bpm, parse_year, read_raw_tags
from cratewise.analyzers.tempo_key import (
    ONSET_FFT,
    ONSET_HOP,
    RATE,
    estimate_bpm,
    magnitude,
    onset_envelope,
    spectral_flux,
)
from cratewise.core import keys
from cratewise.core.audio import decode, excerpt, resample
from cratewise.core.usb import grid
from cratewise.core.usb.export import Analysis, ExportError, ExportTrack, export


def rekordbox_key(text: str | None) -> str:
    code = keys.parse_key(text)
    if not code:
        return ""
    pitch, minor = keys.from_camelot(code)
    name = keys.key_name(pitch, minor).split()[0]
    return name + ("m" if minor else "")


def measure_bpm(samples: np.ndarray, rate: int) -> float:
    x = resample(np.ascontiguousarray(excerpt(samples, rate, 90)), rate, RATE)
    env = onset_envelope(spectral_flux(magnitude(x, ONSET_FFT, ONSET_HOP)), RATE / ONSET_HOP)
    return estimate_bpm(env, RATE / ONSET_HOP)[0]


def prepare(path: Path) -> ExportTrack:
    f = mutagen.File(path)
    if f is None:
        raise SystemExit(f"Not an audio file: {path}")
    raw = read_raw_tags(f, path)
    info = f.info
    audio = decode(path)
    bpm = parse_bpm(raw.bpm) or measure_bpm(audio.samples, audio.sample_rate)
    g = grid.find(audio.samples, audio.sample_rate, bpm)
    offset = grid.mp3_offset_s(path)
    g = grid.shifted(g, offset) if g else None
    late = np.concatenate([np.zeros(round(offset * audio.sample_rate), np.float32), audio.samples])
    length = float(getattr(info, "length", 0.0) or audio.seconds)
    rate = int(getattr(info, "sample_rate", 0) or 44100)
    t = ExportTrack(
        source=path,
        title=raw.title or path.stem,
        artist=raw.artist or "",
        album=raw.album or "",
        genre=raw.genre or "",
        label=raw.label or "",
        key=rekordbox_key(raw.key),
        year=parse_year(raw.date) or 0,
        bpm=g.bpm if g else bpm,
        duration_s=length,
        bitrate=int(getattr(info, "bitrate", 0) or 0) // 1000,
        sample_rate=rate,
        sample_depth=int(getattr(info, "bits_per_sample", 0) or 16),
        total_samples=round(length * rate),
        analyse=lambda: Analysis(
            late, audio.sample_rate, g.beats(length) if g else (), g.bpm if g else bpm, "own"
        ),
    )
    grid_text = (
        f"grid {g.bpm} BPM, first beat {g.first_beat_s:.3f} s (beat {g.first_number}), "
        f"confidence {g.confidence:.2f}" if g else "no grid"
    )  # fmt: skip
    print(f"  {path.name}: {grid_text}")
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", required=True, type=Path, help="the stick's root, e.g. E:\\")
    ap.add_argument("--playlist", default="Cratewise test")
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args()
    print("Analysing (read-only):")
    tracks = [prepare(p) for p in args.files]
    try:
        report = export(args.out, tracks, [(args.playlist, list(range(len(tracks))))])
    except ExportError as e:
        print(e, file=sys.stderr)
        return 1
    print(
        f"Wrote {report.tracks} tracks ({report.copied} copied) and playlist "
        f"'{args.playlist}' to {args.out}"
    )
    for what, items in (("without grid", report.without_grid),
                        ("not playable on the XDJ-1000MK2", report.unplayable),
                        ("over 4 GB", report.too_big)):  # fmt: skip
        if items:
            print(f"  {what}: {', '.join(items)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
