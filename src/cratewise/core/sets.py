"""Building a set from the library (M36): which songs come into question, and what the page shows.

Nothing is stored here. The page saves a draft as an ordinary own playlist.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from cratewise.core import own_playlists, set_builder, set_order
from cratewise.core.genres import filter_sql
from cratewise.core.playlist_match import LibTrack, library_index, match_playlist
from cratewise.core.playlists import PlaylistError, get_playlist
from cratewise.core.sound_map import embeddings

TOO_SHORT_S, TOO_LONG_S = 45, 20 * 60  # a sample; a recording or a mix
SHOWN_LEFT_OUT = 300
DRAFT_TRIES = 5
Source = Literal["playlist", "genre", "library"]


@dataclass(frozen=True)
class Wish:
    source: Source
    source_id: int | None = None
    minutes: float = 90
    per_song: float = 5  # minutes until the next song takes over
    bpm_min: float | None = None
    bpm_max: float | None = None
    shape: set_order.Shape = "peak"
    keep: dict[int, int] = field(default_factory=dict)  # place -> track
    must: tuple[int, ...] = ()
    ban: tuple[int, ...] = ()
    seed: int = 0
    unlike: Sequence[int] = ()  # "another draft": not this one again
    places: int | None = None  # exactly so many songs, whatever the length


def _source_ids(conn: sqlite3.Connection, source: Source, source_id: int | None) -> Iterable[int]:
    if source == "playlist":
        if source_id is None or get_playlist(conn, source_id) is None:
            raise PlaylistError("This playlist doesn't exist any more.")
        return own_playlists.owned_tracks(match_playlist(conn, source_id))
    if source == "genre":
        where, args = filter_sql([source_id or 0], [], [], False)
        sql = "SELECT t.id FROM tracks t WHERE t.status = 'present' AND " + " AND ".join(where)
        return [int(r[0]) for r in conn.execute(sql, args)]
    return list(library_index(conn).tracks)


def _same_song(t: LibTrack) -> tuple[Any, ...]:
    """Copies and edits of one song share it; a remix has its own."""
    return (t.title_n, t.main, t.version) if t.title_n and t.main else (t.id,)


def in_range(bpm: float, low: float | None, high: float | None) -> bool:
    """Half and double time count: 87 plays as 174."""
    return any(
        (low is None or b >= low - 0.05) and (high is None or b <= high + 0.05)
        for b in (bpm, bpm * 2, bpm / 2)
    )


def _candidates(
    conn: sqlite3.Connection, wish: Wish
) -> tuple[dict[int, LibTrack], list[tuple[LibTrack, str]]]:
    """Songs that come into question, and the others with the reason."""
    tracks = library_index(conn).tracks
    wanted = [i for i in (*wish.keep.values(), *wish.must) if i in tracks]
    fit = {i: tracks[i] for i in wanted}
    taken = {_same_song(t) for t in fit.values()}
    # "Never" means the song: no other copy or edit takes its place.
    never = {_same_song(tracks[i]) for i in wish.ban if i in tracks}
    out: list[tuple[LibTrack, str]] = []
    rest: list[LibTrack] = []
    ranged = wish.bpm_min is not None or wish.bpm_max is not None
    for i in _source_ids(conn, wish.source, wish.source_id):
        t = tracks.get(i)
        if t is None or i in fit:
            continue
        if _same_song(t) in never:
            out.append((t, "ban"))
        elif t.duration_s is not None and t.duration_s < TOO_SHORT_S:
            out.append((t, "short"))
        elif t.duration_s is not None and t.duration_s > TOO_LONG_S:
            out.append((t, "long"))
        elif ranged and not t.bpm:
            out.append((t, "no_tempo"))
        elif ranged and t.bpm and not in_range(t.bpm, wish.bpm_min, wish.bpm_max):
            out.append((t, "tempo"))
        else:
            rest.append(t)
    for t in sorted(rest, key=lambda t: (-t.quality, t.id)):
        song = _same_song(t)
        if song in taken:
            out.append((t, "copy"))
        else:
            taken.add(song)
            fit[t.id] = t
    return fit, out


def _songs(
    conn: sqlite3.Connection, tracks: Sequence[LibTrack], sound: bool = True
) -> list[set_order.Song]:
    roles = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT tl.track_id, l.rule FROM track_labels tl JOIN labels l ON l.id = tl.label_id"
            " WHERE tl.shown = 1 AND l.rule LIKE 'role:%'"
            " ORDER BY tl.source = 'user', tl.confidence"
        )
    }
    ids, vectors = embeddings(conn) if sound else ((), ())
    at = {int(tid): n for n, tid in enumerate(ids)}
    return [
        set_order.Song(
            t.bpm, t.key_camelot, t.energy, t.artist, roles.get(t.id, ""),
            vectors[at[t.id]] if t.id in at else None,
        )
        for t in tracks
    ]  # fmt: skip


def _plays(t: LibTrack, per_song: float) -> float:
    return min(t.duration_s or per_song * 60, per_song * 60)


def build(conn: sqlite3.Connection, wish: Wish) -> dict[str, Any]:
    fit, out = _candidates(conn, wish)
    if len(fit) < 2:
        return {
            "songs": [], "quality": None, "seconds": 0, "enough": False,
            **_left_out(out, fit.values()),
        }  # fmt: skip
    ids = list(fit)
    songs = _songs(conn, [fit[i] for i in ids], sound=False)
    index = {i: n for n, i in enumerate(ids)}
    needed = [index[i] for i in (*wish.keep.values(), *wish.must) if i in index]
    drawn = [ids[n] for n in set_builder.pool(songs, needed, wish.seed)]
    # Short songs end before the next one is due: a few more are needed then.
    usual = sum(_plays(fit[i], wish.per_song) for i in drawn) / len(drawn)
    places = wish.places or max(2, round(wish.minutes * 60 / usual))
    places = min(places, set_builder.MAX_PLACES)
    at = {i: n for n, i in enumerate(drawn)}
    kept = {p: at[i] for p, i in wish.keep.items() if i in at}
    songs = _songs(conn, [fit[i] for i in drawn])
    must = [at[i] for i in wish.must if i in at]
    chosen: list[int] = []
    for again in range(DRAFT_TRIES if wish.unlike else 1):
        # The same set can be the best one again: then chance gets a bigger say.
        order = set_builder.choose(
            songs, places, wish.shape, kept, must, wish.seed + 1000 * again, 1 + again
        )
        chosen = [drawn[n] for n in order]
        if chosen != list(wish.unlike):
            break
    used = set(chosen)
    return {
        **describe(conn, chosen, wish.per_song),
        "enough": len(chosen) >= places,
        **_left_out(out, [t for i, t in fit.items() if i not in used]),
    }


def _left_out(out: list[tuple[LibTrack, str]], unused: Iterable[LibTrack]) -> dict[str, Any]:
    rows = [*((t, "unused") for t in unused), *out]
    return {
        "left_out": dict(Counter(why for _t, why in rows)),
        "left_out_songs": [{**t.public(), "why": why} for t, why in rows[:SHOWN_LEFT_OUT]],
    }


def describe(conn: sqlite3.Connection, ids: Sequence[int], per_song: float) -> dict[str, Any]:
    """These songs as a set: when each starts, and which steps are hard."""
    tracks = library_index(conn).tracks
    chosen = [tracks[i] for i in ids if i in tracks]
    songs = _songs(conn, chosen, sound=False)
    start, rows = 0.0, []
    for n, t in enumerate(chosen):
        rows.append({
            "track": t.public(), "start_s": round(start),
            "hard": set_builder.hard(songs[n - 1], songs[n]) if n else [],
        })  # fmt: skip
        start += _plays(t, per_song)
    return {"songs": rows, "quality": asdict(set_order.quality(songs)), "seconds": round(start)}


def fits(
    conn: sqlite3.Connection, wish: Wish, ids: Sequence[int], place: int, bridge: bool
) -> list[dict[str, Any]]:
    """Songs for this place: instead of the one there, from the same source; or, as a bridge,
    between it and the one before, from the whole library and without a hard step."""
    tracks = library_index(conn).tracks
    now = [tracks[i] for i in ids if i in tracks]
    if len(now) != len(ids) or not (1 if bridge else 0) <= place < len(now):
        raise PlaylistError("The library has changed. Build the set again.")
    source: Source = "library" if bridge else wish.source
    pool = Wish(
        source, None if bridge else wish.source_id,
        bpm_min=None if bridge else wish.bpm_min, bpm_max=None if bridge else wish.bpm_max,
        must=tuple(ids), ban=wish.ban,
    )  # fmt: skip
    found, _ = _candidates(conn, pool)
    here = set(ids)
    rest = [t for i, t in found.items() if i not in here]
    songs = _songs(conn, rest, sound=False)
    a, *_ = _songs(conn, [now[place - 1]], sound=False) if place else [None]
    after = place if bridge else place + 1
    b, *_ = _songs(conn, [now[after]], sound=False) if after < len(now) else [None]
    if bridge and a and b:
        good = [
            n for n, s in enumerate(songs)
            if s.key and s.bpm and not set_builder.hard(a, s) and not set_builder.hard(s, b)
        ]  # fmt: skip
        rest, songs = [rest[n] for n in good], [songs[n] for n in good]
    like = None if bridge else _songs(conn, [now[place]], sound=False)[0]
    return [
        {
            **rest[n].public(),
            "hard_before": set_builder.hard(a, songs[n]) if a else [],
            "hard_after": set_builder.hard(songs[n], b) if b else [],
        }
        for n in set_builder.between(songs, a, b, like)
    ]
