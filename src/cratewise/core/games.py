"""The genre games (G4, D-120): from a vague feeling to a change that can be taken back.

All run the same way: a few short rounds by ear, then a proposal with songs to hear, then the
user's decision, stored as one step (core/genre_steps.py).

- `odd`, "Odd one out": three songs of one genre, often one of them a doubtful one.
- `home`, "Where does it live?": a song without a real genre, and the genres it sounds closest to,
  each with a song that stands for it.
- `check`, "Can you tell them apart?": core/genre_check.py.
- `split`, "Two things in here?": core/genre_split.py.
- `vibe`, "Collect the vibe": core/genre_vibe.py. Its rounds follow from the answers before.

The sound only chooses what to ask and what to propose. Nothing changes before the user decides,
and a genre they once said no to is never offered for that song again.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import combinations
from typing import TYPE_CHECKING, Any, Literal, Protocol

from cratewise.core import (
    ear,
    genre_check,
    genre_history,
    genre_split,
    genre_vibe,
    genre_wander,
    genres,
    yardstick,
)
from cratewise.core.genre_steps import step
from cratewise.core.sound_map import embeddings
from cratewise.core.values import USER
from cratewise.db import transaction, utc_now

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

    Floats = NDArray[np.float32]

Kind = Literal["odd", "home", "check", "split", "vibe", "wander"]
ROUNDS = {"odd": 7, "home": 8}
FEWEST = {
    "odd": 12,
    "home": 3,
    "check": 12,
    "split": genre_split.FEWEST,
}  # songs a genre needs for the game
TITLES = {  # in the order they are offered
    "home": "Where does it live?",
    "odd": "Odd one out",
    "check": "Can you tell them apart?",
    "split": "Two things in here?",
    "vibe": "Collect the vibe",
    "wander": "Wander",
}
CALM = 4  # in "odd" one round in so many has no doubtful song: "all fit" must be a real answer
NEAR = 15
CONFIRMED = 3.0  # the user's own word counts for so many shop genres
HOMES = 4
MORE = 8  # songs proposed that were not played in the game
RESTS = 14  # days in which a game that was just played counts for less, so that it changes
AT_ONCE = 500
AT_MOST = 1000  # songs of a genre looked at; more would take long and change nothing


class GameError(ValueError):
    """Something the user can read."""


# ------------------------------------------------------------------------ what sounds like what


@dataclass
class _Sounds:
    tree: genres.Tree
    ids: list[int]
    at: dict[int, int]
    vectors: Floats
    middle: Floats
    length: Floats  # of every vector once the middle is taken off
    real: list[int]  # genres that say something
    votes: Floats  # songs x real: who may speak for which genre, and how loudly
    no: dict[int, set[int]]  # song -> genres the user rejected
    playable: set[int]
    names: dict[int, str]  # song -> what copies of it share

    def alike(self, songs: Sequence[int]) -> Floats:
        """songs x library. The middle of the library is taken off: all music is a little alike."""
        import numpy as np

        q = self.vectors[[self.at[s] for s in songs]] - self.middle
        q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9)
        out: Floats = (q @ self.vectors.T - (q @ self.middle)[:, None]) / self.length
        return out

    def homes(self, songs: Sequence[int]) -> Floats:
        """songs x real: how much the songs around each one speak for a genre, 0 to 1."""
        import numpy as np

        if not songs or not self.real:
            return np.zeros((len(songs), len(self.real)), np.float32)
        if len(songs) > AT_ONCE:  # each song against every other: that needs a lot of memory
            return np.concatenate([
                self.homes(songs[i : i + AT_ONCE]) for i in range(0, len(songs), AT_ONCE)
            ])  # fmt: skip
        like = self.alike(songs)
        like[:, self.votes.sum(1) == 0] = -2
        like[np.arange(len(songs)), [self.at[s] for s in songs]] = -2
        k = min(NEAR, like.shape[1])
        near = np.argpartition(-like, k - 1, axis=1)[:, :k]
        heard = np.take_along_axis(like, near, 1) > -2
        said: NDArray[np.floating[Any]] = (self.votes[near] * heard[:, :, None]).sum(1)
        said = said / np.sqrt(self.votes.sum(0) + 1)  # a big genre is near everything
        for n, s in enumerate(songs):
            for g in self.no.get(s, ()):
                for i, real in enumerate(self.real):
                    if self.tree.is_ancestor(g, real):
                        said[n, i] = 0
        whole = np.maximum(said.sum(1, keepdims=True), 1e-9)
        return np.asarray(said / whole, np.float32)


def _heard(conn: sqlite3.Connection) -> set[int]:
    """Songs the sound model has listened to, without loading what it heard."""
    return {r[0] for r in conn.execute("SELECT track_id FROM track_blobs WHERE name = 'sound'")}


def _playable(conn: sqlite3.Connection) -> set[int]:
    """Songs a game may ask about: not those of the yardstick, it measures with them."""
    measured = {
        r[0] for r in conn.execute("SELECT k.track_id FROM yardstick y JOIN kept_songs k"
                                   " ON k.id = y.song_id WHERE k.track_id IS NOT NULL")
    }  # fmt: skip
    return set(ear._songs(conn)) & _heard(conn) - measured


def _names(conn: sqlite3.Connection) -> dict[int, str]:
    return {
        r["id"]: r["match_key"] or f"#{r['id']}"
        for r in conn.execute("SELECT id, match_key FROM tracks WHERE status = 'present'")
    }


def _sounds(conn: sqlite3.Connection) -> _Sounds:
    import numpy as np

    found, vectors = embeddings(conn)
    ids = [int(i) for i in found]
    at = {s: n for n, s in enumerate(ids)}
    tree = genres.load_tree(conn)
    real = [g for g in sorted(tree.names) if not genres.too_general(tree, [g])]
    column = {g: n for n, g in enumerate(real)}
    votes = np.zeros((len(ids), len(real)), np.float32)
    apart = yardstick.hidden(conn)
    for s, g, own in conn.execute(
        "SELECT track_id, genre_id, max(source = 'user') FROM track_genres"
        " WHERE shown = 1 GROUP BY track_id, genre_id"
    ):
        if s in at and g in column and s not in apart:
            votes[at[s], column[g]] = CONFIRMED if own else 1
    no: dict[int, set[int]] = defaultdict(set)
    for s, g in conn.execute(
        "SELECT track_id, genre_id FROM track_genres WHERE source = ? AND status = 'rejected'",
        (USER,),
    ):
        no[s].add(g)
    middle = vectors.mean(0) if ids else vectors.sum(0)
    length = np.sqrt(np.maximum(1 - 2 * (vectors @ middle) + middle @ middle, 1e-9))
    return _Sounds(
        tree, ids, at, vectors, middle, length, real, votes, no,
        _playable(conn) & set(ids), _names(conn),
    )  # fmt: skip


def _members(conn: sqlite3.Connection, genre: int | None, kind: Kind) -> list[int]:
    """`odd`: everything in the genre and below. `home` and `split`: only what has
    nothing more exact."""
    if genre is None:
        sql = (
            "SELECT id FROM tracks t WHERE status = 'present' AND NOT EXISTS"
            " (SELECT 1 FROM track_genres g WHERE g.track_id = t.id AND g.shown = 1)"
        )
        return [r[0] for r in conn.execute(sql + " ORDER BY id")]
    below = "x.genre_id = ?"
    if kind not in ("home", "split"):
        below = "x.genre_id IN (SELECT descendant_id FROM genre_closure WHERE ancestor_id = ?)"
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT x.track_id FROM track_genres x JOIN tracks t ON t.id = x.track_id"
            f" AND t.status = 'present' WHERE x.shown = 1 AND {below} ORDER BY x.track_id",
            (genre,),
        )
    ]


class _Heard(Protocol):
    """What tells which songs can be asked about."""

    @property
    def playable(self) -> set[int]: ...
    @property
    def names(self) -> dict[int, str]: ...


@dataclass(frozen=True)
class _Can:
    playable: set[int]
    names: dict[int, str]


def _once(s: _Heard, songs: Iterable[int], used: set[str]) -> list[int]:
    """Songs that can be played, one file per recording, none of those `used`."""
    out, seen = [], set(used)
    for i in songs:
        if i in s.playable and s.names.get(i) not in seen:
            seen.add(s.names[i])
            out.append(i)
    return out


def _belongs(s: _Sounds, songs: Sequence[int], genre: int) -> Floats:
    """How much of what is around a song speaks for the genre or anything below it."""
    inside = [i for i, g in enumerate(s.real) if s.tree.is_ancestor(genre, g)]
    out: Floats = s.homes(songs)[:, inside].sum(1)
    return out


# ------------------------------------------------------------------------ choosing


def _odd_rounds(
    conn: sqlite3.Connection, s: _Sounds, genre: int, rng: random.Random
) -> list[dict[str, Any]]:
    import numpy as np

    pool = _once(s, _members(conn, genre, "odd"), set())
    if len(pool) > AT_MOST:
        pool = rng.sample(pool, AT_MOST)
    if len(pool) < FEWEST["odd"]:
        return []
    # Told already: a song the user put here themselves is no longer doubtful.
    own = {
        r[0]
        for r in conn.execute(
            "SELECT x.track_id FROM track_genres x JOIN genre_closure c ON c.descendant_id ="
            " x.genre_id WHERE c.ancestor_id = ? AND x.source = ? AND x.status = 'accepted'",
            (genre, USER),
        )
    }
    belongs = _belongs(s, pool, genre)
    x = s.vectors[[s.at[i] for i in pool]] - s.middle
    middle = x[belongs >= np.median(belongs)].mean(0)
    typical = (x @ middle) / np.maximum(np.linalg.norm(x, axis=1), 1e-9)
    order = np.argsort(belongs + 0.1 * typical)  # the most doubtful first
    rounds = min(ROUNDS["odd"], len(pool) // 3)
    doubtful = [pool[i] for i in order if pool[i] not in own][:rounds]
    calm = [i for i in (pool[n] for n in order[::-1]) if i not in doubtful]
    calm = calm[: max(3 * rounds, len(calm) // 2)]  # the half that is surely at home
    rng.shuffle(calm)
    out: list[dict[str, Any]] = []
    for n in range(rounds):
        quiet = n % CALM == CALM - 1 or not doubtful
        songs = [] if quiet else [doubtful.pop(0)]
        while len(songs) < 3 and calm:
            songs.append(calm.pop())
        if len(songs) < 3:
            break
        doubt = None if quiet else songs[0]
        rng.shuffle(songs)
        out.append({"songs": songs, "doubt": doubt})
    return out


def _anchor(s: _Sounds, song: int, column: int, used: set[str]) -> int | None:
    """A song that stands for a genre: of those the user or a shop put there, one well inside it."""
    import numpy as np

    there = np.flatnonzero(s.votes[:, column])
    mine = _once(s, (s.ids[i] for i in there), used | {s.names.get(song, "")})
    if not mine:
        return None
    x = s.vectors[[s.at[i] for i in mine]] - s.middle
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
    weight = s.votes[[s.at[i] for i in mine], column]
    inside = x @ (x * weight[:, None]).mean(0)
    return mine[int(np.argmax(inside + 0.05 * weight))]


def _choices(
    s: _Sounds, song: int, homes: Floats, wrong: int | None = None
) -> list[tuple[int, int]]:
    """The genres a song may live in, closest first, each with a song that stands for it."""
    import numpy as np

    out: list[tuple[int, int]] = []
    used: set[str] = set()
    for column in np.argsort(-homes):
        g = s.real[int(column)]
        if homes[column] <= 0 or len(out) == HOMES:
            break
        # A genre and its own subgenre side by side would be a trick question.
        if g == wrong or any(s.tree.is_ancestor(g, c) or s.tree.is_ancestor(c, g) for c, _ in out):
            continue
        stands = _anchor(s, song, int(column), used)
        if stands is not None:
            used.add(s.names[stands])
            out.append((g, stands))
    return out


def _farther(s: _Sounds, song: int) -> Floats:
    """`homes` of one song, and after them every other genre by its three songs most like it.
    Around a hip-hop song there may be only hip-hop, and that is just what the user doubts."""
    import numpy as np

    homes: Floats = s.homes([song])[0].copy()
    like = s.alike([song])[0]
    like[[s.names.get(i) == s.names.get(song) for i in s.ids]] = -1  # itself and its copies
    refused = s.no.get(song, set())
    for n, g in enumerate(s.real):
        there = like[s.votes[:, n] > 0]
        if homes[n] <= 0 and len(there) and not any(s.tree.is_ancestor(x, g) for x in refused):
            homes[n] = 1e-4 * (1.01 + np.sort(there)[-3:].mean())
    return homes


def _elsewhere(
    s: _Sounds, song: int, wrong: int | None, rng: random.Random
) -> list[dict[str, Any]]:
    """One question about one song: something is off with where it is (D-138)."""
    if song not in s.playable:
        raise GameError(
            "Cratewise cannot ask about this song: it is not analyzed yet, or it is one of the"
            " songs of the test. Choose its genre by hand."
        )
    choices = _choices(s, song, _farther(s, song), wrong)
    if len(choices) < 2:
        raise GameError("Too few genres sound close to this song. Choose its genre by hand.")
    rng.shuffle(choices)
    return [{"songs": [song], "homes": choices, "wrong": wrong}]


def _home_rounds(
    conn: sqlite3.Connection, s: _Sounds, genre: int | None, rng: random.Random
) -> list[dict[str, Any]]:
    import numpy as np

    pool = _once(s, _members(conn, genre, "home"), set())
    if len(pool) > AT_MOST:
        pool = rng.sample(pool, AT_MOST)
    if len(pool) < FEWEST["home"]:
        return []
    like = s.alike(pool)[:, [s.at[i] for i in pool]]
    k = min(NEAR + 1, len(pool))
    near = np.argpartition(-like, k - 1, axis=1)[:, :k]
    homes = s.homes(pool)
    open_ = np.ones(len(pool), bool)
    left = homes.max(1) > 0
    out: list[dict[str, Any]] = []
    while left.any() and len(out) < ROUNDS["home"]:
        # The song that says something about the most others nobody asked about yet.
        reach = np.where(left, open_[near].sum(1), -1)
        n = int(np.argmax(reach))
        left[n] = False
        open_[near[n]] = False
        choices = _choices(s, pool[n], homes[n])
        if len(choices) > 1:
            rng.shuffle(choices)
            out.append({"songs": [pool[n]], "homes": choices})
    return out


def places(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Where a game is worth it: what says next to nothing first, then the biggest genres. Only
    what can start: the songs of the yardstick aren't asked about, and may leave too few."""
    tree = genres.load_tree(conn)
    can = _Can(_playable(conn), _names(conn))

    known = {
        g
        for t, g in conn.execute("SELECT track_id, genre_id FROM track_genres WHERE shown = 1")
        if t in can.playable and not genres.too_general(tree, [g])
    }
    # "Where does it live?" needs two genres to choose from, and not one inside the other.
    choice = any(
        not tree.is_ancestor(a, b) and not tree.is_ancestor(b, a) for a, b in combinations(known, 2)
    )

    def enough(genre: int | None, kind: Kind) -> bool:
        if kind == "home" and not choice:
            return False
        return len(_once(can, _members(conn, genre, kind), set())) >= FEWEST[kind]

    out: list[dict[str, Any]] = []
    nothing = len(_members(conn, None, "home"))
    if enough(None, "home"):
        out.append({"kind": "home", "genre_id": None, "name": "No genre yet", "songs": nothing})
    counts = {
        g: (n, only)
        for g, n, only in conn.execute(
            "SELECT c.ancestor_id, count(DISTINCT x.track_id),"
            " count(DISTINCT CASE WHEN x.genre_id = c.ancestor_id THEN x.track_id END)"
            " FROM track_genres x JOIN tracks t ON t.id = x.track_id AND t.status = 'present'"
            " JOIN genre_closure c ON c.descendant_id = x.genre_id WHERE x.shown = 1 GROUP BY 1"
        )
    }
    for g, (n, only) in counts.items():
        if genres.too_general(tree, [g]):
            if only >= FEWEST["home"] and enough(g, "home"):
                out.append({"kind": "home", "genre_id": g, "name": tree.names[g], "songs": only})
        elif n >= FEWEST["odd"] and enough(g, "odd"):
            out.append({"kind": "odd", "genre_id": g, "name": tree.names[g], "songs": n})
            big = sorted(counts, key=lambda o: -counts[o][0])
            if next(genre_check.opponents(conn, can, tree, g, big), None):
                out.append({"kind": "check", "genre_id": g, "name": tree.names[g], "songs": n})
            if only >= FEWEST["split"] and enough(g, "split"):
                out.append({"kind": "split", "genre_id": g, "name": tree.names[g], "songs": only})
    out.sort(key=lambda p: (list(TITLES).index(p["kind"]), -int(p["songs"] or 0), str(p["name"])))
    kinds: tuple[Kind, ...] = ("home", "odd", "check", "split")
    for kind in kinds:
        first = next((p for p in out if p["kind"] == kind), None)
        if first:  # a few covers for its picture
            some = _members(conn, first["genre_id"], kind)
            marks = ",".join("?" * min(len(some), 500))
            first["covers"] = [
                r[0]
                for r in conn.execute(
                    f"SELECT min(id) FROM tracks WHERE id IN ({marks}) AND has_artwork = 1"
                    " GROUP BY coalesce(album, id) ORDER BY 1 LIMIT 8",
                    some[:500],
                )
            ]
            # The same genre may lead two games: other covers, if there are enough.
            cut = 4 if kind in ("check", "split") and len(first["covers"]) == 8 else 0
            first["covers"] = first["covers"][cut : cut + 4]
    return [{"covers": [], **p} for p in out]


def helps_most(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The one game to play next (D-151): where the most songs have an open place. That is a song
    with only a wide genre or none, or one that sounds more like another genre than like its own.
    `songs`: how many. Each time it was played lately halves its weight, so the games change.

    "Two things in here?" and "Can you tell them apart?" are never suggested: no number says
    whether a genre holds two things, only the user can."""
    offered = places(conn)
    if not offered:
        return None
    s = _sounds(conn)
    looked, part = genre_wander.look(conn, s, None)
    doubts = [(i, g) for d, i, g in looked if d > 0]
    many = round(len(doubts) / part)  # in the whole library, if only a part was looked at
    since = (datetime.now(UTC) - timedelta(days=RESTS)).isoformat()
    played: dict[tuple[str, int | None], int] = {
        (kind, genre): n
        for kind, genre, n in conn.execute(
            "SELECT kind, genre_id, count(*) FROM games g WHERE created_at >= ? AND EXISTS"
            " (SELECT 1 FROM game_rounds r WHERE r.game_id = g.id AND r.said IS NOT NULL)"
            " GROUP BY 1, 2",
            (since,),
        )
    }

    def worth(p: dict[str, Any]) -> float:
        half: float = 0.5 ** played.get((p["kind"], p["genre_id"]), 0)
        return int(p["songs"]) * half

    homes = [p for p in offered if p["kind"] == "home"]
    odd = []
    for p in offered:
        if p["kind"] == "odd":
            n = round(sum(s.tree.is_ancestor(p["genre_id"], g) for _, g in doubts) / part)
            if n >= genre_wander.FEWEST:
                odd.append({**p, "songs": n})
    # Its parent holds the same songs and more: the finer genre is the better question, if most
    # of the doubtful ones are in there.
    odd.sort(key=lambda p: (-worth(p), p["name"]))
    if odd:
        best = odd[0]
        for p in odd[1:]:
            inside = s.tree.is_ancestor(best["genre_id"], p["genre_id"])
            if inside and worth(p) * 3 >= worth(best) * 2:
                best = p
        odd = [best]
    several = len({g for _, g in doubts})
    wander: list[dict[str, Any]] = []
    if several > 1 and len(doubts) >= genre_wander.FEWEST:
        # All of them at once is less to the point than one genre, so that needs twice as many.
        wander = [{"kind": "wander", "genre_id": None, "name": "The whole library",
                   "songs": many, "covers": []}]  # fmt: skip
    all_ = [(worth(p), p) for p in homes + odd] + [(worth(p) / 2, p) for p in wander]
    return max(all_, key=lambda x: x[0], default=(0.0, None))[1]


# ------------------------------------------------------------------------ playing


def begin(
    conn: sqlite3.Connection,
    kind: Kind,
    genre: int | None,
    rng: random.Random | None = None,
    song: int | None = None,
) -> int:
    """`song`: only about this one, which is wrong in `genre`."""
    rng = rng or random.Random()
    if genre is not None:
        genres._genre(conn, genre)
    if kind == "vibe" and song is None:
        raise GameError("Choose a song to start from.")
    if kind not in ("home", "vibe", "wander") and (
        genre is None or genres.too_general(genres.load_tree(conn), [genre])
    ):
        raise GameError("This genre is too wide for this game. Try “Where does it live?”.")
    s = _sounds(conn)
    if song is not None:
        if kind not in ("home", "vibe"):
            raise GameError("This game is not about a single song.")
        if kind == "vibe":
            genre = None
            first = genre_vibe.closest(s, [song], [], genre_vibe.EACH) if song in s.playable else []
            if len(first) < genre_vibe.EACH:
                raise GameError("Cratewise cannot start from this song: it is not analyzed yet,"
                                " or it is one of the songs of the test.")  # fmt: skip
            rounds = [{"songs": first, "seed": song}]
            rounds += [{"songs": [], "seed": song} for _ in range(genre_vibe.ROUNDS - 1)]
        else:
            rounds = _elsewhere(s, song, genre, rng)
    elif kind == "wander":
        rounds = genre_wander.rounds(conn, s, genre, rng)
        if not rounds:
            raise GameError("Cratewise finds no doubtful songs here.")
    elif kind == "check" and genre is not None:
        rounds = genre_check.rounds(conn, s, genre, rng)
        if not rounds:
            raise GameError("There is no second genre with enough analyzed songs to compare with.")
    elif kind == "split" and genre is not None:
        rounds = genre_split.rounds(conn, s, genre, rng)
    elif kind == "odd" and genre is not None:
        rounds = _odd_rounds(conn, s, genre, rng)
    else:
        rounds = _home_rounds(conn, s, genre, rng)
    if not rounds:
        raise GameError("There are not enough analyzed songs here for this game yet.")
    with transaction(conn):
        cur = conn.execute(
            "INSERT INTO games (kind, genre_id, created_at) VALUES (?, ?, ?)",
            (kind, genre, utc_now()),
        )
        game = int(cur.lastrowid or 0)
        conn.executemany(
            "INSERT INTO game_rounds (game_id, place, asked) VALUES (?, ?, ?)",
            [(game, n, json.dumps(r)) for n, r in enumerate(rounds)],
        )
    return game


def _game(conn: sqlite3.Connection, game: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM games WHERE id = ?", (game,)).fetchone()
    if r is None:
        raise LookupError("This game is no longer there.")
    return r  # type: ignore[no-any-return]


def _rounds(conn: sqlite3.Connection, game: int) -> list[dict[str, Any]]:
    return [
        {"place": r["place"], **json.loads(r["asked"]), "said": json.loads(r["said"] or "null")}
        for r in conn.execute("SELECT * FROM game_rounds WHERE game_id = ? ORDER BY place", (game,))
    ]


def state(conn: sqlite3.Connection, game: int) -> dict[str, Any]:
    """How far the game is and the next round. Never which song is the doubtful one."""
    g = _game(conn, game)
    tree = genres.load_tree(conn)
    rounds = _rounds(conn, game)
    here = {r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present'")}
    out: dict[str, Any] = {
        "id": game, "kind": g["kind"], "genre_id": g["genre_id"],
        "name": tree.names.get(g["genre_id"], "No genre yet"),
        "total": len(rounds), "done": sum(r["said"] is not None for r in rounds),
        "settled": g["settled_at"] is not None, "round": None,
        "single": any("wrong" in r for r in rounds),
        "seed": None,
    }  # fmt: skip
    if g["kind"] == "vibe":
        out["name"] = "Collect the vibe"
        out["seed"] = next(iter(ear._described(conn, [rounds[0]["seed"]])), None)
    if g["kind"] == "wander" and g["genre_id"] is None:
        out["name"] = "The whole library"
    chosen = genre_split.ends(rounds) if g["kind"] == "split" else None
    for r in rounds:
        if g["kind"] == "split" and rounds[0]["said"] and chosen is None:
            break  # no pair differed: there is nothing to sort by
        # A genre deleted or a file gone since: that round is no longer a question.
        pair = r.get("pair", [])
        homes = [(h, a) for h, a in r.get("homes", []) if h in tree.names and a in here]
        whole = (
            bool(r["songs"])
            and here.issuperset(r["songs"])
            and (
                {
                    "odd": True,
                    "split": True,
                    "vibe": True,
                    "home": len(homes) > 1,
                    "wander": r.get("in") in tree.names,
                }.get(g["kind"], tree.names.keys() >= set(pair))
            )
        )
        if r["said"] is None and whole and not g["settled_at"]:
            described = {
                d["id"]: d
                for d in ear._described(
                    conn, [*r["songs"], *(chosen or ()), *(a for _, a in homes)]
                )
            }
            out["round"] = {
                "place": r["place"],
                "songs": [described[i] for i in r["songs"]],
                "homes": [{"id": h, "name": tree.names[h], "song": described[a]} for h, a in homes],
            }
            if "in" in r:
                out["round"]["in"] = {"id": r["in"], "name": tree.names[r["in"]]}
            if "pairs" in r:
                pairs = [[described[i] for i in p] for p in r["pairs"]]
                out["round"] |= {"songs": pairs[0], "pairs": pairs}
            elif chosen and here.issuperset(chosen):
                out["round"]["ends"] = [described[i] for i in chosen]
            if pair:
                out["round"] |= {
                    "songs": [genre_check.blind(described[i], r["place"]) for i in r["songs"]],
                    "pair": [{"id": h, "name": tree.names[h]} for h in pair],
                }
            break
    return out


def answer(conn: sqlite3.Connection, game: int, place: int, said: dict[str, Any]) -> None:
    """odd: {"what": "odd", "song": id} | {"what": "all"} | {"what": "unsure"}
    split: first {"what": "pair", "pair": n} | "none"; then {"what": "side", "side": 0 or 1} |
    "both" | "none" | "unsure"
    home: {"what": "home", "genres": [ids], "fit": "borderline"?, "share": 0 to 1?} | "none" |
    "unsure". `share`: how much of the song is the first of two genres."""
    g = _game(conn, game)
    if g["settled_at"]:
        raise GameError("This game is already decided.")
    r = next((r for r in _rounds(conn, game) if r["place"] == place), None)
    if r is None:
        raise LookupError("This round doesn't exist.")
    what = said.get("what")
    clean: dict[str, Any] = {"what": what}
    fits = {"odd": ("odd", "all", "unsure"), "split": ("side", "both", "none", "unsure")}
    allowed = fits.get(g["kind"], ("home", "none", "unsure"))
    if g["kind"] == "vibe":
        allowed = ("some",)
    if g["kind"] == "wander":
        allowed = ("fits", "off", "unsure")
    if "pairs" in r:
        allowed = ("pair", "none")
    if what not in allowed:
        raise GameError("This answer doesn't fit the question.")
    if what in ("pair", "side"):
        n = said.get(what)
        if n is None or not 0 <= n < (len(r["pairs"]) if what == "pair" else 2):
            raise GameError("This answer doesn't fit the question.")
        clean[what] = n
    if what == "some":
        took = [i for i in r["songs"] if i in set(said.get("songs") or [])]
        if not r["songs"] or len(took) != len(set(said.get("songs") or [])):
            raise GameError("This song isn't part of the round.")
        clean["songs"] = took
    if what == "odd":
        if said.get("song") not in r["songs"]:
            raise GameError("This song isn't part of the round.")
        clean["song"] = said["song"]
    if what == "home":
        chosen = list(dict.fromkeys(said.get("genres") or []))
        if not chosen:
            raise GameError("Choose a genre, or say that none fits.")
        for c in chosen:
            genres._genre(conn, c)
        if "pair" in r and not set(chosen) <= set(r["pair"]):
            raise GameError("This genre is not one of the two.")
        share = said.get("share")
        if share is not None:
            if len(chosen) != 2 or not 0 < share < 1:
                raise GameError("A place between two genres needs two genres.")
            if share < 0.5:  # the one it is more of comes first
                chosen, share = chosen[::-1], 1 - share
            share = round(share, 3)
        fit = "borderline" if said.get("fit") and share is None else None
        clean |= {"genres": chosen, "fit": fit, "share": share}
    with transaction(conn):
        conn.execute(
            "UPDATE game_rounds SET said = ?, said_at = ? WHERE game_id = ? AND place = ?",
            (json.dumps(clean), utc_now(), game, place),
        )
        if g["kind"] == "vibe":
            rounds = _rounds(conn, game)
            after = next((x for x in rounds if x["place"] == place + 1), None)
            if after is not None and after["said"] is None:
                seed = after["seed"]
                yes, no = genre_vibe.sorted_out(seed, rounds)
                six = genre_vibe.closest(_sounds(conn), yes, no, genre_vibe.EACH)
                conn.execute(
                    "UPDATE game_rounds SET asked = ? WHERE game_id = ? AND place = ?",
                    (json.dumps({"songs": six, "seed": seed}), game, place + 1),
                )


def take_back(conn: sqlite3.Connection, game: int) -> None:
    """The last answer, while the game isn't decided."""
    if _game(conn, game)["settled_at"]:
        raise GameError("This game is already decided.")
    with transaction(conn):
        done = conn.execute(
            "UPDATE game_rounds SET said = NULL, said_at = NULL WHERE game_id = ? AND place ="
            " (SELECT max(place) FROM game_rounds WHERE game_id = ? AND said IS NOT NULL)",
            (game, game),
        )
        if not done.rowcount:
            raise GameError("There is no answer to take back.")


# ------------------------------------------------------------------------ the proposal


def _closest(s: _Sounds, song: int, leave: set[int], most: int = 3) -> list[int]:
    import numpy as np

    votes = s.homes([song])[0]
    order = [s.real[int(i)] for i in np.argsort(-votes) if votes[i] > 0]
    return [g for g in order if not any(s.tree.is_ancestor(x, g) for x in leave)][:most]


def proposal(conn: sqlite3.Connection, game: int) -> dict[str, Any]:
    """What the answers come to. `do`: out | borderline | stay | live; `heard`: it was played in
    the game (otherwise it only sounds like one that was, and waits for a yes)."""
    import numpy as np

    g = _game(conn, game)
    if g["kind"] == "check":
        checked = genre_check.report(conn, g["genre_id"], _rounds(conn, game))
        return checked or {"verdict": "few", "right": 0, "answers": 0, "items": [], "sides": []}
    s = _sounds(conn)
    if g["kind"] == "split":
        return genre_split.report(conn, s, g["genre_id"], _rounds(conn, game))
    if g["kind"] == "vibe":
        return genre_vibe.report(conn, s, _rounds(conn, game))
    if g["kind"] == "wander":
        return genre_wander.report(conn, s, _rounds(conn, game))
    rounds = [r for r in _rounds(conn, game) if r["said"] and r["said"]["what"] != "unsure"]
    items: list[dict[str, Any]] = []
    if g["kind"] == "odd":
        odd = [r["said"]["song"] for r in rounds if r["said"]["what"] == "odd"]
        fits = [i for r in rounds for i in r["songs"] if i not in odd]
        odd, fits = ([i for i in x if i in s.at] for x in (odd, fits))
        items += [
            {"song": i, "do": "out", "genres": _closest(s, i, {g["genre_id"]}), "heard": True}
            for i in odd
        ]
        # In a round where all belonged, the doubtful one was heard and passed.
        items += [
            {"song": r["doubt"], "do": "stay", "genres": [], "heard": True}
            for r in rounds
            if r["said"]["what"] == "all" and r["doubt"] in s.at
        ]
        if odd and fits:
            used = {s.names.get(i, "") for i in odd + fits}
            rest = _once(s, _members(conn, g["genre_id"], "odd"), used)[:AT_MOST]
            if rest:
                x = s.vectors[[s.at[i] for i in rest]] - s.middle
                x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
                to = [
                    (x @ ((s.vectors[[s.at[i] for i in some]] - s.middle).T))
                    for some in (odd, fits)
                ]
                stranger = to[0].max(1) - to[1].max(1)
                for n in np.argsort(-stranger)[:MORE]:
                    if stranger[n] > 0:
                        near = odd[int(np.argmax(to[0][n]))]
                        items.append({"song": rest[int(n)], "do": "out", "like": near,
                                      "genres": _closest(s, rest[int(n)], {g["genre_id"]}),
                                      "heard": False})  # fmt: skip
    else:
        placed = {
            r["songs"][0]: r["said"]
            for r in rounds
            if r["said"]["what"] == "home" and r["songs"][0] in s.at
        }
        for i, said in placed.items():
            alive = [x for x in said["genres"] if x in s.tree.names]
            if alive:
                do = "borderline" if said["fit"] else "live"
                share = said.get("share") if len(alive) == 2 else None
                items.append({"song": i, "do": do, "genres": alive, "heard": True, "share": share})
        # One song with something off, and none of the others fits: only the wrong genre goes.
        items += [
            {"song": r["songs"][0], "do": "out", "genres": [], "heard": True}
            for r in rounds
            if r.get("wrong") and r["said"]["what"] == "none"
        ]
        clear = [i for i, said in placed.items() if not said["fit"]]
        heard = {s.names.get(r["songs"][0], "") for r in rounds}
        rest = _once(s, _members(conn, g["genre_id"], "home"), heard)[:AT_MOST] if clear else []
        if rest:
            like = s.alike(rest)[:, [s.at[i] for i in clear]]
            homes = s.homes(rest)
            found = []
            for n, i in enumerate(rest):
                near = clear[int(np.argmax(like[n]))]
                best = s.real[int(np.argmax(homes[n]))] if homes[n].max() > 0 else None
                # Two signs, not one: it sounds like that song, and what is around it agrees.
                if best is not None and best in placed[near]["genres"]:
                    found.append((float(like[n].max()), i, near, best))
            for _, i, near, best in sorted(found, reverse=True)[: 2 * MORE]:
                items.append(
                    {"song": i, "do": "live", "genres": [best], "like": near, "heard": False}
                )
    described = {d["id"]: d for d in ear._described(conn, [i["song"] for i in items])}
    names = s.tree.names
    return {
        "items": [
            {**i, "song": described[i["song"]],
             "genres": [{"id": x, "name": names[x]} for x in i["genres"]]}
            for i in items if i["song"] in described
        ],
        "answers": sum(r["said"] is not None for r in _rounds(conn, game)),
    }  # fmt: skip


def settle(conn: sqlite3.Connection, game: int, decided: Sequence[dict[str, Any]]) -> int:
    """What the user decided, per song: {"song", "do", "genres", "share"?}. One step in the history;
    returns its number (0: nothing changed)."""
    g = _game(conn, game)
    if g["settled_at"]:
        raise GameError("This game is already decided.")
    mine = g["genre_id"]
    title = TITLES[g["kind"]]
    tree = genres.load_tree(conn)
    name = tree.names.get(mine, "No genre yet")
    songs = f"{len(decided)} {'song' if len(decided) == 1 else 'songs'}"
    with transaction(conn):
        before = genre_history.latest(conn)
        with step(conn, f"{title} {name}: {songs}"):
            if g["kind"] == "check":
                genre_check.decide(conn, _rounds(conn, game), {d["song"] for d in decided})
            wrong = next((r["wrong"] for r in _rounds(conn, game) if r.get("wrong")), None)
            for d in decided if g["kind"] != "check" else ():
                do, to = d["do"], list(d.get("genres") or [])
                if do not in ("out", "borderline", "stay", "live"):
                    raise GameError("This decision doesn't exist.")
                if do == "live" and not to:
                    raise GameError("Choose a genre for this song first.")
                if g["kind"] == "odd" and mine is not None:
                    fit = "borderline" if do == "borderline" else None
                    verdict = "rejected" if do == "out" else "accepted"
                    genres.set_track_genre(conn, [d["song"]], mine, verdict, fit)
                    fit = None
                else:
                    fit = "borderline" if do == "borderline" else None
                # It lives elsewhere now. Moved to a finer kind of the same, nothing was wrong.
                if (
                    wrong is not None
                    and (to or do == "out")
                    and not any(tree.is_ancestor(wrong, x) for x in to)
                ):
                    genres.set_track_genre(conn, [d["song"]], wrong, "rejected")
                if d.get("share") is not None:
                    if do != "live" or len(to) != 2:
                        raise GameError("A place between two genres needs two genres.")
                    genres.set_between(conn, [d["song"]], to[0], to[1], d["share"])
                    continue
                for x in to:
                    genres.set_track_genre(conn, [d["song"]], x, "accepted", fit)
        conn.execute(
            "UPDATE games SET settled_at = ?, decided = ? WHERE id = ?",
            (utc_now(), json.dumps(list(decided)), game),
        )
        after = genre_history.latest(conn)
    return after if after != before else 0


def settle_split(conn: sqlite3.Connection, game: int, sides: Sequence[dict[str, Any]]) -> int:
    """What becomes of the two sides (core/genre_split.py). One step in the history; returns its
    number (0: nothing changed)."""
    g = _game(conn, game)
    if g["settled_at"]:
        raise GameError("This game is already decided.")
    if g["kind"] != "split" or g["genre_id"] is None:
        raise GameError("This decision doesn't exist.")
    names = [n for x in sides if (n := (x.get("name") or "").strip())]
    here = {r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present'")}
    if any(i not in here for x in sides for i in x["songs"]):
        raise GameError("One of these songs is no longer there.")
    called = genres.load_tree(conn).names[g["genre_id"]]
    parts = " and ".join(f"“{n}”" for n in names) or "nothing new"
    with transaction(conn):
        after = genre_split.split(conn, g["genre_id"], f"{called}: {parts} inside it", sides)
        conn.execute(
            "UPDATE games SET settled_at = ?, decided = ? WHERE id = ?",
            (utc_now(), json.dumps(list(sides)), game),
        )
    return after


def settle_vibe(
    conn: sqlite3.Connection, game: int, name: str | None, parent: int | None, songs: Sequence[int]
) -> int:
    """The collected songs as a genre; without a name only the answers are kept."""
    g = _game(conn, game)
    if g["settled_at"]:
        raise GameError("This game is already decided.")
    if g["kind"] != "vibe":
        raise GameError("This decision doesn't exist.")
    here = {r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present'")}
    if not here.issuperset(songs):
        raise GameError("One of these songs is no longer there.")
    if parent is not None:
        genres._genre(conn, parent)
    text = (name or "").strip()
    with transaction(conn):
        after = genre_vibe.keep(conn, text, parent, list(dict.fromkeys(songs))) if text else 0
        conn.execute(
            "UPDATE games SET settled_at = ?, decided = ? WHERE id = ?",
            (utc_now(), json.dumps({"name": text, "songs": list(songs)}), game),
        )
    return after


def settle_wander(conn: sqlite3.Connection, game: int, songs: Sequence[int]) -> int:
    """`songs`: those the user keeps where they are, for good. The others wait for their games."""
    g = _game(conn, game)
    if g["settled_at"]:
        raise GameError("This game is already decided.")
    if g["kind"] != "wander":
        raise GameError("This decision doesn't exist.")
    with transaction(conn):
        after = genre_wander.keep(conn, _rounds(conn, game), songs)
        conn.execute(
            "UPDATE games SET settled_at = ?, decided = ? WHERE id = ?",
            (utc_now(), json.dumps({"songs": list(songs)}), game),
        )
    return after
