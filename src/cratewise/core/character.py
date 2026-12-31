"""What a song's groove, sound and course are like, in numbers measured from the audio (D-098).

No models and no taste: every number has one right answer for a song made on purpose, and
tests/test_character.py makes such songs. Times are counted in beats of Cratewise's own grid, so
a song without a sure grid has only the numbers that need none.
"""

from __future__ import annotations

import itertools
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cratewise.core.audio import MAX_DECODE_SECONDS, resample
from cratewise.core.binaries import find_tool, no_window
from cratewise.core.lazy import load

VERSION = 2
RATE = 22050
FFT = 1024
HOP = 128  # 5.8 ms: swing is a matter of 10 to 40 ms
SLOTS = 48  # places within a beat: a sixteenth is 12, a triplet 16
FEWEST_BEATS = 64
EARLY_S = 0.017  # a sound enters the window before its middle
TUNED_LEAST = 0.12  # how much the tones have to agree on one tuning
QUIET_DB = 25.0  # bars this far below the loud ones say nothing about the groove
EPS = 1e-10

Signal = NDArray[np.float32]
Floats = NDArray[np.float64]


def _bands(x: Signal) -> tuple[Floats, Floats]:
    """Power of short moments (moments x frequencies), and the frequencies."""
    window = np.hanning(FFT).astype(np.float32)
    count = max(0, (len(x) - FFT) // HOP + 1)
    out = np.empty((count, FFT // 2 + 1), dtype=np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, FFT)[::HOP]
    for i in range(0, count, 4096):
        out[i : i + 4096] = np.abs(np.fft.rfft(frames[i : i + 4096] * window, axis=1)) ** 2
    return out, np.fft.rfftfreq(FFT, 1 / RATE)  # type: ignore[return-value]


def _db(power: Floats | np.float64) -> Floats:
    return np.asarray(10 * np.log10(np.maximum(power, EPS)), dtype=np.float64)


def _by_slot(line: Floats, beats: Floats) -> Floats:
    """A line over time, as beats x slots."""
    at = beats[:-1, None] + np.diff(beats)[:, None] * (np.arange(SLOTS) + 0.5) / SLOTS
    where = (at * RATE - FFT / 2) / HOP
    return np.interp(where.ravel(), np.arange(len(line)), line).reshape(at.shape)


def _tuning(low: Signal) -> tuple[float, float]:
    """How far (cents) the tones lie from 440 Hz, and how much they agree on that (0 to 1).
    A song at 432 Hz is at -32."""
    rate, n = RATE // 2, 16384
    fine = resample(low, RATE, rate)
    if len(fine) < n:
        return 0.0, 0.0
    steps = np.lib.stride_tricks.sliding_window_view(fine, n)[:: n // 2]
    size = np.abs(np.fft.rfft(steps * np.hanning(n).astype(np.float32), axis=1))
    first, last = np.searchsorted(np.fft.rfftfreq(n, 1 / rate), (180, 2200))
    size = size[:, first:last]
    # Tones stand out of what is around them; drums don't.
    groups = np.array_split(np.arange(size.shape[1]), 12)
    around = np.concatenate(
        [np.repeat(np.median(size[:, g], axis=1)[:, None], len(g), axis=1) for g in groups], axis=1
    )
    here = size[:, 1:-1]
    when, k = np.nonzero(
        (here > size[:, :-2]) & (here > size[:, 2:]) & (here > 8 * around[:, 1:-1])
    )
    if not len(k):
        return 0.0, 0.0
    k = k + 1
    log = np.log(size + 1e-9)
    left, middle, right = log[when, k - 1], log[when, k], log[when, k + 1]
    hz = (k + first + 0.5 * (left - right) / (left - 2 * middle + right)) * rate / n
    weight = np.sqrt(size[when, k])
    turn = np.exp(2j * np.pi * 12 * np.log2(hz / 440))  # one turn is one semitone
    mean = (weight * turn).sum() / weight.sum()
    return float(np.angle(mean) / (2 * np.pi) * 100), float(np.abs(mean))


def measure(x: Signal, rate: int, beats_s: Sequence[float]) -> dict[str, float]:
    low = resample(x, rate, RATE)
    if len(low) < 3 * RATE or float(np.abs(low).max()) < 1e-4:  # too short, or silence
        return {}
    power, hz = _bands(low)

    def band(a: float, b: float) -> Floats:
        first, last = np.searchsorted(hz, (a, b))
        return np.asarray(power[:, first:last].sum(axis=1), dtype=np.float64)

    out: dict[str, float] = {}
    total = band(20, 11025)
    loud = total > np.quantile(total, 0.9) * 10 ** (-QUIET_DB / 10)
    whole = float(total[loud].sum()) + EPS
    # -------------------------------------------------------------- the balance of the sound
    out["sub"] = float(_db(band(20, 65)[loud].sum() / whole))
    out["warmth"] = float(_db(band(150, 500)[loud].sum() / whole))
    out["presence"] = float(_db(band(1500, 5000)[loud].sum() / whole))
    out["air"] = float(_db(band(7000, 11025)[loud].sum() / whole))
    # Loudest moments against the usual level: a limiter takes this away.
    beat = low[: len(low) // 1102 * 1102].reshape(-1, 1102).astype(np.float64)
    rms, top_of = np.sqrt((beat**2).mean(axis=1)), np.abs(beat).max(axis=1)
    full = rms > np.quantile(rms, 0.9) * 10 ** (-QUIET_DB / 20)
    out["punch"] = float(
        20 * np.log10(np.quantile(top_of, 0.99) / (np.sqrt((rms[full] ** 2).mean()) + EPS) + EPS)
    )
    noisy = power[loud][::10, (hz > 1000) & (hz < 8000)].astype(np.float64) + EPS
    out["noise"] = float(np.mean(np.log10(noisy).mean(axis=1) - np.log10(noisy.mean(axis=1))) * 10)
    # From the quiet to the loud parts, over 3 seconds each.
    slow = np.convolve(total, np.ones(516) / 516, "valid")[::86]
    slow_db = _db(slow[slow > slow.mean() / 100])
    out["loudness_range"] = float(np.quantile(slow_db, 0.95) - np.quantile(slow_db, 0.1))
    # -------------------------------------------------------------- tones against drums
    load("scipy.ndimage")
    from scipy.ndimage import median_filter

    some = np.sqrt(power[::10, (hz > 150) & (hz < 6000)])
    held = median_filter(some, size=(7, 1), mode="nearest")
    hits = median_filter(some, size=(1, 17), mode="nearest")
    tones = float((some**2 * (held**2 / (held**2 + hits**2 + EPS))).sum())
    out["melodic"] = tones / (float((some**2).sum()) + EPS)
    octave = np.log2(hz[(hz > 150) & (hz < 6000)])
    out["height"] = float((held**2 @ octave).sum() / (float((held**2).sum()) + EPS))
    cents, agree = _tuning(low)
    out["pitched"] = agree
    if agree > TUNED_LEAST:
        out["tuning"] = cents
    beats = np.asarray(beats_s, dtype=np.float64)
    beats = beats[(beats >= 0) & (beats * RATE + FFT < len(low))]
    if len(beats) < FEWEST_BEATS:
        return out
    # -------------------------------------------------------------- groove, by place in the beat
    level = _by_slot(_db(total), beats).mean(axis=1)
    strong = level > np.quantile(level, 0.9) - 12

    def attacks(a: float, b: float) -> Floats:
        rise = np.diff(_db(band(a, b) + whole / loud.sum() * 1e-5), prepend=0)
        return _by_slot(np.maximum(rise, 0), beats - EARLY_S)

    low_power = band(30, 120)
    deep = np.sqrt(low_power)
    kicks = _by_slot(np.maximum(deep[4:] - deep[:-4], 0), beats + 2 * HOP / RATE)
    top = attacks(5000, 11025)
    bass_level = _by_slot(_db(low_power), beats).max(axis=1)
    with_kick = strong & (bass_level > np.quantile(bass_level, 0.9) - 9)
    # A straight beat has its strongest bass attack on the beat, a broken one often in between.
    k = kicks[with_kick]
    if len(k) >= FEWEST_BEATS // 2:
        near = np.r_[0:6, SLOTS - 5 : SLOTS]
        on, off = k[:, near].max(axis=1), k[:, 6 : SLOTS - 5].max(axis=1)
        out["straight"] = float(np.mean(on > off))
        out["off_beat_bass"] = float(np.median(off / (on + off + EPS)))
    shape = top[strong].mean(axis=0)
    floor = np.median(shape)
    places, sure = [], []
    for middle in (12, 36):
        part = np.arange(middle - 3, middle + 6)
        w = np.maximum(shape[part] - floor, 0)
        if w.max() > 0:
            best = int(w.argmax())
            around = slice(max(0, best - 1), best + 2)
            places.append(float((part[around] * w[around]).sum() / w[around].sum()) - middle)
            sure.append(float(w.max() / (shape.max() - floor + EPS)))
    if sure and max(sure) > 0.12:
        out["swing"] = float(np.average(places, weights=sure)) / 4  # 0 straight, 1 a triplet
    out["sixteenths"] = float(np.mean(sure)) if sure else 0.0

    def at(line: Floats, slot: int) -> float:
        return float(np.maximum(line[np.arange(slot - 2, slot + 3) % SLOTS], 0).max())

    hats = shape - floor
    out["off_beat_hats"] = at(hats, 24) / (at(hats, 24) + at(hats, 0) + EPS)
    triplet, even = at(hats, 16) + at(hats, 32), at(hats, 12) + at(hats, 36)
    out["triplets"] = triplet / (triplet + even + at(hats, 0) + EPS)
    # The clap: attacks in the middle on every second beat.
    middle_band = attacks(1200, 5000)[:, np.r_[0:5, SLOTS - 4 : SLOTS]].max(axis=1)
    pair = [np.median(middle_band[i::2][strong[i::2]]) for i in (0, 1) if strong[i::2].any()]
    out["clap"] = float(abs(pair[0] - pair[-1]) / (sum(pair) + EPS))
    every = attacks(200, 11025)[strong]
    peak = every > 0.35 * np.quantile(every.max(axis=1), 0.75)
    out["density"] = float((peak & ~np.roll(peak, 1, axis=1)).sum(axis=1).mean())
    # How much falls on the weak sixteenths, of what isn't a hi-hat.
    struck = attacks(150, 2500)[strong]
    four = np.array(
        [struck[:, np.arange(c - 3, c + 4) % SLOTS].max(axis=1).mean() for c in (0, 12, 24, 36)]
    )
    four = np.maximum(four - np.median(struck.mean(axis=0)), 0)
    out["syncope"] = float((four[1] + four[3]) / (four.sum() + EPS))
    # Tones chopped into sixteenths: their level goes up and down four times a beat.
    tones_db = _by_slot(_db(band(400, 2500)), beats)[strong]
    waves = np.abs(np.fft.rfft(tones_db - tones_db.mean(axis=1, keepdims=True), axis=1))
    out["gate"] = float(np.median(waves[:, 4]) * 2 / SLOTS)
    # The same drums and stabs in every bar.
    hit = np.concatenate([attacks(30, 150), attacks(150, 2500), attacks(2500, 11025)], axis=1)
    many = len(hit) // 4
    pattern = hit[: many * 4].reshape(many, -1)
    pattern = pattern - pattern.mean(axis=1, keepdims=True)
    pattern /= np.linalg.norm(pattern, axis=1, keepdims=True) + EPS
    full_bar = strong[: many * 4].reshape(many, 4).all(axis=1)
    alike = (pattern[1:] * pattern[:-1]).sum(axis=1)[full_bar[1:] & full_bar[:-1]]
    if len(alike):
        out["loop"] = float(np.median(alike))
    # -------------------------------------------------------------- the bass between the kicks
    under = _by_slot(_db(band(30, 130)), beats)
    if with_kick.sum() >= FEWEST_BEATS // 2:
        u = under[with_kick]
        out["bass_fill"] = float(np.median(np.median(u[:, 20:44], axis=1) - u.max(axis=1)))
        rest = _by_slot(_db(total - low_power), beats)[with_kick].mean(axis=1)
        kick_db = _by_slot(_db(low_power), beats)[with_kick][:, 2:10].max(axis=1)
        out["kick_weight"] = float(np.median(kick_db - rest))
    # -------------------------------------------------------------- ducking under the kick
    if with_kick.sum() >= FEWEST_BEATS // 2:
        rows = power[:, (hz > 250) & (hz < 4000)]
        groups = np.array_split(np.arange(rows.shape[1]), 12)
        duck, heard = [], []
        for g in groups:
            s = _by_slot(_db(rows[:, g].sum(axis=1).astype(np.float64)), beats)[with_kick]
            heard.append(float(np.median(s)))
            curve = np.median(s - s.mean(axis=1, keepdims=True), axis=0)
            # After the kick's click; the same place within a sixteenth, so hi-hats don't count.
            duck.append(float(np.quantile(curve[41:46], 0.3) - np.quantile(curve[17:22], 0.3)))
        out["pumping"] = float(
            np.median(np.array(duck)[np.argsort(heard)[-5:]])
        )  # where there is sound
    # -------------------------------------------------------------- the course, by bar
    edges = np.minimum(((beats * RATE) / HOP).astype(int), len(power) - 1)
    bars = edges[::4]
    if len(bars) < 17:
        return out
    cut = np.unique(np.geomspace(3, 500, 25).astype(int))
    seen = np.stack([power[a:b].mean(axis=0) for a, b in itertools.pairwise(bars)])
    spectrum = _db(np.add.reduceat(seen, cut, axis=1).astype(np.float64))
    volume = _db(seen.sum(axis=1).astype(np.float64))
    keep = volume > np.quantile(volume, 0.9) - QUIET_DB
    moved = spectrum - spectrum.mean(axis=1, keepdims=True)
    apart = [
        np.abs(moved[lag:] - moved[:-lag])[keep[lag:] & keep[:-lag]].mean() for lag in (4, 8, 16)
    ]
    out["change"] = float(np.mean(apart))
    centre = (seen @ np.log2(np.maximum(hz, 20))) / (seen.sum(axis=1) + EPS)
    out["filter"] = float(np.std(centre[keep]))
    jumps = [
        np.mean(volume[i : i + 4]) - np.mean(volume[i - 4 : i]) for i in range(8, len(volume) - 7)
    ]
    out["drop_jump"] = float(max(jumps, default=0.0))
    low_bar = _db(np.array([low_power[a:b].mean() for a, b in itertools.pairwise(bars)]))
    has_bass = low_bar > np.quantile(low_bar, 0.9) - 9
    smooth = np.convolve(has_bass, np.ones(3), "same") >= 2
    out["without_bass"] = float(np.mean(~smooth[keep]))
    # The strongest rise of the highs over 8 bars, and how full it is while the bass is away.
    highs = _db(seen[:, hz > 3000].sum(axis=1).astype(np.float64))
    line = np.arange(8) - 3.5
    climbs = [float(line @ highs[i : i + 8]) / 42 * 7 for i in range(4, len(highs) - 11)]
    out["riser"] = max(climbs, default=0.0)
    away = ~has_bass
    ends = min(8, len(away) // 8)  # intro and outro aren't breaks
    away[:ends] = away[-ends:] = False
    if away.sum() >= 4:
        above = _db(seen[:, hz > 200].sum(axis=1).astype(np.float64))
        out["break_level"] = float(np.median(above[away]) - np.median(above[has_bass]))
    ahead = np.convolve(volume, np.ones(8) / 8, "valid")
    out["peak_at"] = float(ahead.argmax() / max(1, len(ahead) - 1))
    # -------------------------------------------------------------- notes
    fine = resample(low, RATE, RATE // 4)
    n = 4096
    steps = np.lib.stride_tricks.sliding_window_view(fine, n)[:: n // 2]
    tone = np.abs(np.fft.rfft(steps * np.hanning(n), axis=1)) ** 2
    f = np.fft.rfftfreq(n, 4 / RATE)
    use = (f > 110) & (f < 2000)
    pitch = np.round(69 + 12 * np.log2(f[use] / 440)).astype(int) % 12
    chroma = np.stack([tone[:, use][:, pitch == p].sum(axis=1) for p in range(12)], axis=1)
    chroma = np.sqrt(chroma)
    chroma /= np.linalg.norm(chroma, axis=1, keepdims=True) + EPS
    mean = chroma.mean(axis=0)
    major = np.array([1, 0, 0.5, 0, 0.8, 0.4, 0, 0.9, 0, 0.5, 0, 0.3])
    minor = np.array([1, 0, 0.5, 0.8, 0, 0.4, 0, 0.9, 0.3, 0, 0.5, 0.1])
    fits = [max(np.corrcoef(np.roll(q, i), mean)[0, 1] for i in range(12)) for q in (major, minor)]
    out["major"] = float(fits[0] - fits[1])
    out["tension"] = float((chroma * np.roll(chroma, 1, axis=1)).sum(axis=1).mean())
    # Bass notes, in the second half of each beat, where the kick is over.
    lowest = (f > 36) & (f < 180)
    places_at = np.unique(
        ((beats[:-1] + 0.6 * np.diff(beats)) * RATE / 4 / (n // 2) - 1).astype(int)
    )
    places_at = places_at[(places_at >= 0) & (places_at < len(tone))]
    lows = tone[places_at][:, lowest]
    strength = lows.sum(axis=1)
    lows = lows[np.asarray(strength > 0.05 * np.quantile(strength, 0.9), dtype=bool)]
    loudest = np.asarray(f)[lowest][lows.argmax(axis=1)]
    names = np.round(69 + 12 * np.log2(loudest / 440)).astype(int) % 12
    portion = np.bincount(names, minlength=12) / len(names)
    out["bass_notes"] = float(np.exp(-(portion * np.log(portion + EPS)).sum()))
    # Notes that change quickly: how different the tones are from one sixteenth to the next.
    quick = (hz > 300) & (hz < 3000)
    edge = np.minimum(
        (
            (beats[:-1, None] + np.diff(beats)[:, None] * np.arange(4) / 4).ravel() * RATE / HOP
        ).astype(int),
        len(power) - 1,
    )
    edge = np.unique(edge)
    bit = np.sqrt(np.add.reduceat(power[: edge[-1] + 1, quick], edge[:-1], axis=0))
    bit = np.maximum(bit - median_filter(bit, size=(1, 9), mode="nearest"), 0)  # only tones
    size = np.linalg.norm(bit, axis=1)
    bit /= size[:, None] + EPS
    both = (size[1:] > 0.2 * np.quantile(size, 0.9)) & (size[:-1] > 0.2 * np.quantile(size, 0.9))
    out["fast_notes"] = float(1 - np.median((bit[1:] * bit[:-1]).sum(axis=1)[both]))
    # A filter that opens and closes: the middle of the tones moves within a bar.
    centre16 = (bit**2 @ np.log2(hz[quick])) / ((bit**2).sum(axis=1) + EPS)
    groups16 = centre16[: len(centre16) // 16 * 16].reshape(-1, 16)
    smooth16 = (groups16[:, :-2] + groups16[:, 1:-1] + groups16[:, 2:]) / 3
    out["acid"] = float(
        np.median(np.quantile(smooth16, 0.9, axis=1) - np.quantile(smooth16, 0.1, axis=1))
    )
    step = max(1, round(float(np.median(np.diff(beats))) * 4 * RATE / 4 / (n // 2)))
    out["harmony"] = float(1 - (chroma[step:] * chroma[:-step]).sum(axis=1).mean())
    return out


_RMS = re.compile(r"RMS level dB:\s+(-?[\d.]+|-inf)")


def width(path: Path) -> float | None:
    """How much louder (dB) the sides are than the middle, above the bass. Mono: -60."""
    ffmpeg = find_tool("ffmpeg")
    if ffmpeg is None:
        return None
    args = [
        str(ffmpeg), "-hide_banner", "-nostdin", "-nostats", "-v", "info",
        "-t", str(MAX_DECODE_SECONDS), "-i", str(path), "-map", "0:a:0",
        "-af", "aformat=channel_layouts=stereo,highpass=f=200,"
        "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0-0.5*c1,"
        "astats=measure_perchannel=RMS_level:measure_overall=none",
        "-f", "null", "-",
    ]  # fmt: skip
    try:
        run = subprocess.run(args, capture_output=True, timeout=180, check=False, **no_window())
    except subprocess.TimeoutExpired:
        return None
    levels = [
        -120.0 if v == "-inf" else float(v)
        for v in _RMS.findall(run.stderr.decode("utf-8", "replace"))
    ]
    if run.returncode != 0 or len(levels) != 2 or levels[0] <= -100:
        return None
    return max(-60.0, levels[1] - levels[0])
