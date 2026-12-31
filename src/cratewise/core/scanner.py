"""Scanner: keeps the `tracks` table in sync with the music folders on disk.

Read-only towards the music. The scanner lists folders, looks at file metadata (size,
modification time, attributes) and reads three small pieces of new or changed files for
the quick hash. It never writes, moves or renames anything on disk. It never opens cloud
"online-only" placeholders, because opening one makes the sync client download it.

Per file, a scan decides:
- new: path not known before -> insert (unless it is a moved file, see below)
- unchanged: same size and modification time -> only `last_seen_at` is refreshed
- changed: size or modification time differ -> re-hash, update
- missing: known, inside a scanned folder, but not found -> status `missing` (row kept)
- moved/renamed: a new file whose (size, quick hash) equals a file that went missing
  -> the existing row gets the new path, so everything known about the track is kept.

Safety rules:
- A music folder that can't be reached (NAS off, drive unplugged) is reported as offline
  and its tracks are left exactly as they were.
- A subfolder that can't be listed (permissions, network hiccup) doesn't make the tracks
  inside it "missing".
- The whole scan result for missing files is written only at the very end, so an
  interrupted scan never marks anything missing.

Switching to other music folders (`replaces`) is a scan of the new folders in which every
file of the old ones counts as moved away, whether it is still there or not. The same files
in the new folders therefore keep their rows with all answers and results. It is written in
one go at the end, together with switching the old folders off: all or nothing.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path

from cratewise.core.library import Root, RootError, list_roots
from cratewise.db import transaction, utc_now
from cratewise.paths import is_case_insensitive, is_cloud_placeholder, is_under, long_path, path_key

AUDIO_EXTENSIONS = frozenset({"mp3", "wav", "aiff", "aif", "flac", "m4a", "aac", "ogg", "opus"})

# Quick hash: file size + three 256 KB pieces (start, middle, end). The middle piece is
# real audio, so two different tracks with identical tags/artwork at the start and end
# still hash differently. ~0.75 MB read per file instead of the whole file.
HASH_CHUNK = 256 * 1024
HASH_VERSION = "b2q1"  # stored as a prefix, so the scheme can change later
HASH_WORKERS = 8  # reading is I/O-bound (disk/NAS latency), threads help
WRITE_BATCH = 500

# Phase names passed to the progress callback.
CHEAP_ANALYZERS = ("fileinfo", "tags")  # quick, and tags can change without the hash noticing
PHASE_WALK = "walk"
PHASE_HASH = "hash"
ProgressFn = Callable[[str, int, int | None], None]


@dataclass(frozen=True)
class ScanProblem:
    path: str
    message: str


@dataclass
class ScanResult:
    roots_scanned: list[str] = field(default_factory=list)
    roots_offline: list[str] = field(default_factory=list)
    files_seen: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    moved: int = 0
    returned: int = 0  # previously missing, found again at the same place
    now_missing: int = 0  # newly marked missing in this scan
    left_behind: int = 0  # switching folders: tracks of the old ones not found in the new ones
    cloud_only: int = 0  # online-only placeholders seen (not downloaded)
    unreadable: int = 0
    problems: list[ScanProblem] = field(default_factory=list)
    seconds: float = 0.0


# ---------------------------------------------------------------------- excludes


def glob_to_regex(pattern: str) -> str:
    """Translate a glob with `**` support into a regex over '/'-separated paths."""
    p = pattern.replace("\\", "/")
    out: list[str] = []
    i = 0
    while i < len(p):
        if p.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif p.startswith("**", i):
            out.append(".*")
            i += 2
        elif p[i] == "*":
            out.append("[^/]*")
            i += 1
        elif p[i] == "?":
            out.append("[^/]")
            i += 1
        elif p[i] == "[" and (end := p.find("]", i + 2)) != -1:
            inner = p[i + 1 : end]
            if inner.startswith("!"):
                inner = "^" + inner[1:]
            out.append("[" + inner.replace("\\", "\\\\") + "]")
            i = end + 1
        else:
            out.append(re.escape(p[i]))
            i += 1
    return "".join(out)


class ExcludeMatcher:
    """Matches `exclude_globs` against paths relative to a root, or absolute paths."""

    def __init__(
        self, globs: Iterable[str], platform: str = sys.platform, dirs: Iterable[str] = ()
    ) -> None:
        self._fold = is_case_insensitive(platform)
        self._platform = platform
        # Whole folders by absolute path (the quarantine folder, wherever it is).
        self._dir_keys = {path_key(d, platform) for d in dirs if d}
        flags = re.IGNORECASE if self._fold else 0
        self._patterns = [
            re.compile(glob_to_regex(unicodedata.normalize("NFC", g)), flags) for g in globs if g
        ]

    def _match(self, *candidates: str) -> bool:
        norm = [unicodedata.normalize("NFC", c.replace("\\", "/")) for c in candidates]
        return any(p.fullmatch(c) for p in self._patterns for c in norm)

    def excludes_file(self, rel: str, full: str) -> bool:
        return self._match(rel, full)

    def excludes_dir(self, rel: str, full: str) -> bool:
        if self._dir_keys and path_key(full, self._platform) in self._dir_keys:
            return True
        # "dir/" lets patterns like "**/.Trash*/**" prune the whole folder.
        return self._match(rel + "/", full.rstrip("/\\") + "/")


# ---------------------------------------------------------------------- hashing


def quick_hash(path: Path, size: int) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(size.to_bytes(8, "little"))
    with long_path(path).open("rb") as f:
        if size <= 3 * HASH_CHUNK:
            h.update(f.read())
        else:
            for offset in (0, size // 2 - HASH_CHUNK // 2, size - HASH_CHUNK):
                f.seek(offset)
                h.update(f.read(HASH_CHUNK))
    return f"{HASH_VERSION}:{h.hexdigest()}"


def describe_os_error(e: OSError) -> str:
    if isinstance(e, PermissionError):
        return "access denied (file in use or no permission)"
    if isinstance(e, FileNotFoundError):
        return "disappeared during the scan"
    return e.strerror or str(e)


# ---------------------------------------------------------------------- walking


@dataclass(frozen=True)
class FoundFile:
    root_id: int
    path: str
    key: str
    rel_path: str
    filename: str
    ext: str
    size: int
    mtime_ns: int
    placeholder: bool


def walk_root(
    root: Root,
    excludes: ExcludeMatcher,
    problems: list[ScanProblem],
    failed_dir_keys: list[str],
) -> Iterator[FoundFile]:
    """Yield audio files below `root`. Doesn't follow symlinks or junctions."""
    stack: list[tuple[str, str]] = [(root.path, "")]
    while stack:
        dir_path, rel_dir = stack.pop()
        try:
            with os.scandir(long_path(Path(dir_path))) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as e:
            problems.append(ScanProblem(dir_path, f"folder not readable: {describe_os_error(e)}"))
            failed_dir_keys.append(path_key(dir_path))
            continue
        subdirs: list[tuple[str, str]] = []
        for entry in entries:
            name = entry.name
            full = str(Path(dir_path) / name)
            rel = f"{rel_dir}/{name}" if rel_dir else name
            try:
                if entry.is_symlink() or entry.is_junction():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if not excludes.excludes_dir(rel, full):
                        subdirs.append((full, rel))
                    continue
                ext = Path(name).suffix[1:].lower()
                if ext not in AUDIO_EXTENSIONS or name.startswith("._"):
                    continue  # "._x.mp3" = macOS metadata sidecar, not audio
                if excludes.excludes_file(rel, full):
                    continue
                full.encode("utf-8")  # undecodable names can't be stored
                st = entry.stat(follow_symlinks=False)
            except UnicodeEncodeError:
                problems.append(ScanProblem(full, "file name is not valid Unicode; rename it"))
                continue
            except OSError as e:
                problems.append(ScanProblem(full, describe_os_error(e)))
                continue
            yield FoundFile(
                root_id=root.id,
                path=full,
                key=path_key(full),
                rel_path=str(Path(*rel.split("/"))),
                filename=name,
                ext=ext,
                size=st.st_size,
                mtime_ns=st.st_mtime_ns,
                placeholder=is_cloud_placeholder(st),
            )
        stack.extend(reversed(subdirs))  # visit folders in name order


# ---------------------------------------------------------------------- scanning


@dataclass(frozen=True)
class _Known:
    id: int
    root_id: int
    key: str
    filename: str
    size: int | None
    mtime_ns: int | None
    content_hash: str | None
    status: str


@dataclass
class _Writer:
    """Collects row changes and writes them in batches."""

    conn: sqlite3.Connection
    now: str
    all_at_once: bool = False  # write nothing before the final transaction
    inserts: list[tuple[object, ...]] = field(default_factory=list)
    updates: list[tuple[object, ...]] = field(default_factory=list)
    moves: list[tuple[object, ...]] = field(default_factory=list)
    redated: list[tuple[object, ...]] = field(default_factory=list)

    def insert(self, f: FoundFile, content_hash: str | None, status: str) -> None:
        self.inserts.append(
            (
                f.root_id, f.path, f.key, f.rel_path, f.filename, f.ext, f.size, f.mtime_ns,
                content_hash, status, self.now, self.now,
            )
        )  # fmt: skip
        self._maybe_flush()

    def update(self, track_id: int, f: FoundFile, content_hash: str | None, status: str) -> None:
        self.updates.append((f.size, f.mtime_ns, content_hash, status, self.now, track_id))
        self._maybe_flush()

    def move(self, track_id: int, f: FoundFile, status: str) -> None:
        self.moves.append(
            (
                f.root_id, f.path, f.key, f.rel_path, f.filename, f.ext, f.size, f.mtime_ns,
                status, self.now, track_id,
            )
        )  # fmt: skip
        self._maybe_flush()

    def same_sound(self, k: _Known, f: FoundFile) -> None:
        """A file found again elsewhere with another date (copied, synced, another drive): what
        was heard in it stays true, only file info and tags are read again. Not for a new date
        at the same place: that is what an edit looks like, and the hash only takes samples."""
        if k.mtime_ns != f.mtime_ns:
            self.redated.append((f.mtime_ns, k.id, k.mtime_ns, *CHEAP_ANALYZERS))

    def _maybe_flush(self) -> None:
        if self.all_at_once:
            return
        if len(self.inserts) + len(self.updates) + len(self.moves) >= WRITE_BATCH:
            self.flush()

    def flush(self) -> None:
        with transaction(self.conn):
            self.write_pending()

    def write_pending(self) -> None:
        """Write queued changes; the caller provides the transaction."""
        # Moves first: they free nothing, but keep the order easy to reason about.
        self.conn.executemany(
            "UPDATE tracks SET root_id=?, path=?, path_key=?, rel_path=?, filename=?, ext=?, "
            "size_bytes=?, mtime_ns=?, status=?, last_seen_at=? WHERE id=?",
            self.moves,
        )
        self.conn.executemany(
            "UPDATE tracks SET size_bytes=?, mtime_ns=?, content_hash=?, status=?, "
            "last_seen_at=? WHERE id=?",
            self.updates,
        )
        self.conn.executemany(
            "INSERT INTO tracks (root_id, path, path_key, rel_path, filename, ext, size_bytes, "
            "mtime_ns, content_hash, status, first_seen_at, last_seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            self.inserts,
        )
        marks = ", ".join("?" * len(CHEAP_ANALYZERS))
        self.conn.executemany(
            "UPDATE analysis_runs SET file_mtime_ns = ? WHERE track_id = ? AND file_mtime_ns = ?"
            f" AND analyzer NOT IN ({marks})",
            self.redated,
        )
        self.inserts, self.updates, self.moves, self.redated = [], [], [], []


@dataclass(frozen=True)
class _HashJob:
    found: FoundFile
    known: _Known | None  # None = new file


def _load_known(conn: sqlite3.Connection) -> dict[str, _Known]:
    rows = conn.execute(
        "SELECT id, root_id, path_key, filename, size_bytes, mtime_ns, content_hash, status "
        "FROM tracks"
    )
    return {
        r["path_key"]: _Known(
            id=r["id"],
            root_id=r["root_id"],
            key=r["path_key"],
            filename=r["filename"] or "",
            size=r["size_bytes"],
            mtime_ns=r["mtime_ns"],
            content_hash=r["content_hash"],
            status=r["status"],
        )
        for r in rows
    }


def scan(
    conn: sqlite3.Connection,
    exclude_globs: Sequence[str] = (),
    root_ids: Iterable[int] | None = None,
    progress: ProgressFn | None = None,
    exclude_dirs: Sequence[str] = (),
    replaces: Iterable[int] = (),
) -> ScanResult:
    """Scan enabled music folders (or only `root_ids`) and update the database.

    With `replaces`, the folders `root_ids` take the place of those (see the module text).
    """
    started = time.monotonic()
    wanted = None if root_ids is None else set(root_ids)
    old_roots = set(replaces)
    if old_roots and (not wanted or wanted & old_roots):
        raise ValueError("switching needs new folders that differ from the old ones")
    roots = [
        r
        for r in list_roots(conn)
        if (r.enabled or old_roots) and (wanted is None or r.id in wanted)
    ]
    excludes = ExcludeMatcher(exclude_globs, dirs=exclude_dirs)
    result = ScanResult()
    known = _load_known(conn)
    writer = _Writer(conn, utc_now(), all_at_once=bool(old_roots))

    seen: set[str] = set()
    failed_dir_keys: list[str] = []
    scanned_root_ids: set[int] = set()
    touches: list[tuple[str, str, int]] = []  # (status, last_seen_at, id)
    to_hash: list[_HashJob] = []
    new_placeholders: list[FoundFile] = []

    def report(phase: str, done: int, total: int | None) -> None:
        if progress is not None:
            progress(phase, done, total)

    # 1) Walk the folders; decide per file without reading any file content.
    for root in roots:
        if not long_path(Path(root.path)).is_dir():
            result.roots_offline.append(root.path)
            continue
        scanned_root_ids.add(root.id)
        result.roots_scanned.append(root.path)
        for f in walk_root(root, excludes, result.problems, failed_dir_keys):
            if f.key in seen:
                result.problems.append(
                    ScanProblem(f.path, "another file has the same name (differs only in accents)")
                )
                continue
            seen.add(f.key)
            result.files_seen += 1
            if result.files_seen % 250 == 0:
                report(PHASE_WALK, result.files_seen, None)
            k = known.get(f.key)
            if f.placeholder:
                result.cloud_only += 1
            if k is None:
                if f.placeholder:
                    new_placeholders.append(f)
                else:
                    to_hash.append(_HashJob(f, None))
            elif k.size == f.size and k.mtime_ns == f.mtime_ns:
                if f.placeholder:
                    touches.append(("cloud_only", writer.now, k.id))
                    result.unchanged += 1
                elif k.content_hash is None:
                    to_hash.append(_HashJob(f, k))  # finish what an earlier scan couldn't
                else:
                    if k.status == "missing":
                        result.returned += 1
                    else:
                        result.unchanged += 1
                    # "unreadable" with a hash = opens fine but can't be decoded (set by
                    # analysis); it stays that way until the file changes.
                    keep = "unreadable" if k.status == "unreadable" else "present"
                    touches.append((keep, writer.now, k.id))
            elif f.placeholder:
                writer.update(k.id, f, None, "cloud_only")
                result.changed += 1
            else:
                to_hash.append(_HashJob(f, k))
    report(PHASE_WALK, result.files_seen, None)
    if old_roots:
        if result.roots_offline:
            raise RootError(f"{result.roots_offline[0]} can't be reached. Nothing was changed.")
        if not result.files_seen:
            raise RootError("There is no music in the new folder. Nothing was changed.")

    # 2) Known files that weren't found are candidates for "moved" or "missing".
    # Files Cratewise is about to move keep their row: the move looks them up by it.
    being_moved = (
        {
            r[0]
            for r in conn.execute(
                "SELECT track_id FROM action_log WHERE status IN ('planned', 'moving', 'restoring')"
            )
        }
        if old_roots
        else set()
    )

    def protected(k: _Known) -> bool:
        if k.root_id in old_roots:
            return k.id in being_moved
        return k.root_id not in scanned_root_ids or any(is_under(k.key, d) for d in failed_dir_keys)

    gone = [
        k
        for k in known.values()
        if k.key not in seen and k.status != "quarantined" and not protected(k)
    ]
    gone.sort(key=lambda k: k.status == "missing")  # rather one that was still there
    by_hash: dict[tuple[int | None, str], list[_Known]] = defaultdict(list)
    by_name: dict[tuple[int | None, str], list[_Known]] = defaultdict(list)
    for k in gone:
        if k.content_hash:
            by_hash[(k.size, k.content_hash)].append(k)
        by_name[(k.size, k.filename.casefold())].append(k)
    matched: set[int] = set()

    def take(candidates: list[_Known], filename: str) -> _Known | None:
        free = [k for k in candidates if k.id not in matched]
        if not free:
            return None
        same_name = [k for k in free if k.filename.casefold() == filename.casefold()]
        pick = (same_name or free)[0]
        matched.add(pick.id)
        return pick

    # 3) Hash new/changed files (in threads) and write them.
    def handle(job: _HashJob, content_hash: str | None, error: OSError | None) -> None:
        f, k = job.found, job.known
        if error is not None:
            result.unreadable += 1
            result.problems.append(ScanProblem(f.path, describe_os_error(error)))
            if k is None:
                writer.insert(f, None, "unreadable")
                result.new += 1
            else:
                writer.update(k.id, f, None, "unreadable")
                result.changed += 1
            return
        if k is not None:
            writer.update(k.id, f, content_hash, "present")
            if k.size == f.size and k.mtime_ns == f.mtime_ns:
                result.unchanged += 1
            else:
                result.changed += 1
            return
        moved_from = take(by_hash.get((f.size, content_hash or ""), []), f.filename)
        if moved_from is not None:
            # The same bytes that couldn't be decoded there can't be decoded here.
            keep = "unreadable" if moved_from.status == "unreadable" else "present"
            writer.same_sound(moved_from, f)
            writer.move(moved_from.id, f, keep)
            result.moved += 1
        else:
            writer.insert(f, content_hash, "present")
            result.new += 1

    total = len(to_hash)
    report(PHASE_HASH, 0, total)
    pool = ThreadPoolExecutor(max_workers=HASH_WORKERS, thread_name_prefix="cw-hash")
    try:
        pending: dict[Future[str], _HashJob] = {}
        jobs = iter(to_hash)
        done_count = 0
        # Keep a bounded number of reads in flight, process results in the main thread.
        for job in jobs:
            pending[pool.submit(quick_hash, Path(job.found.path), job.found.size)] = job
            if len(pending) >= HASH_WORKERS * 4:
                break
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for fut in finished:
                job = pending.pop(fut)
                exc = fut.exception()
                if exc is not None and not isinstance(exc, OSError):
                    raise exc
                handle(
                    job, None if exc else fut.result(), exc if isinstance(exc, OSError) else None
                )
                done_count += 1
                if done_count % 25 == 0 or done_count == total:
                    report(PHASE_HASH, done_count, total)
                nxt = next(jobs, None)
                if nxt is not None:
                    pending[pool.submit(quick_hash, Path(nxt.found.path), nxt.found.size)] = nxt
    finally:
        pool.shutdown(wait=True, cancel_futures=True)

    # Online-only files can't be hashed without downloading them: match moves by
    # size + file name, and only when exactly one candidate fits.
    for f in new_placeholders:
        candidates = [
            k for k in by_name.get((f.size, f.filename.casefold()), []) if k.id not in matched
        ]
        if len(candidates) == 1:
            matched.add(candidates[0].id)
            writer.move(candidates[0].id, f, "cloud_only")
            result.moved += 1
        else:
            writer.insert(f, None, "cloud_only")
            result.new += 1

    # 4) Final transaction: refresh unchanged rows, mark what's really gone as missing.
    newly_missing = [k.id for k in gone if k.id not in matched and k.status != "missing"]
    with transaction(conn):
        writer.write_pending()
        conn.executemany("UPDATE tracks SET status=?, last_seen_at=? WHERE id=?", touches)
        conn.executemany(
            "UPDATE tracks SET status='missing' WHERE id=?", [(i,) for i in newly_missing]
        )
        if old_roots:
            conn.executemany(
                "UPDATE library_roots SET enabled = ? WHERE id = ?",
                [(0, i) for i in old_roots] + [(1, r.id) for r in roots],
            )
    result.left_behind = sum(k.root_id in old_roots and k.id not in matched for k in gone)
    result.now_missing = len(newly_missing)
    result.seconds = time.monotonic() - started
    return result
