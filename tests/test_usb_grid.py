"""Own beat grid (M18, PLAN_USB.md 3.2) on synthetic tracks: kicks on the beat, a louder
kick on the "1", a chord that comes and goes every 8 bars (always on a "1"), off-beat
hi-hats (which must not pull the grid off the kicks)."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import NDArray

from cratewise.core.usb import grid

R = 44100


def synth(
    bpm: float, first: float, one_at: int, secs: float = 90, seed: int = 0
) -> NDArray[np.float32]:
    rng = np.random.default_rng(seed)
    x = (rng.standard_normal(int(secs * R)) * 0.02).astype(np.float32)
    period = 60 / bpm
    tt = np.arange(int(0.15 * R)) / R
    kick = np.sin(2 * np.pi * 55 * tt) * np.exp(-tt * 25)
    k = 0
    while first + k * period < secs - 0.5:
        s = int((first + k * period) * R)
        x[s : s + len(kick)] += ((1.0 if k % 4 == one_at else 0.6) * kick).astype(np.float32)
        h = s + int(period / 2 * R)
        x[h : h + 800] += (0.2 * rng.standard_normal(800)).astype(np.float32)
        if (k - one_at) % 64 == 32:  # the chord plays for 8 bars, then rests for 8
            chord = x[s : s + int(32 * period * R)]
            at = np.arange(len(chord)) / R
            for hz in (220.0, 277.2, 329.6):
                chord += (0.08 * np.sin(2 * np.pi * hz * at)).astype(np.float32)
        k += 1
    return x


@pytest.mark.parametrize(
    ("bpm", "first", "one_at"),
    [(124.0, 0.3, 2), (128.0, 0.05, 0), (122.37, 0.41, 1), (174.0, 0.2, 3)],
)
def test_grid_sits_on_the_kicks(bpm: float, first: float, one_at: int) -> None:
    g = grid.find(synth(bpm, first, one_at), R, round(bpm + 0.03, 2))  # measured slightly off
    assert g is not None
    assert g.bpm == pytest.approx(bpm, abs=0.006)
    assert g.first_beat_s == pytest.approx(first, abs=0.006)
    assert g.first_number == (-one_at) % 4 + 1
    assert g.confidence > 0.8
    beats = g.beats(90)
    assert beats[0].time_s == g.first_beat_s and beats[0].beat_in_bar == g.first_number
    loud = [b for i, b in enumerate(beats) if i % 4 == one_at]
    assert {b.beat_in_bar for b in loud} == {1}
    # no drift: the last beat is still on a kick
    k = len(beats) - 1
    assert beats[-1].time_s == pytest.approx(first + k * 60 / bpm, abs=0.01)


def test_round_tempo_wins_when_it_fits() -> None:
    g = grid.find(synth(126.0, 0.1, 0), R, 126.04)
    assert g is not None and g.bpm == 126.0


def test_no_grid_without_music() -> None:
    assert grid.find(np.zeros(R * 20, dtype=np.float32), R, 120.0) is None
    assert grid.find(np.zeros(R, dtype=np.float32), R, 120.0) is None
    assert grid.find(synth(120, 0.1, 0, secs=20), R, 0.0) is None
    noise = np.random.default_rng(3).standard_normal(R * 30).astype(np.float32) * 0.3
    g = grid.find(noise, R, 120.0)
    assert g is None or g.confidence < 0.6


@pytest.mark.parametrize("bpm", [100.0, 108.0, 124.0, 128.0, 174.0])
def test_a_file_cut_on_its_first_beat_keeps_it(bpm: float) -> None:
    """Measured a few ms before 0, the first beat was dropped and the bar counted from the
    second one."""
    x = synth(bpm, 0.0, one_at=0)
    g = grid.find(x, R, bpm)
    assert g is not None
    beats = g.beats(len(x) / R)
    assert beats[0].time_s <= 0.01 and beats[0].beat_in_bar == 1
    assert abs(beats[1].time_s - 60 / bpm) <= 0.01
