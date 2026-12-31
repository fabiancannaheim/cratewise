"""Genres learned from the user's own answers (D-123).

A song is compared with the songs whose genre the user has confirmed: by its sound, its tempo,
its artist, and the words its file and Discogs use. None of these decides alone, and what a word
means to this user is learned too ("House" on Discogs is Tech House here, Deep House there).

Ridge regression in its dual form: only likenesses between songs are needed, so thousands of
artists and words cost nothing. Every genre weighs the same, however many songs it has.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import sound_map

Floats = NDArray[np.floating[Any]]
Ints = NDArray[np.int64]

HINT = 0.5  # what each hint weighs beside the sound (1); set once, not tuned (D-123)
SMOOTH = 0.3
ANSWERS = 30  # confirmed songs it takes: below that the rules of genre_hints know more
SONGS = 3  # of one genre, to know it
NEWEST = 3000  # answers learned from; more would only take longer
# Measured on the yardstick: with this lead half the songs get a question, 92 % of them right. Songs
# of a genre never taught get a wrong one in 16 % (46 % with half the lead).
LEAD = 0.2
SURE = 0.9
NEAR = 0.4  # how much its three nearest judged songs must be like it
_BLOCK = 1024
_BPM = np.arange(60, 200, 6, dtype=np.float32)
HINTS = ("tempo", "artist", "words")


@dataclass(frozen=True)
class Songs:
    """What is known about songs, one row each, beside their genre."""

    sound: Floats  # length 1, or 0 when not analyzed
    tempo: Floats
    artist: list[frozenset[str]]
    words: list[frozenset[str]]

    def take(self, rows: Ints) -> Songs:
        at = rows.tolist()
        return Songs(
            self.sound[rows],
            self.tempo[rows],
            [self.artist[i] for i in at],
            [self.words[i] for i in at],
        )


def tempo_shape(bpm: Sequence[float | None]) -> Floats:
    """Soft steps of 6 BPM, so that 122 and 124 are alike and 122 and 140 are not."""
    b = np.array([x or 0 for x in bpm], dtype=np.float32)[:, None]
    x = np.exp(-(((b - _BPM) / 6) ** 2) / 2) * (b > 0)
    return np.asarray(x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9))


Facts = tuple[dict[int, tuple[float | None, str | None]], dict[int, set[str]]]


def facts(conn: sqlite3.Connection) -> Facts:
    """Tempo and artist of every song, and the words its file and Discogs use."""
    row = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, bpm, artist FROM tracks")}
    words: dict[int, set[str]] = defaultdict(set)
    for tid, source, raw in conn.execute(
        "SELECT track_id, source, raw_name FROM track_genres"
        " WHERE source IN ('tag', 'discogs') AND raw_name IS NOT NULL"
    ):
        words[tid].add(f"{source}:{raw.casefold()}")
    return row, words


def about(known: Facts, ids: Sequence[int], sound: Floats) -> Songs:
    """`sound`: one centred vector of length 1 per id."""
    row, words = known
    return Songs(
        sound,
        tempo_shape([row[i][0] for i in ids]),
        [frozenset({(row[i][1] or "").casefold()} - {""}) for i in ids],
        [frozenset(words.get(i, ())) for i in ids],
    )


def _shared(a: list[frozenset[str]], b: list[frozenset[str]]) -> Floats:
    """How much two sets have in common: 1 the same, 0 nothing."""
    where: dict[str, list[int]] = defaultdict(list)
    for j, s in enumerate(b):
        for w in s:
            where[w].append(j)
    size = np.array([max(1, len(s)) for s in b], dtype=np.float32)
    out = np.zeros((len(a), len(b)), np.float32)
    for i, s in enumerate(a):
        for w in s:
            out[i, where.get(w, [])] += 1
        out[i] /= np.sqrt(max(1, len(s)) * size)
    return out


def likeness(a: Songs, b: Songs, hints: Sequence[str] = HINTS) -> Floats:
    k = a.sound @ b.sound.T
    if "tempo" in hints:
        k = k + HINT * (a.tempo @ b.tempo.T)
    if "artist" in hints:
        k = k + HINT * _shared(a.artist, b.artist)
    if "words" in hints:
        k = k + HINT * _shared(a.words, b.words)
    return np.asarray(k)


@dataclass(frozen=True)
class Learned:
    songs: Songs
    weights: Floats
    hints: Sequence[str]

    def scores(self, songs: Songs) -> Floats:
        """How well every genre fits, one row per song."""
        return self.fits(songs)[0]

    def fits(self, songs: Songs) -> tuple[Floats, Floats]:
        """The scores, and how much the three nearest judged songs are like each song."""
        k = likeness(songs, self.songs, self.hints)
        near = np.sort(k, axis=1)[:, -3:].mean(1) if k.size else np.zeros(len(k))
        return np.asarray(k @ self.weights), np.asarray(near)


def learn(songs: Songs, said: Floats, hints: Sequence[str] = HINTS) -> Learned:
    """`said`: one row per song, its share in every genre (1 in all)."""
    said = said.astype(np.float64)
    even = said @ (1 / np.sqrt(np.maximum(said.sum(0), 1)))[:, None]
    k = likeness(songs, songs, hints) * even * even.T
    a = np.linalg.solve(k + SMOOTH * np.eye(len(said)), (said - 1 / said.shape[1]) * even)
    return Learned(songs, (a * even).astype(np.float32), hints)


def answers(
    conn: sqlite3.Connection, unseen: set[int], general: Callable[[int], bool]
) -> tuple[list[int], list[int], Floats] | None:
    """Songs the user has judged, the genres that can be learned, and what was said of each song.

    The last column is "something else": genres with too few songs to know them, so that a song
    of theirs isn't pressed into one of the others. A song that only got a "no" counts evenly for
    everything but that genre. None: not enough answers yet."""
    yes: dict[int, list[int]] = defaultdict(list)
    no: dict[int, set[int]] = defaultdict(set)
    for tid, g, status in conn.execute(
        "SELECT tg.track_id, tg.genre_id, tg.status FROM track_genres tg JOIN tracks t"
        " ON t.id = tg.track_id AND t.status = 'present' WHERE tg.source = 'user'"
        " AND tg.status IN ('accepted', 'rejected') ORDER BY tg.created_at DESC, tg.track_id"
    ):
        if tid in unseen:
            continue
        if status == "rejected":
            no[tid].add(g)
        elif not general(g):
            yes[tid].append(g)
    yes = dict(list(yes.items())[:NEWEST])
    often = Counter(g for gs in yes.values() for g in gs)
    known = sorted(g for g, n in often.items() if n >= SONGS)
    if len(yes) < ANSWERS or len(known) < 2:
        return None
    column = {g: i for i, g in enumerate(known)}
    other = len(known)
    only_no = [t for t, gs in no.items() if t not in yes and any(g in column for g in gs)]
    songs = [*yes, *only_no[: NEWEST - len(yes)]]
    said = np.zeros((len(songs), other + 1))
    for i, t in enumerate(songs):
        if t in yes:
            for g in yes[t]:
                said[i, column.get(g, other)] += 1
        else:
            said[i] = [g not in no[t] for g in (*known, None)]
    said /= said.sum(1, keepdims=True)
    if not said[:, other].any():
        said = said[:, :other]
    return songs, known, said


def guess(
    conn: sqlite3.Connection,
    ask: Sequence[int],
    unseen: set[int],
    general: Callable[[int], bool],
    checkpoint: Callable[[], None] | None = None,
) -> dict[int, int]:
    """song -> the genre the user would probably say. Doubtful songs are left out."""
    judged = answers(conn, unseen, general)
    if judged is None or not ask:
        return {}
    songs, known, said = judged
    ids, vectors = sound_map.embeddings(conn)
    at = {int(t): i for i, t in enumerate(ids)}
    mean = vectors.mean(0) if len(ids) else 0
    known_facts = facts(conn)

    def row(tids: Sequence[int]) -> Songs:
        x = np.zeros((len(tids), vectors.shape[1]), np.float32)
        have = [i for i, t in enumerate(tids) if t in at]
        x[have] = vectors[[at[tids[i]] for i in have]] - mean
        x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
        return about(known_facts, tids, x)

    learned = learn(row(songs), said)
    heard = [t for t in ask if t in at]  # without the sound it would be guessing
    out = {}
    for start in range(0, len(heard), _BLOCK):
        if checkpoint:
            checkpoint()
        part = heard[start : start + _BLOCK]
        scores, near = learned.fits(row(part))
        clear = (lead(scores) >= LEAD) & (near >= NEAR)
        for t, b, yes in zip(part, scores.argmax(1).tolist(), clear.tolist(), strict=True):
            if yes and b < len(known):
                out[t] = known[b]
    return out


def lead(scores: Floats) -> Floats:
    """How far the best genre is ahead of the second: how sure this is."""
    top = np.sort(scores, axis=1)
    return np.asarray(top[:, -1] - top[:, -2])
