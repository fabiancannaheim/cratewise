"""Learn from the user's ear (D-108, D-111): which of two songs is darker, more peak time, ...?

Comparing two songs is easier and steadier than giving marks. From the answers comes a scale for
the whole library: every song gets a number so that the chosen one of a pair lies higher
(Bradley-Terry), and that number is a weighted sum of what is known about the song.

Pairs come from all kinds of songs, small ones too, and every second one has a song the user named
as an example (D-154). How good the scale is gets measured honestly: an answer is only ever compared
with what was learned from the *other* answers, without any pair that has one of its songs.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from cratewise.core import traits
from cratewise.core.matching import fold
from cratewise.db import transaction, utc_now

if TYPE_CHECKING:  # NumPy takes long to load, and isn't needed to start the program
    import numpy as np
    from numpy.typing import NDArray

    Floats = NDArray[np.float64]

ENOUGH = 30  # answers before anything is said about them
FEWEST_SONGS = 20
AGAIN_EVERY = 10  # one in so many questions is an old one with its sides changed
AGAIN_FROM = 20
MOST_EXAMPLES = 20
FOLDS = 10
SOUNDS = 32  # directions of the sound models' numbers
TRAITS = 0.3  # how much the single attributes count beside sound, tempo, energy and the guess
RIDGE = 0.5  # how much has to speak for a weight; from real answers and simulated ears (D-112)
TRIES = 5  # parts the answers are cut into to choose a way
SHORT_S, LONG_S = 40, 20 * 60  # no jingles, no mixes


class EarError(ValueError):
    """Worded for the user."""


@dataclass(frozen=True)
class Scale:
    key: str
    name: str
    question: str
    low: str  # the words at both ends
    high: str
    trait: str | None = None  # the attribute that guesses the same today
    rules: tuple[str, str] | None = None  # or the two labels, low and high
    own: bool = False

    @property
    def dim(self) -> str:
        """Its name among everything songs are measured by."""
        return "peak_time" if self.key == "peak" else f"ear_{self.key}"

    @property
    def shown(self) -> str:
        if self.own:
            return self.name
        return "Your peak time" if self.key == "peak" else f"{self.name}, by your ear"


_PEAK = Scale(
    "peak", "Peak time", "Which one is more peak time?", "warm-up", "peak time",
    rules=("role:warm up", "role:peak"),
)  # fmt: skip
# What the sound models only guess. Measured things (tempo, swing, the kick) need no ear.
_ASK = {
    "danceability": "is more danceable", "valence": "is more cheerful",
    "arousal": "is more exciting",
    "party": "fits a party better", "happy": "is happier", "sad": "is sadder",
    "relaxed": "is more relaxed", "aggressive": "is more aggressive", "dark": "is darker",
    "dreamy": "is dreamier", "emotional": "is more emotional", "groovy": "is groovier",
}  # fmt: skip
SCALES = {
    _PEAK.key: _PEAK,
    **{
        t.key: Scale(t.key, t.name, f"Which one {_ASK[t.key]}?", t.low, t.high, trait=t.key)
        for t in traits.FEEL
    },
}
MOST_OWN = 30
MOST_NAME, MOST_WORD = 40, 24


def _own(row: sqlite3.Row) -> Scale:
    ask = f"Which one is more “{row['high']}”?"
    return Scale(row["key"], row["name"], ask, row["low"], row["high"], own=True)


def scales(conn: sqlite3.Connection) -> list[Scale]:
    """Everything that can be asked: the user's own first."""
    own = conn.execute("SELECT * FROM ear_scales ORDER BY created_at, key")
    return [*map(_own, own), *SCALES.values()]


def _scale(conn: sqlite3.Connection, key: str) -> Scale:
    if key in SCALES:
        return SCALES[key]
    row = conn.execute("SELECT * FROM ear_scales WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise LookupError("There is no such question.")
    return _own(row)


def overview(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    counts = dict(conn.execute("SELECT scale, COUNT(*) FROM comparisons GROUP BY scale").fetchall())
    return [
        {
            "key": s.key, "name": s.name, "low": s.low, "high": s.high, "own": s.own,
            "answers": counts.get(s.key, 0), "used": in_use(conn, s.key),
        }
        for s in scales(conn)
    ]  # fmt: skip


def _word(text: str, most: int, otherwise: str = "") -> str:
    return " ".join(text.split())[:most].strip() or otherwise


def add(conn: sqlite3.Connection, name: str, low: str = "", high: str = "") -> str:
    """A question of the user's own. Without words for its ends, the name says it."""
    name = _word(name, MOST_NAME)
    if not name:
        raise EarError("It needs a name.")
    have = scales(conn)
    if fold(name) in {fold(s.name) for s in have}:
        raise EarError(f"There is already “{name}”.")
    own = [int(s.key[3:]) for s in have if s.own]
    if len(own) >= MOST_OWN:
        raise EarError(f"More than {MOST_OWN} of your own aren't possible. Delete one first.")
    key = f"own{max(own, default=0) + 1}"
    ends = (_word(low, MOST_WORD, "not at all"), _word(high, MOST_WORD, _word(name, MOST_WORD)))
    with transaction(conn):
        conn.execute("INSERT INTO ear_scales VALUES (?, ?, ?, ?, ?)", (key, name, *ends, utc_now()))
    return key


def remove(conn: sqlite3.Connection, key: str) -> None:
    """One of the user's own, with its answers."""
    if not _scale(conn, key).own:
        raise EarError("Only questions of your own can be deleted.")
    with transaction(conn):
        for table in ("comparisons", "track_ears", "kept_comparisons", "ear_examples"):
            conn.execute(f"DELETE FROM {table} WHERE scale = ?", (key,))
        conn.execute("DELETE FROM settings WHERE key = ?", (_setting(key),))
        conn.execute("DELETE FROM ear_scales WHERE key = ?", (key,))


# ------------------------------------------------------------------------ questions


_FIT = "status = 'present' AND bpm IS NOT NULL AND duration_s BETWEEN ? AND ?"


def _songs(conn: sqlite3.Connection) -> list[int]:
    return [
        int(r[0])
        for r in conn.execute(f"SELECT id FROM tracks WHERE {_FIT} ORDER BY id", (SHORT_S, LONG_S))
    ]


def _fits(conn: sqlite3.Connection, *ids: int) -> bool:
    return all(
        conn.execute(
            f"SELECT 1 FROM tracks WHERE id = ? AND {_FIT}", (i, SHORT_S, LONG_S)
        ).fetchone()
        for i in ids
    )


# A kind of song: its genre and its tempo in steps of 12 BPM, as in 96 to 108.
_KIND = "genre_names, CAST(bpm / 12 AS INTEGER)"


_PRIME = 2_147_483_647


def _draw(conn: sqlite3.Connection, used: set[int], rng: random.Random) -> list[int] | None:
    """Two songs; ones not asked about yet teach more. First a kind is drawn, then a song in it, and
    a kind with four times the songs comes only twice as often. Drawn just by chance, a small one
    would hardly ever be asked about: 16 slow house songs of 2,150 never were (D-154)."""
    for new in (" AND id NOT IN (SELECT value FROM json_each(?))", " AND ? IS NOT NULL"):
        about = (SHORT_S, LONG_S, json.dumps(sorted(used)))
        kinds = conn.execute(
            # One pass: with max(), SQLite takes `id` from the row that has it, here one by chance.
            f"SELECT {_KIND}, count(*), id, max((id * ? + ?) % {_PRIME}) FROM tracks"
            f" WHERE {_FIT}{new} GROUP BY 1, 2 ORDER BY 1, 2",
            (rng.randrange(1, _PRIME), rng.randrange(_PRIME), *about),
        ).fetchall()
        if sum(k[2] for k in kinds) >= FEWEST_SONGS:
            break
    else:
        return None
    weights = [k[2] ** 0.5 for k in kinds]
    one = rng.choices(kinds, weights)[0]
    while (two := rng.choices(kinds, weights)[0]) is one:
        if one[2] > 1:  # two of the same kind: another song of it
            i = conn.execute(
                f"SELECT id FROM tracks WHERE {_FIT}{new} AND genre_names IS ?"
                " AND CAST(bpm / 12 AS INTEGER) IS ? AND id != ? ORDER BY id LIMIT 1 OFFSET ?",
                (*about, one[0], one[1], one[3], rng.randrange(one[2] - 1)),
            ).fetchone()[0]
            return [int(one[3]), int(i)]
    return [int(one[3]), int(two[3])]


def _example(conn: sqlite3.Connection, key: str, rng: random.Random) -> int | None:
    """One of the user's own examples, the least asked one."""
    asked = conn.execute(
        "SELECT e.track_id, (SELECT count(*) FROM comparisons c WHERE c.scale = e.scale"
        " AND e.track_id IN (c.left_id, c.right_id)) FROM ear_examples e"
        f" JOIN tracks t ON t.id = e.track_id WHERE e.scale = ? AND {_FIT}",
        (key, SHORT_S, LONG_S),
    ).fetchall()
    least = min((r[1] for r in asked), default=0)
    pool = [int(r[0]) for r in asked if r[1] == least]
    return rng.choice(pool) if pool else None


def ask(conn: sqlite3.Connection, key: str, rng: random.Random | None = None) -> dict[str, Any]:
    """How far the user is, and the next two songs."""
    from cratewise.core.sound_map import song_names

    scale = _scale(conn, key)
    rng = rng or random.Random()
    rows = conn.execute(
        "SELECT left_id, right_id, answer, again FROM comparisons WHERE scale = ? ORDER BY id",
        (scale.key,),
    ).fetchall()
    about = {"key": key, "name": scale.name, "question": scale.question, "own": scale.own}
    about |= {"low": scale.low, "high": scale.high, "dim": scale.dim, "shown": scale.shown}
    out: dict[str, Any] = {"answers": len(rows), "enough": ENOUGH, "about": about, "pair": None}
    out["examples"] = _described(conn, _examples(conn, key))
    few = conn.execute(
        f"SELECT count(*) FROM (SELECT 1 FROM tracks WHERE {_FIT} LIMIT {FEWEST_SONGS})",
        (SHORT_S, LONG_S),
    )
    if few.fetchone()[0] < FEWEST_SONGS:
        return out
    if len(rows) >= AGAIN_FROM and (len(rows) + 1) % AGAIN_EVERY == 0:
        done = {frozenset(r[:2]) for r in rows if r["again"]}
        old = [
            r
            for r in rows[:-AGAIN_EVERY]
            if not r["again"]
            and r["answer"] != "same"
            and frozenset(r[:2]) not in done
            and _fits(conn, r["left_id"], r["right_id"])
        ]
        if old:
            r = rng.choice(old)
            return {**out, "pair": _described(conn, (r["right_id"], r["left_id"]))}
    asked = {frozenset(r[:2]) for r in rows}
    used = {i for r in rows for i in r[:2]}
    own = _example(conn, key, rng) if len(rows) % 2 == 0 else None
    for _ in range(50):
        two = _draw(conn, used, rng)
        if two is None:
            break
        a, b = two
        if own is not None and own != b:
            a, b = (own, b) if rng.random() < 0.5 else (b, own)
        names = song_names(conn, [a, b])
        if frozenset((a, b)) not in asked and names.get(a) != names.get(b):
            return {**out, "pair": _described(conn, (a, b))}
    return out


def _described(conn: sqlite3.Connection, ids: Sequence[int]) -> list[dict[str, Any]]:
    marks = ",".join("?" * len(ids))
    found = {
        r["id"]: r
        for r in conn.execute(
            "SELECT t.id, t.artist, t.title, t.mix, t.filename, t.duration_s, t.has_artwork,"
            " p.extra FROM tracks t LEFT JOIN analysis_runs p ON p.track_id = t.id"
            " AND p.analyzer = 'parts' AND p.status = 'ok'"
            f" WHERE t.id IN ({marks})",
            list(ids),
        )
    }
    return [
        {
            **{k: found[i][k] for k in ("id", "artist", "mix", "duration_s", "has_artwork")},
            "title": found[i]["title"] or found[i]["filename"],
            "start_s": _main_part(found[i]["extra"], found[i]["duration_s"]),
        }
        for i in ids
        if i in found
    ]


def _main_part(extra: str | None, duration: float | None) -> float:
    """Where to start listening: the first drop, else a little before the middle."""
    try:
        parts = json.loads(extra or "{}").get("parts") or []
        drops = [p["start_ms"] / 1000 for p in parts if p["kind"] == "drop"]
    except (ValueError, KeyError, TypeError, AttributeError):
        drops = []
    return round(drops[0] if drops else (duration or 0) * 0.4, 1)


def answer(conn: sqlite3.Connection, key: str, left: int, right: int, said: str) -> int:
    scale = _scale(conn, key)
    if left == right or said not in ("left", "right", "same"):
        raise EarError("That is no answer to this question.")
    with transaction(conn):
        n = conn.execute("SELECT COUNT(*) FROM tracks WHERE id IN (?, ?)", (left, right))
        if n.fetchone()[0] != 2:
            raise LookupError("One of the songs isn't in the library any more.")
        before = conn.execute(
            "SELECT 1 FROM comparisons WHERE scale = ? AND"
            " (left_id = ? AND right_id = ? OR left_id = ? AND right_id = ?)",
            (scale.key, left, right, right, left),
        ).fetchone()
        cur = conn.execute(
            "INSERT INTO comparisons (scale, left_id, right_id, answer, again, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (scale.key, left, right, said, int(before is not None), utc_now()),
        )
    done = int(cur.lastrowid or 0)
    count = conn.execute("SELECT COUNT(*) FROM comparisons WHERE scale = ?", (scale.key,))
    if in_use(conn, key) and count.fetchone()[0] % AGAIN_EVERY == 0:
        update(conn, [scale])
    return done


def take_back(conn: sqlite3.Connection, key: str, answer_id: int) -> None:
    scale = _scale(conn, key)
    with transaction(conn):
        gone = conn.execute(
            "DELETE FROM comparisons WHERE id = ? AND scale = ?", (answer_id, scale.key)
        )
        if not gone.rowcount:
            raise LookupError("That answer was already taken back.")


def _examples(conn: sqlite3.Connection, key: str) -> list[int]:
    return [
        int(r[0])
        for r in conn.execute(
            "SELECT track_id FROM ear_examples WHERE scale = ? ORDER BY created_at, track_id",
            (key,),
        )
    ]


def set_example(conn: sqlite3.Connection, key: str, track: int, on: bool) -> list[dict[str, Any]]:
    """This one is groovy for sure, or not any more. It answers nothing by itself: it makes sure
    that this kind of song is asked about. Returns all of them."""
    scale = _scale(conn, key)
    with transaction(conn):
        conn.execute("DELETE FROM ear_examples WHERE scale = ? AND track_id = ?", (key, track))
        if on:
            if len(_examples(conn, key)) >= MOST_EXAMPLES:
                raise EarError(f"{MOST_EXAMPLES} examples are enough. Take one away first.")
            if not _fits(conn, track):
                raise EarError("This song can't be used: it isn't analyzed yet, or it is a mix.")
            conn.execute("INSERT INTO ear_examples VALUES (?, ?, ?)", (scale.key, track, utc_now()))
    return _described(conn, _examples(conn, key))


# ------------------------------------------------------------------------ learning


@dataclass(frozen=True)
class _Known:
    """What is known about the songs."""

    ids: NDArray[np.int64]
    keys: list[str]  # tempo, energy and the attributes
    values: Floats  # ... 0-1, NaN if unknown
    sounds: Floats  # where each lies in the sound models' numbers; no columns without them


def _features(conn: sqlite3.Connection) -> _Known:
    import numpy as np

    from cratewise.core.anatomy import places
    from cratewise.core.sound_map import embeddings

    keys = ["bpm", "energy", *traits.KEYS]
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        f"SELECT t.id, t.bpm, t.energy, {', '.join('x.' + k for k in traits.KEYS)}"
        " FROM tracks t LEFT JOIN track_traits x ON x.track_id = t.id"
        " WHERE t.status IN ('present', 'cloud_only') ORDER BY t.id"
    ).fetchall()
    table = np.array(rows, dtype=np.float64).reshape(len(rows), len(keys) + 1)
    ids, known = table[:, 0].astype(np.int64), table[:, 1:]
    known[:, :2] = places(known[:, :2])
    sounds = np.zeros((len(ids), 0))
    heard, vectors = embeddings(conn)
    if len(heard) >= FEWEST_SONGS:
        some = vectors[:: max(1, len(vectors) // 4000)].astype(np.float64)
        middle = some.mean(axis=0)
        _, axes = np.linalg.eigh(np.cov((some - middle).T))
        at = (vectors - middle) @ axes[:, ::-1][:, :SOUNDS]
        at = at / max(1e-9, float(at[:, 0].std())) * 0.29  # as wide as a place in the library
        sounds = np.zeros((len(ids), at.shape[1]))
        where = np.searchsorted(ids, heard)
        there = (where < len(ids)) & (ids[np.minimum(where, len(ids) - 1)] == heard)
        sounds[where[there]] = at[there]
    return _Known(ids, keys, known, sounds)


@dataclass(frozen=True)
class _Way:
    """How to look at the songs, and how to learn from pairs of them."""

    x: Floats
    one: bool = False  # by a single column instead of a sum of all

    def learn(self, pairs: NDArray[np.int64]) -> Floats:
        better, worse = self.x[pairs[:, 0]], self.x[pairs[:, 1]]
        return pick(better, worse) if self.one else fit(better, worse)

    def score(self, pairs: NDArray[np.int64], known: Floats) -> Floats:
        """Every song on the learned scale. By one attribute, songs without it have no place."""
        import numpy as np

        w = self.learn(pairs)
        out = np.asarray(self.x @ w, dtype=np.float64)
        if self.one:
            out[np.isnan(known[:, int(np.argmax(np.abs(w)))])] = np.nan
        return out


def _ways(songs: _Known, guess: Floats) -> list[_Way]:
    """The ways to look at the songs, for `_best` to choose from: everything that is known, the
    sound alone, and the one attribute that fits best. Many attributes at once hide what the sound
    says, but somebody who goes by tempo or energy can't be understood without them (D-112); and
    few answers can't tell a hundred weights, but they can point at one attribute (D-144)."""
    import numpy as np

    known = np.nan_to_num(songs.values - 0.5)  # unknown: in the middle, speaks for nothing
    columns = [songs.sounds, known[:, :2], known[:, 2:] * TRAITS]
    if np.isfinite(guess).any():
        wide = 0.29 / max(1e-9, float(np.nanstd(guess)))
        columns.append((np.nan_to_num(guess - np.nanmean(guess)) * wide)[:, None])
    every = np.column_stack(columns)
    sound = [_Way(songs.sounds)] if songs.sounds.shape[1] else []
    return [_Way(every), *sound, _Way(known, one=True)]


def pick(better: Floats, worse: Floats) -> Floats:
    """The single column that agrees with most answers, as weights; the first one if equal."""
    import numpy as np

    agrees = np.sign(better - worse).sum(axis=0)
    w = np.zeros(better.shape[1])
    best = int(np.argmax(np.abs(agrees)))
    w[best] = np.sign(agrees[best])
    return w


def fit(better: Floats, worse: Floats, ridge: float = RIDGE) -> Floats:
    """Weights that place the better song of each pair higher (logistic, by Newton's method)."""
    import numpy as np

    d = better - worse
    w = np.zeros(d.shape[1])
    for _ in range(25):
        p = 1 / (1 + np.exp(np.clip(d @ w, -30, 30)))  # how surprising each answer is
        slope = d.T @ p - ridge * w
        curve = (d * (p * (1 - p))[:, None]).T @ d + ridge * np.eye(len(w))
        step = np.linalg.solve(curve, slope)
        w += step
        if float(np.abs(step).max()) < 1e-6:
            break
    return np.asarray(w, dtype=np.float64)


def _right(way: _Way, pairs: NDArray[np.int64], parts: int) -> Floats:
    """For every answer (better, worse): how clearly the scale learned from the others agrees.
    Answers about the same songs are never learned from."""
    import numpy as np

    out = np.zeros(len(pairs))
    fold = np.arange(len(pairs)) % parts
    for k in range(parts):
        test = fold == k
        rest = ~test & ~np.isin(pairs, pairs[test]).any(axis=1)
        if test.any() and rest.any():
            w = way.learn(pairs[rest])
            out[test] = (way.x[pairs[test, 0]] - way.x[pairs[test, 1]]) @ w
    return out


def _best(ways: Sequence[_Way], pairs: NDArray[np.int64]) -> _Way:
    """The way that understands these answers best; the first one if they are equal."""
    if len(ways) == 1:
        return ways[0]
    return max(ways, key=lambda way: int((_right(way, pairs, TRIES) > 0).sum()))


def _unseen(ways: Sequence[_Way], pairs: NDArray[np.int64]) -> Floats:
    """As `_right`, with the way chosen anew each time: the answers that are tested have no say
    in that either, or the result would flatter itself."""
    import numpy as np

    out = np.zeros(len(pairs))
    fold = np.arange(len(pairs)) % FOLDS
    for k in range(FOLDS):
        test = fold == k
        rest = pairs[~test & ~np.isin(pairs, pairs[test]).any(axis=1)]
        if test.any() and len(rest):
            way = _best(ways, rest)
            out[test] = (way.x[pairs[test, 0]] - way.x[pairs[test, 1]]) @ way.learn(rest)
    return out


def _answers(conn: sqlite3.Connection, scale: Scale, ids: NDArray[np.int64]) -> NDArray[np.int64]:
    """(better, worse) as rows of `ids`, first answers only, clear ones only."""
    import numpy as np

    row = {int(i): n for n, i in enumerate(ids)}
    out = [
        (row[r[0]], row[r[1]]) if r[2] == "left" else (row[r[1]], row[r[0]])
        for r in conn.execute(
            "SELECT left_id, right_id, answer FROM comparisons"
            " WHERE scale = ? AND again = 0 AND answer != 'same' ORDER BY id",
            (scale.key,),
        )
        if r[0] in row and r[1] in row
    ]
    return np.array(out, dtype=np.int64).reshape(-1, 2)


def _guess(
    conn: sqlite3.Connection, scale: Scale, ids: NDArray[np.int64], keys: list[str], known: Floats
) -> Floats:
    """What Cratewise says today, NaN where the sound models haven't listened. There is no guess
    for the user's own questions."""
    import numpy as np

    from cratewise.core import labels

    if scale.trait:
        return known[:, keys.index(scale.trait)]
    out = np.full(len(ids), np.nan)
    if scale.rules is None:
        return out
    heard, values = labels.features(conn)
    if len(heard) >= labels.MIN_TRACKS:
        at = np.searchsorted(ids, heard)
        low, high = (labels.scores(values, labels.rule(r)) for r in scale.rules)
        out[at] = high - low
    return out


def _unmeasured(conn: sqlite3.Connection, scale: Scale) -> list[int]:
    """Compared songs whose rhythm, bass and tones were never measured: their answers teach less."""
    return [
        r[0]
        for r in conn.execute(
            "SELECT t.id FROM tracks t WHERE t.status = 'present' AND t.id IN"
            " (SELECT left_id FROM comparisons WHERE scale = ?1"
            "  UNION SELECT right_id FROM comparisons WHERE scale = ?1)"
            " AND NOT EXISTS (SELECT 1 FROM analysis_runs r"
            "  WHERE r.track_id = t.id AND r.analyzer = 'character') ORDER BY t.id",
            (scale.key,),
        )
    ]


def _steady(conn: sqlite3.Connection, scale: Scale) -> dict[str, int] | None:
    """How often the user gave the same answer when a pair came back."""
    first: dict[frozenset[int], int] = {}
    right = of = 0
    for r in conn.execute(
        "SELECT left_id, right_id, answer, again FROM comparisons WHERE scale = ? ORDER BY id",
        (scale.key,),
    ):
        pair = frozenset((r["left_id"], r["right_id"]))
        chosen = {"left": r["left_id"], "right": r["right_id"], "same": 0}[r["answer"]]
        if not r["again"]:
            first[pair] = chosen
        elif first.get(pair):
            of += 1
            right += first[pair] == chosen
    return {"right": right, "of": of} if of else None


def result(conn: sqlite3.Connection, key: str) -> dict[str, Any]:
    """What the answers say: about today's guess, about the user, and about the library."""
    import numpy as np

    from cratewise.core.anatomy import places

    scale = _scale(conn, key)
    counts = conn.execute(
        "SELECT COUNT(*), SUM(answer = 'same') FROM comparisons WHERE scale = ?", (scale.key,)
    ).fetchone()
    out: dict[str, Any] = {
        "answers": counts[0], "same": counts[1] or 0, "enough": ENOUGH, "used": in_use(conn, key),
        "ready": False, "unmeasured": _unmeasured(conn, scale),
    }  # fmt: skip
    songs = _features(conn)
    ids, keys, known = songs.ids, songs.keys, songs.values
    guess = _guess(conn, scale, ids, keys, known)
    pairs = _answers(conn, scale, ids)
    if len(pairs) < ENOUGH:
        return {**out, "clear": len(pairs)}

    def agree(d: Floats) -> dict[str, int] | None:
        there = ~np.isnan(d)
        n = int(there.sum())
        return {"right": int((d[there] > 0).sum()), "of": n} if n >= ENOUGH else None

    ways = _ways(songs, guess)
    learned = _unseen(ways, pairs)
    today = guess[pairs[:, 0]] - guess[pairs[:, 1]]
    bpm, energy = (known[pairs[:, 0], k] - known[pairs[:, 1], k] for k in (0, 1))
    way = _best(ways, pairs)
    score = way.score(pairs, known)
    at = places(np.column_stack([known, score]))
    weights: list[dict[str, Any]] = []
    names = {t.key: t for t in traits.TRAITS}
    for i, k in enumerate(keys):
        there = ~np.isnan(at[:, i])
        if (k in names and names[k].models) or there.sum() < ENOUGH:
            continue
        a, b = at[there, i], at[there, -1]
        if a.std() > 0 and b.std() > 0:
            weights.append({"key": k, "r": round(float(np.corrcoef(a, b)[0, 1]), 2)})
    weights = [v for v in weights if abs(v["r"]) >= 0.25]
    weights.sort(key=lambda v: -abs(v["r"]))
    playable = np.isin(ids, _songs(conn)) & np.isfinite(score)
    fits = np.isin(ids, _songs(conn)) & ~np.isnan(known[:, 0])
    place = {int(i): float(p) for i, p in zip(ids, at[:, -1], strict=True) if np.isfinite(p)}
    order = np.flatnonzero(playable)[np.argsort(-score[playable], kind="stable")]
    return {
        **out,
        "ready": True,
        "clear": len(pairs),
        "learned": agree(learned),
        "today": agree(today),
        "bpm": agree(bpm),
        "energy": agree(energy),
        "you": _steady(conn, scale),
        "better": _clearly(learned, today),
        "because": weights[:6],
        "silent": int((fits & ~np.isfinite(score)).sum()),
        "examples": [
            {**d, "place": round(place[d["id"]], 3) if d["id"] in place else None}
            for d in _described(conn, _examples(conn, key))
        ],
        "high": _described(conn, [int(i) for i in ids[order[:6]]]),
        "low": _described(conn, [int(i) for i in ids[order[::-1][:6]]]),
    }


def _clearly(a: Floats, b: Floats) -> str:
    """Is `a` right more often than `b`, on the same answers? Only what chance hardly does
    (one in twenty) counts as clear."""
    import numpy as np

    both = ~np.isnan(b)
    if both.sum() < ENOUGH:
        return "unknown"
    wins = int(((a > 0) & (b <= 0) & both).sum())
    losses = int(((a <= 0) & (b > 0) & both).sum())
    z = (wins - losses) / max(1.0, float(wins + losses)) ** 0.5
    return "yes" if z > 1.65 else "no" if z < -1.65 else "maybe"


# ------------------------------------------------------------------------ using it


def _setting(key: str) -> str:
    return f"ear_{key}_used"


def in_use(conn: sqlite3.Connection, key: str) -> bool:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_setting(key),)).fetchone()
    return row is not None and row[0] == "1"


def use(conn: sqlite3.Connection, key: str, on: bool) -> None:
    """Give every song its place on the learned scale, or take the places away again."""
    name, scale = _setting(key), _scale(conn, key)
    if on and len(_answers(conn, scale, _features(conn).ids)) < ENOUGH:
        raise EarError(f"That needs at least {ENOUGH} clear answers.")
    with transaction(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (name,))
        if on:
            conn.execute("INSERT INTO settings (key, value) VALUES (?, '1')", (name,))
    update(conn, [scale])


def update(conn: sqlite3.Connection, some: Sequence[Scale] | None = None) -> None:
    """Place all songs again on the scales in use (or on these). After every analysis, and as
    answers come in."""
    import numpy as np

    from cratewise.core.anatomy import places

    wanted = scales(conn) if some is None else some
    used = [s for s in wanted if in_use(conn, s.key)]
    placed: dict[str, list[tuple[str, int, float]]] = {s.key: [] for s in wanted}
    if used:
        songs = _features(conn)
        ids, keys, known = songs.ids, songs.keys, songs.values
        heard = ~np.isnan(known[:, 0])  # without a tempo nothing was analyzed
        for s in used:
            pairs = _answers(conn, s, ids)
            if len(pairs) >= ENOUGH and heard.any():
                mine = _best(_ways(songs, _guess(conn, s, ids, keys, known)), pairs)
                score = mine.score(pairs, known)
                there = heard & np.isfinite(score)
                at = places(score[there][:, None])[:, 0]
                placed[s.key] = [
                    (s.key, int(i), round(float(p), 4)) for i, p in zip(ids[there], at, strict=True)
                ]
    with transaction(conn):
        for key, rows in placed.items():
            conn.execute("DELETE FROM track_ears WHERE scale = ?", (key,))
            conn.executemany(
                "INSERT INTO track_ears (scale, track_id, place)"
                " SELECT ?1, ?2, ?3 WHERE EXISTS (SELECT 1 FROM tracks WHERE id = ?2)",
                rows,
            )
