"""Pick songs for a set and order them (M36, D-077). Pure: no database, no files.

Built on core/set_order.py: the same costs for neighbours and for the energy's course. Here most
songs stay out, so the search also tries other songs, not only other places.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence

import numpy as np

from cratewise.core import keys
from cratewise.core.set_order import (
    ENERGY,
    HALF_TEMPO,
    ROLE,
    ROLE_PLACES,
    SAME_ARTIST,
    SHAPE,
    TEMPO_JUMP,
    UNKNOWN,
    Matrix,
    Shape,
    Song,
    key_cost,
    tempo_change,
    transition_costs,
    wanted_energy,
)

POOL = 500  # songs compared with each other; from more, a fair choice is drawn
MAX_PLACES = 200
ARTIST_AGAIN = 0.4  # the same artist once more, anywhere in the set
SAME_KEY = 0.1  # as good as a neighbour on the wheel, so that a set doesn't stay in one key
# Another draft: the search is good enough to find the same set again, so every song and every step
# gets a little liking of its own, by chance.
LIKING, STEP_LIKING = 0.4, 0.1  # measured: more of it brings clashing keys
ROUNDS = 40_000  # or this many per place, for long sets
ROUNDS_PER_PLACE = 1_500


def pool(songs: Sequence[Song], needed: Sequence[int], seed: int, size: int = POOL) -> list[int]:
    """At most `size` songs, from calm to intense in fair shares, and all of `needed`."""
    if len(songs) <= size:
        return list(range(len(songs)))
    rng = random.Random(seed)
    must = set(needed)
    known = [i for i, s in enumerate(songs) if i not in must and s.energy is not None and s.key]
    rest = [
        i for i, s in enumerate(songs) if i not in must and not (s.energy is not None and s.key)
    ]
    known.sort(key=lambda i: songs[i].energy or 0)
    room = max(0, size - len(must))
    if len(known) > room:  # one from each of `room` equal stretches
        step = len(known) / room if room else 1
        known = [known[int((n + rng.random()) * step)] for n in range(room)]
    rng.shuffle(rest)
    return sorted({*must, *known, *rest[: room - len(known)]})


def _place_costs(songs: Sequence[Song], places: int, shape: Shape) -> Matrix:
    """[song, place], as `shape_costs`, but with the energy compared among all songs."""
    out = np.zeros((len(songs), places))
    if shape == "smooth" or places < 2:
        return out
    place = np.linspace(0, 1, places)
    if shape == "peak":
        for i, s in enumerate(songs):
            if s.role in ROLE_PLACES:
                out[i] = ROLE * np.abs(place - ROLE_PLACES[s.role])
    values = sorted(s.energy for s in songs if s.energy is not None)
    if len(values) < 2:
        return out
    wanted = wanted_energy(place, shape)
    for i, s in enumerate(songs):
        if s.energy is None:
            out[i] += SHAPE * UNKNOWN
        else:
            rank = np.searchsorted(values, s.energy, side="right") - 1
            out[i] += SHAPE * np.abs(rank / (len(values) - 1) - wanted)
    return out


def choose(
    songs: Sequence[Song],
    places: int,
    shape: Shape = "peak",
    kept: Mapping[int, int] | None = None,
    must: Sequence[int] = (),
    seed: int = 0,
    chance_share: float = 1.0,
) -> list[int]:
    """The songs' indexes for a set with this many places. `kept`: place -> song that stays there;
    `must`: songs that are in it, wherever they fit. Another seed gives another draft."""
    kept = dict(kept or {})
    must = [s for s in dict.fromkeys(must) if s not in kept.values()]
    places = max(min(places, len(songs)), len(kept) + len(must))
    # A place that no longer exists: the song goes where it fits.
    must += [s for p, s in kept.items() if p >= places]
    kept = {p: s for p, s in kept.items() if p < places}
    near = transition_costs(songs)
    code = {k: n for n, k in enumerate(dict.fromkeys(s.key for s in songs if s.key))}
    key = np.array([code[s.key] if s.key else -1 for s in songs])
    near += SAME_KEY * ((key[:, None] == key[None, :]) & (key[:, None] >= 0))
    there = _place_costs(songs, places, shape)
    if seed:
        chance = np.random.default_rng(seed)
        there += chance_share * LIKING * chance.random((len(songs), 1))
        by_step = np.triu(chance.random(near.shape), 1)
        near += chance_share * STEP_LIKING * (by_step + by_step.T)
    d: list[list[float]] = near.tolist()
    t: list[list[float]] = there.tolist()
    artist = [s.artist.casefold() for s in songs]
    rng = random.Random(seed)

    order: list[int] = [-1] * places
    for p, s in kept.items():
        order[p] = s
    for s in must:
        free = [p for p in range(places) if order[p] < 0]
        order[min(free, key=lambda p: t[s][p] + 0.01 * rng.random())] = s
    left = set(range(len(songs))) - set(order)
    for p in range(places):
        if order[p] >= 0:
            continue
        before = order[p - 1] if p else -1
        used = {artist[s] for s in order if s >= 0}

        def fits(s: int, p: int = p, before: int = before, used: set[str] = used) -> float:
            again = ARTIST_AGAIN if artist[s] and artist[s] in used else 0.0
            return t[s][p] + (d[before][s] if before >= 0 else 0.0) + again

        order[p] = min(sorted(left), key=fits)
        left.discard(order[p])

    free = [p for p in range(places) if p not in kept]
    if not free:
        return order
    fixed = set(must)
    out = sorted(left)
    count = Counter(artist[s] for s in order if artist[s])

    def around(p: int, s: int, but: int = -1) -> float:
        """What song `s` costs at place p. `but`: a neighbour's place counted elsewhere."""
        c = t[s][p]
        if p and p - 1 != but:
            c += d[order[p - 1]][s]
        if p + 1 < places and p + 1 != but:
            c += d[s][order[p + 1]]
        return c

    shaped = shape != "smooth"
    cost, best, best_cost = 0.0, order[:], 0.0
    hot, cold = 0.6, 0.01
    rounds = max(ROUNDS, ROUNDS_PER_PLACE * places)
    for step in range(rounds):
        heat = hot * (cold / hot) ** (step / rounds)
        p = free[rng.randrange(len(free))]
        a = order[p]
        if out and a not in fixed and rng.random() < 0.6:  # another song
            n = rng.randrange(len(out))
            b = out[n]
            change = around(p, b) - around(p, a)
            if artist[a] != artist[b]:
                change += ARTIST_AGAIN * ((count[artist[b]] > 0) if artist[b] else 0)
                change -= ARTIST_AGAIN * ((count[artist[a]] > 1) if artist[a] else 0)
            if change < 0 or rng.random() < math.exp(-change / heat):
                order[p], out[n] = b, a
                count[artist[b]] += 1
                count[artist[a]] -= 1
                cost += change
        elif rng.random() < 0.6:  # a stretch without kept songs is turned round
            q = min(places, p + 2 + int(rng.random() ** 2 * min(places - p, 60)))
            stretch = order[p:q]
            if len(stretch) < 2 or any(k in kept for k in range(p, q)):
                continue
            change = 0.0
            if p:
                change += d[order[p - 1]][stretch[-1]] - d[order[p - 1]][stretch[0]]
            if q < places:
                change += d[stretch[0]][order[q]] - d[stretch[-1]][order[q]]
            if shaped:
                for k, (new, old_song) in enumerate(zip(stretch[::-1], stretch, strict=True), p):
                    change += t[new][k] - t[old_song][k]
            if change < 0 or rng.random() < math.exp(-change / heat):
                order[p:q] = stretch[::-1]
                cost += change
        else:  # two change places
            q = free[rng.randrange(len(free))]
            if p == q:
                continue
            b = order[q]
            old = around(p, a, q) + around(q, b, p)
            order[p], order[q] = b, a  # neighbours keep the step between them: it has no direction
            change = around(p, b, q) + around(q, a, p) - old
            if change < 0 or rng.random() < math.exp(-change / heat):
                cost += change
            else:
                order[p], order[q] = a, b
        if cost < best_cost - 1e-9:
            best, best_cost = order[:], cost
    return best


# ---------------------------------------------------------------------- single steps


def hard(a: Song, b: Song) -> list[str]:
    """Why the step from a to b is a hard one: "key", "tempo"."""
    out = []
    if a.key and b.key and not keys.compatible(a.key, b.key):
        out.append("key")
    if a.bpm and b.bpm and tempo_change(a.bpm, b.bpm)[0] > TEMPO_JUMP:
        out.append("tempo")
    return out


def _step(a: Song, b: Song) -> float:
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
    return cost


def between(
    songs: Sequence[Song], before: Song | None, after: Song | None, like: Song | None = None,
    limit: int = 8,
) -> list[int]:  # fmt: skip
    """The songs that go best between two neighbours, the best first; one per artist.
    `like`: the song they'd replace; its energy is wanted."""
    costs = []
    for i, s in enumerate(songs):
        steps = [_step(before, s)] if before else []
        if after:
            steps.append(_step(s, after))
        cost = sum(steps) + (
            max(steps) if steps else 0.0
        )  # two fair steps beat a good and a bad one
        if like is not None and like.energy is not None:
            cost += SHAPE * (abs(s.energy - like.energy) if s.energy is not None else UNKNOWN)
        costs.append((cost, i))
    costs.sort()
    out: list[int] = []
    seen: set[str] = set()
    for _cost, i in costs:
        name = songs[i].artist.casefold()
        if name and name in seen:
            continue
        seen.add(name)
        out.append(i)
        if len(out) == limit:
            break
    return out
