"""Duplicate finder (docs/CLEANUP.md -> Duplicate detection, Grouping, Keeper scoring).

Three kinds of evidence that two files are the same recording, strongest first:

- exact: same size and same content hash (byte-identical copies)
- same_audio: the acoustic fingerprints match, and the lengths are within ±3 s / ±2 %
- same_metadata: same normalized artist|title|mix and similar length, but the audio
  couldn't confirm it (fingerprint missing, or not similar enough)

Pairs are joined into groups (a "connected component": A~B and B~C puts A, B and C in
one group). A group is only as certain as its weakest necessary link. Each member gets
a keeper score with readable reasons; the best one is the suggested keeper.

Only reads the database and writes duplicate_groups/duplicate_members. Never touches
files.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.db import transaction, utc_now
from cratewise.paths import is_under, path_key

KINDS = ("exact", "same_audio", "same_metadata")  # strongest first
_RANK = {k: i for i, k in enumerate(KINDS)}

DURATION_TOLERANCE_S = 3.0
DURATION_TOLERANCE_REL = 0.02
# Fingerprint similarity = share of identical bits over the aligned overlap (random
# audio gives ~0.5). On the user's test copy every real duplicate scored >= 0.92 and
# every different song <= 0.84 (D-020); 0.90 sits in that gap.
FP_THRESHOLD = 0.90
# Different mix names (e.g. "Original Mix" vs "Radio Edit") need near-identical audio:
# never group different versions just because their intros sound alike.
FP_DIFFERENT_MIX_THRESHOLD = 0.97

# Fingerprint index (to avoid comparing every pair): each track is filed under some of
# its fingerprint values (low bits dropped: they flip most between encodings) together
# with a coarse duration bucket. Candidates must share several such values.
_FP_SKIP = 10  # first frames: often silence/fade-in shared by unrelated tracks
_FP_MIDDLE = 480  # one minute in
_FP_INDEX_FRAMES = 120  # ~15 s of fingerprint, at each of the two places
_FP_DROP_BITS = 4
_FP_MIN_SHARED = 4
_FP_SMALL_SHIFT = 3  # frames (~0.4 s): encoder delay/padding differences
_FP_MAX_BUCKET = 200  # values shared by many tracks say nothing (silence, test tones)
_FP_MIN_OVERLAP = 50  # frames (~6 s)
_DURATION_BUCKET_S = 8.0  # >= 2 x tolerance, so a match is always in a neighbouring bucket


# ---------------------------------------------------------------------- data


@dataclass
class Candidate:
    """The columns the finder and the keeper scoring need."""

    id: int
    path: str
    root_path: str
    filename: str
    ext: str
    size_bytes: int | None
    content_hash: str | None
    status: str
    is_lossless: int | None
    bitrate_kbps: int | None
    sample_rate: int | None
    duration_s: float | None
    artist: str | None
    title: str | None
    mix: str | None
    label: str | None
    year: int | None
    has_artwork: int | None
    cutoff_hz: int | None
    quality_verdict: str | None
    match_key: str | None
    truncated: int | None = None  # the sound stops before the file does
    fingerprint: NDArray[np.uint32] | None = None


_CANDIDATE_SQL = """
    SELECT t.id, t.path, r.path AS root_path, t.filename, t.ext, t.size_bytes, t.content_hash,
           t.status, t.is_lossless, t.bitrate_kbps, t.sample_rate, t.duration_s, t.artist,
           t.title, t.mix, t.label, t.year, t.has_artwork, t.cutoff_hz, t.quality_verdict,
           t.match_key, t.fingerprint,
           (SELECT json_extract(q.extra, '$.truncated') FROM analysis_runs q
            WHERE q.track_id = t.id AND q.analyzer = 'quality') AS truncated
    FROM tracks t JOIN library_roots r ON r.id = t.root_id
"""


def _candidate(row: sqlite3.Row) -> Candidate:
    d = dict(row)
    blob = d.pop("fingerprint")
    c = Candidate(**d)
    if blob:
        c.fingerprint = np.frombuffer(blob, dtype="<u4")
    return c


def load_candidates(conn: sqlite3.Connection) -> list[Candidate]:
    """Present tracks in enabled folders: only those can be compared and cleaned up."""
    rows = conn.execute(
        _CANDIDATE_SQL + " WHERE t.status = 'present' AND r.enabled = 1 ORDER BY t.id"
    ).fetchall()
    return [_candidate(r) for r in rows]


def load_tracks(conn: sqlite3.Connection, ids: Iterable[int]) -> list[Candidate]:
    ids = list(ids)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = conn.execute(_CANDIDATE_SQL + f" WHERE t.id IN ({marks})", ids).fetchall()
    return [_candidate(r) for r in rows]


# ---------------------------------------------------------------------- pairs


@dataclass(frozen=True)
class Pair:
    a: int
    b: int
    kind: str
    confidence: float
    similarity: float | None = None


def durations_close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= max(DURATION_TOLERANCE_S, DURATION_TOLERANCE_REL * max(a, b))


def fingerprint_similarity(
    a: NDArray[np.uint32], b: NDArray[np.uint32], offsets: Iterable[int] = range(-40, 41)
) -> tuple[float, int]:
    """Best share of identical bits over the overlap, trying the given frame offsets
    (b shifted against a). Returns (similarity, offset); 0.0 if nothing overlaps enough."""
    best, best_off = 0.0, 0
    for off in offsets:
        if off >= 0:
            x, y = a[off:], b
        else:
            x, y = a, b[-off:]
        n = min(len(x), len(y))
        if n < _FP_MIN_OVERLAP:
            continue
        errors = int(np.bitwise_count(x[:n] ^ y[:n]).sum())
        s = 1.0 - errors / (32.0 * n)
        if s > best:
            best, best_off = s, off
    return best, best_off


def _mix_part(match_key: str | None) -> str | None:
    return match_key.rpartition("|")[2] if match_key else None


def _different_mixes(a: Candidate, b: Candidate) -> bool:
    ma, mb = _mix_part(a.match_key), _mix_part(b.match_key)
    return ma is not None and mb is not None and ma != mb


def audio_confidence(similarity: float) -> float:
    """0.80 at the threshold up to 0.99 for identical fingerprints."""
    span = (similarity - FP_THRESHOLD) / (1.0 - FP_THRESHOLD)
    return round(min(0.99, max(0.80, 0.80 + 0.19 * span)), 3)


def exact_pairs(tracks: Sequence[Candidate]) -> list[Pair]:
    by_hash: dict[tuple[int | None, str], list[int]] = defaultdict(list)
    for t in tracks:
        if t.content_hash:
            by_hash[(t.size_bytes, t.content_hash)].append(t.id)
    pairs: list[Pair] = []
    for ids in by_hash.values():
        pairs.extend(Pair(ids[0], other, "exact", 1.0) for other in ids[1:])
    return pairs


def _index_keys(fp: NDArray[np.uint32]) -> list[tuple[int, int]]:
    """(position, value) at the start and in the middle: a start of silence or one long tone
    says nothing."""
    keys = fp >> np.uint32(_FP_DROP_BITS)
    return [
        (at + i, key)
        for at in (_FP_SKIP, _FP_MIDDLE)
        for i, key in enumerate(keys[at : at + _FP_INDEX_FRAMES].tolist())
    ]


def audio_pairs(
    tracks: Sequence[Candidate],
    skip: set[tuple[int, int]] | None = None,
    progress: Callable[[int, int], None] | None = None,
    wanted: set[int] | None = None,
) -> list[Pair]:
    """Fingerprint matches between tracks of similar length; with `wanted`, only between one of
    those and any other track."""
    fps = [t for t in tracks if t.fingerprint is not None and t.duration_s is not None]
    by_id = {t.id: t for t in fps}
    skip = skip or set()
    # value + duration bucket -> [(track id, position)]
    index: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for t in fps:
        if wanted is not None and t.id not in wanted:
            continue
        assert t.fingerprint is not None and t.duration_s is not None
        bucket = int(t.duration_s // _DURATION_BUCKET_S)
        seen: set[int] = set()
        for pos, key in _index_keys(t.fingerprint):
            if key not in seen:
                seen.add(key)
                index[(key, bucket)].append((t.id, pos))

    pairs: list[Pair] = []
    for n, t in enumerate(fps):
        if progress and n % 500 == 0:
            progress(n, len(fps))
        if wanted is not None and t.id in wanted:
            continue
        assert t.fingerprint is not None and t.duration_s is not None
        tol = max(DURATION_TOLERANCE_S, DURATION_TOLERANCE_REL * t.duration_s * 1.03)
        lo = int((t.duration_s - tol) // _DURATION_BUCKET_S)
        hi = int((t.duration_s + tol) // _DURATION_BUCKET_S)
        shared: Counter[int] = Counter()
        offsets: dict[int, Counter[int]] = defaultdict(Counter)
        seen = set()
        for pos, key in _index_keys(t.fingerprint):
            if key in seen:
                continue
            seen.add(key)
            for bucket in range(lo, hi + 1):
                hits = index.get((key, bucket))
                if not hits or len(hits) > _FP_MAX_BUCKET:
                    continue
                for other, other_pos in hits:
                    if wanted is not None or other > t.id:  # each pair once
                        shared[other] += 1
                        offsets[other][other_pos - pos] += 1
        for other, count in shared.items():
            if count < _FP_MIN_SHARED or (t.id, other) in skip:
                continue
            o = by_id[other]
            if not durations_close(t.duration_s, o.duration_s):
                continue
            assert o.fingerprint is not None
            # Shared values rarely line up at one offset (single bit flips), so try the
            # usual small encoder shifts plus the most-voted shift (different silence).
            # `off` = position in o minus position in t, i.e. t is shifted by -off.
            off = offsets[other].most_common(1)[0][0]
            tries = {*range(-_FP_SMALL_SHIFT, _FP_SMALL_SHIFT + 1), -off - 1, -off, -off + 1}
            sim, _ = fingerprint_similarity(t.fingerprint, o.fingerprint, sorted(tries))
            needed = FP_DIFFERENT_MIX_THRESHOLD if _different_mixes(t, o) else FP_THRESHOLD
            if sim >= needed:
                pairs.append(Pair(t.id, other, "same_audio", audio_confidence(sim), round(sim, 4)))
    if progress:
        progress(len(fps), len(fps))
    return pairs


def metadata_pairs(tracks: Sequence[Candidate], skip: set[tuple[int, int]]) -> list[Pair]:
    """Same artist|title|mix and similar length, not already confirmed by the audio."""
    by_key: dict[str, list[Candidate]] = defaultdict(list)
    for t in tracks:
        if t.match_key:
            by_key[t.match_key].append(t)
    pairs = []
    for group in by_key.values():
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                if (a.id, b.id) in skip or not durations_close(a.duration_s, b.duration_s):
                    continue
                if a.fingerprint is None or b.fingerprint is None:
                    pairs.append(Pair(a.id, b.id, "same_metadata", 0.7))
                    continue
                # Both fingerprinted but no match: the audio argues against it.
                sim, _ = fingerprint_similarity(a.fingerprint, b.fingerprint)
                conf = 0.5 + 0.2 * min(1.0, max(0.0, (sim - 0.6) / (FP_THRESHOLD - 0.6)))
                pairs.append(Pair(a.id, b.id, "same_metadata", round(conf, 3), round(sim, 4)))
    return pairs


# ---------------------------------------------------------------------- grouping


@dataclass
class Group:
    members: list[int]
    kind: str
    confidence: float
    links: list[Pair] = field(default_factory=list)


def group_pairs(pairs: Iterable[Pair]) -> list[Group]:
    """Connected components. Strongest links first (Kruskal), so a group's kind and
    confidence come from the weakest link that was really needed to join it."""
    parent: dict[int, int] = {}

    def find(x: int) -> int:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    used: list[Pair] = []
    for p in sorted(pairs, key=lambda p: (_RANK[p.kind], -p.confidence)):
        ra, rb = find(p.a), find(p.b)
        if ra != rb:
            parent[ra] = rb
            used.append(p)
    comps: dict[int, Group] = {}
    for p in used:
        root = find(p.a)
        g = comps.setdefault(root, Group([], p.kind, p.confidence))
        g.links.append(p)
        if (_RANK[p.kind], -p.confidence) > (_RANK[g.kind], -g.confidence):
            g.kind = p.kind
        g.confidence = min(g.confidence, p.confidence)
    members: dict[int, set[int]] = defaultdict(set)
    for x in parent:
        members[find(x)].add(x)
    for root, g in comps.items():
        g.members = sorted(members[root])
    return sorted(comps.values(), key=lambda g: g.members[0])


def find_groups(
    tracks: Sequence[Candidate], progress: Callable[[int, int], None] | None = None
) -> list[Group]:
    exact = exact_pairs(tracks)
    done = {(min(p.a, p.b), max(p.a, p.b)) for p in exact}
    audio = audio_pairs(tracks, done, progress)
    done |= {(p.a, p.b) for p in audio}
    meta = metadata_pairs(tracks, done)
    return group_pairs([*exact, *audio, *meta])


# ---------------------------------------------------------------------- keeper scoring

FORMAT_POINTS = (10, 8, 6, 2)
_FORMAT_ALIASES = {"aif": "aiff", "aifc": "aiff"}
_FORMAT_NAMES = {"aiff": "AIFF", "flac": "FLAC", "wav": "WAV", "mp3": "MP3", "m4a": "M4A"}
_TIDY_NAME = re.compile(r"^[^-]+? - .+$")
_COPY_SUFFIX = re.compile(r"(\(\d+\)|\bcopy\b|\bkopie\b)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Reason:
    text: str
    points: float


def _format_of(t: Candidate) -> str:
    ext = (t.ext or "").lower().lstrip(".")
    return _FORMAT_ALIASES.get(ext, ext)


def score_track(
    t: Candidate,
    preferred_formats: Sequence[str] = ("aiff", "flac", "wav", "mp3"),
    preferred_folder_keys: Sequence[str] = (),
) -> tuple[float, list[Reason]]:
    reasons: list[Reason] = []
    if t.status != "present":
        reasons.append(Reason("file is missing", -1000))
    if t.truncated:
        reasons.append(Reason("the sound stops early", -200))
    if t.is_lossless == 1 and t.quality_verdict == "fake_lossless":
        reasons.append(Reason("fake lossless (made from an MP3)", -50))
    elif t.is_lossless == 1:
        reasons.append(Reason("lossless", 100))
    elif t.bitrate_kbps:
        reasons.append(Reason(f"{t.bitrate_kbps} kbps", t.bitrate_kbps / 10))
    nyquist = (t.sample_rate or 44100) // 2
    cutoff = min(t.cutoff_hz or nyquist, nyquist)
    if cutoff > 15000:
        reasons.append(
            Reason(f"sound up to {cutoff / 1000:.1f} kHz", round((cutoff - 15000) / 200, 1))
        )
    fmt = _format_of(t)
    order = [_FORMAT_ALIASES.get(f.lower(), f.lower()) for f in preferred_formats]
    if fmt in order and order.index(fmt) < len(FORMAT_POINTS):
        name = _FORMAT_NAMES.get(fmt, fmt.upper())
        reasons.append(Reason(f"{name} (preferred format)", FORMAT_POINTS[order.index(fmt)]))
    tags = {"artist": t.artist, "title": t.title, "mix": t.mix, "label": t.label, "year": t.year}
    have = [k for k, v in tags.items() if v not in (None, "")]
    if have:
        text = "complete tags" if len(have) == len(tags) else f"tags: {', '.join(have)}"
        reasons.append(Reason(text, 2 * len(have)))
    if t.has_artwork:
        reasons.append(Reason("artwork", 3))
    stem = PurePath(t.filename or "x").stem
    if _TIDY_NAME.match(stem) and not _COPY_SUFFIX.search(stem):
        reasons.append(Reason("tidy filename", 2))
    if preferred_folder_keys and any(is_under(path_key(t.path), k) for k in preferred_folder_keys):
        reasons.append(Reason("in a preferred folder", 5))
    return round(sum(r.points for r in reasons), 1), reasons


def choose_keeper(scored: dict[int, float], tracks: dict[int, Candidate]) -> int:
    """Highest score; ties: shorter path (fewer nested copies), then the older row."""
    return min(scored, key=lambda i: (-scored[i], len(tracks[i].path), i))


# ---------------------------------------------------------------------- persistence


@dataclass
class FindResult:
    tracks: int = 0
    groups: int = 0
    by_kind: dict[str, int] = field(default_factory=dict)
    kept_decisions: int = 0
    files_in_groups: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "tracks": self.tracks,
            "groups": self.groups,
            "by_kind": self.by_kind,
            "kept_decisions": self.kept_decisions,
            "files_in_groups": self.files_in_groups,
        }


def _existing_groups(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for r in conn.execute("SELECT * FROM duplicate_groups"):
        out[r["id"]] = {**dict(r), "members": set()}
    for r in conn.execute("SELECT group_id, track_id FROM duplicate_members"):
        if r["group_id"] in out:
            out[r["group_id"]]["members"].add(r["track_id"])
    return out


def _members_json(reasons: list[Reason]) -> str:
    return json.dumps([{"text": r.text, "points": r.points} for r in reasons])


def find_duplicates(
    conn: sqlite3.Connection,
    preferred_formats: Sequence[str] = ("aiff", "flac", "wav", "mp3"),
    preferred_folders: Sequence[str] = (),
    progress: Callable[[int, int], None] | None = None,
) -> FindResult:
    """Recompute all duplicate groups.

    Keeps the user's decisions: a group whose members are exactly the same as before
    keeps its id, status ("not duplicates" stays ignored) and a keeper the user picked.
    Resolved groups stay as a record unless one of their files shows up in a new group.
    """
    tracks = load_candidates(conn)
    by_id = {t.id: t for t in tracks}
    groups = find_groups(tracks, progress)
    folder_keys = [path_key(f) for f in preferred_folders if f]
    now = utc_now()
    res = FindResult(tracks=len(tracks))

    old = _existing_groups(conn)
    old_by_members = {frozenset(g["members"]): gid for gid, g in old.items()}
    in_new: set[int] = {m for g in groups for m in g.members}

    with transaction(conn):
        kept: set[int] = set()
        for g in groups:
            scored: dict[int, float] = {}
            reasons: dict[int, list[Reason]] = {}
            for m in g.members:
                scored[m], reasons[m] = score_track(by_id[m], preferred_formats, folder_keys)
            auto_keeper = choose_keeper(scored, by_id)
            gid = old_by_members.get(frozenset(g.members))
            if gid is not None and old[gid]["status"] != "resolved":
                prev = old[gid]
                user_keeper = prev["keeper_source"] == "user" and prev["keeper_track_id"] in scored
                keeper = prev["keeper_track_id"] if user_keeper else auto_keeper
                if user_keeper or prev["status"] == "ignored":
                    res.kept_decisions += 1
                conn.execute(
                    "UPDATE duplicate_groups SET kind=?, confidence=?, keeper_track_id=?,"
                    " keeper_source=?, updated_at=? WHERE id=?",
                    (g.kind, g.confidence, keeper, "user" if user_keeper else "auto", now, gid),
                )
                conn.execute("DELETE FROM duplicate_members WHERE group_id=?", (gid,))
                kept.add(gid)
            else:
                cur = conn.execute(
                    "INSERT INTO duplicate_groups (kind, confidence, keeper_track_id,"
                    " keeper_source, status, created_at, updated_at)"
                    " VALUES (?, ?, ?, 'auto', 'open', ?, ?)",
                    (g.kind, g.confidence, auto_keeper, now, now),
                )
                gid = int(cur.lastrowid or 0)
            conn.executemany(
                "INSERT INTO duplicate_members (group_id, track_id, score, reasons)"
                " VALUES (?, ?, ?, ?)",
                [(gid, m, scored[m], _members_json(reasons[m])) for m in g.members],
            )
            res.by_kind[g.kind] = res.by_kind.get(g.kind, 0) + 1
            res.files_in_groups += len(g.members)
        for gid, prev_group in old.items():
            if gid in kept:
                continue
            if prev_group["status"] == "resolved" and not (prev_group["members"] & in_new):
                continue
            conn.execute("DELETE FROM duplicate_groups WHERE id=?", (gid,))
    res.groups = len(groups)
    return res


# ---------------------------------------------------------------------- review (API)

MEMBER_COLUMNS = (
    "id", "path", "filename", "ext", "codec", "status", "size_bytes", "is_lossless",
    "bitrate_kbps", "bitrate_mode", "sample_rate", "bit_depth", "duration_s", "artist",
    "title", "mix", "label", "year", "has_artwork", "cutoff_hz", "quality_verdict", "bpm",
    "key_camelot", "rel_path",
)  # fmt: skip
GROUP_STATUSES = ("open", "resolved", "ignored")


class ReviewError(ValueError):
    """Invalid review request; the message is shown to the user."""


def _group_filter(
    status: str | None, kind: str | None, min_confidence: float | None
) -> tuple[str, list[Any]]:
    where: list[str] = ["1=1"]
    params: list[Any] = []
    if status:
        if status not in GROUP_STATUSES:
            raise ReviewError(f"Unknown status {status!r}.")
        where.append("g.status = ?")
        params.append(status)
    if kind:
        if kind not in KINDS:
            raise ReviewError(f"Unknown kind {kind!r}.")
        where.append("g.kind = ?")
        params.append(kind)
    if min_confidence is not None:
        where.append("g.confidence >= ?")
        params.append(min_confidence)
    return " AND ".join(where), params


def list_groups(
    conn: sqlite3.Connection,
    status: str | None = "open",
    kind: str | None = None,
    min_confidence: float | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Groups with their members, most certain first, then biggest."""
    where, params = _group_filter(status, kind, min_confidence)
    (total,) = conn.execute(
        f"SELECT COUNT(*) FROM duplicate_groups g WHERE {where}", params
    ).fetchone()
    groups = conn.execute(
        f"""SELECT g.*, COALESCE(SUM(t.size_bytes), 0) AS size_bytes,
                   COALESCE(SUM(CASE WHEN m.track_id IS NOT g.keeper_track_id
                                     AND t.status = 'present' THEN t.size_bytes END), 0)
                     AS reclaimable_bytes
            FROM duplicate_groups g
            LEFT JOIN duplicate_members m ON m.group_id = g.id
            LEFT JOIN tracks t ON t.id = m.track_id
            WHERE {where}
            GROUP BY g.id
            ORDER BY g.confidence DESC, size_bytes DESC, g.id
            LIMIT ? OFFSET ?""",
        [*params, limit, offset],
    ).fetchall()
    out = [dict(g) for g in groups]
    if not out:
        return out, int(total)
    by_id = {g["id"]: g for g in out}
    for g in out:
        g["members"] = []
    marks = ",".join("?" * len(by_id))
    cols = ", ".join(f"t.{c}" for c in MEMBER_COLUMNS)
    rows = conn.execute(
        f"""SELECT m.group_id, m.score, m.reasons, {cols}
            FROM duplicate_members m JOIN tracks t ON t.id = m.track_id
            WHERE m.group_id IN ({marks}) ORDER BY m.score DESC, length(t.path), t.id""",
        list(by_id),
    ).fetchall()
    for r in rows:
        d = dict(r)
        gid = d.pop("group_id")
        d["reasons"] = json.loads(d["reasons"] or "[]")
        by_id[gid]["members"].append(d)
    return out, int(total)


def group_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    counts = {s: {k: 0 for k in KINDS} for s in GROUP_STATUSES}
    for status, kind, n in conn.execute(
        "SELECT status, kind, COUNT(*) FROM duplicate_groups GROUP BY 1, 2"
    ):
        if status in counts and kind in counts[status]:
            counts[status][kind] = n
    reclaimable = conn.execute(
        """SELECT COALESCE(SUM(t.size_bytes), 0), COUNT(t.id) FROM duplicate_members m
           JOIN duplicate_groups g ON g.id = m.group_id
           JOIN tracks t ON t.id = m.track_id
           WHERE g.status = 'open' AND t.status = 'present'
             AND m.track_id IS NOT g.keeper_track_id"""
    ).fetchone()
    # Space already freed: the other copies of resolved groups that went to quarantine.
    (freed,) = conn.execute(
        """SELECT COALESCE(SUM(t.size_bytes), 0) FROM duplicate_members m
           JOIN duplicate_groups g ON g.id = m.group_id
           JOIN tracks t ON t.id = m.track_id
           WHERE g.status = 'resolved' AND t.status = 'quarantined'
             AND m.track_id IS NOT g.keeper_track_id"""
    ).fetchone()
    return {
        "counts": counts,
        "reclaimable_bytes": reclaimable[0],
        "extra_files": reclaimable[1],
        "freed_bytes": int(freed),
    }


def set_keeper(conn: sqlite3.Connection, group_id: int, track_id: int) -> None:
    with transaction(conn):
        member = conn.execute(
            "SELECT 1 FROM duplicate_members WHERE group_id=? AND track_id=?", (group_id, track_id)
        ).fetchone()
        if member is None:
            raise ReviewError(f"Track {track_id} isn't in group {group_id}.")
        conn.execute(
            "UPDATE duplicate_groups SET keeper_track_id=?, keeper_source='user', updated_at=?"
            " WHERE id=?",
            (track_id, utc_now(), group_id),
        )


def set_group_status(conn: sqlite3.Connection, group_id: int, status: str) -> None:
    """open <-> ignored ("not duplicates"). Resolving goes through a quarantine batch."""
    if status not in ("open", "ignored"):
        raise ReviewError("A group can only be set to open or ignored here.")
    with transaction(conn):
        cur = conn.execute(
            "UPDATE duplicate_groups SET status=?, updated_at=? WHERE id=? AND status!='resolved'",
            (status, utc_now(), group_id),
        )
        if cur.rowcount == 0:
            raise ReviewError(f"Group {group_id} doesn't exist or is already resolved.")


def files_to_resolve(
    conn: sqlite3.Connection,
    group_ids: Sequence[int] | None = None,
    kind: str | None = None,
    min_confidence: float | None = None,
) -> tuple[list[int], list[int]]:
    """(open group ids, their present non-keeper track ids) for a resolve request."""
    where, params = _group_filter("open", kind, min_confidence)
    if group_ids is not None:
        if not group_ids:
            return [], []
        where += f" AND g.id IN ({','.join('?' * len(group_ids))})"
        params += list(group_ids)
    rows = conn.execute(
        f"""SELECT g.id, m.track_id FROM duplicate_groups g
            JOIN duplicate_members m ON m.group_id = g.id
            JOIN tracks t ON t.id = m.track_id
            WHERE {where} AND g.keeper_track_id IS NOT NULL
              AND m.track_id != g.keeper_track_id AND t.status = 'present'
            ORDER BY g.id, m.track_id""",
        params,
    ).fetchall()
    groups = sorted({r[0] for r in rows})
    # Groups never share files, but stay safe: never quarantine any group's keeper.
    keepers = {
        r[0]
        for r in conn.execute(
            "SELECT keeper_track_id FROM duplicate_groups WHERE status != 'ignored'"
        )
    }
    tracks = sorted({r[1] for r in rows} - keepers)
    return groups, tracks
