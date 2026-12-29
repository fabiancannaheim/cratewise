"""The kick's tone and length: made-up kicks with a known tone, with and without a bassline."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from cratewise.analyzers.kick import KickAnalyzer
from cratewise.core import kick
from tests.test_audio_analyzers import context
from tests.test_cues import write

RATE = 11025


def song(seed: int, bass: str = "", level: float = 0.5, change: float = 0) -> tuple[
    np.ndarray, list[float], float, float
]:  # fmt: skip
    """Sound, beats, and the true tone and length of its kick."""
    r = np.random.default_rng(seed)
    beat = 60 / r.uniform(118, 130)
    hz, fall, glide = r.uniform(42, 62), r.uniform(0.05, 0.14), r.uniform(0.01, 0.03)
    t = np.arange(int(0.5 * RATE)) / RATE
    beats = [0.05 + i * beat for i in range(96)]
    x = np.zeros(int(98 * beat * RATE))
    for i, b in enumerate(beats):
        tone = hz * 2 ** (change / 12) if i >= 48 else hz
        turns = tone * t + r.uniform(200, 201) * glide * (1 - np.exp(-t / glide))
        a = int(b * RATE)
        x[a : a + len(t)] += (np.sin(2 * np.pi * turns) * np.exp(-t / fall))[: len(x) - a]
    root = r.uniform(41, 65)
    for i in range(96 * 4):
        if not {"": False, "off": i % 4 == 2, "sixteenths": i % 4 != 0, "rolling": True}[bass]:
            continue
        u = np.arange(int(0.9 * beat / 4 * RATE)) / RATE
        f = root * 2 ** (r.choice([0, 0, 0, 3, 5, 7, -2]) / 12)
        edge = np.minimum(1, np.minimum(u, u[-1] - u) / 0.005)
        duck = 1 - 0.7 * np.exp(-(u + i % 4 * beat / 4) / 0.12)
        a = int((beats[0] + i * beat / 4) * RATE)
        x[a : a + len(u)] += level * np.sin(2 * np.pi * f * u + r.uniform(0, 6)) * edge * duck
    x += r.normal(0, 0.02, len(x))
    return x.astype(np.float32), beats, hz, fall * kick.ENDS_DB / 20 * math.log(10) * 1000


def off(found: kick.Kick, hz: float) -> float:
    return abs(12 * math.log2(found.hz / hz))


def test_tone_and_length_of_a_kick_alone() -> None:
    away = []
    for seed in range(12):
        x, beats, hz, ms = song(seed)
        found = kick.measure(x, RATE, beats)
        assert found and found.ms == pytest.approx(ms, rel=0.25), seed
        away.append(off(found, hz))
    # Short kicks are over before their tone is clear.
    assert max(away) < 1 and np.mean(np.array(away) < 0.5) >= 0.7


@pytest.mark.parametrize("bass", ["off", "sixteenths", "rolling"])
def test_under_a_bassline_it_is_right_or_silent(bass: str) -> None:
    said = []
    for seed in range(20, 50):
        x, beats, hz, _ = song(seed, bass, 0.3)
        found = kick.measure(x, RATE, beats)
        if found:
            said.append(off(found, hz))
    assert len(said) >= 12
    assert np.mean(np.array(said) <= 1) >= 0.85


def test_a_grid_that_is_a_little_off_changes_nothing() -> None:
    x, beats, hz, _ = song(3)
    found = kick.measure(x, RATE, [b + 0.008 for b in beats])
    assert found and off(found, hz) < 0.5


def test_nothing_is_said_when_it_is_not_sure() -> None:
    x, beats, _, _ = song(4)
    noise = np.random.default_rng(1).normal(0, 0.1, len(x)).astype(np.float32)
    assert kick.measure(noise, RATE, beats) is None
    assert kick.measure(np.zeros_like(x), RATE, beats) is None
    assert kick.measure(x, RATE, beats[:30]) is None  # too few beats
    assert kick.measure(x[:100], RATE, beats) is None
    assert kick.measure(x, RATE, []) is None
    x, beats, _, _ = song(4, change=3)  # another kick from the middle on
    assert kick.measure(x, RATE, beats) is None


def test_notes() -> None:
    assert [kick.note(hz) for hz in (55, 49, 43.65, 65.4, 56.5)] == ["A", "G", "F", "C", "A"]


def test_the_analyzer(tmp_path: Path) -> None:
    x, beats, hz, _ = song(5)
    ctx = context(write(tmp_path / "ü.wav", np.repeat(x, 2)), bpm=60 / (beats[1] - beats[0]))
    fields = KickAnalyzer().analyze(ctx).fields
    assert off(kick.Kick(fields["kick_hz"], fields["kick_ms"]), hz) < 0.5
    noise = np.random.default_rng(4).normal(0, 0.1, 22050 * 30).astype("f4")
    unsure = KickAnalyzer().analyze(context(write(tmp_path / "noise.wav", noise), bpm=120.0))
    assert unsure.fields == {"kick_hz": None, "kick_ms": None}


@pytest.mark.parametrize("bass", ["", "off", "sixteenths"])
def test_a_song_leads_to_its_own_kick(bass: str) -> None:
    """Twenty kicks as samples: the one a song was made with comes first."""
    alone = []
    for seed in range(20):
        x, beats, _, _ = song(seed)
        a = int(beats[4] * RATE)
        alone.append(kick.of_one(x[a : a + int(0.4 * RATE)] * 0.3, RATE).shape)
    shapes = np.stack([s for s in alone if s is not None])
    assert len(shapes) == 20
    first = 0
    for seed in range(20):
        x, beats, _, _ = song(seed, bass, 0.3)
        found = kick.shape(x, RATE, beats)
        first += found is not None and int(kick.alike(found, shapes).argmax()) == seed
    assert first >= 17


def test_no_kick_to_look_for() -> None:
    r = np.random.default_rng(1)
    noise = r.normal(0, 0.2, 60 * RATE).astype(np.float32)
    beats = [i * 0.5 for i in range(110)]
    assert kick.shape(noise, RATE, beats) is None
    assert kick.shape(np.zeros_like(noise), RATE, beats) is None
    assert kick.shape(noise[: 5 * RATE], RATE, beats) is None
    assert kick.of_one(np.zeros(100, np.float32), RATE) == kick.Alone()
