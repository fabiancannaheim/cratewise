"""Generate synthetic audio fixtures into tests/fixtures/gen/ (git-ignored).

Never touches any real music. Requires ffmpeg: the bundled one from
`uv run scripts/fetch_binaries.py`, or one on PATH.

The files and what tests should expect from them are listed in
tests/fixtures/gen/manifest.json. See docs/ANALYSIS.md -> Testing.

Usage:
    uv run scripts/make_fixtures.py           # generate if missing or outdated
    uv run scripts/make_fixtures.py --force   # wipe and regenerate
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

GENERATOR_VERSION = 2
SR = 44100
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "gen"
MANIFEST = "manifest.json"

Signal = npt.NDArray[np.float64]

# Note frequencies (Hz) in octave 3/4.
NOTES = {
    "C": 261.63,
    "C#": 277.18,
    "D": 293.66,
    "E": 329.63,
    "F#": 185.00,
    "G": 196.00,
    "A": 220.00,
}
KEYS = {  # key name -> (Camelot, chord notes)
    "A minor": ("8A", ["A", "C", "E"]),
    "C major": ("8B", ["C", "E", "G"]),
    "F# minor": ("11A", ["F#", "A", "C#"]),
}
BPMS = [120, 124, 128, 174]


# ---------------------------------------------------------------- helpers


def long_path(p: Path) -> Path:
    """Return a path usable beyond 260 characters on Windows (\\\\?\\ prefix)."""
    if os.name == "nt":
        s = str(p.resolve())
        if not s.startswith("\\\\?\\"):
            return Path("\\\\?\\" + s)
    return p


def find_ffmpeg() -> str:
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    bundled = REPO_ROOT / "src" / "cratewise" / "bin" / exe
    if bundled.is_file():
        return str(bundled)
    found = shutil.which("ffmpeg")
    if found:
        return found
    sys.exit("ffmpeg not found. Run `uv run scripts/fetch_binaries.py` first.")


def ffmpeg(ff: str, *args: str | Path) -> None:
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", *map(str, args)]
    # sys.platform (not os.name) so mypy knows the constant only exists on Windows.
    if sys.platform == "win32":
        subprocess.run(cmd, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        subprocess.run(cmd, check=True)


def write_wav(path: Path, signal: Signal) -> None:
    """Write mono (N,) or stereo (N, 2) float signal in [-1, 1] as 16-bit PCM."""
    if signal.ndim == 1:
        signal = signal[:, None]
    peak = float(np.max(np.abs(signal))) or 1.0
    pcm = (signal / peak * 0.89 * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def tag_args(tags: dict[str, str]) -> list[str]:
    out: list[str] = []
    for k, v in tags.items():
        out += ["-metadata", f"{k}={v}"]
    return out


# ---------------------------------------------------------------- synthesis


def kick_pattern(bpm: float, seconds: float, rng: np.random.Generator) -> Signal:
    n = int(seconds * SR)
    out = np.zeros(n)
    beat = 60.0 / bpm
    # Kick: pitch sweep 150 -> 50 Hz with fast decay.
    kt = np.arange(int(0.25 * SR)) / SR
    freq = 50 + 100 * np.exp(-kt * 30)
    kick = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-kt * 14)
    # Hi-hat: short high-passed noise burst on the off-beat.
    ht = np.arange(int(0.05 * SR)) / SR
    hat = np.diff(rng.standard_normal(len(ht) + 1)) * np.exp(-ht * 80) * 0.25
    t = 0.0
    while t < seconds:
        i = int(t * SR)
        seg = kick[: max(0, min(len(kick), n - i))]
        out[i : i + len(seg)] += seg
        j = int((t + beat / 2) * SR)
        if j < n:
            hseg = hat[: min(len(hat), n - j)]
            out[j : j + len(hseg)] += hseg
        t += beat
    return out


def pad(key: str, seconds: float) -> Signal:
    t = np.arange(int(seconds * SR)) / SR
    _camelot, notes = KEYS[key]
    out = np.zeros_like(t)
    for name in notes:
        f = NOTES[name]
        for harmonic, amp in ((1, 1.0), (2, 0.4), (3, 0.2)):
            out += amp * np.sin(2 * np.pi * f * harmonic * t)
    root = NOTES[notes[0]]
    out += 0.8 * np.sin(2 * np.pi * (root / 2) * t)  # bass root an octave down
    fade: Signal = np.minimum(1.0, np.minimum(t, t[-1] - t) / 0.5)
    result: Signal = out * fade
    return result


def broadband_source(rng: np.random.Generator, seconds: float) -> Signal:
    """Stereo 'full-spectrum' music stand-in with content up to ~22 kHz."""
    music = kick_pattern(126, seconds, rng) + 0.3 * pad("A minor", seconds)
    left = music + 0.03 * rng.standard_normal(len(music))
    right = music + 0.03 * rng.standard_normal(len(music))
    return np.stack([left, right], axis=1)


# ---------------------------------------------------------------- generation


def generate(out: Path, ff: str) -> list[dict[str, Any]]:
    rng = np.random.default_rng(42)
    tmp = out / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []

    def add(path: Path, **expect: Any) -> None:
        entries.append({"path": path.relative_to(out).as_posix(), **expect})

    # 1. Tempo: kick + hi-hat loops at known BPM, 2 minutes each.
    d = out / "tempo"
    d.mkdir()
    for bpm in BPMS:
        wav = tmp / f"kick_{bpm}.wav"
        write_wav(wav, kick_pattern(bpm, 120, rng))
        dst = d / f"kick_{bpm}bpm.flac"
        tags = {"artist": "Cratewise Fixture", "title": f"Kick {bpm}"}
        ffmpeg(ff, "-i", wav, *tag_args(tags), dst)
        add(dst, kind="tempo", bpm=bpm, format="flac", lossless=True, quality="ok")

    # 2. Key: sustained chords in known keys, 30 seconds each.
    d = out / "key"
    d.mkdir()
    for key, (camelot, _notes) in KEYS.items():
        wav = tmp / f"pad_{camelot}.wav"
        write_wav(wav, pad(key, 30))
        dst = d / f"pad_{key.replace(' ', '_').replace('#', 'sharp')}.flac"
        ffmpeg(ff, "-i", wav, *tag_args({"title": f"Pad {key}"}), dst)
        add(dst, kind="key", key=key, camelot=camelot, format="flac", lossless=True)

    # 3. Formats & quality: one source in many formats, plus fake lossless.
    d = out / "formats"
    d.mkdir()
    src = tmp / "source.wav"
    write_wav(src, broadband_source(rng, 30))
    tags = {
        "artist": "Fixture Artist",
        "title": "Same Song (Extended Mix)",
        "album": "Fixture EP",
        "genre": "Techno",
        "date": "2020",
    }
    variants: list[tuple[str, list[str], dict[str, Any]]] = [
        ("same_song.wav", ["-c:a", "pcm_s16le"], {"lossless": True, "quality": "ok"}),
        ("same_song.aiff", ["-c:a", "pcm_s16be"], {"lossless": True, "quality": "ok"}),
        ("same_song.flac", ["-c:a", "flac"], {"lossless": True, "quality": "ok"}),
        (
            "same_song_320.mp3",
            ["-c:a", "libmp3lame", "-b:a", "320k"],
            {"lossless": False, "bitrate_kbps": 320, "quality": "ok"},
        ),
        (
            "same_song.m4a",
            ["-c:a", "aac", "-b:a", "256k"],
            {"lossless": False, "bitrate_kbps": 256, "quality": "ok"},
        ),
        (
            "same_song_128.mp3",
            ["-c:a", "libmp3lame", "-b:a", "128k"],
            {"lossless": False, "bitrate_kbps": 128, "quality": "low_bitrate"},
        ),
    ]
    for name, codec, expect in variants:
        dst = d / name
        ffmpeg(ff, "-i", src, *codec, *tag_args(tags), dst)
        add(dst, kind="format", group="same_song", format=dst.suffix[1:], **expect)

    fake = d / "same_song_fake_lossless.wav"
    ffmpeg(ff, "-i", d / "same_song_128.mp3", "-c:a", "pcm_s16le", fake)
    add(
        fake, kind="format", group="same_song", format="wav", lossless=True, quality="fake_lossless"
    )

    # 4. Duplicates & broken files.
    d = out / "dupes"
    d.mkdir()
    retagged = d / "same_song_retagged.mp3"
    other_tags = {**tags, "artist": "fixture artist", "title": "Same Song", "genre": "House"}
    ffmpeg(
        ff,
        "-i",
        out / "formats" / "same_song_320.mp3",
        "-c",
        "copy",
        "-map_metadata",
        "-1",
        *tag_args(other_tags),
        retagged,
    )
    add(retagged, kind="duplicate", group="same_song", format="mp3")

    renamed = d / "01 - fixture artist - same song (extended).mp3"
    shutil.copy2(out / "formats" / "same_song_320.mp3", renamed)
    add(
        renamed,
        kind="duplicate",
        group="same_song",
        format="mp3",
        identical_to="formats/same_song_320.mp3",
    )

    d = out / "broken"
    d.mkdir()
    full = (out / "formats" / "same_song.flac").read_bytes()
    truncated = d / "truncated.flac"
    truncated.write_bytes(full[: len(full) * 2 // 5])
    add(truncated, kind="broken", problem="truncated")

    corrupt = d / "corrupt.mp3"
    corrupt.write_bytes(rng.integers(0, 256, 200_000, dtype=np.uint8).tobytes())
    add(corrupt, kind="broken", problem="unreadable")

    empty = d / "empty.flac"
    empty.write_bytes(b"")
    add(empty, kind="broken", problem="empty")

    # 5. Unicode file names and a very deep path.
    d = out / "unicode"
    d.mkdir()
    short_mp3 = tmp / "short.mp3"
    ffmpeg(ff, "-i", src, "-t", "10", "-c:a", "libmp3lame", "-b:a", "192k", short_mp3)
    for name, title in [
        ("Björk – Jóga (Ø Remix).mp3", "Jóga (Ø Remix)"),  # noqa: RUF001
        ("坂本龍一 - 戦場のメリークリスマス.mp3", "戦場のメリークリスマス"),
        ("🔥 Fire Track 🎧.mp3", "🔥 Fire Track 🎧"),
        ("Café del Mar – Señorita.mp3", "Señorita"),  # noqa: RUF001
    ]:
        dst = d / name
        ffmpeg(ff, "-i", short_mp3, "-c", "copy", *tag_args({"title": title}), dst)
        add(dst, kind="unicode", title=title, format="mp3")

    deep = out / "deep"
    for i in range(5):
        deep = deep / f"level_{i}_{'x' * 52}"
    deep_file = deep / ("_".join(["very_long_file_name"] * 4) + ".mp3")
    long_path(deep).mkdir(parents=True)
    shutil.copyfile(short_mp3, long_path(deep_file))
    add(deep_file, kind="long_path", format="mp3", path_length=len(str(deep_file)))

    shutil.rmtree(tmp)
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--force", action="store_true", help="wipe and regenerate")
    args = parser.parse_args(argv)
    out: Path = args.out.resolve()

    manifest_path = out / MANIFEST
    if manifest_path.is_file() and not args.force:
        current = json.loads(manifest_path.read_text(encoding="utf-8"))
        if current.get("generator_version") == GENERATOR_VERSION:
            print(f"Fixtures are up to date in {out}")
            return 0

    if out.exists():
        shutil.rmtree(long_path(out))
    out.mkdir(parents=True)

    ff = find_ffmpeg()
    print(f"Generating fixtures in {out} (ffmpeg: {ff}) ...", flush=True)
    entries = generate(out, ff)
    manifest = {"generator_version": GENERATOR_VERSION, "sample_rate": SR, "files": entries}
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Done: {len(entries)} files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
