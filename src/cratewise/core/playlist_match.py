"""Which playlist tracks are in the library (docs/PLAN_V2.md, M9).

Results are computed when asked for (fast: one index of the library, dictionary
lookups), so they always reflect the latest scan, clean-up and the user's decisions.

Statuses:
- owned       the same recording (same ISRC, or same artist/title/mix and length);
- owned_edit  the same song in another edit: Radio Edit <-> Extended Mix <-> Original
              Mix ... with no other remixer involved (the user's rule);
- uncertain   probably, but artist or title only nearly agree: the user confirms;
- missing     not in the library; `others` lists other versions the user owns
              (remixes, dubs ...), which deliberately don't count.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import cached_property, lru_cache
from itertools import pairwise
from typing import Any

from cratewise.analyzers.titles import split_mix
from cratewise.core.duplicates import Candidate, score_track
from cratewise.core.matching import (
    artist_names,
    artist_set,
    fold,
    match_key,
    normalize_mix,
    normalize_title,
)
from cratewise.core.spotify import split_spotify_title
from cratewise.db import transaction, utc_now

STATUSES = ("owned", "owned_edit", "uncertain", "missing")
_RANK = {s: i for i, s in enumerate(STATUSES)}
TITLE_CLOSE = 0.88  # SequenceMatcher ratio for "nearly the same title"
MAX_OTHERS = 5

# Words that name an *edit* of the same production. Whatever is left of a mix name after
# removing them identifies the version: "" = the original production; "dennis ferrer
# remix", "dub", "instrumental" ... are other versions.
_EDIT_WORDS = frozenset(
    [
        "original",
        "extended",
        "radio",
        "edit",
        "mix",
        "version",
        "club",
        "short",
        "long",
        "full",
        "length",
        "album",
        "single",
        "main",
        "clean",
        "explicit",
        "dirty",
        "vocal",
        "remaster",
        "remastered",
        "mixed",
        "intro",
        "outro",
        "dj",
    ]
)
_ALIASES = (
    (re.compile(r"\brmx\b"), "remix"),
    (re.compile(r"\bre ?edit\b"), "reedit"),
    (re.compile(r"\ba ?cap+el+a\b"), "acapella"),
    (re.compile(r"\binstr\b"), "instrumental"),
    (re.compile(r"\b\d+\b"), " "),  # years ("2012 Remaster"), "12 inch" ...
    (re.compile(r"\binch\b"), " "),
)


@lru_cache(maxsize=20_000)
def version_of(mix: str | None) -> str:
    """'' for the original production in any edit; otherwise what makes it different.

    'Radio Edit', 'Extended Mix', '2012 Remaster' -> ''; 'Dennis Ferrer Extended Remix'
    -> 'dennis ferrer remix'; 'Extended Dub' -> 'dub'; 'Todd Terje Edit' -> 'todd terje'.
    """
    m = fold(mix or "")
    for pattern, repl in _ALIASES:
        m = pattern.sub(repl, m)
    return " ".join(w for w in m.split() if w not in _EDIT_WORDS)


def _without_remixers(names: frozenset[str], version: str) -> frozenset[str]:
    """Spotify often lists the remixer as an artist; drop names that are in the mix."""
    rest = frozenset(n for n in names if not (version and f" {n} " in f" {version} "))
    return rest or names


def durations_agree(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return True
    return abs(a - b) <= max(3.0, 0.02 * max(a, b))


# ---------------------------------------------------------------------- library index


_artist_names = lru_cache(maxsize=50_000)(artist_names)


@dataclass
class LibTrack:
    id: int
    artist: str
    title: str
    mix: str | None
    duration_s: float | None
    isrc: str | None
    ext: str
    is_lossless: int | None
    bitrate_kbps: int | None
    path: str
    file: Candidate
    title_n: str
    main: frozenset[str]
    all: frozenset[str]
    mix_n: str
    version: str
    # for the set flow chart and covers (U6)
    bpm: float | None = None
    key_camelot: str | None = None
    energy: float | None = None
    has_artwork: int | None = None
    # ISRCs found online (MusicBrainz, M12): a recording can have several
    isrcs: frozenset[str] = frozenset()

    @cached_property
    def quality(self) -> float:
        """Only asked of the few songs that match: for all of them it would take seconds."""
        return score_track(self.file)[0]

    @property
    def rank(self) -> tuple[float, int]:
        """The best first. Of two equally good files always the same one, also after a restart:
        it decides what goes onto the USB stick."""
        return -self.quality, self.id

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "artist": self.artist, "title": self.title, "mix": self.mix,
            "duration_s": self.duration_s, "ext": self.ext, "is_lossless": self.is_lossless,
            "bitrate_kbps": self.bitrate_kbps, "path": self.path, "bpm": self.bpm,
            "key_camelot": self.key_camelot, "energy": self.energy,
            "has_artwork": self.has_artwork,
        }  # fmt: skip


@dataclass
class LibraryIndex:
    tracks: dict[int, LibTrack] = field(default_factory=dict)
    rows: dict[int, tuple[Any, ...]] = field(default_factory=dict)  # what each was made of
    by_isrc: dict[str, list[LibTrack]] = field(default_factory=lambda: defaultdict(list))
    by_title: dict[str, list[LibTrack]] = field(default_factory=lambda: defaultdict(list))
    by_artist: dict[str, list[LibTrack]] = field(default_factory=lambda: defaultdict(list))


_SQL = """
    SELECT t.id, t.path, r.path AS root_path, t.filename, t.ext, t.size_bytes, t.content_hash,
           t.status, t.is_lossless, t.bitrate_kbps, t.sample_rate, t.duration_s, t.artist,
           t.title, t.mix, t.label, t.year, t.has_artwork, t.cutoff_hz, t.quality_verdict,
           t.match_key, t.isrc, t.bpm, t.key_camelot, t.energy
    FROM tracks t JOIN library_roots r ON r.id = t.root_id
    WHERE t.status = 'present' AND r.enabled = 1
"""


def build_index(conn: sqlite3.Connection, before: LibraryIndex | None = None) -> LibraryIndex:
    """`before`: the index from before a change; what is still the same is taken from it."""
    idx = LibraryIndex()
    extra: dict[int, set[str]] = defaultdict(set)
    for r in conn.execute(
        "SELECT track_id, value FROM track_values WHERE field = 'isrc'"
        " AND (source = 'user' OR status IN ('auto', 'accepted'))"
    ):
        extra[r[0]].add(str(r[1]).upper())
    old = before.rows if before else {}
    for row in conn.execute(_SQL):
        key = (*row, frozenset(extra.get(row["id"], ())))
        had = old.get(row["id"])
        t = before.tracks[row["id"]] if before and had == key else _lib_track(row, key[-1])
        idx.rows[t.id] = key
        idx.tracks[t.id] = t
        if t.isrc:
            idx.by_isrc[t.isrc].append(t)
        if t.title_n and t.main:
            idx.by_title[t.title_n].append(t)
            for name in t.all:
                idx.by_artist[name].append(t)
    for tid in extra:
        if lt := idx.tracks.get(tid):
            for code in lt.isrcs - {lt.isrc}:
                idx.by_isrc[code].append(lt)
    return idx


def _lib_track(row: sqlite3.Row, isrcs: frozenset[str]) -> LibTrack:
    d = dict(row)
    isrc = (d.pop("isrc") or "").strip().upper() or None
    bpm, key, energy = d.pop("bpm"), d.pop("key_camelot"), d.pop("energy")
    cand = Candidate(**d)
    title, mix = cand.title or "", cand.mix
    if title and not mix:  # mix still inside the title tag ("Song - Radio Edit")
        title, mix = split_spotify_title(title)
    main, every = _artist_names(cand.artist or "")
    version = version_of(mix)
    return LibTrack(
        id=cand.id, artist=cand.artist or "", title=cand.title or "", mix=cand.mix,
        duration_s=cand.duration_s, isrc=isrc, ext=cand.ext or "",
        is_lossless=cand.is_lossless, bitrate_kbps=cand.bitrate_kbps, path=cand.path,
        file=cand, title_n=normalize_title(title),
        main=_without_remixers(main, version), all=_without_remixers(every, version),
        mix_n=normalize_mix(mix), version=version, bpm=bpm, key_camelot=key,
        energy=energy, has_artwork=cand.has_artwork, isrcs=isrcs,
    )  # fmt: skip


_cache_lock = threading.Lock()
_cache: dict[str, tuple[int, LibraryIndex]] = {}


def library_version(conn: sqlite3.Connection) -> int:
    """Goes up when a track changes in anything that matters here (triggers, migration 0024)."""
    return int(conn.execute("SELECT n FROM library_version").fetchone()[0])


def library_index(conn: sqlite3.Connection) -> LibraryIndex:
    """Cached per database until tracks change."""
    db = next((f for _s, n, f in conn.execute("PRAGMA database_list") if n == "main"), "")
    now = library_version(conn)
    with _cache_lock:
        hit = _cache.get(db)
        if hit and hit[0] == now and db:
            return hit[1]
    idx = build_index(conn, hit[1] if hit else None)
    if not conn.in_transaction:  # what isn't final may be taken back
        with _cache_lock:
            _cache[db] = (now, idx)
    return idx


# ---------------------------------------------------------------------- one item


@dataclass
class Want:
    """A playlist entry, normalized once."""

    title_n: str
    names: frozenset[str]
    mix_n: str
    version: str
    isrc: str | None
    duration_s: float | None
    keys: list[str]


def item_keys(item: dict[str, Any]) -> list[str]:
    """Stable names for a playlist song (decisions are stored under these)."""
    keys = []
    if item.get("external_id"):
        keys.append(f"sp:{item['external_id']}")
    if item.get("isrc"):
        keys.append(f"isrc:{str(item['isrc']).upper()}")
    mk = match_key(item.get("artist"), item.get("title"), item.get("mix"))
    if mk:
        keys.append(f"meta:{mk}")
    return keys


def want_of(item: dict[str, Any]) -> Want:
    title, mix = item.get("title") or "", item.get("mix")
    if not mix:
        title, mix = split_mix(title)
    version = version_of(mix)
    artists = item.get("artists") or [item.get("artist") or ""]
    names = _without_remixers(artist_set(artists), version)
    return Want(
        title_n=normalize_title(title), names=names, mix_n=normalize_mix(mix),
        version=version, isrc=(item.get("isrc") or "").upper() or None,
        duration_s=item.get("duration_s"), keys=item_keys(item),
    )  # fmt: skip


def _artists(w: Want, t: LibTrack) -> str:
    """'strong' (same people), 'subset' (one side lists more), 'overlap', or ''."""
    if not w.names or not t.main:
        return ""
    if t.main <= w.names <= t.all or w.names == t.main:
        return "strong"
    if w.names <= t.all or t.main <= w.names:
        return "subset"
    return "overlap" if w.names & t.all else ""


@lru_cache(maxsize=20_000)
def _places(text: str) -> dict[str, int]:
    """Per letter, where it stands in the text, as bits."""
    out: dict[str, int] = {}
    for i, c in enumerate(text):
        out[c] = out.get(c, 0) | (1 << i)
    return out


def _in_common(a: str, b: str) -> int:
    """How many letters both have in the same order (longest common subsequence), worked out
    for all places of `a` at once with the bits of one number (Hyyrö 2004)."""
    at = _places(a)
    full = (1 << len(a)) - 1
    row = full
    for c in b:
        hit = row & at.get(c, 0)
        row = ((row + hit) | (row - hit)) & full
    return len(a) - row.bit_count()


def _title_close(a: str, b: str) -> bool:
    """SequenceMatcher's ratio, asked only where it can be high enough: what it counts is never
    more than the shorter text, nor than the letters in common in the same order."""
    if not a or not b:
        return False
    if a == b:
        return True
    both = len(a) + len(b)
    if 2.0 * min(len(a), len(b)) / both < TITLE_CLOSE:
        return False
    if 2.0 * _in_common(a, b) / both < TITLE_CLOSE:
        return False
    return _ratio(a, b) >= TITLE_CLOSE


@lru_cache(maxsize=100_000)  # the same titles meet again on every visit to Playlists
def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


@dataclass
class Verdict:
    status: str
    track: LibTrack | None = None
    reason: str = ""
    source: str = "auto"  # or "user"
    others: list[tuple[LibTrack, str]] = field(default_factory=list)


def _classify(w: Want, t: LibTrack) -> tuple[str, str] | None:
    """(status, reason) of one library track for one playlist entry, or None."""
    if w.isrc and (t.isrc == w.isrc or w.isrc in t.isrcs):
        return "owned", "same ISRC (the same recording)"
    rel = _artists(w, t)
    if not rel:
        return None
    exact_title = w.title_n == t.title_n
    if not exact_title and not _title_close(w.title_n, t.title_n):
        return None
    if w.version != t.version:
        return "other", t.mix or "Original"
    same_length = durations_agree(w.duration_s, t.duration_s)
    if exact_title and (rel == "strong" or (rel == "subset" and same_length)):
        if w.mix_n == t.mix_n and same_length:
            return "owned", "same artist, title and mix"
        what = t.mix or "Original"
        if w.mix_n == t.mix_n:
            return "owned_edit", f"same song, different length ({what})"
        return "owned_edit", f"another edit of the same song: {what}"
    if not exact_title:
        return "uncertain", "title almost the same"
    return "uncertain", "artists differ slightly"


def match_item(
    w: Want,
    idx: LibraryIndex,
    decisions: dict[str, list[tuple[int, str]]],
    known: set[int] | None = None,
) -> Verdict:
    """`known` collects every file that is, or may be, this song."""
    said_not: set[int] = set()
    for key in w.keys:
        for track_id, verdict in decisions.get(key, ()):
            if verdict == "same" and track_id in idx.tracks:
                if known is not None:
                    known.add(track_id)
                return Verdict("owned", idx.tracks[track_id], "you confirmed this file", "user")
            if verdict == "not":
                said_not.add(track_id)

    cands: dict[int, LibTrack] = {}
    if w.isrc:
        cands.update((t.id, t) for t in idx.by_isrc.get(w.isrc, ()))
    cands.update((t.id, t) for t in idx.by_title.get(w.title_n, ()))
    for name in w.names:  # near-identical titles by the same artists
        for t in idx.by_artist.get(name, ()):
            if t.id not in cands and t.title_n[:1] == w.title_n[:1]:
                cands[t.id] = t

    best: Verdict = Verdict("missing")
    others: list[tuple[LibTrack, str]] = []
    for t in cands.values():
        if t.id in said_not:
            continue
        found = _classify(w, t)
        if found is None:
            continue
        status, reason = found
        if status == "other":
            others.append((t, reason))
            continue
        if known is not None:
            known.add(t.id)
        better = _RANK[status] < _RANK[best.status] or (
            status == best.status and best.track is not None and t.rank < best.track.rank
        )
        if better:
            if best.track is not None:
                others.append((best.track, best.status))
            best = Verdict(status, t, reason)
        else:
            others.append((t, status))
    # One entry per version (duplicates of a file: show the best copy only).
    seen = {(best.track.title_n, best.track.mix_n)} if best.track else set()
    for t, rel in sorted(others, key=lambda o: o[0].rank):
        if (t.title_n, t.mix_n) not in seen and len(best.others) < MAX_OTHERS:
            seen.add((t.title_n, t.mix_n))
            best.others.append((t, rel))
    return best


def match_entry(
    item: dict[str, Any],
    idx: LibraryIndex,
    decisions: dict[str, list[tuple[int, str]]],
) -> Verdict:
    """An entry of an own playlist names its file. Everything else is looked up by song."""
    if item.get("own"):
        t = idx.tracks.get(item["track_id"] or 0)
        if t is not None:
            return Verdict("owned", t, "the file you chose")
        # The file is gone: only the same recording may stand in, never another edit.
        v = match_item(want_of(item), idx, {})
        return v if v.status == "owned" else Verdict("missing")
    return match_item(want_of(item), idx, decisions)


# ---------------------------------------------------------------------- playlists


def load_decisions(conn: sqlite3.Connection) -> dict[str, list[tuple[int, str]]]:
    out: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for key, track_id, verdict in conn.execute(
        "SELECT item_key, track_id, verdict FROM playlist_decisions ORDER BY decided_at"
    ):
        out[key].append((int(track_id), verdict))
    return out


def _items(conn: sqlite3.Connection, playlist_id: int) -> list[dict[str, Any]]:
    own = conn.execute(
        "SELECT 1 FROM playlists WHERE id = ? AND source = 'own'", (playlist_id,)
    ).fetchone()
    rows = conn.execute(
        "SELECT position, external_id, artist, artists, title, mix, album, isrc, duration_s,"
        " url, added_at, track_id FROM playlist_items WHERE playlist_id = ? ORDER BY position",
        (playlist_id,),
    ).fetchall()
    return [
        {**dict(r), "artists": json.loads(r["artists"] or "[]"), "own": own is not None}
        for r in rows
    ]


def match_playlist(
    conn: sqlite3.Connection, playlist_id: int, idx: LibraryIndex | None = None
) -> list[dict[str, Any]]:
    """Every item of the playlist with its `match`. `idx`: for many playlists in a row."""
    idx = idx or library_index(conn)
    decisions = load_decisions(conn)
    out = []
    for item in _items(conn, playlist_id):
        v = match_entry(item, idx, decisions)
        if item["own"] and v.track is not None:  # what the library calls it now
            t = v.track
            item |= {"artist": t.artist, "artists": [t.artist], "title": t.title or item["title"],
                     "mix": t.mix, "duration_s": t.duration_s}  # fmt: skip
        item["match"] = {
            "status": v.status,
            "source": v.source,
            "reason": v.reason,
            "track": v.track.public() if v.track else None,
            "others": [{**t.public(), "relation": r} for t, r in v.others],
        }
        out.append(item)
    return out


def summarize(items: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts = dict.fromkeys(STATUSES, 0)
    for it in items:
        counts[it["match"]["status"]] += 1
    return counts


COVERS = 4
SHAPE = 24

# The sidebar, Playlists, USB ... ask for the overviews at the same moment. One works them
# out, the others wait for that answer; it holds until the library, the user's decisions or
# the playlist itself change.
Files = dict[int, list[tuple[int, str]]]  # track -> positions it stands at, with the status
_overview_lock = threading.Lock()
_overview_cache: dict[int, tuple[Any, LibraryIndex, dict[str, Any], Files]] = {}


def overviews(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """Per imported playlist: counts per status, and up to four owned files with cover
    art in playlist order (a 2x2 mosaic for playlists without an image, U6)."""
    return {pid: about for pid, (about, _) in _overviews(conn).items()}


def _overviews(conn: sqlite3.Connection) -> dict[int, tuple[dict[str, Any], Files]]:
    with _overview_lock:
        idx = library_index(conn)
        decisions = load_decisions(conn)
        entries: dict[int, list[tuple[Any, ...]]] = {
            r[0]: [(r[1],)] for r in conn.execute("SELECT id, source FROM playlists")
        }
        for r in conn.execute(
            "SELECT playlist_id, position, external_id, artist, artists, title, mix, isrc,"
            " duration_s, track_id FROM playlist_items ORDER BY playlist_id, position"
        ):
            entries[r[0]].append(tuple(r))
        said = sorted(decisions.items())
        out: dict[int, tuple[dict[str, Any], Files]] = {}
        for pid, rows in entries.items():
            hit = _overview_cache.get(pid)
            if hit is None or hit[1] is not idx or hit[0] != (said, rows):
                hit = ((said, rows), idx, *_overview(conn, pid, idx, decisions))
                _overview_cache[pid] = hit
            out[pid] = hit[2], hit[3]
        for gone in set(_overview_cache) - set(entries):
            del _overview_cache[gone]
    return out


def _overview(
    conn: sqlite3.Connection,
    pid: int,
    idx: LibraryIndex,
    decisions: dict[str, list[tuple[int, str]]],
) -> tuple[dict[str, Any], Files]:
    statuses: list[dict[str, Any]] = []
    files: Files = {}
    covers: list[int] = []
    energies: list[float] = []
    seconds = 0.0
    for it in _items(conn, pid):
        v = match_entry(it, idx, decisions)
        statuses.append({"match": {"status": v.status}})
        t = v.track
        if t is not None and v.status != "missing":
            files.setdefault(t.id, []).append((it["position"], v.status))
        if t is not None and v.status in ("owned", "owned_edit"):
            seconds += t.duration_s or 0
            if t.energy is not None:
                energies.append(t.energy)
        if (
            len(covers) < COVERS
            and t is not None
            and v.status in ("owned", "owned_edit")
            and t.has_artwork
            and t.id not in covers
        ):
            covers.append(t.id)
    return {
        "counts": summarize(statuses),
        "covers": covers,
        "shape": shape(energies),
        "seconds": round(seconds),
    }, files


def shape(energies: list[float], parts: int = SHAPE) -> list[float]:
    """How the energy runs through a playlist, in at most `parts` steps (the mean of each)."""
    n = min(parts, len(energies))
    cuts = [round(i * len(energies) / n) for i in range(n + 1)] if n else []
    return [round(sum(energies[a:b]) / (b - a), 2) for a, b in pairwise(cuts)]


def summaries(conn: sqlite3.Connection) -> dict[int, dict[str, int]]:
    """Counts per status for every imported playlist (for the overview cards)."""
    return {pid: o["counts"] for pid, o in overviews(conn).items()}


def playlists_with_track(conn: sqlite3.Connection, track_id: int) -> list[dict[str, Any]]:
    """The playlists in which this file stands for a song (owned, other edit or still to
    check), with the song's positions (for the track detail: "in playlists")."""
    known = _overviews(conn)
    out = []
    for pl in conn.execute("SELECT id, name, source, image_url FROM playlists ORDER BY name"):
        if pl["id"] in known and (hits := known[pl["id"]][1].get(track_id)):
            out.append({
                **dict(pl), "positions": [p for p, _ in hits], "status": hits[0][1],
            })  # fmt: skip
    return out


def decide(conn: sqlite3.Connection, item: dict[str, Any], track_id: int, verdict: str) -> None:
    """Remember 'this file is / isn't that song' ('clear' forgets the answer). No to a file is no
    to its duplicates as well, or the same question comes again about the next copy."""
    keys = item_keys(item)
    if not keys:
        raise ValueError("this playlist entry has no artist/title to remember it by")
    with transaction(conn):
        marks = ",".join("?" * len(keys))
        if verdict == "same":  # one confirmed file per song: replace earlier answers
            conn.execute(
                f"DELETE FROM playlist_decisions WHERE item_key IN ({marks}) AND verdict='same'",
                keys,
            )
        conn.execute(
            f"DELETE FROM playlist_decisions WHERE item_key IN ({marks}) AND track_id = ?",
            (*keys, track_id),
        )
        copies = [
            int(r[0])
            for r in conn.execute(
                "SELECT DISTINCT b.track_id FROM duplicate_members a"
                " JOIN duplicate_groups g ON g.id = a.group_id AND g.status != 'ignored'"
                " JOIN duplicate_members b ON b.group_id = g.id AND b.track_id != a.track_id"
                " WHERE a.track_id = ?",
                (track_id,),
            )
        ]
        conn.executemany(
            f"DELETE FROM playlist_decisions WHERE item_key IN ({marks}) AND track_id = ?"
            " AND verdict = 'not'",
            [(*keys, c) for c in copies],
        )
        if verdict in ("same", "not"):
            # A copy the user confirmed keeps that answer.
            sure = {
                r[0]
                for r in conn.execute(
                    f"SELECT track_id FROM playlist_decisions WHERE item_key IN ({marks})", keys
                )
            }
            also = [c for c in copies if c not in sure] if verdict == "not" else []
            conn.executemany(
                "INSERT INTO playlist_decisions (item_key, track_id, verdict, decided_at)"
                " VALUES (?, ?, ?, ?)",
                [(keys[0], t, verdict, utc_now()) for t in (track_id, *also)],
            )


def inherit(conn: sqlite3.Connection, group_id: int, keeper: int) -> None:
    """The kept file stands for the songs its removed copies stood for, unless the user said
    something else about it."""
    conn.execute(
        """INSERT OR IGNORE INTO playlist_decisions
             (item_key, track_id, verdict, decided_at, inherited_from)
           SELECT d.item_key, :keeper, d.verdict, d.decided_at, d.track_id
           FROM playlist_decisions d
           JOIN duplicate_members m ON m.track_id = d.track_id AND m.group_id = :g
           JOIN tracks t ON t.id = d.track_id AND t.status = 'quarantined'
           WHERE d.track_id != :keeper ORDER BY d.decided_at DESC""",
        {"g": group_id, "keeper": keeper},
    )


def drop_inherited(conn: sqlite3.Connection, restored: int) -> None:
    conn.execute("DELETE FROM playlist_decisions WHERE inherited_from = ?", (restored,))


def get_item(conn: sqlite3.Connection, playlist_id: int, position: int) -> dict[str, Any] | None:
    for it in _items(conn, playlist_id):
        if it["position"] == position:
            return it
    return None
