"""fingerprint: Chromaprint acoustic fingerprint (via the bundled `fpcalc`).

The audio is already decoded, so it is piped into fpcalc as raw 16-bit PCM instead of
letting fpcalc decode the file a second time (same result, half the work, and no
problems with very long Windows paths). Matching happens in the duplicate finder (M6).
"""

from __future__ import annotations

import json
import subprocess

import numpy as np
from numpy.typing import NDArray

from cratewise.analyzers.tempo_key import RATE
from cratewise.core.audio import resample
from cratewise.core.binaries import find_tool, no_window
from cratewise.core.plugins import (
    AnalysisContext,
    Analyzer,
    AnalyzerError,
    AnalyzerResult,
    registry,
)

LENGTH_S = 120
TIMEOUT_S = 60


def to_blob(values: list[int]) -> bytes:
    return np.asarray(values, dtype=np.int64).astype("<u4").tobytes()


def from_blob(blob: bytes) -> NDArray[np.uint32]:
    return np.frombuffer(blob, dtype="<u4")


class Fingerprint(Analyzer):
    name = "fingerprint"
    version = 1
    cost = "expensive"
    requires_audio = True
    depends_on = ("fileinfo",)
    columns = ("fingerprint", "fingerprint_duration_s")

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        fpcalc = find_tool("fpcalc")
        if fpcalc is None:
            raise AnalyzerError("fpcalc not found (run: uv run scripts/fetch_binaries.py)")
        audio = ctx.audio()
        x = resample(audio.samples[: audio.sample_rate * LENGTH_S], audio.sample_rate, RATE)
        if len(x) < RATE * 3:
            raise AnalyzerError("too short to fingerprint (under 3 s)")
        pcm = (np.clip(x, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        args = [
            str(fpcalc), "-raw", "-json", "-format", "s16le", "-rate", str(RATE),
            "-channels", "1", "-length", str(LENGTH_S), "-",
        ]  # fmt: skip
        try:
            proc = subprocess.run(
                args, input=pcm, capture_output=True, timeout=TIMEOUT_S, check=False, **no_window()
            )
        except subprocess.TimeoutExpired as e:
            raise AnalyzerError("fpcalc took too long") from e
        try:
            values = json.loads(proc.stdout)["fingerprint"]
        except (ValueError, KeyError) as e:
            msg = proc.stderr.decode("utf-8", "replace").strip()[:200]
            raise AnalyzerError(f"fpcalc failed: {msg or 'no output'}") from e
        if not values:
            raise AnalyzerError("fpcalc returned an empty fingerprint")
        return AnalyzerResult(
            fields={
                "fingerprint": to_blob(values),
                "fingerprint_duration_s": round(len(x) / RATE, 2),
            }
        )


registry.register(Fingerprint())
