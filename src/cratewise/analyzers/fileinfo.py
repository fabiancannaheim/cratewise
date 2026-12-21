"""fileinfo: format, codec, bitrate, sample rate, bit depth, channels, length."""

from __future__ import annotations

from typing import Any

from cratewise.analyzers.audiofile import open_audio
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    registry,
)

LONG_FILE_SECONDS = 900  # longer = probably a DJ mix / live set (ANALYSIS.md)
LOSSLESS_CODECS = ("flac", "alac", "wavpack")

# WAV format tags (WAVEFORMATEX wFormatTag).
_WAV_PCM, _WAV_FLOAT, _WAV_MP3, _WAV_EXTENSIBLE = 0x0001, 0x0003, 0x0055, 0xFFFE


def _bitrate_mode(info: Any) -> str:
    mode = str(getattr(info, "bitrate_mode", "")).rsplit(".", 1)[-1]
    return {"CBR": "CBR", "VBR": "VBR", "ABR": "VBR"}.get(mode, "unknown")


def _pcm(bits: int | None, endian: str) -> str:
    if not bits:
        return "pcm"
    if bits == 8:
        return "pcm_u8" if endian == "le" else "pcm_s8"
    return f"pcm_s{bits}{endian}"


def describe(f: Any) -> tuple[str, str, str]:
    """(codec, container, bitrate_mode) for a mutagen file."""
    kind = type(f).__name__
    info = f.info
    bits = getattr(info, "bits_per_sample", None)
    if kind in ("MP3", "EasyMP3"):
        return "mp3", "mp3", _bitrate_mode(info)
    if kind == "FLAC":
        return "flac", "flac", "VBR"
    if kind == "WAVE":
        fmt = getattr(info, "audio_format", _WAV_PCM)
        if fmt in (_WAV_PCM, _WAV_EXTENSIBLE):
            return _pcm(bits, "le"), "wav", "CBR"
        if fmt == _WAV_FLOAT:
            return f"pcm_f{bits or 32}le", "wav", "CBR"
        if fmt == _WAV_MP3:
            return "mp3", "wav", "unknown"  # an MP3 wrapped in a .wav: not lossless!
        return f"wav_format_0x{fmt:04x}", "wav", "unknown"
    if kind == "AIFF":
        return _pcm(bits, "be"), "aiff", "CBR"
    if kind in ("MP4", "EasyMP4"):
        codec = str(getattr(info, "codec", "") or "")
        if codec.startswith("mp4a"):
            return "aac", "mp4", _bitrate_mode(info)
        return codec or "unknown", "mp4", "VBR" if codec == "alac" else "unknown"
    if kind == "OggVorbis":
        return "vorbis", "ogg", "VBR"
    if kind == "OggOpus":
        return "opus", "ogg", "VBR"
    if kind == "AAC":
        return "aac", "adts", _bitrate_mode(info)
    return kind.lower(), kind.lower(), "unknown"


def is_lossless(codec: str) -> bool | None:
    if codec.startswith("pcm") or codec in LOSSLESS_CODECS:
        return True
    if codec in ("mp3", "aac", "vorbis", "opus"):
        return False
    return None


class FileInfo(Analyzer):
    name = "fileinfo"
    version = 1
    cost = "cheap"
    marks_unreadable = True
    columns = (
        "codec",
        "container",
        "is_lossless",
        "bitrate_kbps",
        "bitrate_mode",
        "sample_rate",
        "bit_depth",
        "channels",
        "duration_s",
    )

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        f = open_audio(ctx)
        info = f.info
        length = float(getattr(info, "length", 0) or 0)
        if length <= 0:
            raise AnalyzerError("contains no audio (length 0)")
        codec, container, mode = describe(f)
        lossless = is_lossless(codec)
        bitrate = getattr(info, "bitrate", 0) or 0
        result = AnalyzerResult(
            fields={
                "codec": codec,
                "container": container,
                "is_lossless": None if lossless is None else int(lossless),
                "bitrate_kbps": round(bitrate / 1000) if bitrate else None,
                "bitrate_mode": mode,
                "sample_rate": getattr(info, "sample_rate", None) or None,
                "bit_depth": (getattr(info, "bits_per_sample", None) or None) if lossless else None,
                "channels": getattr(info, "channels", None) or None,
                "duration_s": round(length, 3),
            }
        )
        if length > LONG_FILE_SECONDS:
            result.extra["long_file"] = True
        if desc := getattr(info, "codec_description", None):
            result.extra["codec_description"] = str(desc)
        if enc := getattr(info, "encoder_info", None):
            result.extra["encoder"] = str(enc)
        if getattr(info, "sketchy", False):
            result.warnings.append("MP3 frames look damaged; the file may not play fully")
            result.extra["sketchy"] = True
        return result


registry.register(FileInfo())
