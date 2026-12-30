"""Job system: long-running work (scan, analyze) with persisted state.

- Every job is a row in `jobs`; problems go to `job_errors`. The CLI and the web server
  use the same code, so a job looks the same wherever it was started.
- `JobRunner` (used by the server) runs queued jobs one at a time in a background
  thread, so the API never blocks. File actions (quarantine, undo) have their own lane:
  they don't wait behind a long analysis, but they never run during a scan
  (`LIBRARY_LOCK`), so a scan can't mistake a file being moved for a missing one.
- Pause/cancel are cooperative: checked between tracks.
- After a crash, jobs that were running are marked `interrupted`; resuming simply runs them
  again, and the pipeline skips work that is already done. A scan or analysis that ran when
  the app was closed normally goes on by itself at the next start.
- One program at a time works on a library (core/instance.py).
"""

from __future__ import annotations

import json
import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from cratewise.config import Config, ConfigError
from cratewise.core import answers
from cratewise.core.instance import InstanceLock
from cratewise.db import connect, transaction, utc_now

log = logging.getLogger(__name__)

# queued -> running <-> paused -> completed | failed | cancelled ; running -> interrupted
ACTIVE_STATUSES = ("queued", "running", "paused")
FINAL_STATUSES = ("completed", "failed", "cancelled", "interrupted")
PROGRESS_INTERVAL_S = 0.3
CLOSED = "Stopped when Cratewise closed. Resume to continue."

# Held by scans and by file actions: the two must never overlap.
LIBRARY_LOCK = threading.Lock()
FILE_ACTION_KINDS = frozenset({"apply_actions", "undo_actions"})
# Talking to online services: own lane, so an import never waits behind a long analysis.
NET_KINDS = frozenset({"spotify_import", "identify", "sound_models", "discogs", "ai_facts"})
# Copying to a slow stick takes a while: own lane too. It only reads the library.
USB_KINDS = frozenset({"usb_export"})
# A friend's library: seconds, for somebody who is waiting. Changes no own song.
FRIEND_KINDS = frozenset({"friend_file", "friend_compare", "rekordbox_read", "rekordbox_import"})


# Go on by themselves after the app was closed: they repeat nothing, cost nothing and need
# nobody (a USB stick, a paid question or a download does).
CONTINUE_KINDS = frozenset({"scan", "analyze"})
CONTINUE_KEY = "jobs.continue"  # in `settings`: written when closing, used up when starting


class JobCancelled(Exception):
    pass


class JobError(ValueError):
    """Invalid job request or state change; the message is shown to the user."""


class JobControl:
    """Pause/cancel flags shared between the API thread and the job thread."""

    def __init__(self) -> None:
        self._resume = threading.Event()
        self._resume.set()
        self._cancel = threading.Event()
        self.closing = False  # stopped because the app closes, not by the user

    def pause(self) -> None:
        self._resume.clear()

    def resume(self) -> None:
        self._resume.set()

    def close(self) -> None:
        self.closing = not self.cancelled
        self.cancel()

    def cancel(self) -> None:
        self._cancel.set()
        self._resume.set()  # wake a paused job so it can stop

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def wait_while_paused(self, timeout: float | None = None) -> bool:
        return self._resume.wait(timeout)


class JobContext:
    """Handed to job functions: progress, errors, pause/cancel checkpoints."""

    def __init__(self, conn: sqlite3.Connection, job_id: int, control: JobControl) -> None:
        self.conn = conn
        self.job_id = job_id
        self.control = control
        self.errors = 0
        self._last_write = 0.0
        self._on_progress: list[Callable[[int, int | None], None]] = []
        self._on_phase: list[Callable[[str], None]] = []

    def on_progress(self, fn: Callable[[int, int | None], None]) -> None:
        self._on_progress.append(fn)

    def progress(self, done: int, total: int | None) -> None:
        for fn in self._on_progress:
            fn(done, total)
        now = time.monotonic()
        if now - self._last_write < PROGRESS_INTERVAL_S and done != total:
            return
        self._last_write = now
        try:
            self.conn.execute(
                "UPDATE jobs SET done = ?, total = ?, errors = ? WHERE id = ?",
                (done, total, self.errors, self.job_id),
            )
        except sqlite3.OperationalError as e:  # another job writes: a number can wait
            if "locked" not in str(e):
                raise

    def error(
        self,
        message: str,
        *,
        path: str | None = None,
        track_id: int | None = None,
        analyzer: str | None = None,
    ) -> None:
        self.errors += 1
        self.conn.execute(
            "INSERT INTO job_errors (job_id, track_id, path, analyzer, error, at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (self.job_id, track_id, path, analyzer, message, utc_now()),
        )

    def checkpoint(self) -> None:
        if self.control.cancelled:
            raise JobCancelled
        if self.control.paused:
            self._set_status("paused")
            while not self.control.wait_while_paused(0.5):
                pass
            if self.control.cancelled:
                raise JobCancelled
            self._set_status("running")

    def phase(self, label: str) -> None:
        """What the job is doing right now (shown in the UI/CLI)."""
        for fn in self._on_phase:
            fn(label)
        self.conn.execute("UPDATE jobs SET message = ? WHERE id = ?", (label, self.job_id))

    def on_phase(self, fn: Callable[[str], None]) -> None:
        self._on_phase.append(fn)

    def _set_status(self, status: str) -> None:
        self.conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, self.job_id))


JobFn = Callable[[JobContext, dict[str, Any], Config], dict[str, Any]]


# ---------------------------------------------------------------------- job kinds


def _switch_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Other music folders take the place of one; the same files keep all answers."""
    return _scan_job(ctx, params, cfg)


def _scan_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import library
    from cratewise.core.scanner import PHASE_HASH, scan

    def progress(phase: str, done: int, total: int | None) -> None:
        # Walking has no known total; report it as "found so far".
        ctx.progress(done, total if phase == PHASE_HASH else None)
        ctx.checkpoint()

    exclude_dirs = []
    if cfg.library.quarantine_dir.strip():
        exclude_dirs.append(cfg.library.quarantine_dir.strip())
    _wait_for_library(ctx, "Waiting for a file action to finish")
    old, new_ids = params.get("replace"), params.get("root_ids")
    try:
        if old is not None:
            new_ids = library.prepare_switch(ctx.conn, old, params["paths"])
        res = scan(
            ctx.conn, cfg.library.exclude_globs, new_ids, progress,
            exclude_dirs=exclude_dirs, replaces=() if old is None else (old,),
        )  # fmt: skip
    except BaseException:
        if old is not None and new_ids:
            library.drop_unused_roots(ctx.conn, new_ids)
        raise
    finally:
        LIBRARY_LOCK.release()
    for p in res.problems:
        ctx.error(p.message, path=p.path)
    out = asdict(res)
    out["problems"] = len(res.problems)
    out["seconds"] = round(res.seconds, 2)
    out["answers_back"] = answers.bring_back(ctx.conn, sound=False)["songs"]
    ctx.phase("Checking for issues")
    out["issues"] = _issues(ctx.conn)
    return out


def _analyze_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.analyzers.moments import Moments
    from cratewise.analyzers.sound import OPTION as SOUND_OPTION
    from cratewise.analyzers.sound import SoundAnalyzer
    from cratewise.core import labels, sound_map, sound_models, traits
    from cratewise.core.energy import update_energy
    from cratewise.core.pipeline import run_analysis
    from cratewise.core.plugins import load_builtin_plugins

    registry = load_builtin_plugins()
    analyzers = registry.analyzers({"cheap"} if params.get("cheap_only") else None)
    options: dict[str, Any] = {"analyze_seconds": cfg.analysis.analyze_seconds}
    data_dir = _data_dir(ctx.conn)
    if not params.get("cheap_only") and sound_models.installed(data_dir):
        if sound_models.intact(data_dir):
            analyzers += [SoundAnalyzer(), Moments()]
            options[SOUND_OPTION] = str(sound_models.folder(data_dir))
        else:
            ctx.error("A sound model file is damaged. Delete the models in Settings and download"
                      " them again. Everything else is analyzed.")  # fmt: skip
    res = run_analysis(
        ctx.conn,
        analyzers,
        hooks=ctx,
        retry_failed=bool(params.get("retry_failed")),
        track_ids=params.get("track_ids"),
        force=bool(params.get("force")),
        workers=cfg.analysis.workers,
        options=options,
        also=[
            *(name for name in ("club", "parts", "moments") if params.get(name)),
            # All three need the beats of the whole song.
            *(["kick", "character"] if params.get("parts") else []),
        ],
    )
    out = res.to_dict()
    if answers.waiting(ctx.conn):
        ctx.phase("Finding songs you answered questions about")
        out["answers_back"] = answers.bring_back(ctx.conn)["songs"]
    if any(a.name == "tempo_key" for a in analyzers):
        ctx.phase("Rating energy across the library")
        out["energy_updated"] = update_energy(ctx.conn)
        out["traits"] = traits.update(ctx.conn)
    if any(a.name == "sound" for a in analyzers):
        ctx.phase("Drawing the sound map")
        out["sound_map"] = sound_map.update(ctx.conn)
        ctx.phase("Guessing moods")
        out["labels"] = labels.guess(ctx.conn)
    out["genre_questions"] = _genre_hints(ctx)
    if not params.get("track_ids") and not params.get("cheap_only"):
        ctx.phase("Finding duplicates")
        out["duplicates"] = _duplicates(ctx, cfg)
    ctx.phase("Checking for issues")
    out["issues"] = _issues(ctx.conn)
    return out


def _data_dir(conn: sqlite3.Connection) -> Path:
    return Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent


def _sound_models_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import sound_models

    def progress(done: int, total: int) -> None:
        ctx.progress(done, total)
        ctx.checkpoint()

    ctx.phase("Downloading the sound models")
    return sound_models.download(_data_dir(ctx.conn), progress)


def _discogs_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import discogs

    ctx.phase("Reading Discogs' monthly data")
    out = discogs.run(ctx.conn, ctx.progress, ctx.checkpoint)
    out["genre_questions"] = _genre_hints(ctx)
    ctx.phase("Checking for issues")
    out["issues"] = _issues(ctx.conn)
    return out


def _genre_hints(ctx: JobContext) -> int:
    from cratewise.core import genre_hints

    ctx.phase("Comparing genres across the library")
    return genre_hints.suggest(ctx.conn, ctx.checkpoint)


def _genre_hints_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    return {"genre_questions": _genre_hints(ctx)}


def _wait_for_library(ctx: JobContext, message: str) -> None:
    """Take LIBRARY_LOCK; while someone else has it, say so and stay cancellable."""
    if LIBRARY_LOCK.acquire(blocking=False):
        return
    ctx.phase(message)
    while not LIBRARY_LOCK.acquire(timeout=0.5):
        ctx.checkpoint()


def _duplicates(ctx: JobContext, cfg: Config) -> dict[str, Any]:
    from cratewise.core.duplicates import find_duplicates

    def progress(done: int, total: int) -> None:
        ctx.progress(done, total)
        ctx.checkpoint()

    from cratewise.core.values import suggest_from_copies

    # While files are being moved, new groups would leave the running batch without its own.
    _wait_for_library(ctx, "Waiting for a file action to finish")
    try:
        ctx.phase("Finding duplicates")
        res = find_duplicates(
            ctx.conn, cfg.cleanup.preferred_formats, cfg.cleanup.preferred_folders, progress
        )
    finally:
        LIBRARY_LOCK.release()
    # Untagged copies get the tagged copy's details as suggestions (review list, M11).
    return {**res.to_dict(), "suggestions": suggest_from_copies(ctx.conn)}


def _issues(conn: sqlite3.Connection) -> dict[str, Any]:
    from cratewise.core.issues import find_issues

    return find_issues(conn).to_dict()


def _find_duplicates_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    return _duplicates(ctx, cfg)


def _find_issues_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    return _issues(ctx.conn)


def _file_action_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import actions

    def progress(done: int, total: int) -> None:
        ctx.progress(done, total)

    batch = str(params["batch_id"])
    try:
        _wait_for_library(ctx, "Waiting for the scan to finish")
    except JobCancelled:
        if not params.get("undo"):
            actions.drop_planned(ctx.conn, batch)
        raise
    try:
        if params.get("undo"):
            res = actions.undo(ctx.conn, batch, params.get("action_ids"), progress, ctx.checkpoint)
        else:
            res = actions.apply_batch(ctx.conn, batch, progress, ctx.checkpoint)
    finally:
        LIBRARY_LOCK.release()
    for e in res.errors:
        ctx.error(e["error"], path=e["path"])
    out = res.to_dict()
    out.pop("errors")
    if res.done:
        ctx.phase("Checking for issues")
        out["issues"] = _issues(ctx.conn)
    return out


def _spotify_import_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Import Spotify playlists (and/or Liked Songs) into the database. Read-only on Spotify.

    `only_changed` (refresh, M10): playlists whose snapshot didn't change since the last
    import are skipped without fetching their tracks.
    """
    from cratewise.core import playlists, spotify

    client = spotify.SpotifyClient(spotify.data_dir_of(ctx.conn), cfg.spotify.client_id)
    targets: list[str] = ([spotify.LIKED_ID] if params.get("liked") else []) + list(
        params.get("playlists") or []
    )
    imported: list[dict[str, Any]] = []
    unchanged: list[str] = []
    failed = 0
    known = playlists.imported_spotify_ids(ctx.conn)
    for n, pid in enumerate(targets, 1):
        ctx.checkpoint()
        try:
            if pid == spotify.LIKED_ID:
                total, newest = client.liked_state()
                snap = playlists.liked_snapshot(total, newest)
                source, info = "spotify_liked", playlists.liked_info(total, snap)
            else:
                source, info = "spotify", client.playlist(pid)
            before = known.get(info.source_id or "")
            if (
                params.get("only_changed")
                and before
                and info.snapshot_id
                and before["snapshot_id"] == info.snapshot_id
            ):
                unchanged.append(info.name)
                continue
            old = playlists.song_keys(ctx.conn, before["id"]) if before else None
            ctx.phase(f"Importing {info.name} ({n} of {len(targets)})")
            ctx.progress(0, info.track_count or None)
            items = (
                client.liked(ctx.progress)
                if source == "spotify_liked"
                else client.playlist_items(pid, ctx.progress)
            )
            ctx.checkpoint()
            new_id = playlists.save_playlist(ctx.conn, source, info, items)
            row: dict[str, Any] = {"id": new_id, "name": info.name, "tracks": len(items)}
            if old is not None:
                new = playlists.song_keys(ctx.conn, new_id)
                row["added"] = sum((new - old).values())
                row["removed"] = sum((old - new).values())
            imported.append(row)
        except spotify.NotConnected:
            raise
        except spotify.SpotifyError as e:
            failed += 1
            ctx.error(str(e), path=f"Spotify playlist {pid}")
    return {"imported": imported, "unchanged": unchanged, "failed": failed}


def _identify_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Identify tracks online (M12): AcoustID + MusicBrainz + Cover Art Archive."""
    from cratewise.core import identify, spotify

    ctx.phase("Identifying tracks online")
    out = identify.run(
        ctx.conn, cfg, spotify.data_dir_of(ctx.conn), params,
        checkpoint=ctx.checkpoint, progress=ctx.progress, error=ctx.error,
    )  # fmt: skip
    return {**out, "genre_questions": _genre_hints(ctx)}  # new albums and labels


def _ai_facts_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Ask an AI with web search for missing facts (M16): only what the user picked."""
    from cratewise.core import gapfill

    ctx.phase("Asking the AI about missing facts")
    return gapfill.run(
        ctx.conn, cfg.online, params["track_ids"], checkpoint=ctx.checkpoint,
        progress=ctx.progress, error=lambda name, why: ctx.error(f"{name}: {why}"),
    )  # fmt: skip


def _usb_export_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Write playlists to a USB stick for Pioneer players (M18)."""
    from cratewise.core import spotify
    from cratewise.core.usb import library

    ctx.phase("Preparing the USB export")
    return library.run(
        ctx.conn, cfg, spotify.data_dir_of(ctx.conn), params,
        checkpoint=ctx.checkpoint, progress=ctx.progress, phase=ctx.phase, error=ctx.error,
    )  # fmt: skip


def _friend_file_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Read the library a friend shared (M35). A bad file changes nothing."""
    from cratewise.core import friends, share

    ctx.phase("Reading a friend's library")
    try:
        return friends.load(ctx.conn, Path(params["file"]))
    except share.ShareError as e:
        ctx.error(str(e), path=params["file"])
        return {"friend": None, "state": "refused", "why": str(e)}
    finally:
        if params.get("remove"):  # our own copy of a file that was opened
            Path(params["file"]).unlink(missing_ok=True)


def _answers_file_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """Take in the user's own answers from another library (D-114). All or nothing."""
    from cratewise.core import backup

    file = Path(params["file"])
    ctx.phase("Reading your answers")
    try:
        answers.parse(raw := file.read_bytes())
        backup.before(Path(ctx.conn.execute("PRAGMA database_list").fetchone()[2]), "answers")
        return answers.load(ctx.conn, raw, ctx.phase)
    except (answers.AnswersError, OSError) as e:
        ctx.error(str(e))
        return {"why": str(e)}
    finally:
        file.unlink(missing_ok=True)  # our own copy


def _rekordbox_read_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """What Rekordbox's export file would bring (D-148). Changes nothing."""
    from cratewise.core import rekordbox_import as rb

    def progress(done: int, total: int) -> None:
        ctx.progress(done, total)
        ctx.checkpoint()

    ctx.phase("Reading the file from Rekordbox")
    file = Path(params["file"])
    try:
        return {"token": file.stem, **rb.plan(ctx.conn, file, progress)}
    except (rb.ImportFileError, OSError) as e:
        file.unlink(missing_ok=True)  # our own copy
        return {"why": str(e)}


def _rekordbox_import_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import backup
    from cratewise.core import rekordbox_import as rb

    ctx.phase("Importing from Rekordbox")
    file = Path(params["file"])
    try:
        backup.before(Path(ctx.conn.execute("PRAGMA database_list").fetchone()[2]), "rekordbox")
        done = rb.run(
            ctx.conn, file, playlists=params["playlists"], take_cues=params["cues"],
            take_grids=params["grids"], replace=params["replace"], progress=ctx.progress,
        )  # fmt: skip
    except (rb.ImportFileError, OSError) as e:
        ctx.error(str(e))
        return {"why": str(e)}
    file.unlink(missing_ok=True)
    return done


def _friend_compare_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import compare

    def progress(done: int, total: int) -> None:
        ctx.progress(done, total)
        ctx.checkpoint()

    ctx.phase("Comparing with a friend's library")
    return {"counts": compare.run(ctx.conn, int(params["friend"]), progress)}


def _samples_job(ctx: JobContext, params: dict[str, Any], cfg: Config) -> dict[str, Any]:
    from cratewise.core import samples

    def progress(done: int, total: int) -> None:
        ctx.progress(done, total)
        ctx.checkpoint()

    ctx.phase("Listening to your samples")
    return dict(samples.read(ctx.conn, progress))


JOB_KINDS: dict[str, JobFn] = {
    "samples": _samples_job,
    "scan": _scan_job,
    "switch": _switch_job,
    "analyze": _analyze_job,
    "find_duplicates": _find_duplicates_job,
    "find_issues": _find_issues_job,
    "apply_actions": _file_action_job,
    "undo_actions": _file_action_job,
    "spotify_import": _spotify_import_job,
    "identify": _identify_job,
    "usb_export": _usb_export_job,
    "sound_models": _sound_models_job,
    "discogs": _discogs_job,
    "genre_hints": _genre_hints_job,
    "ai_facts": _ai_facts_job,
    "answers_file": _answers_file_job,
    "rekordbox_read": _rekordbox_read_job,
    "rekordbox_import": _rekordbox_import_job,
    "friend_file": _friend_file_job,
    "friend_compare": _friend_compare_job,
}


def lane_of(kind: str) -> str:
    if kind in FILE_ACTION_KINDS:
        return "files"
    if kind in USB_KINDS:
        return "usb"
    if kind in FRIEND_KINDS:
        return "friends"
    return "net" if kind in NET_KINDS else "main"


# ---------------------------------------------------------------------- persistence


def job_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["params"] = json.loads(d["params"]) if d.get("params") else {}
    d["result"] = json.loads(d["result"]) if d.get("result") else None
    return d


def create_job(conn: sqlite3.Connection, kind: str, params: dict[str, Any] | None = None) -> int:
    if kind not in JOB_KINDS:
        raise JobError(f"unknown job kind '{kind}'")
    cur = conn.execute(
        "INSERT INTO jobs (kind, params, status, created_at) VALUES (?, ?, 'queued', ?)",
        (kind, json.dumps(params or {}), utc_now()),
    )
    return int(cur.lastrowid or 0)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return job_to_dict(row) if row else None


def list_jobs(
    conn: sqlite3.Connection, limit: int = 50, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    (total,) = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()
    rows = conn.execute(
        "SELECT * FROM jobs ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
    ).fetchall()
    return [job_to_dict(r) for r in rows], total


def list_job_errors(
    conn: sqlite3.Connection, job_id: int, limit: int = 100, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    (total,) = conn.execute(
        "SELECT COUNT(*) FROM job_errors WHERE job_id = ?", (job_id,)
    ).fetchone()
    rows = conn.execute(
        "SELECT * FROM job_errors WHERE job_id = ? ORDER BY id LIMIT ? OFFSET ?",
        (job_id, limit, offset),
    ).fetchall()
    return [dict(r) for r in rows], total


def _drop_batch(conn: sqlite3.Connection, job: dict[str, Any]) -> None:
    """A file action that ends before it began: its files are free again."""
    from cratewise.core.actions import drop_planned

    if job["kind"] == "apply_actions":
        drop_planned(conn, str(job["params"].get("batch_id")))


def continue_closed(conn: sqlite3.Connection) -> list[int]:
    """Queue again what ran when the app was closed. Once only: a job that brings the app
    down isn't tried at every start."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (CONTINUE_KEY,)).fetchone()
    if row is None:
        return []
    conn.execute("DELETE FROM settings WHERE key = ?", (CONTINUE_KEY,))
    ids = []
    for job_id in json.loads(row[0]):
        job = get_job(conn, job_id)
        if job and job["status"] == "interrupted" and job["kind"] in CONTINUE_KINDS:
            requeue(conn, job_id)
            ids.append(job_id)
    return ids


def recover_interrupted(conn: sqlite3.Connection) -> list[int]:
    """After a restart: running/paused jobs can't continue -> `interrupted`."""
    with transaction(conn):
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM jobs WHERE status IN ('running', 'paused') ORDER BY id"
            )
        ]
        conn.executemany(
            "UPDATE jobs SET status = 'interrupted', finished_at = ?, message = ? WHERE id = ?",
            [(utc_now(), CLOSED, i) for i in ids],
        )
    return ids


def recover_file_actions(conn: sqlite3.Connection) -> dict[str, int]:
    """After a restart: settle unfinished file moves (see actions.recover_actions) and
    cancel file-action jobs that never started; their files were marked "not moved"."""
    from cratewise.core.actions import recover_actions

    out = recover_actions(conn)
    kinds = ",".join("?" * len(FILE_ACTION_KINDS))
    with transaction(conn):
        conn.execute(
            f"UPDATE jobs SET status = 'cancelled', finished_at = ?, "
            f"message = 'Cratewise was closed before this started; nothing was moved.' "
            f"WHERE status IN ('queued', 'paused') AND kind IN ({kinds})",
            (utc_now(), *sorted(FILE_ACTION_KINDS)),
        )
    return out


def requeue(conn: sqlite3.Connection, job_id: int) -> None:
    """Run an interrupted/failed/cancelled job again from the start (work already done
    is skipped by the pipeline)."""
    with transaction(conn):
        conn.execute("DELETE FROM job_errors WHERE job_id = ?", (job_id,))
        conn.execute(
            "UPDATE jobs SET status = 'queued', done = 0, total = NULL, errors = 0, "
            "message = NULL, result = NULL, started_at = NULL, finished_at = NULL WHERE id = ?",
            (job_id,),
        )


def run_job(
    conn: sqlite3.Connection, job_id: int, cfg: Config, control: JobControl | None = None,
    ctx_hook: Callable[[JobContext], None] | None = None,
) -> str:  # fmt: skip
    """Run one queued job to the end in the current thread. Returns the final status.

    KeyboardInterrupt (Ctrl+C in the CLI) marks the job cancelled and is re-raised.
    """
    job = get_job(conn, job_id)
    if job is None:
        raise JobError(f"no job {job_id}")
    control = control or JobControl()
    ctx = JobContext(conn, job_id, control)
    if ctx_hook:
        ctx_hook(ctx)
    conn.execute(
        "UPDATE jobs SET status = 'running', started_at = ? WHERE id = ?", (utc_now(), job_id)
    )
    status, message, result = "completed", None, None
    interrupted = False
    try:
        result = JOB_KINDS[job["kind"]](ctx, job["params"], cfg)
    except (JobCancelled, KeyboardInterrupt) as e:
        status, message = "cancelled", "Cancelled. Work already done is kept."
        if control.closing and job["kind"] not in FILE_ACTION_KINDS:
            status, message = "interrupted", CLOSED
        interrupted = isinstance(e, KeyboardInterrupt)
    except Exception as e:
        status = "failed"
        if getattr(e, "user_facing", False):  # expected problem, already explained
            log.warning("job %s (%s) failed: %s", job_id, job["kind"], e)
            message = str(e)
        else:
            log.exception("job %s (%s) failed", job_id, job["kind"])
            message = f"{type(e).__name__}: {e}"
    if conn.in_transaction:
        conn.rollback()
    conn.execute(
        "UPDATE jobs SET status = ?, message = ?, result = ?, errors = ?, finished_at = ? "
        "WHERE id = ?",
        (
            status,
            message,
            json.dumps(result, ensure_ascii=False) if result is not None else None,
            ctx.errors,
            utc_now(),
            job_id,
        ),
    )
    if status == "failed":
        _drop_batch(conn, job)
    if interrupted:
        raise KeyboardInterrupt
    return status


# ---------------------------------------------------------------------- runner


class JobRunner:
    """Runs queued jobs one after another in a background thread (server only)."""

    def __init__(self, db_file: Path, load_config: Callable[[], Config]) -> None:
        self.db_file = db_file
        self.load_config = load_config
        # Lanes: library work (scan, analyze, find ...), file actions, online services.
        self._queues: dict[str, queue.Queue[int | None]] = {
            "main": queue.Queue(),
            "files": queue.Queue(),
            "net": queue.Queue(),
            "usb": queue.Queue(),
            "friends": queue.Queue(),
        }
        self._controls: dict[int, JobControl] = {}
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._instance = InstanceLock(db_file.parent)

    def _conn(self) -> sqlite3.Connection:
        return connect(self.db_file)

    def hold(self) -> None:
        """This library is ours from now on; AlreadyRunning if another program has it."""
        self._instance.acquire()

    def let_go(self) -> None:
        self._instance.release()

    def start(self) -> None:
        self.hold()  # before anything counts as left over from a crash
        conn = self._conn()
        try:
            recover_interrupted(conn)
            continue_closed(conn)
            recover_file_actions(conn)
            queued = [
                (r[0], r[1])
                for r in conn.execute(
                    "SELECT id, kind FROM jobs WHERE status = 'queued' ORDER BY id"
                )
            ]
        finally:
            conn.close()
        for job_id, kind in queued:
            self._enqueue(job_id, kind)
        for lane in self._queues:
            t = threading.Thread(
                target=self._loop, args=(lane,), name=f"cw-jobs-{lane}", daemon=True
            )
            t.start()
            self._threads.append(t)

    def stop(self, timeout: float = 10.0) -> None:
        with self._lock:
            going = [i for i, c in self._controls.items() if not (c.paused or c.cancelled)]
        self._remember(going)
        with self._lock:
            for control in self._controls.values():
                control.close()
        for q in self._queues.values():
            q.put(None)
        for t in self._threads:
            t.join(timeout)
        if not any(t.is_alive() for t in self._threads):  # else it ends with the program
            self._instance.release()

    def _remember(self, job_ids: list[int]) -> None:
        """Which running jobs go on at the next start (written first: a job may take longer
        to stop than the app waits)."""
        if not self._threads or not job_ids:
            return
        try:
            conn = self._conn()
            try:
                running = [
                    i
                    for i in job_ids
                    if (job := get_job(conn, i))
                    and job["status"] == "running"
                    and job["kind"] in CONTINUE_KINDS
                ]
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (CONTINUE_KEY, json.dumps(running)),
                )
            finally:
                conn.close()
        except sqlite3.Error:
            log.exception("can't note which jobs to continue")

    def _enqueue(self, job_id: int, kind: str) -> None:
        with self._lock:
            self._controls[job_id] = JobControl()
        self._queues[lane_of(kind)].put(job_id)

    def submit(self, kind: str, params: dict[str, Any] | None = None) -> int:
        conn = self._conn()
        try:
            job_id = create_job(conn, kind, params)
        finally:
            conn.close()
        self._enqueue(job_id, kind)
        return job_id

    def control(self, job_id: int, action: str) -> None:
        conn = self._conn()
        try:
            job = get_job(conn, job_id)
            if job is None:
                raise KeyError(job_id)
            status = job["status"]
            with self._lock:
                ctl = self._controls.get(job_id)
            if action == "pause":
                if status not in ("running", "queued") or ctl is None:
                    raise JobError(f"can't pause a {status} job")
                ctl.pause()
                if status == "queued":
                    conn.execute("UPDATE jobs SET status = 'paused' WHERE id = ?", (job_id,))
            elif action == "resume":
                if status == "paused" and ctl is not None:
                    ctl.resume()
                    conn.execute(
                        "UPDATE jobs SET status = CASE WHEN started_at IS NULL "
                        "THEN 'queued' ELSE 'running' END WHERE id = ?",
                        (job_id,),
                    )
                elif status in ("interrupted", "failed", "cancelled"):
                    if job["kind"] in FILE_ACTION_KINDS:
                        raise JobError("File actions can't be resumed; start them again.")
                    requeue(conn, job_id)
                    self._enqueue(job_id, job["kind"])
                else:
                    raise JobError(f"can't resume a {status} job")
            elif action == "cancel":
                if status not in ACTIVE_STATUSES:
                    raise JobError(f"can't cancel a {status} job")
                if ctl is not None:
                    ctl.cancel()
                if status in ("queued", "paused") and (
                    ctl is None or not self._is_started(conn, job_id)
                ):
                    conn.execute(
                        "UPDATE jobs SET status = 'cancelled', finished_at = ? WHERE id = ?",
                        (utc_now(), job_id),
                    )
                    _drop_batch(conn, job)
            else:
                raise JobError(f"unknown action '{action}'")
        finally:
            conn.close()

    @staticmethod
    def _is_started(conn: sqlite3.Connection, job_id: int) -> bool:
        row = conn.execute("SELECT started_at FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return bool(row and row[0])

    def _loop(self, lane: str) -> None:
        while True:
            job_id = self._queues[lane].get()
            if job_id is None:
                return
            with self._lock:
                ctl = self._controls.get(job_id) or JobControl()
            conn = self._conn()
            try:
                job = get_job(conn, job_id)
                if job is None or job["status"] == "cancelled":
                    continue
                # A job paused while still queued waits here until resumed or cancelled.
                while not ctl.wait_while_paused(0.5):
                    pass
                if ctl.cancelled:
                    continue
                try:
                    cfg = self.load_config()
                except ConfigError as e:  # say so; the job would wait forever otherwise
                    conn.execute(
                        "UPDATE jobs SET status = 'failed', message = ?, finished_at = ? "
                        "WHERE id = ?",
                        (f"Can't read the settings file: {e}", utc_now(), job_id),
                    )
                    _drop_batch(conn, job)
                    continue
                run_job(conn, job_id, cfg, ctl)
            except Exception:
                log.exception("job runner: job %s crashed", job_id)
            finally:
                conn.close()
                with self._lock:
                    self._controls.pop(job_id, None)
