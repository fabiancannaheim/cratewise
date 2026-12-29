"""Groove, bass, tones and course (D-098), on songs made so that the right answer is known."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pytest

from cratewise.analyzers.character import CharacterAnalyzer
from cratewise.core import character, traits
from tests.test_audio_analyzers import context
from tests.test_cues import write

RATE = 22050
BEATS = 96
BPM = 124
Q = 60 / BPM


@lru_cache(maxsize=2)
def _time() -> np.ndarray:
    return np.arange(int((BEATS + 2) * Q * RATE)) / RATE


@lru_cache(maxsize=40)
def numbers(kind: str = "", v: float = 0) -> dict[str, float]:
    x = song(kind, v)
    return character.measure(x, RATE, [i * Q for i in range(BEATS)])


def song(kind: str = "", v: float = 0) -> np.ndarray:
    rng, t = np.random.default_rng(1), _time()
    x, held = np.zeros(len(t)), np.ones(len(t))

    def put(beat: float, sound: np.ndarray) -> None:
        a = int(beat * Q * RATE)
        x[a : a + len(sound)] += sound[: len(x) - a]

    s = np.arange(int(0.3 * RATE)) / RATE
    kick = 0.8 * np.sin(2 * np.pi * (48 * s + 3.5 * (1 - np.exp(-s * 32)))) * np.exp(-s * 13)
    broken = [4 * bar + o for bar in range(BEATS // 4) for o in (0, 1.5, 2.75)]
    for beat in broken if kind == "broken" else range(BEATS):
        put(beat, kick)
    if kind == "pump":
        held = 10 ** (-v * np.exp(-(t % Q) / (0.3 * Q)) / 20)
    bar = (t / Q / 4).astype(int) if kind == "chords" else np.zeros(len(t), int)
    out_of = 2 ** (v / 1200) if kind == "tune" else 1
    if kind == "chopped":
        held = np.where(t / Q * 4 % 1 < 0.5, 1, 10 ** (-v / 20))
    if kind == "high":
        out_of = v
    up = 2 ** (np.array([0, -4, 3, -2])[bar % 4] / 12)
    level = v if kind == "pad" else 0.1
    for hz in (220, 262, 330):
        for h in (1, 2, 3):
            x += level * np.sin(2 * np.pi * h * np.cumsum(hz * up * out_of) / RATE) / h * held
    for i in range(BEATS * 4):
        late = v / 12 if kind == "swing" and i % 2 else 0
        n = int(0.05 * RATE)
        if kind == "varied" and rng.random() < v:
            continue
        put(i / 4 + late, 0.1 * np.diff(rng.normal(0, 1, n + 1)) * np.exp(-s[:n] * 90))
    if kind == "bass":
        steps = np.array([0, 3, 7, 10, 5, 2])[: int(v)]
        hz = 55 * 2 ** (steps[(t / Q).astype(int) % int(v)] / 12)
        x += 0.4 * np.sin(2 * np.pi * np.cumsum(hz) / RATE) * (t % Q > 0.4 * Q)
    if kind == "rumble":
        x += v * np.sin(2 * np.pi * 50 * t) * np.minimum(1, t % Q / Q * 2)
    if kind == "notes":
        hz = np.array([440, 523, 659, 784, 988])[(t / Q * v).astype(int) * 3 % 5]
        x += 0.6 * np.sin(2 * np.pi * np.cumsum(hz) / RATE)
    if kind == "clap":
        for beat in range(1, BEATS, 2):
            put(beat, v * rng.normal(0, 1, 2205) * np.exp(-s[:2205] * 40))
    if kind == "stabs":  # between the beats or on them
        for beat in range(BEATS):
            put(beat + v, 0.5 * np.sin(2 * np.pi * 700 * s[:2205]) * np.exp(-s[:2205] * 40))
    if kind == "riser":
        way = np.clip((t / Q - 48) / 32, 0, 1) * (t / Q < 80)
        x += (10 ** (v * way / 20) - 1) * 0.003 * rng.normal(0, 1, len(t))
    if kind == "limit":
        x = np.tanh(x * 8)
    if kind in ("gap", "full gap"):  # no drums from beat 48 on, for so many beats
        a, b = int(48 * Q * RATE), int((48 + v) * Q * RATE)
        x[a:b] = (0.3 if kind == "full gap" else 0.05) * np.sin(2 * np.pi * 330 * t[a:b])
    x += rng.normal(0, 0.002, len(x))
    if kind == "drop":
        x[: len(x) // 2] *= 10 ** (-v / 20)
    return np.asarray(x / np.abs(x).max() * 0.9, dtype=np.float32)


@pytest.mark.parametrize("swing", [0, 0.3, 0.6, 1])
def test_swing_is_right(swing: float) -> None:
    assert numbers("swing", swing)["swing"] == pytest.approx(swing, abs=0.08)


@pytest.mark.parametrize("cents", [-31.8, 0, 20, 45])  # the first is 432 Hz
def test_the_tuning(cents: float) -> None:
    assert numbers("tune", cents)["tuning"] == pytest.approx(cents, abs=2)


def test_quiet_to_loud_in_db() -> None:
    assert numbers("drop", 6)["loudness_range"] == pytest.approx(6, abs=0.5)
    assert numbers()["loudness_range"] < 1


@pytest.mark.parametrize("notes", [1, 2, 4, 6])
def test_bass_notes_are_counted(notes: int) -> None:
    assert numbers("bass", notes)["bass_notes"] == pytest.approx(notes, abs=0.6)


def test_what_is_without_bass() -> None:
    d = numbers("gap", 32)
    assert d["without_bass"] == pytest.approx(1 / 3, abs=0.06)


def test_the_jump_to_the_drop_in_db() -> None:
    assert numbers("drop", 6)["drop_jump"] == pytest.approx(6, abs=0.5)
    assert numbers()["drop_jump"] < 0.5


@pytest.mark.parametrize(
    ("key", "less", "more", "least"),
    [
        ("pumping", ("", 0), ("pump", 6), 1),
        ("straight", ("broken", 0), ("", 0), 0.4),
        ("melodic", ("pad", 0.01), ("pad", 0.3), 0.3),
        ("harmony", ("", 0), ("chords", 0), 0.1),
        ("bass_fill", ("", 0), ("rumble", 0.3), 10),
        ("fast_notes", ("notes", 1), ("notes", 4), 0.3),
        ("clap", ("", 0), ("clap", 0.3), 0.1),
        ("punch", ("limit", 0), ("", 0), 4),
        ("syncope", ("stabs", 0), ("stabs", 0.75), 0.2),
        ("loop", ("varied", 0.4), ("", 0), 0.1),
        ("gate", ("", 0), ("chopped", 12), 2),
        ("kick_weight", ("pad", 0.4), ("pad", 0.02), 4),
        ("height", ("high", 1), ("high", 4), 0.8),
        ("pitched", ("pad", 0), ("", 0), 0.1),
        ("riser", ("", 0), ("riser", 40), 4),
        ("break_level", ("gap", 32), ("full gap", 32), 10),
    ],
)
def test_more_of_it_is_a_higher_number(
    key: str, less: tuple[str, float], more: tuple[str, float], least: float
) -> None:
    assert numbers(*more)[key] - numbers(*less)[key] > least


def test_without_beats_only_the_sound() -> None:
    d = character.measure(song(), RATE, [])
    assert {"sub", "air", "punch", "melodic"} <= set(d) and "swing" not in d
    assert character.measure(np.zeros(100, dtype="f4"), RATE, []) == {}
    assert character.measure(np.zeros(RATE * 60, dtype="f4"), RATE, []) == {}
    assert all(np.isfinite(v) for v in numbers().values())


def test_the_analyzer_and_its_names(tmp_path: Path) -> None:
    path = write(tmp_path / "ü.wav", song())
    found = CharacterAnalyzer().analyze(context(path, bpm=float(BPM))).extra
    wanted = {t.source[10:] for t in traits.TRAITS if t.source.startswith("character:")}
    assert wanted - set(found) == {"break_level"}  # this song has no break
    assert found["width"] == -60  # one channel
