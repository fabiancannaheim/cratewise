"""Shared audio decoding (ffmpeg -> numpy), done once per track per job.

One ffmpeg run produces:
- a mono float32 signal at 44.1 kHz (for tempo, key, quality, fingerprint), and
- the bass below 150 Hz, once per channel and once with left and right added up (4 of every
  20 seconds: the same result, and all of it would double the decode time), and
- EBU R128 integrated loudness + sample peak, measured by ffmpeg on the original
  channels (stereo-correct, unlike measuring a mono downmix). True peak (4x oversampled)
  would cost ~1.2 s per track, more than everything else together (D-018).

Very long files (DJ mixes) are only decoded up to `MAX_DECODE_SECONDS`.
"""

from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cratewise.core.binaries import find_tool, no_window
from cratewise.core.lazy import load

SAMPLE_RATE = 44100
MAX_DECODE_SECONDS = 600
WHOLE_SECONDS = 1200  # where the end of a long song matters: its beats, waveform and cues
DECODE_TIMEOUT_S = 180

Signal = NDArray[np.float32]

_LUFS = re.compile(r"^\s*I:\s+(-?[\d.]+|-inf)\s+LUFS", re.MULTILINE)
_PEAK = re.compile(r"^\s*Peak:\s+(-?[\d.]+|-inf)\s+dBFS", re.MULTILINE)
# From the two `astats` filters, which report in any order: (which one, level) per channel.
_BASS = re.compile(r"\[(Parsed_astats_\d+) @[^\]]*\] RMS level dB:\s+(-?[\d.]+|-inf)")
_RMS = "astats=measure_perchannel=RMS_level:measure_overall=none"
_NOISE = ("Summary:", "Integrated loudness", "Loudness range", "True peak", "size=", "out#")


class DecodeError(Exception):
    pass


@dataclass
class DecodedAudio:
    samples: Signal  # mono float32, nominally -1..1 (loud masters go above)
    sample_rate: int
    lufs: float | None  # integrated loudness of the decoded part
    peak_db: float | None  # sample peak of the loudest channel, dBFS
    capped: bool  # True if the file is longer than what was decoded
    warnings: list[str] = field(default_factory=list)
    bass_db: float | None = None  # below 150 Hz, the mean of both channels
    bass_mono_db: float | None = None  # the same after adding the channels up

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.sample_rate


_PREFIX = re.compile(r"^\[[^\]]*@ [0-9a-fA-Fx]+\]\s*")
_EXPLANATIONS = (
    ("Could not find codec parameters", "no playable audio stream found"),
    ("Header missing", "damaged or not really audio data"),
    ("Invalid data found", "damaged or not really audio data"),
    ("No such file", "file not found"),
    ("Permission denied", "access denied (file in use?)"),
    ("does not contain any stream", "no audio stream in the file"),
)


def _explain(stderr: str) -> str:
    """A short human reason from ffmpeg's log."""
    for needle, text in _EXPLANATIONS:
        if needle in stderr:
            return text
    lines = [_PREFIX.sub("", ln).strip() for ln in stderr.splitlines()]
    lines = [ln for ln in lines if ln and "Terminating thread" not in ln]
    return lines[-1][:200] if lines else "unknown error"


def _parse_level(pattern: re.Pattern[str], text: str) -> float | None:
    m = pattern.search(text)
    if not m or m.group(1) == "-inf":
        return None
    value = float(m.group(1))
    return value if math.isfinite(value) else None


def _parse_bass(text: str) -> tuple[float | None, float | None]:
    power: dict[str, list[float]] = {}
    for which, v in _BASS.findall(text):
        power.setdefault(which, []).append(0.0 if v == "-inf" else 10 ** (float(v) / 10))
    both = next((p for p in power.values() if len(p) == 2), None)
    added = next((p for p in power.values() if len(p) == 1), None)
    if not both or not added or not sum(both):
        return None, None
    return 10 * math.log10(sum(both) / 2), 10 * math.log10(max(added[0], 1e-20))


def decode(path: Path, max_seconds: float = MAX_DECODE_SECONDS) -> DecodedAudio:
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        raise DecodeError("ffmpeg not found (run: uv run scripts/fetch_binaries.py)")
    args = [
        str(ffmpeg), "-hide_banner", "-nostdin", "-nostats", "-v", "info",
        "-t", str(max_seconds), "-i", str(path),
        "-filter_complex",
        "[0:a:0]asplit=3[m][o][b];[m]ebur128=peak=sample:framelog=quiet[l];"
        f"[b]aselect='lt(mod(t,20),4)',aformat=channel_layouts=stereo,lowpass=f=150,lowpass=f=150,asplit=2[s][p];"
        f"[s]{_RMS}[bs];[p]pan=mono|c0=0.5*c0+0.5*c1,{_RMS}[bm]",
        "-map", "[l]", "-f", "null", "-",
        "-map", "[bs]", "-f", "null", "-",
        "-map", "[bm]", "-f", "null", "-",
        "-map", "[o]", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1",
    ]  # fmt: skip
    try:
        proc = subprocess.run(
            args, capture_output=True, timeout=DECODE_TIMEOUT_S, check=False, **no_window()
        )
    except subprocess.TimeoutExpired as e:
        raise DecodeError(f"decoding took longer than {DECODE_TIMEOUT_S} s") from e
    err = proc.stderr.decode("utf-8", "replace")
    returncode = proc.returncode
    raw = proc.stdout
    del proc  # don't keep the raw bytes and the array alive together longer than needed
    # Not clipped: loud masters decode to values above 1.0, and clipping them here would
    # add distortion across the whole spectrum (it hid MP3 cutoffs, D-018).
    samples = np.array(np.frombuffer(raw, dtype="<f4", count=len(raw) // 4))
    del raw
    problems = [
        line.strip()
        for line in err.splitlines()
        if ("error" in line.lower() or "invalid" in line.lower())
        and not any(n in line for n in _NOISE)
    ]
    if returncode != 0 or len(samples) == 0:
        raise DecodeError(f"can't decode the audio: {_explain(err)}")
    bass, bass_mono = _parse_bass(err)
    return DecodedAudio(
        samples=samples.astype(np.float32, copy=False),
        sample_rate=SAMPLE_RATE,
        lufs=_parse_level(_LUFS, err),
        peak_db=_parse_level(_PEAK, err),
        capped=len(samples) >= int((max_seconds - 0.5) * SAMPLE_RATE),
        warnings=[f"decoder: {p[:200]}" for p in dict.fromkeys(problems)][:5],
        bass_db=bass,
        bass_mono_db=bass_mono,
    )


# ---------------------------------------------------------------------- helpers


def resample(x: Signal, from_rate: int, to_rate: int) -> Signal:
    if from_rate == to_rate:
        return x
    g = math.gcd(from_rate, to_rate)
    load("scipy.signal")
    from scipy.signal import resample_poly  # slow to load, only needed for analysis

    out = resample_poly(x, to_rate // g, from_rate // g)
    return np.asarray(out, dtype=np.float32)


def excerpt(x: Signal, rate: int, seconds: float) -> Signal:
    """A centered excerpt (skips intro/outro), or everything if the signal is shorter."""
    n = int(seconds * rate)
    if len(x) <= n:
        return x
    start = (len(x) - n) // 2
    return x[start : start + n]


def excerpts(x: Signal, rate: int, count: int, seconds: float) -> list[Signal]:
    """`count` evenly spread excerpts, avoiding the first and last 10 %."""
    n = int(seconds * rate)
    if len(x) <= n * count:
        return [x]
    lo, hi = int(len(x) * 0.1), int(len(x) * 0.9) - n
    if hi <= lo:
        return [excerpt(x, rate, seconds * count)]
    starts = np.linspace(lo, hi, count).astype(int)
    return [x[s : s + n] for s in starts]
