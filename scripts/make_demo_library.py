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
                  home-view/   the same again, for looking only (screenshots, axe), with its
                  view/music/  own copy of the music: "Tidy folders" moves files in the other
                  first/, home-first/   a few files and no data yet: the first run

Start the app on it (PowerShell):
    $env:CRATEWISE_HOME = "$PWD\\.demo\\run\\home"
    $env:PYTHON_KEYRING_BACKEND = "keyring.backends.null.Keyring"
    uv run cratewise serve --port 8799
The second line keeps the demo away from the keys in this computer's password store.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from make_fixtures import SR, ffmpeg, find_ffmpeg, long_path, tag_args, write_wav
from PIL import Image, ImageDraw, ImageFilter

from cratewise.core import assistant, compare, friends, samples, share, wishlist
from cratewise.db import open_database

VERSION = 7
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / ".demo"
MARKER = "cratewise-demo.json"  # only a folder with this file is ever wiped
SECONDS = 48.0
LONG = 160.0  # one song is long enough to have parts (80 bars at 120 BPM)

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
    track: str = ""
    ext: str = "mp3"
    kbps: int = 320
    seed: int = 0
    seconds: float = SECONDS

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
# Songs whose genre tag is a name the genre tree doesn't know.
ODD_NAMES = {
    **dict.fromkeys((17, 37, 57), "Slow Hause"),
    **dict.fromkeys((29, 49), "Promo Pool"),
}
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
        genre = ODD_NAMES.get(i, genre)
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
                # The first artist has a real album, numbered from the back.
                album="Night Ferry" if i % 16 == 0 else f"{first} {second} EP",
                track=str(5 - i // 16) if i % 16 == 0 else "",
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
                 "Kiesel", title[:40], seed=100 + k, seconds=LONG if k == 2 else SECONDS)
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
    n = int(song.seconds * SR)
    beat = 60.0 / song.bpm
    beats = int(song.seconds / beat)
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
        in_break = 0.45 <= pos < 0.6 or (song.seconds == LONG and pos >= 0.9)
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
    x = t_all / song.seconds
    swell = np.interp(
        x, [0, 0.2, 0.45, 0.52, 0.6, 0.9, 1], [0.05, 0.12, 0.15, 0.35, 0.18, 0.15, 0.02]
    )
    air = rng.standard_normal((n, 2)) * 0.012
    out: Signal = (drums + bass + pad * swell * 0.5)[:, None] + air
    return out


# Ground, two colours, a light: picked by eye, so the sleeves look like a record shop's.
PALETTES = [
    ("#14213d", "#e76f51", "#f4a261", "#f1e9da"),
    ("#2b2d42", "#ef476f", "#8d99ae", "#edf2f4"),
    ("#0b3c49", "#e8871e", "#bad4aa", "#fff4e0"),
    ("#3d1f2b", "#c8553d", "#f28f3b", "#ffd5c2"),
    ("#e9e3d5", "#2a4d69", "#d9583b", "#1f1f1f"),
    ("#101010", "#c9c5bc", "#7a7469", "#f4f1ea"),
    ("#23395b", "#8ea8c3", "#cbf7ed", "#f7f7ff"),
    ("#4a1942", "#893168", "#e07be0", "#eaeaea"),
    ("#d8c99b", "#273e47", "#bd632f", "#a4243b"),
    ("#1b3022", "#7a9e7e", "#e0c879", "#f3efe0"),
]


def cover(song: Song) -> bytes:
    """Abstract sleeve art: the album decides the colours and the shape."""
    h = hashlib.sha256(song.album.encode()).digest()
    size = 500
    ground, one, two, light = PALETTES[h[0] % len(PALETTES)]
    img = Image.new("RGB", (size, size), ground)
    d = ImageDraw.Draw(img)
    kind = h[2] % 6
    if kind == 0:  # low sun over water
        d.ellipse((120, 90, 380, 350), fill=one)
        for i in range(8):
            y = 235 + i * 34
            d.rectangle((0, y, size, y + 5 + i * 3), fill=ground)
        d.rectangle((0, 440, size, size), fill=two)
    elif kind == 1:  # record grooves
        for i, colour in enumerate((one, ground, two, ground, light, ground)):
            r = 330 - i * 52
            d.ellipse((90 - r, 410 - r, 90 + r, 410 + r), fill=colour)
    elif kind == 2:  # two overlapping sheets
        d.polygon([(0, 0), (340, 0), (160, size), (0, size)], fill=one)
        d.polygon([(500, 120), (500, 500), (220, 500)], fill=two)
        d.ellipse((205, 95, 295, 185), fill=light)
    elif kind == 3:  # soft light in the dark
        for i, colour in enumerate((one, two, one, light)):
            cx, cy, r = 90 + h[i + 4] * 5 // 4, 90 + h[i + 10] * 5 // 4, 150 - i * 28
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=colour)
        img = img.filter(ImageFilter.GaussianBlur(46))
    elif kind == 4:  # bars like an equalizer
        for i in range(9):
            top = 120 + h[i + 4] * 260 // 255
            d.rectangle((40 + i * 48, top, 72 + i * 48, 440), fill=(one, two, light)[i % 3])
    else:  # quarter circles
        for i in range(3):
            for j in range(3):
                x, y, colour = i * 167, j * 167, (one, two, light)[(i * 2 + j + h[3]) % 3]
                dx, dy = (h[4 + i] % 2) * 167, (h[8 + j] % 2) * 167
                box = (x - 167 + dx, y - 167 + dy, x + 167 + dx, y + 167 + dy)
                tile = Image.new("RGB", (size, size), ground)
                ImageDraw.Draw(tile).ellipse(box, fill=colour)
                img.paste(tile.crop((x, y, x + 167, y + 167)), (x, y))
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
                "date": str(s.year), "publisher": s.label,
                **({"track": s.track} if s.track else {})}  # fmt: skip

    def one(s: Song) -> Path:
        wav = tmp / f"{s.seed}.wav"
        write_wav(wav, render(s))
        folder = out / folder_of.get(s.genre, "Misc")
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


def own_music(run: Path, home: Path) -> None:
    """Point this data at a second copy of the music, so nobody moves its files."""
    from cratewise.paths import path_key

    old, new = run / "music", run / "view" / "music"
    shutil.copytree(old, new)
    db = home / "data" / "cratewise.sqlite3"
    with closing(sqlite3.connect(db)) as conn, conn:
        for table in ("library_roots", "tracks"):
            rows = conn.execute(f"SELECT id, path FROM {table}").fetchall()
            moved = [(new / Path(path).relative_to(old), i) for i, path in rows]
            conn.executemany(
                f"UPDATE {table} SET path = ?, path_key = ? WHERE id = ?",
                [(str(p), path_key(p), i) for p, i in moved],
            )


TEMPLATE = 6  # one more whenever the template gets something new, so an old one is made again


def make_template(out: Path) -> None:
    template = out / "template"
    wipe(template)
    music = fresh_music(out)
    # Never the beat grids of the Rekordbox on this computer.
    config = template / "config" / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[usb]\nrekordbox_grids = false\n", encoding="utf-8")
    cratewise(template, "roots", "add", str(music))
    cratewise(template, "scan")
    cratewise(template, "analyze")
    code = (
        "import sys; from cratewise.config import AppPaths; from cratewise.db import open_database;"
        "from cratewise.core import playlists; c = open_database(AppPaths.default().db_file);"
        "playlists.import_csv(c, 'Friday night', sys.stdin.buffer.read().decode('utf-8'));"
        "from cratewise.core import own_playlists;"
        "own_playlists.create(c, 'Warm-up', [r[0] for r in c.execute("
        "'SELECT id FROM tracks WHERE bpm IS NOT NULL ORDER BY bpm, id LIMIT 9')]);"
        "c.close()"
    )
    subprocess.run([sys.executable, "-c", code], input=playlist_csv().encode("utf-8"),
                   check=True, env=app_env(template))  # fmt: skip
    pretend_to_listen(template / "data" / "cratewise.sqlite3")


def pretend_to_listen(db_file: Path) -> None:
    """Fill in what the sound models would hear (M13). The real ones can't be part of the
    demo (licence, size), so this makes it up from genre and energy: alike genres get alike
    sounds. Only ever used on the demo's own database."""
    from cratewise.analyzers.sound import SIZES, SoundAnalyzer, pack
    from cratewise.core import character, genre_hints, genres, labels, moments, sound_map, traits
    from cratewise.core.sound import COLUMNS, Sound
    from cratewise.db import open_database, transaction

    conn = open_database(db_file)
    rng = np.random.default_rng(11)
    kinds: dict[str, Any] = {}
    part_sounds: dict[str, Any] = {}
    with transaction(conn):
        rows = conn.execute(
            "SELECT id, genre_tag, energy, duration_s, mtime_ns, filename FROM tracks"
            " WHERE energy NOT NULL ORDER BY id"
        ).fetchall()
        # Some songs aren't read for similar moments yet: always the same ones, whatever number
        # they got, and not the one the browser tests open.
        files = sorted(r["filename"] for r in rows if "Silent Harbour" not in r["filename"])
        unread = set(files[4::9])
        for r in rows:
            name = r["genre_tag"] or "Tech House"
            kind = kinds.setdefault(name, rng.normal(size=SIZES[0]))
            e = float(r["energy"])
            v = (kind + rng.normal(0, 0.9, SIZES[0]) + e).astype(np.float32)
            values = {c: round(float(rng.uniform(0.05, 0.95)), 3) for c in COLUMNS}
            values["arousal"] = round(4 + 3 * e + float(rng.normal(0, 0.2)), 3)
            values["valence"] = round(float(rng.uniform(4, 7)), 3)
            sound = Sound(
                values, v / np.linalg.norm(v),
                np.zeros(SIZES[1], np.float32),
                rng.uniform(0, 0.2, SIZES[2]).astype(np.float32),
            )  # fmt: skip
            conn.execute(
                f"UPDATE tracks SET {', '.join(f'{c} = ?' for c in COLUMNS)} WHERE id = ?",
                [*(values[c] for c in COLUMNS), r["id"]],
            )
            conn.execute(
                "INSERT OR REPLACE INTO track_blobs VALUES (?, 'sound', ?)", (r["id"], pack(sound))
            )
            conn.execute(
                "INSERT OR REPLACE INTO analysis_runs (track_id, analyzer, version, status,"
                " file_mtime_ns, ran_at, extra) VALUES (?, 'sound', ?, 'ok', ?, '2026-01-01', ?)",
                (r["id"], SoundAnalyzer.version, r["mtime_ns"],
                 json.dumps({"styles": [[name, 0.62], ["House", 0.21]]})),
            )  # fmt: skip
            measured = [t.source[10:] for t in traits.TRAITS if t.source.startswith("character:")]
            conn.execute(
                "INSERT OR REPLACE INTO analysis_runs (track_id, analyzer, version, status,"
                " file_mtime_ns, ran_at, extra)"
                " VALUES (?, 'character', ?, 'ok', ?, '2026-01-01', ?)",
                (r["id"], character.VERSION, r["mtime_ns"],
                 json.dumps({k: round(float(rng.normal()), 3) for k in measured})),
            )  # fmt: skip
            if r["filename"] in unread:
                continue
            pieces = []  # breaks sound like breaks, a little like their genre (S5)
            found = conn.execute(
                "SELECT extra FROM analysis_runs WHERE track_id = ? AND analyzer = 'parts'",
                (r["id"],),
            ).fetchone()
            parts = json.loads(found[0] or "{}").get("parts") or [] if found else []
            for n in range(int((r["duration_s"] or 0) / moments.PIECE_S)):
                at = (n + 0.5) * moments.PIECE_S * 1000
                part = next((p["kind"] for p in parts if p["start_ms"] <= at < p["end_ms"]), "")
                own = part_sounds.setdefault(part, rng.normal(size=moments.SIZE))
                pieces.append(2 * own + kind[: moments.SIZE] + rng.normal(0, 0.5, moments.SIZE))
            conn.execute(
                "INSERT OR REPLACE INTO track_blobs VALUES (?, 'moments', ?)",
                (r["id"], moments.pack(np.array(pieces, np.float32).reshape(-1, moments.SIZE))),
            )
            conn.execute(
                "INSERT OR REPLACE INTO analysis_runs (track_id, analyzer, version, status,"
                " file_mtime_ns, ran_at) VALUES (?, 'moments', ?, 'ok', ?, '2026-01-01')",
                (r["id"], moments.VERSION, r["mtime_ns"]),
            )
        # Discogs says something else than the file: one question for both songs (D-118).
        for r in [r for r in rows if r["genre_tag"] == "Afro House"][:2]:
            conn.execute(
                "INSERT OR REPLACE INTO discogs_matches VALUES (?, 1, '20260101', ?, '2026-01-01')",
                (r["id"], json.dumps({"styles": ["Deep House"]})),
            )
        genres.recompute(conn)
    sound_map.update(conn)
    traits.update(conn)
    genre_hints.suggest(conn)
    labels.ensure_seeded(conn)
    labels.guess(conn)
    pretend_to_ask(conn)
    change_of_view(conn)
    conn.close()


def change_of_view(conn: sqlite3.Connection) -> None:
    """Four times a yes in spring and a no in autumn for two songs that sound alike (D-119).
    The closest there are: how the songs come out differs a little between computers."""
    from cratewise.core import genres, sound_map
    from cratewise.db import transaction

    genres.ensure_seeded(conn)  # what the app does when it starts
    ids, vectors = sound_map.embeddings(conn)
    names = dict(conn.execute("SELECT id, genre_names FROM tracks WHERE status = 'present'"))
    known = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM genres")}
    # The songs of the other questions about genres keep theirs.
    asked = {r[0] for r in conn.execute("SELECT track_id FROM discogs_matches")}
    songs = [
        (n, int(t), names[int(t)])
        for n, t in enumerate(ids)
        if names.get(int(t)) and int(t) not in asked
    ]
    alike = vectors @ vectors.T
    np.fill_diagonal(alike, -2)
    place = (-alike).argsort(axis=1).argsort(axis=1)  # place[b][a]: a is b's nth nearest
    close = sorted(
        (int(place[b][a]), no, yes, name)
        for a, yes, name in songs
        for b, no, other in songs
        if name in known and name not in other
    )
    used: set[int | str] = set()  # every song and every genre once
    for _place, no, yes, name in close:
        if not used.isdisjoint((yes, no, name)):
            continue
        used |= {yes, no, name}
        for song, what, when in (
            (yes, "accepted", "2026-04-11T20:15:00+00:00"),
            (no, "rejected", "2026-10-03T21:40:00+00:00"),
        ):
            genres.set_track_genre(conn, [song], known[name], what)
            with transaction(conn):
                conn.execute(
                    "UPDATE track_genres SET created_at = ? WHERE track_id = ? AND genre_id = ?"
                    " AND source = 'user'",
                    (when, song, known[name]),
                )
        if len(used) == 4 * 3:
            break


def pretend_to_ask(conn: sqlite3.Connection) -> None:
    """Two made-up answers of the AI fact search (M16): one confirmed, one not."""
    from cratewise.core import gapfill, values
    from cratewise.db import transaction

    row = conn.execute(
        "SELECT id FROM tracks WHERE title IS NOT NULL AND artist IS NOT NULL AND label IS NULL"
        " AND status = 'present' ORDER BY id LIMIT 1"
    ).fetchone()
    if row is None:
        return
    page = "https://example.com/releases/tw-014"
    with transaction(conn):
        for field, value, quote, sure in (
            ("label", "Tidal Works", "Out now on Tidal Works, limited to 300 copies", True),
            ("catalog_no", "TW-014", "Cat. no. TW-014", False),
        ):
            values.add_found(
                conn, row["id"], field, value, gapfill.SOURCE, "review",
                gapfill.CONFIRMED if sure else gapfill.UNCONFIRMED, "demo", page, quote,
            )  # fmt: skip


def pretend_to_be_an_assistant(db_file: Path) -> None:
    """A playlist an AI assistant drafted (D-124)."""
    conn = open_database(db_file)
    ids = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM tracks WHERE status = 'present' AND bpm BETWEEN 100 AND 122"
            " ORDER BY bpm, id LIMIT 8"
        )
    ]
    why = "Starts slow and gets a little faster with every song."
    assistant.draft_playlist(conn, "Warm-up for a small room", ids, why)
    conn.close()


def make_samples(folder: Path) -> None:
    """A little sample library: six packs of drum hits and tones, a loop, one sound twice."""

    def hit(kind: str, rng: np.random.Generator) -> Signal:
        n = int(rng.uniform(0.15, 0.9) * SR)
        t = np.arange(n) / SR
        noise = rng.standard_normal(n + 1)
        if kind == "Kick":
            sweep = rng.uniform(43, 60) + rng.uniform(70, 160) * np.exp(-t * rng.uniform(22, 45))
            return np.asarray(np.sin(2 * np.pi * np.cumsum(sweep) / SR) * np.exp(-t * 11))
        if kind == "Closed Hat":
            return np.asarray(np.diff(noise) * np.exp(-t * rng.uniform(45, 110)))
        if kind == "Crash":
            return np.asarray(np.diff(noise) * np.exp(-t * rng.uniform(3, 7)))
        if kind == "Snare":
            tone = np.sin(2 * np.pi * rng.uniform(170, 240) * t)
            return np.asarray((tone + 0.7 * noise[:n]) * np.exp(-t * rng.uniform(16, 26)))
        if kind == "Conga":
            fall = rng.uniform(190, 420) * (1 + 0.25 * np.exp(-t * 60))
            return np.asarray(np.sin(2 * np.pi * np.cumsum(fall) / SR) * np.exp(-t * 14))
        hz = rng.uniform(40, 80) if kind == "Bass" else rng.uniform(250, 700)
        tone = np.sin(2 * np.pi * hz * t)
        for k in (2, 3, 4):
            tone = tone + np.sin(2 * np.pi * hz * k * t) / k**1.5
        return np.asarray(tone * np.exp(-t * rng.uniform(1, 5)))

    def save(path: Path, x: Signal) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (x / np.abs(x).max() * 0.8 * 32767).astype("<i2")
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(SR)
            f.writeframes(data.tobytes())

    packs = ("Harbour Drums", "Late Tram", "Nachtbus Öl", "Salt Room", "Tin Roof", "Velvet Yard")
    for p, pack in enumerate(packs):
        for k, kind in enumerate(
            ("Kick", "Closed Hat", "Crash", "Snare", "Conga", "Bass", "Pluck")
        ):
            for i in range(5):
                rng = np.random.default_rng(p * 1000 + k * 100 + i)
                note = " " + ("C", "D", "F#", "G", "A")[i] if kind in ("Bass", "Pluck") else ""
                save(folder / pack / f"{kind} {p + 1}{i + 1}{note}.wav", hit(kind, rng))
    same = np.random.default_rng(0)
    save(folder / "Velvet Yard" / "Kick from Harbour.wav", hit("Kick", same))
    rng = np.random.default_rng(77)
    loop = np.zeros(int(8 * 60 / 124 * SR))
    for beat in range(8):
        _put(loop, beat * 60 / 124, hit("Kick", np.random.default_rng(5)))
        _put(loop, (beat + 0.5) * 60 / 124, hit("Closed Hat", rng) * 0.4)
    save(folder / "Late Tram" / "Drum Loop 124 bpm.wav", loop)
    save(folder / "Late Tram" / "zz 001.wav", hit("Closed Hat", rng))


def friend_file(
    file: Path, name: str, songs: int, ident: str, mine: sqlite3.Connection | None = None
) -> None:
    """The library of a made-up friend, as they would send it (M35). `mine`: a library they have
    some songs of too, one in five as another mix and some with a slip in the title."""
    rng = random.Random(songs)
    who = ["Mira Volant", "Oru Sund", "Kestrel & Fen", "Björk Ås", "夜の列車", "Tidal Works"]
    what = ["Night Ferry", "Paper Lanterns", "Slow Orbit", "Jóga", "Harbour Lights", "Ember"]
    kinds = ["House", "Deep House", "Techno", "Ambient", "Disco"]
    rows = [
        {
            "artist": rng.choice(who), "title": f"{rng.choice(what)} {i + 1}",
            "mix": rng.choice(["Extended Mix", "Dub", None]), "album": rng.choice(what),
            "label": "Tidal Works", "year": rng.randint(1996, 2026),
            "genres": rng.sample(kinds, rng.randint(1, 2)), "bpm": round(rng.uniform(95, 140), 1),
            "key": f"{rng.randint(1, 12)}{rng.choice('AB')}", "energy": rng.random(),
            "duration": rng.randint(180, 520), "format": rng.choice(["flac", "mp3"]),
        }
        for i in range(songs)
    ]  # fmt: skip
    if mine is not None:
        own = mine.execute(
            "SELECT artist, title, mix, duration_s AS duration FROM tracks"
            " WHERE artist != '' AND title != '' ORDER BY id LIMIT ?",
            (songs // 8,),
        ).fetchall()
        for i, r in enumerate(own):
            other = {"mix": rng.choice(["Extended Mix", "Night Remix"])} if i % 5 == 0 else {}
            rows[songs // 2 + i] |= {**dict(r), **other}
            rows[i * 7 % (songs // 2)]["artist"] = r[
                "artist"
            ]  # a song I don't have, by someone I do
            if i % 12 == 1:
                rows[songs // 2 + i]["title"] = r["title"][:-2] + r["title"][-1] + r["title"][-2]
    clean = [s for s in map(share.clean_song, rows) if s]
    lists = [{"name": "Sunday closing", "songs": [4, 0, 2]}] if songs > 4 else []
    head = share.Header(ident * 32, name, "2026-12-20T18:00:00Z", 3)
    share.write(file, share.pack(share.Shared(clean, lists), head))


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
        if args.rescan or state.get("template") != TEMPLATE:
            make_template(out)
            state["template"] = TEMPLATE
            marker.write_text(json.dumps(state), encoding="utf-8")
        fresh_music(out)
        run = out / "run"
        for home in ("home", "home-view"):
            shutil.copytree(out / "template", run / home)
            pretend_to_be_an_assistant(run / home / "data" / "cratewise.sqlite3")
        own_music(run, run / "home-view")
        conn = open_database(run / "home-view" / "data" / "cratewise.sqlite3")
        friend_file(run / f"Oru{share.SUFFIX}", "Oru", 400, "a", conn)
        fid = friends.load(conn, run / f"Oru{share.SUFFIX}")["friend"]
        compare.run(conn, fid, lambda _done, _total: None)
        some = [
            s["id"] for have in ("theirs", "both") for s in friends.search(conn, fid, have=have)[0]
        ]
        wishlist.add_from_friend(conn, fid, [*some[:7], *some[-6:]])
        conn.close()
        make_samples(run / "samples")
        conn = open_database(run / "home-view" / "data" / "cratewise.sqlite3")
        samples.add_folder(conn, str(run / "samples"))
        samples.read(conn)
        conn.close()
        (run / "first").mkdir()
        for stick in ("STICK", "STICK-view"):  # folders that play the USB stick (M18)
            (run / stick).mkdir()
        for p in sorted((out / "music" / "House").glob("*.mp3"))[:5]:
            shutil.copy2(p, run / "first" / p.name)
    n = sum(1 for p in (out / "music").rglob("*") if p.is_file())
    print(f"Demo library ready: {n} files in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
