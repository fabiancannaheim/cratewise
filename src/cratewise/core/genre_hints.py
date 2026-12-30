"""Genre questions from the user's own library (M24, D-054).

A track that is only "Electronic", or has no genre, is compared with tracks whose genre is
known: another copy of the song, its album, the artist, the label, and the tracks that sound
most like it. The first of these with a clear majority becomes a question on Review, never an
answer. Once the user has confirmed some songs, what those teach (`genre_learner.py`)
goes before artist, label and sound. Measured on 466 known tracks of the test copy: exactly
right for 96 % (album), 64 % (label), 53 % (artist) and 66 % (sound), and in the right family
for 95 % or more.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import numpy as np

from cratewise.core import genre_learner, genres, sound_map, yardstick
from cratewise.core.genres import LIBRARY, normalize
from cratewise.core.values import is_junk
from cratewise.db import transaction, utc_now

SHARE = 0.6  # of the songs that must agree
NEAREST, NEAREST_SHARE = 9, 0.5  # the same for "sounds like"
_POOL = 40  # looked at to find NEAREST different songs
_BLOCK = 1024

# why -> how many different songs it takes, how sure
RULES = {"copy": (1, 0.9), "album": (1, 0.9), "artist": (2, 0.6), "label": (2, 0.6)}
SOUND_SURE = 0.6


@dataclass(frozen=True)
class _Track:
    id: int
    song: str  # the title without its mix: copies and remixes don't count twice
    keys: dict[str, str]  # why -> what it must share
    shown: frozenset[int]


def _tracks(conn: sqlite3.Connection) -> dict[int, _Track]:
    shown: dict[int, set[int]] = defaultdict(set)
    for tid, g in conn.execute("SELECT track_id, genre_id FROM track_genres WHERE shown = 1"):
        shown[tid].add(g)
    out = {}
    for r in conn.execute(
        "SELECT id, artist, title, mix, album, label, filename FROM tracks WHERE status = 'present'"
    ):
        artist = "" if is_junk("artist", r["artist"]) else normalize(r["artist"])
        title = "" if is_junk("title", r["title"]) else normalize(r["title"])
        album = "" if is_junk("album", r["album"]) else normalize(r["album"])
        keys = {
            "copy": f"{artist}|{title}|{normalize(r['mix'] or '')}" if artist and title else "",
            # Album names such as "Remixes" repeat, so the label or the artist must fit too.
            "album": f"{album}|{normalize(r['label'] or '') or artist}" if album else "",
            "artist": artist,
            "label": "" if is_junk("label", r["label"]) else normalize(r["label"]),
        }
        out[r["id"]] = _Track(
            r["id"], title or f"#{r['id']}", keys, frozenset(shown.get(r["id"], ()))
        )
    return out


def _majority(votes: Iterable[_Track], least: int, share: float) -> int | None:
    """The genre most songs have. Each song has one vote, split over its genres and files."""
    songs: dict[str, list[_Track]] = defaultdict(list)
    for t in votes:
        songs[t.song].append(t)
    if len(songs) < least:
        return None
    count: Counter[int] = Counter()
    for files in songs.values():
        for t in files:
            for g in t.shown:
                count[g] += 1 / len(t.shown) / len(files)  # type: ignore[assignment]
    best, n = max(count.items(), key=lambda x: (x[1], -x[0]))
    return best if n >= share * len(songs) else None


def _by_sound(
    conn: sqlite3.Connection,
    ask: list[_Track],
    known: dict[int, _Track],
    fits: Callable[[_Track, int], bool],
    checkpoint: Callable[[], None] | None,
) -> dict[int, int]:
    ids, vectors = sound_map.embeddings(conn)
    at = {int(t): i for i, t in enumerate(ids)}
    mine = [t for t in ask if t.id in at]
    pool = [known[int(t)] for t in ids if int(t) in known]
    if not mine or len(pool) < NEAREST:
        return {}
    matrix = vectors[[at[t.id] for t in pool]]
    out: dict[int, int] = {}
    for start in range(0, len(mine), _BLOCK):
        if checkpoint:
            checkpoint()
        chunk = mine[start : start + _BLOCK]
        scores = vectors[[at[t.id] for t in chunk]] @ matrix.T
        k = min(_POOL, len(pool))
        near = np.argpartition(-scores, k - 1, axis=1)[:, :k]
        for row, t in enumerate(chunk):
            seen: dict[str, _Track] = {}
            for i in near[row][np.argsort(-scores[row][near[row]])]:
                other = pool[int(i)]
                if other.song != t.song:
                    seen.setdefault(other.song, other)
                if len(seen) == NEAREST:
                    break
            g = _majority(seen.values(), NEAREST, NEAREST_SHARE)
            if g is not None and fits(t, g):
                out[t.id] = g
    return out


def suggest(conn: sqlite3.Connection, checkpoint: Callable[[], None] | None = None) -> int:
    """Ask again for every track without a real genre. Returns how many questions there are."""
    tree = genres.load_tree(conn)
    tracks = _tracks(conn)
    answered = {
        r[0]
        for r in conn.execute(
            "SELECT track_id FROM track_genres WHERE source = 'user' AND status = 'accepted'"
        )
    }
    rejected: dict[int, set[int]] = defaultdict(set)
    for tid, g in conn.execute(
        "SELECT track_id, genre_id FROM track_genres WHERE source = 'user' AND status = 'rejected'"
    ):
        rejected[tid].add(g)
    unseen = yardstick.hidden(conn)  # what measures the suggestions must not teach them
    known: dict[int, _Track] = {}
    ask: list[_Track] = []
    for t in tracks.values():
        if genres.too_general(tree, t.shown):
            if t.id not in answered:
                ask.append(t)
        elif t.id not in unseen:
            known[t.id] = t

    def fits(t: _Track, g: int) -> bool:
        if any(g == no or tree.is_ancestor(no, g) for no in rejected.get(t.id, ())):
            return False
        return not t.shown or any(tree.is_ancestor(s, g) for s in t.shown)

    groups: dict[tuple[str, str], list[_Track]] = defaultdict(list)
    for t in known.values():
        for why, key in t.keys.items():
            if key:
                groups[why, key].append(t)
    found: dict[int, tuple[int, str, float]] = {}
    for t in ask:
        for why, (least, sure) in RULES.items():
            votes = groups.get((why, t.keys[why]), ())
            if why != "copy":
                votes = [v for v in votes if v.song != t.song]
            g = _majority(votes, least, SHARE) if votes else None
            if g is not None and fits(t, g):
                found[t.id] = (g, why, sure)
                break
    # What the user's own answers teach comes after the copy and the album (D-123).
    by_id = {t.id: t for t in ask}
    open_ = [t.id for t in ask if t.id not in found or found[t.id][1] not in ("copy", "album")]
    taught = genre_learner.guess(
        conn, open_, unseen, lambda g: genres.too_general(tree, [g]), checkpoint
    )
    for tid, g in taught.items():
        if fits(by_id[tid], g):
            found[tid] = (g, "answers", genre_learner.SURE)
    left = [t for t in ask if t.id not in found]
    for tid, g in _by_sound(conn, left, known, fits, checkpoint).items():
        found[tid] = (g, "sound", SOUND_SURE)

    now = utc_now()
    with transaction(conn):
        before = {
            r[0]
            for r in conn.execute("SELECT track_id FROM track_genres WHERE source = ?", (LIBRARY,))
        }
        conn.execute("DELETE FROM track_genres WHERE source = ?", (LIBRARY,))
        conn.executemany(
            "INSERT INTO track_genres (track_id, genre_id, source, raw_name, confidence, status,"
            " shown, created_at) SELECT id, ?, ?, ?, ?, 'review', 0, ? FROM tracks WHERE id = ?",
            [(g, LIBRARY, why, sure, now, tid) for tid, (g, why, sure) in found.items()],
        )
        # Drops what no longer fits, and the weaker question of the sound models.
        genres.recompute(conn, before | set(found))
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM track_genres WHERE source = ?", (LIBRARY,)
            ).fetchone()[0]
        )
