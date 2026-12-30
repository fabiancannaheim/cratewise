"""Audio analyzers on the generated fixtures (M4 "done when": BPM ±0.5, keys, fake lossless
detected, real lossless not flagged)."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from cratewise.analyzers.fileinfo import FileInfo
from cratewise.analyzers.fingerprint import Fingerprint, from_blob
from cratewise.analyzers.loudness import Loudness, clipping_ratio
from cratewise.analyzers.quality import Quality, find_cliff, verdict
from cratewise.analyzers.tempo_key import TempoKey, fold_ratio, slower
from cratewise.core.audio import decode, excerpts, resample
from cratewise.core.plugins import AnalysisContext, AnalyzerError, TrackInfo
from tests.conftest import long_path


def context(path: Path, **fields: Any) -> AnalysisContext:
    st = long_path(path).stat()
    track = TrackInfo(
        id=1,
        path=str(path),
        ext=path.suffix[1:].lower(),
        size_bytes=st.st_size,
        mtime_ns=st.st_mtime_ns,
        filename=path.name,
        fields=dict(fields),
    )
    ctx = AnalysisContext(track, {"analyze_seconds": 90})
    info = FileInfo().analyze(ctx).fields
    for k, v in info.items():
        ctx.track.fields.setdefault(k, v)  # type: ignore[attr-defined]
    return ctx


@pytest.fixture(scope="module")
def fx(fixtures_dir: Path) -> Path:
    return fixtures_dir


# ---------------------------------------------------------------------- tempo / key


@pytest.mark.parametrize("bpm", [120, 124, 128, 174])
def test_bpm_of_kick_tracks(fx: Path, bpm: int) -> None:
    res = TempoKey().analyze(context(fx / "tempo" / f"kick_{bpm}bpm.flac"))
    assert res.fields["bpm"] == pytest.approx(bpm, abs=0.5)
    assert res.fields["bpm_confidence"] > 0.5


@pytest.mark.parametrize(
    ("name", "camelot", "key"),
    [
        ("pad_A_minor.flac", "8A", "A minor"),
        ("pad_C_major.flac", "8B", "C major"),
        ("pad_Fsharp_minor.flac", "11A", "F# minor"),
    ],
)
def test_key_of_pads(fx: Path, name: str, camelot: str, key: str) -> None:
    res = TempoKey().analyze(context(fx / "key" / name))
    assert res.fields["key_camelot"] == camelot
    assert res.fields["key"] == key
    assert res.extra["open_key"]


def test_tag_comparisons_are_recorded(fx: Path) -> None:
    ctx = context(fx / "tempo" / "kick_124bpm.flac", tag_bpm=62.0, tag_key="Am")
    res = TempoKey().analyze(ctx)
    assert res.extra["tag_bpm_agrees"] is True  # half tempo counts as the same
    assert res.extra["tag_key_camelot"] == "8A"
    assert "energy_raw" in res.extra
    assert res.fields["energy"] is None  # filled in later, library-wide


def _drums(bpm: float, places: Mapping[Any, float], seconds: float = 40) -> np.ndarray:
    """The kick at 86 frames a second; places in beats of a bar -> how loud."""
    fps, beat = 86.13, 60 / bpm
    env = np.zeros(int(seconds * fps))
    for bar in range(int(seconds / beat / 4)):
        for at, loud in places.items():
            i = round((bar * 4 + at) * beat * fps)
            if i < len(env):
                env[i] += loud
    return np.convolve(env, [0.3, 1, 0.3], "same")


HIPHOP = {0: 1.0, 1.75: 0.6, 2.5: 0.9}  # the kick; the snare is on 1 and 3


@pytest.mark.parametrize(
    ("genre", "tag", "halved"),
    [(None, None, True), ("Hip-Hop", None, True), ("Hip-Hop", 88.0, True),
     ("Hip-Hop", 176.0, False),
     ("Drum & Bass", None, False), ("Drum'n'Bass", None, False), ("DnB", None, False)],
)  # fmt: skip
def test_a_slow_song_isnt_shown_at_double_tempo(
    genre: str | None, tag: float | None, halved: bool
) -> None:
    assert slower(176.0, _drums(88, HIPHOP), 86.13, genre, tag) is halved


def test_fast_and_straight_stays_fast() -> None:
    kick = dict.fromkeys(range(4), 1.0)
    assert not slower(176.0, _drums(176, kick), 86.13, None, None)
    assert not slower(124.0, _drums(124, kick), 86.13, None, None)


def test_fold_ratio() -> None:
    assert fold_ratio(124, 62) == 1.0
    assert fold_ratio(174, 87) == 1.0
    assert fold_ratio(126, 124) == pytest.approx(1.016, abs=0.001)


# ---------------------------------------------------------------------- quality


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("same_song.wav", "ok"),
        ("same_song.flac", "ok"),
        ("same_song.aiff", "ok"),
        ("same_song_320.mp3", "ok"),
        ("same_song.m4a", "ok"),
        ("same_song_128.mp3", "low_bitrate"),
        ("same_song_fake_lossless.wav", "fake_lossless"),
    ],
)
def test_quality_verdicts(fx: Path, name: str, expected: str) -> None:
    res = Quality().analyze(context(fx / "formats" / name))
    assert res.fields["quality_verdict"] == expected


def test_fake_lossless_cutoff_looks_like_128k_mp3(fx: Path) -> None:
    res = Quality().analyze(context(fx / "formats" / "same_song_fake_lossless.wav"))
    assert 15000 <= res.fields["cutoff_hz"] <= 17500
    assert res.extra["sharp_cutoff"] is True


def test_truncated_file_is_detected(fx: Path) -> None:
    res = Quality().analyze(context(fx / "broken" / "truncated.flac"))
    assert res.extra.get("truncated") is True
    assert any("cut off" in w for w in res.warnings)


@pytest.mark.parametrize(
    ("lossless", "kbps", "mode", "cliff", "expected"),
    [
        (1, 1411, "CBR", None, "ok"),
        (1, 1411, "CBR", 21500, "ok"),
        (1, 1411, "CBR", 20000, "suspicious"),
        (1, 1411, "CBR", 16000, "fake_lossless"),
        (0, 320, "CBR", 20000, "ok"),
        (0, 192, "CBR", 19000, "low_bitrate"),
        (0, 320, "CBR", 16000, "low_bitrate"),  # a 128k MP3 re-encoded as 320k
        (0, 230, "VBR", 19500, "ok"),  # LAME V0
        (None, None, None, None, "unknown"),
    ],
)
def test_verdict_rules(
    lossless: int | None, kbps: int | None, mode: str | None, cliff: int | None, expected: str
) -> None:
    assert verdict(lossless, kbps, mode, cliff) == expected


# ---------------------------------------------------------------------- loudness


def test_loudness_is_the_same_across_lossless_formats(fx: Path) -> None:
    values = [
        Loudness().analyze(context(fx / "formats" / n)).fields
        for n in ("same_song.wav", "same_song.flac", "same_song.aiff")
    ]
    assert values[0]["lufs"] is not None
    assert -30 < values[0]["lufs"] < 0
    assert values[0] == values[1] == values[2]


def test_clipping_ratio() -> None:
    x = np.zeros(1000, dtype=np.float32)
    x[10:15] = 1.0  # a run of 5: counts
    x[100] = -1.0  # single sample: doesn't
    x[200:202] = 1.0  # run of 2: doesn't
    assert clipping_ratio(x) == pytest.approx(5 / 1000)
    assert clipping_ratio(np.zeros(0, dtype=np.float32)) == 0.0


# ---------------------------------------------------------------------- fingerprint


def _similarity(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    diff = np.bitwise_xor(a[:n], b[:n])
    bits = np.unpackbits(diff.view(np.uint8)).sum()
    return float(1 - bits / (n * 32))


def test_fingerprints_match_across_formats_but_not_songs(fx: Path) -> None:
    def fp(path: Path) -> np.ndarray:
        res = Fingerprint().analyze(context(path))
        assert res.fields["fingerprint_duration_s"] > 5
        return from_blob(res.fields["fingerprint"])

    flac = fp(fx / "formats" / "same_song.flac")
    mp3 = fp(fx / "formats" / "same_song_128.mp3")
    other = fp(fx / "tempo" / "kick_124bpm.flac")
    assert _similarity(flac, mp3) > 0.85
    assert _similarity(flac, other) < 0.7


# ---------------------------------------------------------------------- decoding


def test_decode_fixture(fx: Path) -> None:
    audio = decode(fx / "formats" / "same_song.flac")
    assert audio.sample_rate == 44100
    assert audio.seconds == pytest.approx(30, abs=0.1)
    assert audio.samples.dtype == np.float32
    assert not audio.capped
    short = decode(fx / "formats" / "same_song.flac", max_seconds=5)
    assert short.capped
    assert short.seconds == pytest.approx(5, abs=0.1)


def test_decode_errors_are_readable(fx: Path) -> None:
    ctx = context(fx / "formats" / "same_song.flac")
    broken = AnalysisContext(
        TrackInfo(2, str(fx / "broken" / "corrupt.mp3"), "mp3", 1, 1, "corrupt.mp3")
    )
    with pytest.raises(AnalyzerError, match="can't decode the audio"):
        Loudness().analyze(broken)
    assert ctx.audio() is ctx.audio()  # decoded once, shared


def test_long_path_file(fx: Path, fixture_manifest: dict[str, Any]) -> None:
    (entry,) = [f for f in fixture_manifest["files"] if f["kind"] == "long_path"]
    res = TempoKey().analyze(context(fx / entry["path"]))
    assert res.fields["bpm"]


def test_excerpts_and_resample() -> None:
    x = np.arange(100 * 1000, dtype=np.float32)
    parts = excerpts(x, 1000, 5, 10.0)
    assert len(parts) == 5
    assert all(len(p) == 10_000 for p in parts)
    assert parts[0][0] >= 10_000  # skips the first 10 %
    assert len(resample(np.zeros(44100, dtype=np.float32), 44100, 11025)) == 11025


def _spectrum(shape: Any) -> tuple[np.ndarray, np.ndarray]:
    centres = np.arange(50.0, 22050.0, 100.0)
    return centres, np.array([shape(f) for f in centres], dtype=float)


def test_cliff_with_a_real_world_floor_and_soft_rolloff() -> None:
    # Like a real 128k MP3: music, a ~1 kHz roll-off, then a flat floor well above silence.
    rng = np.random.default_rng(1)
    centres, level = _spectrum(
        lambda f: 10.0 if f < 15500 else (-45.0 if f > 16500 else 10 - 55 * (f - 15500) / 1000)
    )
    level += rng.normal(0, 0.7, level.size)
    assert find_cliff(centres, level) == pytest.approx(16000, abs=300)


def test_natural_fade_is_not_a_cliff() -> None:
    centres, level = _spectrum(lambda f: 10.0 - f / 400.0)  # keeps falling to the top
    assert find_cliff(centres, level) is None


def test_full_band_is_not_a_cliff() -> None:
    centres, level = _spectrum(lambda f: 5.0 - f / 4000.0)
    assert find_cliff(centres, level) is None


def test_decoded_audio_is_not_clipped(tmp_path: Path) -> None:
    # Loud masters decode above 1.0; clipping them adds distortion that hides cutoffs.
    import subprocess

    from cratewise.core.binaries import find_tool

    ffmpeg = find_tool("ffmpeg")
    assert ffmpeg is not None
    loud = tmp_path / "loud.wav"
    subprocess.run(
        [str(ffmpeg), "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
         "-af", "volume=24dB", "-c:a", "pcm_f32le", str(loud)],
        check=True, capture_output=True,
    )  # fmt: skip
    assert float(np.abs(decode(loud).samples).max()) > 1.5
