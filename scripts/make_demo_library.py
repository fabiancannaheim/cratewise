"""Make a small, invented music library for screenshots, browser tests and trying things out.

Everything is generated here: the sounds, the covers, the artists. No real music is read.
The result is cached, so only the first run is slow.

    uv run scripts/make_demo_library.py            # music only (cached)
    uv run scripts/make_demo_library.py --reset    # + a scanned and analyzed app, ready to run

Layout of the output folder (default `.demo/`, git-ignored):
    music/      the generated files, never changed afterwards
    template/   Cratewise's own data after scanning and analyzing run/music
    run/        what the app works on, made fresh by every --reset:
                  music/       a copy of the music
                  home/        Cratewise's data for it (tests that change things)
                  home-view/   the same again, for looking only (screenshots, axe)
                  first/, home-first/   a few files and no data yet: the first run

Start the app on it (PowerShell):
    $env:CRATEWISE_HOME = "$PWD\\.demo\\run\\home"
    $env:PYTHON_KEYRING_BACKEND = "keyring.backends.null.Keyring"
    uv run cratewise serve --port 8799
The second line keeps the demo away from the keys in this computer's password store.
"""

from __future__ import annotations

import argparse
import colorsys
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from make_fixtures import SR, ffmpeg, find_ffmpeg, long_path, tag_args, write_wav
from PIL import Image, ImageDraw, ImageFilter

VERSION = 1
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / ".demo"
MARKER = "cratewise-demo.json"  # only a folder with this file is ever wiped
SECONDS = 48.0

Signal = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Song:
    artist: str
    title: str
    mix: str
    bpm: float
    root: int  # MIDI note of the bass, 33 = A1
    minor: bool
    genre: str
    year: int
    label: str
    album: str
    ext: str = "mp3"
    kbps: int = 320
    seed: int = 0

    @property
    def full_title(self) -> str:
        return f"{self.title} ({self.mix})" if self.mix else self.title


# (genre tag, tempo from, tempo to, folder)
STYLES = [
    ("Deep House", 118, 123, "House"),
    ("Tech House", 124, 128, "House"),
    ("Melodic House & Techno", 120, 125, "Beatport"),
    ("Organic House / Downtempo", 104, 118, "Beatport"),
    ("Afro House", 118, 123, "Beatport"),
    ("Techno", 128, 138, "Techno"),
    ("Indie Dance", 110, 122, "House"),
    ("Slow House", 92, 108, "Slow"),
    ("Drum & Bass", 172, 176, "Misc"),
    ("Electronica", 98, 126, "Misc"),
]
ARTISTS = [
    "Mira Volant", "Kaltwasser", "Ondine & Pike", "Tobar Lune", "Neon Heron", "Sable Orchard",
    "Jorin Fex", "Palmera Nord", "Velvet Turbine", "Askja Rue", "Low Tide Union", "Oru Benko",
    "Feldspat", "Lumen Drift", "Casa Marlo", "The Quiet Engine",
]  # fmt: skip
FIRST = ["Paper", "Golden", "Hollow", "Silent", "Copper", "Distant", "Slow", "Glass", "Northern",
         "Velvet", "Salt", "Second"]  # fmt: skip
SECOND = ["Lanterns", "Harbour", "Signal", "Dunes", "Mirror", "Orbit", "Garden", "Rain",
          "Letters", "Avenue", "Bloom"]  # fmt: skip
MIXES = ["Original Mix", "Extended Mix", "", "Extended Mix", "Oru Benko Remix", "Dub"]
LABELS = ["Nachtgleis", "Low Orbit Recordings", "Palmengarten", "Fourth Floor Audio", "Kiesel"]
FORMATS = [("mp3", 320), ("wav", 0), ("mp3", 320), ("flac", 0), ("mp3", 256), ("aiff", 0),
           ("mp3", 320), ("m4a", 256), ("mp3", 192)]  # fmt: skip


def songs() -> list[Song]:
    rng = np.random.default_rng(2026)
    out: list[Song] = []
    for i in range(80):
        genre, lo, hi, _folder = STYLES[i % len(STYLES)]
        ext, kbps = FORMATS[i % len(FORMATS)]
        first = FIRST[i % len(FIRST)]
        second = SECOND[(i * 5 + i // len(FIRST)) % len(SECOND)]
        out.append(
            Song(
                artist=ARTISTS[(i * 7) % len(ARTISTS)],
                title=f"{first} {second}",
                mix=MIXES[i % len(MIXES)],
                bpm=float(rng.integers(lo, hi + 1)),
                root=int(33 + (i * 5) % 12),
                minor=i % 3 != 0,
                genre=genre,
                year=int(rng.integers(2004, 2027)),
                label=LABELS[i % len(LABELS)],
                album=f"{first} {second} EP",
                ext=ext,
                kbps=kbps,
                seed=i,
            )
        )
    special = [
        ("Björk Ólafsdóttir-Lindqvist", "Þoka yfir höfninni", "Sólarupprás Mix"),
        ("山田ハルカ", "夜明けの電車", "Extended Mix"),
        ("Żółta Łódź", "Świt nad Wisłą", ""),
        ("DJ Früchtebrot 🍐", "Süße Träume 🌙", "Original Mix"),
        (
            "The Extraordinarily Long-Winded Orchestra of Upper Lower Saxony feat. Mira Volant",
            "A Title That Simply Keeps Going Because Nobody Told the Producer to Stop",
            "Kaltwasser's Never Ending Afterhours Reinterpretation",
        ),
    ]
    for k, (artist, title, mix) in enumerate(special):
        out.append(
            Song(artist, title, mix, 116.0 + 2 * k, 34 + k, True, "Deep House", 2019 + k,
                 "Kiesel", title[:40], seed=100 + k)
        )  # fmt: skip
    return out


# ---------------------------------------------------------------- sound and cover


def _env(n: int, decay: float) -> Signal:
    out: Signal = np.exp(-np.arange(n) / SR * decay)
    return out


def _put(out: Signal, at: float, sound: Signal) -> None:
    i = int(at * SR)
    if i < len(out):
        part = sound[: len(out) - i]
        out[i : i + len(part)] += part


def _hz(note: float) -> float:
    return float(440.0 * 2 ** ((note - 69) / 12))


def render(song: Song) -> Signal:
    """A little arrangement (intro, groove, break, groove), so waveforms look like music."""
    rng = np.random.default_rng(1000 + song.seed)
    n = int(SECONDS * SR)
    beat = 60.0 / song.bpm
    beats = int(SECONDS / beat)
    drums, bass = np.zeros(n), np.zeros(n)

    kt = np.arange(int(0.24 * SR)) / SR
    kick = np.sin(2 * np.pi * np.cumsum(48 + 110 * np.exp(-kt * 32)) / SR) * np.exp(-kt * 13)
    hat = np.diff(rng.standard_normal(int(0.05 * SR) + 1)) * _env(int(0.05 * SR), 85) * 0.22
    clap = np.diff(rng.standard_normal(int(0.14 * SR) + 1)) * _env(int(0.14 * SR), 30) * 0.3
    nb = int(beat * 0.45 * SR)
    tb = np.arange(nb) / SR
    pattern = rng.choice([0, 0, 7, 12, 10 if song.minor else 9], size=8)
    notes = []
    for step in pattern:
        wave_ = 2 * np.pi * _hz(song.root + step) * tb
        notes.append((np.sin(wave_) + 0.4 * np.sin(2 * wave_)) * _env(nb, 7) * 0.5)

    for b in range(beats):
        pos = b / beats
        t = b * beat
        in_break = 0.45 < pos < 0.6
        if not in_break:
            _put(drums, t, kick)
            if pos > 0.12:
                _put(bass, t + beat / 2, notes[b % len(notes)])
        if pos > 0.06:
            _put(drums, t + beat / 2, hat)
        if b % 2 == 1 and pos > 0.2 and not in_break:
            _put(drums, t, clap)

    t_all = np.arange(n) / SR
    third = 3 if song.minor else 4
    pad = np.zeros(n)
    for semi in (0, third, 7, 12):
        f = _hz(song.root + 24 + semi)
        for harmonic, amp in ((1, 1.0), (2, 0.35), (3, 0.15)):
            pad += amp * np.sin(2 * np.pi * f * harmonic * t_all + semi)
    x = t_all / SECONDS
    swell = np.interp(
        x, [0, 0.2, 0.45, 0.52, 0.6, 0.9, 1], [0.05, 0.12, 0.15, 0.35, 0.18, 0.15, 0.02]
    )
    air = rng.standard_normal((n, 2)) * 0.012
    out: Signal = (drums + bass + pad * swell * 0.5)[:, None] + air
    return out


def cover(song: Song) -> bytes:
    """Abstract sleeve art: the album decides the colours and the shape."""
    h = hashlib.sha256(song.album.encode()).digest()
    size = 500

    def colour(k: int, light: float, sat: float) -> tuple[int, int, int]:
        r, g, b = colorsys.hls_to_rgb(((h[0] + k * (30 + h[1] % 90)) % 255) / 255, light, sat)
        return int(r * 255), int(g * 255), int(b * 255)

    img = Image.new("RGB", (size, size), colour(0, 0.16, 0.45))
    d = ImageDraw.Draw(img)
    kind = h[2] % 4
    if kind == 0:  # sun over stripes
        d.ellipse((110, 70, 390, 350), fill=colour(1, 0.58, 0.75))
        for i in range(7):
            y = 260 + i * 34
            d.rectangle((0, y, size, y + 8 + i * 3), fill=colour(2, 0.3, 0.5))
    elif kind == 1:  # rings
        for i in range(9):
            r = 260 - i * 28
            d.ellipse((250 - r, 270 - r, 250 + r, 270 + r), fill=colour(i % 3, 0.2 + i * 0.05, 0.6))
    elif kind == 2:  # blocks
        for i in range(5):
            for j in range(5):
                if h[(i * 5 + j) % 32] % 3:
                    box = (i * 100, j * 100, i * 100 + 99, j * 100 + 99)
                    d.rectangle(box, fill=colour((i + j) % 4, 0.3 + (h[i] % 5) * 0.07, 0.55))
    else:  # blurred light
        for i in range(6):
            cx, cy, r = h[i + 4] * 2, h[i + 10] * 2, 70 + h[i + 16] % 90
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=colour(i, 0.55, 0.8))
        img = img.filter(ImageFilter.GaussianBlur(38))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


# ---------------------------------------------------------------- files


def safe(name: str) -> str:
    return "".join("_" if c in '<>:"/\\|?*' else c for c in name).strip(" .")


def codec(ext: str, kbps: int) -> list[str]:
    if ext == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", f"{kbps}k", "-id3v2_version", "3"]
    if ext == "m4a":
        return ["-c:a", "aac", "-b:a", f"{kbps}k"]
    return {
        "flac": ["-c:a", "flac"],
        "aiff": ["-c:a", "pcm_s16be", "-write_id3v2", "1"],
        "wav": ["-c:a", "pcm_s16le"],
    }[ext]


def add_cover(path: Path, jpeg: bytes) -> None:
    from mutagen.aiff import AIFF
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import APIC
    from mutagen.mp3 import MP3
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.wave import WAVE

    ext = path.suffix.lower()
    if ext == ".flac":
        flac = FLAC(path)
        pic = Picture()
        pic.type, pic.mime, pic.data = 3, "image/jpeg", jpeg
        flac.add_picture(pic)
        flac.save()
    elif ext == ".m4a":
        mp4 = MP4(path)
        mp4["covr"] = [MP4Cover(jpeg, MP4Cover.FORMAT_JPEG)]
        mp4.save()
    else:
        kinds: dict[str, Any] = {".mp3": MP3, ".aiff": AIFF, ".wav": WAVE}
        audio = kinds[ext](path)
        if audio.tags is None:
            audio.add_tags()
        audio.tags.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="", data=jpeg))
        audio.save()


def make_music(out: Path) -> None:
    ff = find_ffmpeg()
    tmp = out.parent / "_tmp"
    tmp.mkdir()
    folder_of = {s[0]: s[3] for s in STYLES}
    all_songs = songs()

    def tags_of(s: Song) -> dict[str, str]:
        return {"artist": s.artist, "title": s.full_title, "album": s.album, "genre": s.genre,
                "date": str(s.year), "publisher": s.label}  # fmt: skip

    def one(s: Song) -> Path:
        wav = tmp / f"{s.seed}.wav"
        write_wav(wav, render(s))
        folder = out / folder_of[s.genre]
        folder.mkdir(parents=True, exist_ok=True)
        dst = folder / f"{safe(f'{s.artist} - {s.full_title}')[:150]}.{s.ext}"
        ffmpeg(ff, "-i", wav, *codec(s.ext, s.kbps), *tag_args(tags_of(s)), dst)
        if s.seed % 9 != 8:  # some files have no cover
            add_cover(dst, cover(s))
        return dst

    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = list(pool.map(one, all_songs))

    # Copies and problems, the reason Cratewise exists.
    old = out / "Old laptop" / "Downloads"
    old.mkdir(parents=True)
    for i in (1, 3, 5, 10, 12):  # the same song again as an old, small MP3
        s = all_songs[i]
        ffmpeg(ff, "-i", tmp / f"{s.seed}.wav", *codec("mp3", 128),
               *tag_args({"artist": s.artist, "title": s.title}),
               old / f"{safe(s.artist.lower())}_{safe(s.title.lower())}_128.mp3")  # fmt: skip
    for i in (0, 2, 6):  # exact copies under another name
        shutil.copy2(paths[i], old / f"Copy of {paths[i].name}")
    for i in (20, 21):  # "lossless" files made from a small MP3
        s = all_songs[i]
        small = tmp / f"small{i}.mp3"
        ffmpeg(ff, "-i", tmp / f"{s.seed}.wav", *codec("mp3", 128), small)
        ffmpeg(ff, "-i", small, *codec("wav", 0),
               *tag_args({"artist": s.artist, "title": f"{s.title} (Club Mix)"}),
               old / f"{safe(s.artist)} - {s.title} (Club Mix).wav")  # fmt: skip
    for i, name in ((30, "track 07.mp3"), (31, "AUDIO_0231.mp3"), (32, "unbekannt.mp3")):
        ffmpeg(ff, "-i", tmp / f"{i}.wav", *codec("mp3", 192), "-map_metadata", "-1", old / name)
    whole = next(p for p in paths if p.suffix == ".flac").read_bytes()
    (old / "Kaltwasser - Broken Download.flac").write_bytes(whole[: len(whole) // 2])
    (old / "not really music.mp3").write_bytes(
        np.random.default_rng(1).integers(0, 256, 60_000, dtype=np.uint8).tobytes()
    )
    shutil.rmtree(tmp)


# ---------------------------------------------------------------- app data


def playlist_csv() -> str:
    """Friday night: mostly owned, one other edit, two missing."""
    rows = ["Track Name,Artist Name(s)"]
    rows += [f'"{s.full_title}","{s.artist}"' for s in songs()[0:36:3]]
    rows += ['"Tangerine Static","Lumen Drift"', '"Ferry to Nowhere","Askja Rue"']
    return "\n".join(rows) + "\n"


def app_env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("CRATEWISE_")}
    env["CRATEWISE_HOME"] = str(home)
    env["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def cratewise(home: Path, *args: str) -> None:
    subprocess.run([sys.executable, "-m", "cratewise", *args], check=True, env=app_env(home))


def wipe(folder: Path) -> None:
    if folder.exists():
        shutil.rmtree(long_path(folder))


def fresh_music(out: Path) -> Path:
    music = out / "run" / "music"
    wipe(out / "run")
    shutil.copytree(out / "music", music)  # copy2: same dates, so nothing looks "changed"
    return music


def make_template(out: Path) -> None:
    template = out / "template"
    wipe(template)
    music = fresh_music(out)
    cratewise(template, "roots", "add", str(music))
    cratewise(template, "scan")
    cratewise(template, "analyze")
    code = (
        "import sys; from cratewise.config import AppPaths; from cratewise.db import open_database;"
        "from cratewise.core import playlists; c = open_database(AppPaths.default().db_file);"
        "playlists.import_csv(c, 'Friday night', sys.stdin.buffer.read().decode('utf-8'));"
        "c.close()"
    )
    subprocess.run([sys.executable, "-c", code], input=playlist_csv().encode("utf-8"),
                   check=True, env=app_env(template))  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--reset", action="store_true", help="also prepare a fresh run/ folder")
    parser.add_argument("--rescan", action="store_true", help="scan and analyze again")
    parser.add_argument("--force", action="store_true", help="wipe and generate everything again")
    args = parser.parse_args(argv)
    out: Path = args.out.resolve()
    marker = out / MARKER

    if out.exists() and any(out.iterdir()) and not marker.is_file():
        sys.exit(f"{out} isn't empty and wasn't made by this script. Nothing was changed.")
    state = json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else {}
    if args.force or state.get("version") != VERSION:
        out.mkdir(parents=True, exist_ok=True)
        marker.write_text("{}", encoding="utf-8")
        for name in ("music", "template", "run", "_tmp"):
            wipe(out / name)
        print(f"Generating the demo music in {out} ...", flush=True)
        (out / "music").mkdir()
        make_music(out / "music")
        state = {"version": VERSION}
        marker.write_text(json.dumps(state), encoding="utf-8")
    if args.reset or args.rescan:
        if args.rescan or not state.get("template"):
            make_template(out)
            state["template"] = True
            marker.write_text(json.dumps(state), encoding="utf-8")
        fresh_music(out)
        run = out / "run"
        for home in ("home", "home-view"):
            shutil.copytree(out / "template", run / home)
        (run / "first").mkdir()
        for p in sorted((out / "music" / "House").glob("*.mp3"))[:5]:
            shutil.copy2(p, run / "first" / p.name)
    n = sum(1 for p in (out / "music").rglob("*") if p.is_file())
    print(f"Demo library ready: {n} files in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
