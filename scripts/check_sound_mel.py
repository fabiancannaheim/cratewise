"""Check our mel spectrogram (core/sound.py) against Essentia's own reference values.

    uv run scripts/check_sound_mel.py

Downloads one short recording and one test file from Essentia's public repositories into a
temporary folder, compares, and deletes them. Needed only after a change to `mel()`.
"""

from __future__ import annotations

import re
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

from cratewise.core.audio import decode, resample
from cratewise.core.sound import RATE, mel

RAW = "https://raw.githubusercontent.com/MTG/"
AUDIO = RAW + "essentia-audio/master/recorded/vignesh.wav"
TEST = RAW + "essentia/master/test/src/unittests/spectral/test_tensorflowinputmusicnn.py"
ALLOWED = 0.02


def main() -> int:
    with urllib.request.urlopen(TEST, timeout=30) as r:
        found = re.search(r"expected = \[([^\]]*)\]", r.read().decode("utf-8"))
    assert found, "Essentia's test file changed"
    expected = np.array([float(v) for v in found[1].split(",")])
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "reference.wav"
        with urllib.request.urlopen(AUDIO, timeout=30) as r:
            wav.write_bytes(r.read())
        audio = decode(wav)
    ours = mel(resample(audio.samples, audio.sample_rate, RATE)).mean(axis=0)
    worst = float(np.abs(ours - expected).max())
    print(f"largest difference over {len(expected)} bands: {worst:.4f} (allowed {ALLOWED})")
    return int(worst > ALLOWED)


if __name__ == "__main__":
    raise SystemExit(main())
