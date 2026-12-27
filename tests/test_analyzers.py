"""fileinfo and tags analyzers on real audio formats (copies in tmp; fixtures untouched)."""

import shutil
import struct
import wave
from pathlib import Path
from typing import Any

import pytest
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC,
    COMM,
    ID3,
    TBPM,
    TCON,
    TDRC,
    TIT1,
    TIT2,
    TKEY,
    TPE1,
    TPE4,
    TPUB,
    TSRC,
    TXXX,
)
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

from cratewise.analyzers.fileinfo import FileInfo
from cratewise.analyzers.riff import read_riff_info
from cratewise.analyzers.tags import Tags, parse_bpm, parse_year
from cratewise.core.matching import match_key
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    TrackInfo,
)


def run(analyzer: Analyzer, path: Path) -> AnalyzerResult:
    st = path.stat()
    track = TrackInfo(
        id=1,
        path=str(path),
        ext=path.suffix[1:].lower(),
        size_bytes=st.st_size,
        mtime_ns=st.st_mtime_ns,
        filename=path.name,
    )
    return analyzer.analyze(AnalysisContext(track))


def key(f: dict[str, Any]) -> str | None:
    return match_key(f["tag_artist"], f["tag_title"], f["tag_mix"])


def copy(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return dst


# ---------------------------------------------------------------------- fileinfo


@pytest.mark.parametrize(
    ("name", "codec", "lossless", "kbps"),
    [
        ("same_song.wav", "pcm_s16le", 1, 1411),
        ("same_song.aiff", "pcm_s16be", 1, 1411),
        ("same_song.flac", "flac", 1, None),
        ("same_song.m4a", "aac", 0, 256),
        ("same_song_320.mp3", "mp3", 0, 320),
        ("same_song_128.mp3", "mp3", 0, 128),
    ],
)
def test_fileinfo_formats(
    fixtures_dir: Path, name: str, codec: str, lossless: int, kbps: int | None
) -> None:
    f = run(FileInfo(), fixtures_dir / "formats" / name).fields
    assert f["codec"] == codec
    assert f["is_lossless"] == lossless
    if kbps:
        assert f["bitrate_kbps"] == kbps
    assert f["duration_s"] == pytest.approx(30, abs=0.2)
    assert f["sample_rate"] == 44100
    assert f["channels"] in (1, 2)
    assert (f["bit_depth"] == 16) if lossless else (f["bit_depth"] is None)


def test_fileinfo_mp3_bitrate_mode(fixtures_dir: Path) -> None:
    f = run(FileInfo(), fixtures_dir / "formats" / "same_song_320.mp3").fields
    assert f["bitrate_mode"] == "CBR"
    assert f["container"] == "mp3"


@pytest.mark.parametrize(
    ("name", "message"), [("corrupt.mp3", "not a readable"), ("empty.flac", "empty")]
)
def test_fileinfo_broken(fixtures_dir: Path, name: str, message: str) -> None:
    with pytest.raises(AnalyzerError, match=message):
        run(FileInfo(), fixtures_dir / "broken" / name)


def test_fileinfo_not_audio(tmp_path: Path) -> None:
    p = tmp_path / "fake.mp3"
    p.write_text("this is not audio " * 100, encoding="utf-8")
    with pytest.raises(AnalyzerError):
        run(FileInfo(), p)


# ---------------------------------------------------------------------- tags: ID3


def test_id3_tags_beatport_style(fixtures_dir: Path, tmp_path: Path) -> None:
    p = copy(fixtures_dir / "formats" / "same_song_320.mp3", tmp_path / "01 x.mp3")
    tags = ID3()
    tags.add(TPE1(encoding=3, text=["Thomas Gandey", "KatrinKa"]))
    tags.add(TIT2(encoding=3, text=["Longitude (Original Mix) *Beatport*"]))
    tags.add(TPUB(encoding=3, text=["Luna Records"]))
    tags.add(TXXX(encoding=3, desc="CATALOGNUMBER", text=["LUNA042"]))
    tags.add(TDRC(encoding=3, text=["2019-05-03"]))
    tags.add(TCON(encoding=3, text=["Melodic House & Techno"]))
    tags.add(COMM(encoding=3, lang="eng", desc="", text=["Purchased at Beatport"]))
    tags.add(TSRC(encoding=3, text=["gb-aaa-19-12345"]))
    tags.add(TBPM(encoding=3, text=["124"]))
    tags.add(TKEY(encoding=3, text=["8A"]))
    tags.add(TPE4(encoding=3, text=["Remixer Person"]))
    tags.add(TIT1(encoding=3, text=["Luna Records"]))
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=b"\xff\xd8\xff"))
    tags.save(p)

    res = run(Tags(), p)
    f = res.fields
    assert f["tag_artist"] == "Thomas Gandey, KatrinKa"
    assert (f["tag_title"], f["tag_mix"]) == ("Longitude", "Original Mix")
    assert f["tag_label"] == "Luna Records"
    assert f["tag_catalog_no"] == "LUNA042"
    assert f["tag_year"] == 2019
    assert f["genre_tag"] == "Melodic House & Techno"
    assert f["comment"] == "Purchased at Beatport"
    assert f["tag_isrc"] == "GBAAA1912345"
    assert f["tag_bpm"] == 124.0
    assert f["tag_key"] == "8A"
    assert f["has_artwork"] == 1
    assert key(f) == "katrinka thomas gandey|longitude|original"
    assert res.extra["store"] == "beatport"
    assert res.extra["raw_title"] == "Longitude (Original Mix) *Beatport*"
    assert res.extra["remixer"] == "Remixer Person"
    assert "missing_tags" not in res.extra


def test_id3_txxx_fallbacks(fixtures_dir: Path, tmp_path: Path) -> None:
    p = copy(fixtures_dir / "formats" / "same_song_320.mp3", tmp_path / "a.mp3")
    tags = ID3()
    tags.add(TPE1(encoding=3, text=["A"]))
    tags.add(TIT2(encoding=3, text=["B"]))
    for desc, value in [("label", "Kompakt"), ("initial_key", "Am"), ("isrc", "DEKO11900001"),
                        ("bpm", "122.5"), ("year", "2015")]:  # fmt: skip
        tags.add(TXXX(encoding=3, desc=desc, text=[value]))
    tags.save(p)
    f = run(Tags(), p).fields
    assert (f["tag_label"], f["tag_key"], f["tag_isrc"], f["tag_bpm"], f["tag_year"]) == (
        "Kompakt",
        "Am",
        "DEKO11900001",
        122.5,
        2015,
    )


def test_no_tags_uses_filename(fixtures_dir: Path, tmp_path: Path) -> None:
    p = copy(
        fixtures_dir / "formats" / "same_song_320.mp3",
        tmp_path / "01 - Some Artist - Some Title (Extended Mix).mp3",
    )
    ID3(p).delete(p)
    res = run(Tags(), p)
    f = res.fields
    assert (f["tag_artist"], f["tag_title"], f["tag_mix"]) == (
        "Some Artist",
        "Some Title",
        "Extended Mix",
    )
    assert res.extra["missing_tags"] == ["artist", "title"]
    assert res.extra["from_filename"] == ["artist", "title", "mix"]
    assert key(f) == "some artist|some title|extended"
    assert f["has_artwork"] == 0


# ---------------------------------------------------------------------- tags: FLAC / MP4


def test_vorbis_tags(fixtures_dir: Path, tmp_path: Path) -> None:
    p = copy(fixtures_dir / "formats" / "same_song.flac", tmp_path / "a.flac")
    f = FLAC(p)
    f.delete()
    f["artist"] = ["Artist One", "Artist Two"]
    f["title"] = "Song"
    f["subtitle"] = "Extended Mix"
    f["organization"] = "Label X"
    f["catalognumber"] = "LX001"
    f["date"] = "2021"
    f["isrc"] = "USAAA2100001"
    f["bpm"] = "128"
    f["initialkey"] = "F#m"
    pic = Picture()
    pic.type, pic.mime, pic.data = 3, "image/jpeg", b"\xff\xd8\xff"
    f.add_picture(pic)
    f.save()
    res = run(Tags(), p)
    v = res.fields
    assert v["tag_artist"] == "Artist One, Artist Two"
    assert (v["tag_title"], v["tag_mix"]) == ("Song", "Extended Mix")
    assert (v["tag_label"], v["tag_catalog_no"], v["tag_year"]) == ("Label X", "LX001", 2021)
    assert (v["tag_isrc"], v["tag_bpm"], v["tag_key"], v["has_artwork"]) == (
        "USAAA2100001",
        128.0,
        "F#m",
        1,
    )
    assert res.extra["tag_format"] == "vorbis"


def test_mp4_tags(fixtures_dir: Path, tmp_path: Path) -> None:
    p = copy(fixtures_dir / "formats" / "same_song.m4a", tmp_path / "a.m4a")
    m = MP4(p)
    m["©ART"] = ["MP4 Artist"]
    m["©nam"] = ["Groove (Dub Mix)"]
    m["tmpo"] = [126]
    m["----:com.apple.iTunes:LABEL"] = [MP4FreeForm(b"Freeform Label")]
    m["----:com.apple.iTunes:initialkey"] = [MP4FreeForm(b"11A")]
    m["covr"] = [MP4Cover(b"\xff\xd8\xff", imageformat=MP4Cover.FORMAT_JPEG)]
    m.save()
    res = run(Tags(), p)
    v = res.fields
    assert (v["tag_artist"], v["tag_title"], v["tag_mix"]) == ("MP4 Artist", "Groove", "Dub Mix")
    assert (v["tag_bpm"], v["tag_label"], v["tag_key"], v["has_artwork"]) == (
        126.0,
        "Freeform Label",
        "11A",
        1,
    )
    assert v["tag_year"] == 2020  # from the fixture's ©day


# ---------------------------------------------------------------------- tags: WAV


def make_wav(path: Path, info: dict[bytes, str] | None = None) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00" * 2 * 4410)
    if info:
        body = b"INFO"
        for key, value in info.items():
            raw = value.encode("utf-8") + b"\x00"
            body += key + struct.pack("<I", len(raw)) + raw + (b"\x00" if len(raw) % 2 else b"")
        data = bytearray(path.read_bytes())
        data += b"LIST" + struct.pack("<I", len(body)) + body
        data[4:8] = struct.pack("<I", len(data) - 8)
        path.write_bytes(bytes(data))
    return path


def test_wav_riff_info(tmp_path: Path) -> None:
    p = make_wav(
        tmp_path / "x.wav",
        {b"IART": "Ünïcode Artist", b"INAM": "Deep (Dub)", b"ICRD": "2018", b"ISFT": "Lavf"},
    )
    assert read_riff_info(p) == {"artist": "Ünïcode Artist", "title": "Deep (Dub)", "date": "2018"}
    res = run(Tags(), p)
    assert (res.fields["tag_artist"], res.fields["tag_title"], res.fields["tag_mix"]) == (
        "Ünïcode Artist",
        "Deep",
        "Dub",
    )
    assert res.fields["tag_year"] == 2018
    assert res.extra["tag_format"] == "riff_info"
    fi = run(FileInfo(), p).fields
    assert (fi["codec"], fi["is_lossless"], fi["bit_depth"]) == ("pcm_s16le", 1, 16)


def test_beatport_wav_without_tags(tmp_path: Path) -> None:
    p = make_wav(tmp_path / "13671803_Overtone Earth_(KlangDruide Remix).wav")
    res = run(Tags(), p)
    assert (res.fields["tag_artist"], res.fields["tag_title"], res.fields["tag_mix"]) == (
        None,
        "Overtone Earth",
        "KlangDruide Remix",
    )
    assert res.extra["beatport_id"] == "13671803"
    assert res.extra["store"] == "beatport"


def test_riff_info_ignores_non_wav(tmp_path: Path) -> None:
    p = tmp_path / "x.wav"
    p.write_bytes(b"not a riff file at all")
    assert read_riff_info(p) == {}


# ---------------------------------------------------------------------- helpers


@pytest.mark.parametrize(
    ("text", "year"),
    [("2019-05-03", 2019), ("1999", 1999), ("03/2004", 2004), ("abc", None), (None, None)],
)
def test_parse_year(text: str | None, year: int | None) -> None:
    assert parse_year(text) == year


@pytest.mark.parametrize(
    ("text", "bpm"), [("124", 124.0), ("122,50", 122.5), ("0", None), ("fast", None)]
)
def test_parse_bpm(text: str, bpm: Any) -> None:
    assert parse_bpm(text) == bpm


def test_place_on_the_album(tmp_path: Path) -> None:
    import subprocess

    from cratewise.core.binaries import find_tool

    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        pytest.skip("no ffmpeg")
    for ext in ("mp3", "flac", "m4a"):
        p = tmp_path / f"song.{ext}"
        subprocess.run(
            [str(ffmpeg), "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
             "-metadata", "track=7/12", "-metadata", "disc=2", str(p)],
            check=True,
        )  # fmt: skip
        extra = run(Tags(), p).extra
        assert (ext, extra.get("track_no"), extra.get("disc_no")) == (ext, 7, 2)
    named = tmp_path / "04 - Artist - Title.mp3"
    shutil.copy2(tmp_path / "song.mp3", named)
    ID3(named).delete()
    assert run(Tags(), named).extra["track_no"] == 4
