"""Learn from the user's ear (D-108): which of two songs is more peak time?

Comparing two songs is easier and steadier than giving marks. From the answers comes a scale for
the whole library: every song gets a number so that the chosen one of a pair lies higher
(Bradley-Terry), and that number is a weighted sum of what is known about the song.

How good that is gets measured honestly: pairs are drawn at random, and an answer is only ever
compared with what was learned from the *other* answers, without any pair that has one of its songs.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from cratewise.db import transaction, utc_now

if TYPE_CHECKING:  # NumPy takes long to load, and isn't needed to start the program
    import numpy as np
    from numpy.typing import NDArray

    Floats = NDArray[np.float64]

ENOUGH = 30  # answers before anything is said about them
FEWEST_SONGS = 20
AGAIN_EVERY = 10  # one in so many questions is an old one with its sides changed
AGAIN_FROM = 20
FOLDS = 10
SOUNDS = 16  # directions of the sound models' numbers
HINT = 3.0  # how much more tempo, energy and the built-in guess count from the start
RIDGE = 3.0  # how much has to speak for a weight; from simulated ears (D-108)
SHORT_S, LONG_S = 40, 20 * 60  # no jingles, no mixes


class EarError(ValueError):
    """Worded for the user."""


@dataclass(frozen=True)
class Scale:
    key: str
    trait: str  # its column in track_traits
    low: str  # the built-in label at either end, to compare with today's guess
    high: str


SCALES = {"peak": Scale("peak", "peak_time", "role:warm up", "role:peak")}


def _scale(key: str) -> Scale:
    if key not in SCALES:
        raise LookupError("There is no such question.")
    return SCALES[key]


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


def _draw(conn: sqlite3.Connection, used: set[int], rng: random.Random) -> list[int] | None:
    """Two songs, each as likely as any other; ones not asked about yet teach more. Throwing dice for
    the number of a song is quick, however many there are; only a library full of gaps is read."""
    first, last = conn.execute("SELECT min(id), max(id) FROM tracks").fetchone()
    out: list[int] = []
    for _ in range(400):
        i = rng.randint(first, last)
        if i not in used and i not in out and _fits(conn, i):
            out.append(i)
            if len(out) == 2:
                return out
    songs = _songs(conn)
    fresh = [i for i in songs if i not in used]
    pool = fresh if len(fresh) >= FEWEST_SONGS else songs
    return rng.sample(pool, 2) if len(pool) >= FEWEST_SONGS else None


def ask(conn: sqlite3.Connection, key: str, rng: random.Random | None = None) -> dict[str, Any]:
    """How far the user is, and the next two songs."""
    from cratewise.core.sound_map import song_names

    scale = _scale(key)
    rng = rng or random.Random()
    rows = conn.execute(
        "SELECT left_id, right_id, answer, again FROM comparisons WHERE scale = ? ORDER BY id",
        (scale.key,),
    ).fetchall()
    out: dict[str, Any] = {"answers": len(rows), "enough": ENOUGH, "pair": None}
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
    for _ in range(50):
        two = _draw(conn, used, rng)
        if two is None:
            break
        a, b = two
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
    scale = _scale(key)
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
        update(conn)
    return done


def take_back(conn: sqlite3.Connection, key: str, answer_id: int) -> None:
    scale = _scale(key)
    with transaction(conn):
        gone = conn.execute(
            "DELETE FROM comparisons WHERE id = ? AND scale = ?", (answer_id, scale.key)
        )
        if not gone.rowcount:
            raise LookupError("That answer was already taken back.")


# ------------------------------------------------------------------------ learning


def _features(
    conn: sqlite3.Connection, scale: Scale
) -> tuple[NDArray[np.int64], Floats, list[str], Floats, Floats]:
    """(song ids, what is known about each around 0, names of the first columns, those columns
    as they are: 0-1, NaN if unknown, today's built-in guess)."""
    import numpy as np

    from cratewise.core import traits
    from cratewise.core.anatomy import places
    from cratewise.core.sound_map import embeddings

    keys = ["bpm", "energy", *traits.MEASURED]
    cur = conn.cursor()
    cur.row_factory = None
    rows = cur.execute(
        f"SELECT t.id, t.bpm, t.energy, {', '.join('x.' + k for k in traits.MEASURED)}"
        " FROM tracks t LEFT JOIN track_traits x ON x.track_id = t.id"
        " WHERE t.status IN ('present', 'cloud_only') ORDER BY t.id"
    ).fetchall()
    table = np.array(rows, dtype=np.float64).reshape(len(rows), len(keys) + 1)
    ids, known = table[:, 0].astype(np.int64), table[:, 1:]
    known[:, :2] = places(known[:, :2])
    x = np.nan_to_num(known - 0.5)  # unknown: in the middle, speaks for nothing
    x[:, :2] *= HINT
    guess = _guess(conn, scale, ids)
    if np.isfinite(guess).any():
        wide = 0.29 * HINT / max(1e-9, float(np.nanstd(guess)))
        x = np.column_stack([x, np.nan_to_num(guess) * wide])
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
        x = np.concatenate([x, sounds], axis=1)
    return ids, x, keys, known, guess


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


def _unseen(x: Floats, pairs: NDArray[np.int64]) -> Floats:
    """For every answer (better, worse): how clearly the scale learned from the others agrees."""
    import numpy as np

    out = np.zeros(len(pairs))
    fold = np.arange(len(pairs)) % FOLDS
    for k in range(FOLDS):
        test = fold == k
        rest = ~test & ~np.isin(pairs, pairs[test]).any(axis=1)
        if test.any() and rest.any():
            w = fit(x[pairs[rest, 0]], x[pairs[rest, 1]])
            out[test] = (x[pairs[test, 0]] - x[pairs[test, 1]]) @ w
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


def _guess(conn: sqlite3.Connection, scale: Scale, ids: NDArray[np.int64]) -> Floats:
    """What the built-in labels say today; NaN where the sound models haven't listened."""
    import numpy as np

    from cratewise.core import labels

    out = np.full(len(ids), np.nan)
    heard, values = labels.features(conn)
    if len(heard) >= labels.MIN_TRACKS:
        at = np.searchsorted(ids, heard)
        high, low = (labels.scores(values, labels.rule(r)) for r in (scale.high, scale.low))
        out[at] = high - low
    return out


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

    from cratewise.core import traits
    from cratewise.core.anatomy import places

    scale = _scale(key)
    counts = conn.execute(
        "SELECT COUNT(*), SUM(answer = 'same') FROM comparisons WHERE scale = ?", (scale.key,)
    ).fetchone()
    out: dict[str, Any] = {
        "answers": counts[0], "same": counts[1] or 0, "enough": ENOUGH, "used": in_use(conn, key),
        "ready": False,
    }  # fmt: skip
    ids, x, keys, known, guess = _features(conn, scale)
    pairs = _answers(conn, scale, ids)
    if len(pairs) < ENOUGH:
        return {**out, "clear": len(pairs)}

    def agree(d: Floats) -> dict[str, int] | None:
        there = ~np.isnan(d)
        n = int(there.sum())
        return {"right": int((d[there] > 0).sum()), "of": n} if n >= ENOUGH else None

    learned = _unseen(x, pairs)
    today = guess[pairs[:, 0]] - guess[pairs[:, 1]]
    bpm, energy = (known[pairs[:, 0], k] - known[pairs[:, 1], k] for k in (0, 1))
    w = fit(x[pairs[:, 0]], x[pairs[:, 1]])
    score = x @ w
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
    playable = np.isin(ids, _songs(conn))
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
    return f"ear_{_scale(key).key}_used"


def in_use(conn: sqlite3.Connection, key: str) -> bool:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_setting(key),)).fetchone()
    return row is not None and row[0] == "1"


def use(conn: sqlite3.Connection, key: str, on: bool) -> None:
    """Give every song its place on the learned scale, or take the places away again."""
    name = _setting(key)
    if on:
        scale = _scale(key)
        if len(_answers(conn, scale, _features(conn, scale)[0])) < ENOUGH:
            raise EarError(f"That needs at least {ENOUGH} clear answers.")
    with transaction(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (name,))
        if on:
            conn.execute("INSERT INTO settings (key, value) VALUES (?, '1')", (name,))
    update(conn)


def update(conn: sqlite3.Connection) -> None:
    """Place all songs again on the scales in use. After every analysis, and as answers come in."""
    import numpy as np

    from cratewise.core.anatomy import places

    for scale in SCALES.values():
        rows: list[tuple[float, int]] = []
        if in_use(conn, scale.key):
            ids, x, _, known, _ = _features(conn, scale)
            pairs = _answers(conn, scale, ids)
            heard = ~np.isnan(known[:, 0])  # without a tempo nothing was analyzed
            if len(pairs) >= ENOUGH and heard.any():
                score = x[heard] @ fit(x[pairs[:, 0]], x[pairs[:, 1]])
                at = places(score[:, None])[:, 0]
                rows = [(round(float(p), 4), int(i)) for p, i in zip(at, ids[heard], strict=True)]
        with transaction(conn):
            conn.execute(f"UPDATE track_traits SET {scale.trait} = NULL")
            conn.executemany(f"UPDATE track_traits SET {scale.trait} = ? WHERE track_id = ?", rows)
