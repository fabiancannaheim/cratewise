"""Suggest an order for the songs of a playlist (M32, D-061). Pure: no database, no files.

Two things count. How well neighbours go together (tempo, key, energy, sound, not the same
artist twice in a row), and, if the user picked a shape, whether the energy follows it. The
best order can't be computed for more than a few songs, so the search starts from a sensible
one and keeps trying small changes; the same playlist always gets the same answer.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from cratewise.core import keys

Shape = Literal["smooth", "build", "peak", "wind"]
MAX_SONGS = 1000
TEMPO_JUMP = 6.0  # %: what most DJs still pitch without the song sounding wrong

# What a poor transition costs. 1 = a clear key clash, or a tempo jump of TEMPO_JUMP.
UNKNOWN = 0.5
HALF_TEMPO = 0.3  # 87 into 174 works, but it's a trick, not the normal case
SAME_ARTIST = 0.6
ENERGY = 1.2
SOUND = 0.8
SHAPE = 2.0
ROLE = 0.8

# Where in a set these belong (0 = start, 1 = end); only used for the shape with a peak.
ROLE_PLACES = {
    "role:opener": 0.0, "role:warm up": 0.2, "role:build": 0.45, "role:peak": 0.75,
    "role:cool down": 0.9, "role:closing": 1.0,
}  # fmt: skip

Matrix = NDArray[np.float64]


@dataclass(frozen=True)
class Song:
    bpm: float | None = None
    key: str | None = None  # Camelot
    energy: float | None = None  # 0-1
    artist: str = ""
    role: str = ""  # the built-in set role, as in ROLE_PLACES
    sound: NDArray[np.float32] | None = None  # any length; only the direction counts


@dataclass(frozen=True)
class Quality:
    """What the user sees of an order."""

    key_clashes: int
    tempo_jumps: int
    artist_repeats: int
    energy_step: float | None  # the average difference between neighbours, 0-1


def tempo_change(a: float, b: float) -> tuple[float, bool]:
    """How many percent b is away from a, and whether that is at half or double time."""
    octaves = math.log2(b / a)
    whole = round(octaves)
    if abs(whole) > 1:
        whole = 0
    return (2 ** abs(octaves - whole) - 1) * 100, whole != 0


def key_cost(a: str | None, b: str | None) -> float:
    if not a or not b:
        return UNKNOWN
    if a == b:
        return 0.0
    if keys.compatible(a, b):
        return 0.1
    steps = min((int(a[:-1]) - int(b[:-1])) % 12, (int(b[:-1]) - int(a[:-1])) % 12)
    near = steps == 2 if a[-1] == b[-1] else steps == 1
    return 0.7 if near else 1.0


def transition_costs(songs: Sequence[Song]) -> Matrix:
    n = len(songs)
    out = np.zeros((n, n))
    for i, a in enumerate(songs):
        for j in range(i):
            b = songs[j]
            cost = key_cost(a.key, b.key)
            if a.bpm and b.bpm:
                percent, folded = tempo_change(a.bpm, b.bpm)
                cost += min(percent / TEMPO_JUMP, 4.0) + HALF_TEMPO * folded
            else:
                cost += UNKNOWN
            if a.energy is not None and b.energy is not None:
                cost += ENERGY * abs(a.energy - b.energy)
            if a.artist and a.artist.casefold() == b.artist.casefold():
                cost += SAME_ARTIST
            out[i, j] = out[j, i] = cost
    heard = [i for i, s in enumerate(songs) if s.sound is not None]
    if len(heard) > 1:
        v = np.stack([np.asarray(songs[i].sound, dtype=np.float64) for i in heard])
        v -= v.mean(axis=0)  # what all songs of the playlist share says nothing
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        out[np.ix_(heard, heard)] += SOUND * (1 - v @ v.T) / 2
    np.fill_diagonal(out, 0.0)
    return out


def _ranks(values: NDArray[np.float64]) -> NDArray[np.float64]:
    out = np.empty(len(values))
    out[np.argsort(values, kind="stable")] = np.linspace(0, 1, len(values))
    return out


def wanted_energy(place: NDArray[np.float64], shape: Shape) -> NDArray[np.float64]:
    """0-1 for places 0-1: rise, wind down, or up to three quarters and half way down again."""
    if shape == "build":
        return place
    if shape == "wind":
        return 1 - place
    return np.where(place <= 0.75, place / 0.75, 1 - (place - 0.75) * 2)


def shape_costs(songs: Sequence[Song], shape: Shape) -> Matrix:
    """[song, place]: how far the song's energy is from what the shape wants there. Compared
    inside the playlist, so a calm playlist has its peak too."""
    n = len(songs)
    out = np.zeros((n, n))
    if shape == "smooth" or n < 2:
        return out
    place = np.linspace(0, 1, n)
    if shape == "peak":
        for i, s in enumerate(songs):
            if s.role in ROLE_PLACES:
                out[i] = ROLE * np.abs(place - ROLE_PLACES[s.role])
    known = [i for i, s in enumerate(songs) if s.energy is not None]
    if len(known) < 2:
        return out
    wanted = wanted_energy(place, shape)
    energy = _ranks(np.array([songs[i].energy for i in known], dtype=np.float64))
    out[known] += SHAPE * np.abs(energy[:, None] - _ranks(wanted)[None, :])
    return out


def suggest(
    songs: Sequence[Song], shape: Shape = "smooth", keep_first: bool = False,
    keep_last: bool = False,
) -> list[int]:  # fmt: skip
    """The songs' indexes in the suggested order."""
    n = len(songs)
    if n > MAX_SONGS:
        raise ValueError(f"{MAX_SONGS} songs at most")
    lo, hi = int(keep_first), n - int(keep_last)  # places that may change
    if hi - lo < 2:
        return list(range(n))
    near, there = transition_costs(songs), shape_costs(songs, shape)
    best = list(range(n))  # what the user has is never made worse
    best_cost = _total(best, near, there)
    for start in {tuple(_nearest(near, there, lo, hi)), tuple(best)}:
        order, cost = _improve(list(start), near, there, lo, hi)
        if cost < best_cost - 1e-9:
            best, best_cost = order, cost
    return best


def _total(order: Sequence[int], near: Matrix, there: Matrix) -> float:
    o = np.asarray(order)
    return float(near[o[:-1], o[1:]].sum() + there[o, np.arange(len(o))].sum())


def _nearest(near: Matrix, there: Matrix, lo: int, hi: int) -> list[int]:
    """Place after place, the song that fits best there."""
    n = len(near)
    left = set(range(lo, hi))
    order = list(range(lo))
    while left:
        k = len(order)
        ids = np.array(sorted(left))
        cost = there[ids, k] + (near[order[-1], ids] if order else 0)
        pick = int(ids[int(np.argmin(cost))])
        order.append(pick)
        left.discard(pick)
    return order + list(range(hi, n))


def _improve(
    order: list[int], near: Matrix, there: Matrix, lo: int, hi: int
) -> tuple[list[int], float]:
    """Simulated annealing: turn a stretch round, or move a few songs elsewhere."""
    rng = random.Random(7)
    n = len(order)
    d, t = near.tolist(), there.tolist()
    shaped = bool(there.any())
    cost = _total(order, near, there)
    best, best_cost = order[:], cost
    rounds = min(60_000, 2_000 * (hi - lo))
    hot, cold = 0.6, 0.01
    for step in range(rounds):
        heat = hot * (cold / hot) ** (step / rounds)
        i = rng.randrange(lo, hi - 1)
        j = min(hi, i + 2 + int(rng.random() ** 2 * min(hi - i - 1, 80)))  # places i..j-1
        old = order[i:j]
        if rng.random() < 0.5 or len(old) < 3:
            new = old[::-1]
            c = 0
        else:  # the first or last 1-3 songs go to the other end of the stretch
            c = rng.randint(1, min(3, len(old) - 1))
            c = c if rng.random() < 0.5 else len(old) - c
            new = old[c:] + old[:c]
        change = 0.0
        if i > 0:
            change += d[order[i - 1]][new[0]] - d[order[i - 1]][old[0]]
        if j < n:
            change += d[new[-1]][order[j]] - d[old[-1]][order[j]]
        if c:  # turned round, the inside costs the same
            change += d[old[-1]][old[0]] - d[old[c - 1]][old[c]]
        if shaped:
            for k, (a, b) in enumerate(zip(new, old, strict=True), start=i):
                change += t[a][k] - t[b][k]
        if change < 0 or rng.random() < math.exp(-change / heat):
            order[i:j] = new
            cost += change
            if cost < best_cost - 1e-9:
                best, best_cost = order[:], cost
    return best, _total(best, near, there)


def quality(songs: Sequence[Song]) -> Quality:
    """Of songs in this order."""
    clashes = jumps = repeats = 0
    steps = []
    for a, b in pairwise(songs):
        clashes += bool(a.key and b.key and not keys.compatible(a.key, b.key))
        jumps += bool(a.bpm and b.bpm and tempo_change(a.bpm, b.bpm)[0] > TEMPO_JUMP)
        repeats += bool(a.artist and a.artist.casefold() == b.artist.casefold())
        if a.energy is not None and b.energy is not None:
            steps.append(abs(a.energy - b.energy))
    return Quality(clashes, jumps, repeats, sum(steps) / len(steps) if steps else None)
