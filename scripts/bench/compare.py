"""Which sound model understands the user best? For docs/BENCHMARK_GENRES.md (G2).

    uv run scripts/bench/compare.py DB VECTORS

DB is a copy of the user's database (only read), VECTORS the folder scripts/bench/listen.py
wrote. Three measurements, each only on answers that were not learned from:

- ear: which of two songs is more ...? The user's comparisons.
- shops: the genre Discogs or the file says. Not the user's ear, but there are many of them.
- yardstick: the genre the user said (D-115). Its songs, copies and releases teach nobody.

Today's model (Discogs-EffNet, from the database) is the one to beat. All models are measured on
the same songs, so differences are counted song by song; "sure" is the share of 2,000 redrawn
samples in which a model stays ahead of today's.
"""

from __future__ import annotations

import argparse
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.core import ear, genres, sound_map, yardstick
from cratewise.db import connect

Floats = NDArray[np.floating[Any]]
TODAY = "today"
FOLDS = 5
NEAREST = 15


def spaces(conn: sqlite3.Connection, folder: Path) -> tuple[NDArray[np.int64], dict[str, Floats]]:
    """Songs every model has heard, and their vectors: one entry per model and layer."""
    ids, vectors = sound_map.embeddings(conn)
    found = {TODAY: (ids, vectors[:, None])}
    for file in sorted(folder.glob("*.npz")):
        if not file.name.endswith(".part.npz"):
            with np.load(file) as d:
                found[file.stem] = (d["ids"], d["vectors"].astype(np.float32))
    common = np.array(sorted(set.intersection(*(set(i.tolist()) for i, _ in found.values()))))
    out: dict[str, Floats] = {}
    for name, (own, v) in found.items():
        at = {int(t): n for n, t in enumerate(own)}
        v = v[[at[int(t)] for t in common]]
        for layer in range(v.shape[1]):
            x = v[:, layer] - v[:, layer].mean(0)
            x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
            out[name if v.shape[1] == 1 else f"{name}:{layer}"] = x
    return common, out


def main_directions(x: Floats, count: int) -> Floats:
    """The strongest directions, as core/ear.py takes them."""
    x = x.astype(np.float64) - x.mean(0)
    _, axes = np.linalg.eigh(x.T @ x)
    at = x @ axes[:, ::-1][:, :count]
    return np.asarray(at / max(1e-9, float(at[:, 0].std())) * 0.29)


# ------------------------------------------------------------------------ the ear


def by_ear(conn: sqlite3.Connection, at: dict[int, int], x: Floats) -> dict[str, Floats]:
    """Question -> for every clear answer, whether it was foretold without having seen it."""
    out: dict[str, Floats] = {}
    scales = [r[0] for r in conn.execute("SELECT DISTINCT scale FROM comparisons")]
    for scale in scales:
        pairs = np.array(
            [
                (at[a], at[b]) if said == "left" else (at[b], at[a])
                for a, b, said in conn.execute(
                    "SELECT left_id, right_id, answer FROM comparisons WHERE scale = ?"
                    " AND answer != 'same' AND NOT again ORDER BY id",
                    (scale,),
                )
                if a in at and b in at
            ]
        )
        if len(pairs) < ear.ENOUGH:
            continue
        y = main_directions(x, ear.SOUNDS)
        right = np.zeros(len(pairs))
        for seed in range(5):  # how the answers are split changes the result by a few
            part = np.random.default_rng(seed).permutation(len(pairs)) % 10
            for p in range(10):
                test = part == p
                learn = pairs[~test & ~np.isin(pairs, pairs[test]).any(axis=1)]
                w = ear.fit(y[learn[:, 0]], y[learn[:, 1]])
                right[test] += (y[pairs[test, 0]] - y[pairs[test, 1]]) @ w > 0
        out[scale] = right / 5
    return out


# ------------------------------------------------------------------------ genres


def _balanced(
    x: Floats, labels: NDArray[np.int64], classes: int, test: Floats
) -> NDArray[np.int64]:
    """Ridge regression, every genre weighing the same however many songs it has."""
    target = np.eye(classes, dtype=np.float32)[labels]
    count = target.sum(0)
    weight = (1 / np.sqrt(np.maximum(count, 1)))[labels][:, None]
    a, b = x * weight, (target - 1 / classes) * weight
    w = np.linalg.solve(a.T @ a + 0.3 * np.eye(x.shape[1], dtype=np.float32), a.T @ b)
    return np.asarray(np.asarray(test @ w).argmax(1), np.int64)


def _neighbours(
    x: Floats, labels: NDArray[np.int64], classes: int, test: Floats
) -> NDArray[np.int64]:
    near = np.argpartition(-(test @ x.T), NEAREST, axis=1)[:, :NEAREST]
    votes = np.zeros((len(test), classes))
    np.add.at(votes, (np.arange(len(test))[:, None], labels[near]), 1)
    share = np.bincount(labels, minlength=classes)
    return np.asarray((votes / np.sqrt(share + 1)).argmax(1), np.int64)


def hints(conn: sqlite3.Connection, ids: NDArray[np.int64]) -> dict[str, Floats]:
    """What is known beside the sound, one row per song: tempo, artist, the words of the file
    and of Discogs. Each block has length 0.7 at most (the sound has 1); set once, not tuned."""
    tempo = np.zeros((len(ids), 1), np.float32)
    said: dict[str, list[set[str]]] = {"artist": [], "words": []}
    for i, t in enumerate(ids.tolist()):
        row = conn.execute("SELECT artist, bpm FROM tracks WHERE id = ?", (t,)).fetchone()
        tempo[i] = row[1] or 0
        said["artist"].append({row[0].casefold()} if row[0] else set())
        words = conn.execute(
            "SELECT source, raw_name FROM track_genres WHERE track_id = ?"
            " AND source IN ('tag', 'discogs') AND raw_name IS NOT NULL",
            (t,),
        )
        said["words"].append({f"{s}:{w.casefold()}" for s, w in words})
    centres = np.arange(60, 200, 6, dtype=np.float32)
    x = np.exp(-(((tempo - centres) / 6) ** 2) / 2) * (tempo > 0)
    out = {"tempo": x}
    for name, sets in said.items():
        number = {w: n for n, w in enumerate(sorted(set().union(*sets)))}
        x = np.zeros((len(ids), len(number)), np.float32)
        for i, ws in enumerate(sets):
            x[i, [number[w] for w in ws]] = 1
        out[name] = x
    return {n: 0.7 * x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
            for n, x in out.items()}  # fmt: skip


METHODS = {"rule": _balanced, "neighbours": _neighbours}


def shop_genres(conn: sqlite3.Connection) -> dict[int, int]:
    """Songs with exactly one real genre from the file or Discogs."""
    tree = genres.load_tree(conn)
    said: dict[int, set[int]] = defaultdict(set)
    for t, g in conn.execute(
        "SELECT track_id, genre_id FROM track_genres WHERE status IN ('auto', 'accepted')"
        " AND source IN ('tag', 'discogs')"
    ):
        said[t].add(g)
    out = {}
    for t, gs in said.items():
        real = {g for g in gs if not genres.too_general(tree, [g])}
        real = {g for g in real if not any(tree.is_ancestor(g, h) for h in real if h != g)}
        if len(real) == 1:
            out[t] = real.pop()
    return out


def report(rows: dict[str, Floats], title: str) -> None:
    base = rows[TODAY] if TODAY in rows else next(iter(rows.values()))
    n = len(base)
    print(f"\n{title}, {n} answers")
    draw = np.random.default_rng(0).integers(0, n, (2000, n))
    for name, r in sorted(rows.items(), key=lambda kv: -kv[1].mean()):
        redrawn = r[draw].mean(1)
        low, high = np.percentile(redrawn, [2.5, 97.5])
        ahead = (redrawn > base[draw].mean(1)).mean()
        print(f"  {name:24} {r.mean():6.1%}  ({low:.0%} to {high:.0%})  sure {ahead:.0%}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db", type=Path)
    ap.add_argument("vectors", type=Path)
    a = ap.parse_args()
    conn = connect(a.db)
    conn.execute("PRAGMA query_only = 1")
    ids, spc = spaces(conn, a.vectors)
    at = {int(t): i for i, t in enumerate(ids)}
    print(f"{len(ids)} songs heard by all: {', '.join(spc)}")

    heard: dict[str, dict[str, Floats]] = defaultdict(dict)
    for name, x in spc.items():
        for scale, right in by_ear(conn, at, x).items():
            heard[scale][name] = right
    for scale, rows in heard.items():
        report(rows, f"EAR {scale}")

    label = {t: g for t, g in shop_genres(conn).items() if t in at}
    count = np.bincount(list(label.values()))
    label = {t: g for t, g in label.items() if count[g] >= 10}
    names = sorted(set(label.values()))
    number = {g: i for i, g in enumerate(names)}
    songs = np.array([at[t] for t in label])
    y = np.array([number[g] for g in label.values()])
    artist = [
        (conn.execute("SELECT artist FROM tracks WHERE id = ?", (t,)).fetchone()[0] or str(t))
        for t in label
    ]
    who = np.unique([s.casefold() for s in artist], return_inverse=True)[1]
    part = np.random.default_rng(1).permutation(who.max() + 1)[who] % FOLDS  # artists stay whole
    rows = {}
    for name, x in spc.items():
        for method, f in METHODS.items():
            right = np.zeros(len(y))
            for p in range(FOLDS):
                learn, test = part != p, part == p
                got = f(x[songs[learn]], y[learn], len(names), x[songs[test]])
                right[test] = got == y[test]
            rows[name if method == "neighbours" else f"{name} {method}"] = right
    report(rows, f"SHOPS {len(names)} genres")

    said = conn.execute(
        "SELECT k.track_id, y.genre_id, y.second_id FROM yardstick y JOIN kept_songs k"
        " ON k.id = y.song_id WHERE y.genre_id IS NOT NULL AND y.why != 'again'"
        " AND k.track_id IS NOT NULL ORDER BY y.id"
    ).fetchall()
    said = [r for r in said if r[0] in at]
    if not said:
        print("\nYARDSTICK: not labelled yet")
        return
    hidden = yardstick.hidden(conn)
    learn = np.array([t not in hidden for t in label])
    test = np.array([at[r[0]] for r in said])
    rows = {}
    for name, x in spc.items():
        for method, f in METHODS.items():
            got = f(x[songs[learn]], y[learn], len(names), x[test])
            rows[name if method == "neighbours" else f"{name} {method}"] = np.array(
                [float(names[g] in (r[1], r[2])) for g, r in zip(got, said, strict=True)]
            )
    report(rows, "YARDSTICK")

    # What the user's own answers would teach. Only measured, always on answers left out of the
    # learning; nothing learned here goes into the app (the yardstick stays a yardstick).
    often = {g for g, n in Counter(r[1] for r in said).items() if n >= 10}
    mine = [r for r in said if r[1] in often]
    if len(mine) < 50:
        return
    own = sorted(often)
    here = np.array([at[r[0]] for r in mine])
    main_genre = np.array([own.index(r[1]) for r in mine])
    good = np.array([[g in (r[1], r[2]) for g in own] for r in mine])
    rows = {}

    def learned(name: str, x: Floats) -> None:
        right = np.zeros(len(mine))
        for seed in range(5):
            part = np.random.default_rng(seed).permutation(len(mine)) % FOLDS
            for p in range(FOLDS):
                out = part == p
                got = _balanced(x[here[~out]], main_genre[~out], len(own), x[here[out]])
                right[out] += good[out, got] / 5
        rows[name] = right

    for name, x in spc.items():
        got = METHODS["neighbours"](x[songs[learn]], y[learn], len(names), x[here])
        rows[f"{name} shops"] = np.array(
            [float(names[g] in (r[1], r[2])) for g, r in zip(got, mine, strict=True)]
        )
        learned(name, x)
    beside = hints(conn, ids)
    everything = np.hstack(list(beside.values()))
    for name, block in {**beside, "all hints": everything}.items():
        learned(f"only {name}", block)
        learned(f"{TODAY} + {name}", np.hstack([spc[TODAY], block]))
    for name, x in spc.items():
        if name != TODAY:
            both = np.hstack([spc[TODAY], x])
            learned(f"{TODAY} + {name}", both)
            learned(f"{name} + all hints", np.hstack([x, everything]))
            learned(f"{TODAY} + {name} + all hints", np.hstack([both, everything]))
    report(rows, f"OWN ANSWERS as teacher, {len(own)} genres")


if __name__ == "__main__":
    main()
