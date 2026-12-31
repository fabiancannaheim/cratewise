"""U2: overview waveforms (analyzer, storage, on-demand API) and cover art thumbnails."""

from __future__ import annotations

import base64
import io
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3
from mutagen.mp4 import MP4, MP4Cover
from PIL import Image

from cratewise.analyzers.fileinfo import FileInfo
from cratewise.analyzers.waveform import (
    POINTS,
    WaveformAnalyzer,
    compute,
    from_blob,
    to_blob,
)
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import artwork
from cratewise.core.binaries import find_tool
from cratewise.core.library import add_root
from cratewise.core.pipeline import run_analysis
from cratewise.core.plugins import AnalyzerError
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track

BASE = "http://127.0.0.1:8765"
needs_ffmpeg = pytest.mark.skipif(find_tool("ffmpeg") is None, reason="ffmpeg not available")

# ---------------------------------------------------------------------- waveform


def tone(hz: float, seconds: float, rate: int = 44100, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * rate)) / rate
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def test_bands_follow_the_music() -> None:
    # 10 s of bass, then 10 s of hi-hat-like highs, then 2 s of silence.
    x = np.concatenate([tone(60, 10), tone(6000, 10, amp=0.2), np.zeros(2 * 44100, np.float32)])
    w = compute(x, 44100)
    assert w.points == POINTS
    assert w.seconds == pytest.approx(22, abs=0.01)
    first, second, tail = slice(50, 400), slice(500, 850), slice(920, 1000)
    assert w.low[first].min() > 200 and w.low[second].max() < 10
    assert w.high[second].min() > 200 and w.high[first].max() < 10
    assert w.mid[first].max() < 40 and w.mid[second].max() < 40  # nothing at 200 Hz-2 kHz
    assert w.peak.max() == 255 and w.peak[tail].max() == 0
    assert w.peak[second].mean() == pytest.approx(255 * 0.2 / 0.5, abs=3)


def test_blob_round_trip_and_size() -> None:
    w = compute(tone(440, 30), 44100, capped=True)
    blob = to_blob(w)
    assert len(blob) == 12 + 4 * POINTS  # ~4 KB per track
    back = from_blob(blob)
    assert back.capped and back.seconds == pytest.approx(30, abs=0.01)
    assert np.array_equal(back.mid, w.mid) and np.array_equal(back.peak, w.peak)
    with pytest.raises(ValueError):
        from_blob(b"nonsense" * 10)


def test_short_files() -> None:
    w = compute(tone(440, 1.2), 44100)
    assert 0 < w.points <= POINTS
    with pytest.raises(AnalyzerError):
        compute(tone(440, 0.5), 44100)


@pytest.fixture
def conn_and_music(tmp_path: Path) -> tuple[Any, Path, int]:
    music = tmp_path / "Music"
    music.mkdir()
    conn = open_database(tmp_path / "db.sqlite3")
    root = add_root(conn, music)
    return conn, music, root.id


@needs_ffmpeg
def test_pipeline_stores_the_waveform_blob(
    conn_and_music: tuple[Any, Path, int], fixtures_dir: Path
) -> None:
    conn, music, root_id = conn_and_music
    src = shutil.copy(fixtures_dir / "tempo" / "kick_128bpm.flac", music / "kick.flac")
    st = Path(src).stat()
    tid = insert_track(conn, root_id, Path(src), root=music, mtime_ns=st.st_mtime_ns)
    res = run_analysis(conn, [FileInfo(), WaveformAnalyzer()], workers=1)
    assert res.by_analyzer["waveform"].ok == 1
    (blob,) = conn.execute("SELECT data FROM track_blobs WHERE track_id = ?", (tid,)).fetchone()
    w = from_blob(bytes(blob))
    assert w.points == POINTS and w.low.max() > 200  # kick drums are lows
    # Deleting the track removes its blobs.
    conn.execute("DELETE FROM tracks WHERE id = ?", (tid,))
    assert conn.execute("SELECT COUNT(*) FROM track_blobs").fetchone()[0] == 0


# ---------------------------------------------------------------------- API


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def client(paths: AppPaths) -> Iterator[TestClient]:
    with TestClient(create_app(paths=paths, start_jobs=False), base_url=BASE) as c:
        yield c


def add_tracks(paths: AppPaths, music: Path, files: list[Path]) -> list[int]:
    conn = open_database(paths.db_file)
    root = add_root(conn, music)
    ids = [insert_track(conn, root.id, f, root=music, mtime_ns=f.stat().st_mtime_ns) for f in files]
    conn.commit()
    conn.close()
    return ids


@needs_ffmpeg
def test_waveform_api_computes_once_then_reads(
    client: TestClient, paths: AppPaths, tmp_path: Path, fixtures_dir: Path
) -> None:
    music = tmp_path / "Music"
    music.mkdir()
    f = Path(shutil.copy(fixtures_dir / "tempo" / "kick_124bpm.flac", music / "k.flac"))
    (tid,) = add_tracks(paths, music, [f])
    data = client.get(f"/api/tracks/{tid}/waveform").json()
    raw = base64.b64decode(data["data"])
    assert data["points"] == POINTS and len(raw) == 4 * POINTS and data["seconds"] > 5
    conn = open_database(paths.db_file)
    run = conn.execute("SELECT * FROM analysis_runs WHERE analyzer = 'waveform'").fetchone()
    assert run["status"] == "ok" and run["file_mtime_ns"] == f.stat().st_mtime_ns
    conn.close()
    f.unlink()  # now it can only come from the database
    assert client.get(f"/api/tracks/{tid}/waveform").json()["data"] == data["data"]
    assert client.get("/api/tracks/9999/waveform").status_code == 404


def test_small_waveforms_for_the_list_never_decode(
    client: TestClient, paths: AppPaths, tmp_path: Path, fixtures_dir: Path
) -> None:
    music = tmp_path / "m"
    music.mkdir()
    a = Path(shutil.copy(fixtures_dir / "tempo" / "kick_124bpm.flac", music / "a.flac"))
    b = Path(shutil.copy(fixtures_dir / "tempo" / "kick_128bpm.flac", music / "b.flac"))
    first, second = add_tracks(paths, music, [a, b])
    assert client.get(f"/api/tracks/{first}/waveform").status_code == 200  # stores it
    got = client.get("/api/tracks/waveforms", params={"ids": f"{first},{second},999"}).json()
    assert list(got) == [str(first)]  # the other one isn't computed just for a list
    data = base64.b64decode(got[str(first)])
    assert len(data) == 300 and max(data[:100]) > 200  # low, mid, high; kicks are lows
    assert client.get("/api/tracks/waveforms", params={"ids": "x"}).status_code in (400, 422)


def test_waveform_api_unreadable_audio(client: TestClient, paths: AppPaths, tmp_path: Path) -> None:
    music = tmp_path / "Music"
    music.mkdir()
    f = music / "broken.mp3"
    f.write_bytes(b"not audio at all" * 100)
    (tid,) = add_tracks(paths, music, [f])
    assert client.get(f"/api/tracks/{tid}/waveform").status_code == 422


# ---------------------------------------------------------------------- artwork


def png(color: tuple[int, int, int], size: tuple[int, int] = (300, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def embed(path: Path, data: bytes) -> None:
    ext = path.suffix.lower()
    if ext == ".flac":
        f = FLAC(path)
        pic = Picture()
        pic.type, pic.mime, pic.data = 3, "image/png", data
        f.add_picture(pic)
        f.save()
    elif ext == ".mp3":
        tags = ID3()
        tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=data))
        tags.save(path)
    elif ext == ".m4a":
        m = MP4(path)
        m["covr"] = [MP4Cover(data, imageformat=MP4Cover.FORMAT_PNG)]
        m.save()


def colour_of(jpeg: bytes) -> tuple[int, ...]:
    with Image.open(io.BytesIO(jpeg)) as im:
        return tuple(im.convert("RGB").getpixel((im.width // 2, im.height // 2)))  # type: ignore[arg-type]


@pytest.fixture
def art_library(paths: AppPaths, tmp_path: Path, fixtures_dir: Path) -> dict[str, int]:
    music = tmp_path / "Music"
    (music / "album").mkdir(parents=True)
    fmt = fixtures_dir / "formats"
    files = {
        "flac": Path(shutil.copy(fmt / "same_song.flac", music / "a.flac")),
        "mp3": Path(shutil.copy(fmt / "same_song_320.mp3", music / "b.mp3")),
        "m4a": Path(shutil.copy(fmt / "same_song.m4a", music / "c.m4a")),
        "folder": Path(shutil.copy(fmt / "same_song.wav", music / "album" / "d.wav")),
        "none": Path(shutil.copy(fmt / "same_song.aiff", music / "e.aiff")),
    }
    embed(files["flac"], png((255, 0, 0)))
    embed(files["mp3"], png((0, 255, 0)))
    embed(files["m4a"], png((0, 0, 255)))
    (music / "album" / "Cover.JPG").write_bytes(png((255, 255, 0)))
    ids = add_tracks(paths, music, list(files.values()))
    return dict(zip(files, ids, strict=True))


def test_artwork_from_every_format_and_folder(
    client: TestClient, art_library: dict[str, int]
) -> None:
    expected = {"flac": (255, 0, 0), "mp3": (0, 255, 0), "m4a": (0, 0, 255),
                "folder": (255, 255, 0)}  # fmt: skip
    for name, rgb in expected.items():
        resp = client.get(f"/api/tracks/{art_library[name]}/artwork", params={"size": 64})
        assert resp.status_code == 200, name
        assert resp.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(resp.content)) as im:
            assert im.size == (64, 64)  # square, centre-cropped
        assert all(abs(a - b) < 20 for a, b in zip(colour_of(resp.content), rgb, strict=True))
    resp = client.get(f"/api/tracks/{art_library['none']}/artwork")
    assert resp.status_code == 404 and "max-age" in resp.headers["cache-control"]
    assert client.get("/api/tracks/9999/artwork").status_code == 404


def test_artwork_sizes_and_cache(
    client: TestClient, art_library: dict[str, int], paths: AppPaths
) -> None:
    tid = art_library["flac"]
    big = client.get(f"/api/tracks/{tid}/artwork", params={"size": 300})
    with Image.open(io.BytesIO(big.content)) as im:
        assert im.size == (512, 512)
    cache = paths.data_dir / "artwork-cache"
    assert len(list(cache.rglob("*.jpg"))) == 1
    client.get(f"/api/tracks/{art_library['none']}/artwork")
    assert len(list(cache.rglob("*.none"))) == 1  # not read again next time
    assert client.get(f"/api/tracks/{tid}/artwork", params={"size": 5000}).status_code == 422


def test_thumbnail_is_remade_when_the_file_changes(tmp_path: Path) -> None:
    src = tmp_path / "x.flac"
    cache = tmp_path / "cache"
    pic = tmp_path / "cover.png"
    pic.write_bytes(png((10, 200, 10)))
    src.write_bytes(b"no tags in here")  # falls back to the folder image
    first = artwork.thumbnail(cache, 7, src, 1, 64)
    assert first is not None and first.is_file()
    second = artwork.thumbnail(cache, 7, src, 2, 64)
    assert second is not None and second != first and not first.exists()


def test_no_comment_is_copied_into_a_cover() -> None:
    out = io.BytesIO()
    Image.new("RGB", (300, 300), (9, 99, 200)).save(out, "JPEG", comment=b"made by someone")
    small = artwork.make_thumbnail(out.getvalue(), 80)
    assert small and b"made by" in out.getvalue() and b"made by" not in small


def test_not_an_image_is_no_artwork() -> None:
    assert artwork.make_thumbnail(b"garbage", 64) is None
    assert artwork.nearest_size(10) == 64 and artwork.nearest_size(100) == 160
    assert artwork.nearest_size(9999) == 512
