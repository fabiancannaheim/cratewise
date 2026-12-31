"""The yardstick (D-115): the user says by ear what genre 200 songs are, only to measure with.

Every method that guesses genres is compared on these answers, so none may ever learn from them:
`hidden` names the songs, their copies and everything on the same releases, and whatever learns
leaves those out. The answers don't become genres of the songs either.

Most songs are drawn blindly, so a result holds for the whole library. The rest is chosen so
that rare genres come up at all; `why` tells them apart. Some come back later, to see how steady
the user's own answer is: no method can be expected to do better.
"""

from __future__ import annotations

import random
import sqlite3
from collections import Counter, defaultdict
from typing import Any, Literal

from cratewise.core import ear, genres
from cratewise.core.matching import fold
from cratewise.db import transaction, utc_now

SIZE = 200
SHARE = 3  # never more than one song in so many: the rest is there to learn from and play with
BLIND = 0.7  # share drawn blindly
AGAIN = 0.1  # so many come back
GAP = 60  # songs in between, at least
FEWEST = 30  # with fewer songs there is nothing to measure

Sure = Literal["clear", "borderline", "unknown"]


class YardstickError(ValueError):
    """The text is for the user."""


# ------------------------------------------------------------------------ drawing


def _candidates(conn: sqlite3.Connection) -> list[tuple[int, tuple[int, ...]]]:
    """(song, genres guessed so far): one file per song, none the user has given a genre."""
    guessed: dict[int, list[int]] = defaultdict(list)
    for t, g in conn.execute(
        "SELECT track_id, genre_id FROM track_genres WHERE source != 'user'"
        " AND status != 'rejected' ORDER BY track_id, genre_id"
    ):
        guessed[t].append(g)
    tree = genres.load_tree(conn)
    out, seen = [], set()
    for r in conn.execute(
        "SELECT id, artist, title, mix, filename, match_key FROM tracks t WHERE status = 'present'"
        " AND fingerprint IS NOT NULL AND duration_s BETWEEN ? AND ? AND NOT EXISTS (SELECT 1"
        " FROM track_genres g WHERE g.track_id = t.id AND g.source = 'user') ORDER BY id",
        (ear.SHORT_S, ear.LONG_S),
    ):
        name = r["match_key"] or f"{fold(r['artist'] or '')}|{fold(r['title'] or r['filename'])}"
        if name in seen:
            continue
        seen.add(name)
        real = tuple(
            dict.fromkeys(g for g in guessed[r["id"]] if not genres.too_general(tree, [g]))
        )
        out.append((int(r["id"]), real))
    return out


def _draw(songs: list[tuple[int, tuple[int, ...]]], rng: random.Random) -> list[tuple[int, str]]:
    size = min(SIZE, max(FEWEST, len(songs) // SHARE), len(songs))
    songs = rng.sample(songs, len(songs))
    blind, rest = songs[: round(size * BLIND)], songs[round(size * BLIND) :]
    chosen = [(t, "random") for t, _ in blind]
    have = Counter(g for _, gs in blind for g in gs)
    while len(chosen) < size:
        # The genre that came up least so far, and a song somebody believes to be it.
        waiting = {g for _, gs in rest for g in gs}
        if waiting:
            rare = min(sorted(waiting), key=lambda g: have[g])
            i = next(i for i, (_, gs) in enumerate(rest) if rare in gs)
        else:
            i = 0
        t, gs = rest.pop(i)
        have.update(gs)
        chosen.append((t, "rare"))
    rng.shuffle(chosen)
    gap = min(GAP, size // 3)
    at = [(float(i), t, why) for i, (t, why) in enumerate(chosen)]
    for i in rng.sample(range(size - gap), min(round(size * AGAIN), size - gap)):
        at.append((rng.uniform(i + gap, size), chosen[i][0], "again"))
    return [(t, why) for _, t, why in sorted(at)]


def begun(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM yardstick LIMIT 1").fetchone() is not None


def begin(conn: sqlite3.Connection, rng: random.Random | None = None) -> None:
    """Draw the songs, once and for all."""
    if begun(conn):
        raise YardstickError("The songs are already chosen.")
    songs = _candidates(conn)
    if len(songs) < FEWEST:
        raise YardstickError(f"This needs at least {FEWEST} analyzed songs.")
    drawn = _draw(songs, rng or random.Random())
    with transaction(conn):
        if begun(conn):  # by another window, in the meantime
            raise YardstickError("The songs are already chosen.")
        kept: dict[int, int] = {}
        for place, (track, why) in enumerate(drawn):
            if track not in kept:
                kept[track] = _keep(conn, track)
            conn.execute(
                "INSERT INTO yardstick (song_id, place, why) VALUES (?, ?, ?)",
                (kept[track], place, why),
            )


def _keep(conn: sqlite3.Connection, track: int) -> int:
    old = conn.execute("SELECT id FROM kept_songs WHERE track_id = ?", (track,)).fetchone()
    if old:
        return int(old[0])
    cur = conn.execute(
        "INSERT INTO kept_songs (track_id, artist, title, mix, match_key, isrc, duration_s,"
        " content_hash, fingerprint) SELECT id, artist, title, mix, match_key, isrc, duration_s,"
        " content_hash, fingerprint FROM tracks WHERE id = ?",
        (track,),
    )
    return int(cur.lastrowid or 0)


# ------------------------------------------------------------------------ asking


def ask(conn: sqlite3.Connection) -> dict[str, Any]:
    """How far the user is, and the next song. Without its genres: they would answer."""
    total, done = conn.execute("SELECT COUNT(*), COUNT(said_at) FROM yardstick").fetchone()
    out: dict[str, Any] = {"total": total, "done": done, "song": None, "result": None}
    last = conn.execute(
        "SELECT id FROM yardstick WHERE said_at IS NOT NULL ORDER BY place DESC LIMIT 1"
    ).fetchone()
    out["last"] = last[0] if last else None
    entry = conn.execute(
        "SELECT y.id, k.track_id FROM yardstick y JOIN kept_songs k ON k.id = y.song_id"
        " JOIN tracks t ON t.id = k.track_id AND t.status = 'present'"
        " WHERE y.said_at IS NULL ORDER BY y.place LIMIT 1"
    ).fetchone()
    if entry:
        (song,) = ear._described(conn, [entry[1]])
        out["song"] = {"entry": entry[0], **song}
    elif done:
        out["result"] = result(conn)
    return out


def _word(conn: sqlite3.Connection, word: str | None) -> tuple[int | None, str | None]:
    text = " ".join((word or "").split())[:80]
    if not text:
        return None, None
    tree = genres.load_tree(conn)
    gid = tree.by_norm.get(genres.normalize(text))
    return gid, tree.names[gid] if gid else text


def answer(
    conn: sqlite3.Connection, entry: int, sure: Sure, genre: str | None, second: str | None = None
) -> None:
    """The user's word for the main genre, maybe a second one. Any word is right."""
    main, other = _word(conn, genre), _word(conn, second)
    if sure == "unknown":
        main = other = (None, None)
    elif main[1] is None:
        raise YardstickError("Choose a genre, or say that you can't tell.")
    if other == main:
        other = (None, None)
    with transaction(conn):
        done = conn.execute(
            "UPDATE yardstick SET said_at = ?, sure = ?, genre_id = ?, genre = ?, second_id = ?,"
            " second = ? WHERE id = ?",
            (utc_now(), sure, *main, *other, entry),
        )
        if not done.rowcount:
            raise LookupError("This song isn't part of the yardstick.")


def take_back(conn: sqlite3.Connection, entry: int) -> None:
    with transaction(conn):
        done = conn.execute(
            "UPDATE yardstick SET said_at = NULL, sure = NULL, genre_id = NULL, genre = NULL,"
            " second_id = NULL, second = NULL WHERE id = ? AND said_at IS NOT NULL",
            (entry,),
        )
        if not done.rowcount:
            raise LookupError("There is no answer to take back.")


def result(conn: sqlite3.Connection) -> dict[str, Any]:
    """What was said, and how steady it is where a song came back."""
    rows = conn.execute("SELECT * FROM yardstick WHERE said_at IS NOT NULL").fetchall()
    first = {r["song_id"]: r for r in rows if r["why"] != "again"}
    same = near = asked = 0
    for r in rows:
        a = first.get(r["song_id"])
        if r["why"] != "again" or a is None or not (a["genre"] and r["genre"]):
            continue
        asked += 1
        if fold(a["genre"]) == fold(r["genre"]):
            same += 1
        elif {a["genre"], a["second"]} & {r["genre"], r["second"]} - {None}:
            near += 1
    count = Counter(r["genre"] for r in first.values() if r["genre"])
    return {
        "songs": len(first),
        "unknown": sum(r["sure"] == "unknown" for r in first.values()),
        "borderline": sum(r["sure"] == "borderline" for r in first.values()),
        "again": {"same": same, "near": near, "of": asked},
        "genres": [{"name": g, "songs": n} for g, n in count.most_common()],
    }


# ------------------------------------------------------------------------ apart


def hidden(conn: sqlite3.Connection) -> set[int]:
    """Files nothing may learn genres from: the yardstick's songs, their copies, and everything
    else on the same releases (the same producer on the same day gives the answer away)."""
    mine = (
        "SELECT k.track_id FROM yardstick y JOIN kept_songs k ON k.id = y.song_id"
        " WHERE k.track_id IS NOT NULL"
    )
    out = {int(r[0]) for r in conn.execute(mine)}
    for sql in (
        "SELECT id FROM tracks WHERE match_key IN (SELECT match_key FROM tracks"
        f" WHERE id IN ({mine}) AND match_key IS NOT NULL)",
        "SELECT track_id FROM duplicate_members WHERE group_id IN"
        f" (SELECT group_id FROM duplicate_members WHERE track_id IN ({mine}))",
        # The few releases first: compared song by song this takes half a minute at 60,000 songs.
        "WITH m AS MATERIALIZED (SELECT DISTINCT album, coalesce(album_artist, artist) AS artist"
        f" FROM tracks WHERE id IN ({mine}) AND trim(album) != '')"
        " SELECT id FROM tracks WHERE album IN (SELECT album FROM m) AND EXISTS (SELECT 1 FROM m"
        " WHERE m.album = tracks.album"
        " AND m.artist IS coalesce(tracks.album_artist, tracks.artist))",
    ):
        out |= {int(r[0]) for r in conn.execute(sql)}
    return out
