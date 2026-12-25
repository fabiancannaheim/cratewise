"""Stored waveforms for the UI, and computing one on demand when the analysis hasn't
reached a track yet (so the player shows a waveform for every track you play)."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from cratewise.analyzers.waveform import Waveform, WaveformAnalyzer, compute, from_blob, to_blob
from cratewise.core.audio import decode
from cratewise.db import transaction, utc_now
from cratewise.paths import long_path

_locks: dict[int, threading.Lock] = {}
_guard = threading.Lock()


def _lock(track_id: int) -> threading.Lock:
    with _guard:
        return _locks.setdefault(track_id, threading.Lock())


def stored_waveform(conn: sqlite3.Connection, track_id: int) -> Waveform | None:
    row = conn.execute(
        "SELECT data FROM track_blobs WHERE track_id = ? AND name = 'waveform'", (track_id,)
    ).fetchone()
    if row is None:
        return None
    try:
        return from_blob(bytes(row["data"]))
    except ValueError:
        return None


def ensure_waveform(conn: sqlite3.Connection, track_id: int) -> Waveform | None:
    """The stored waveform, or a freshly computed one (also stored, together with an
    analysis run so the next analysis job skips it). None if the track doesn't exist.
    Raises DecodeError / AnalyzerError if the audio can't be read."""
    with _lock(track_id):
        found = stored_waveform(conn, track_id)
        if found is not None:
            return found
        row = conn.execute("SELECT path, mtime_ns FROM tracks WHERE id = ?", (track_id,)).fetchone()
        if row is None:
            return None
        started = time.perf_counter()
        audio = decode(long_path(Path(row["path"])))
        w = compute(audio.samples, audio.sample_rate, capped=audio.capped)
        ms = round((time.perf_counter() - started) * 1000)
        with transaction(conn):
            conn.execute(
                "INSERT OR REPLACE INTO track_blobs (track_id, name, data) "
                "VALUES (?, 'waveform', ?)",
                (track_id, to_blob(w)),
            )
            conn.execute(
                "INSERT OR REPLACE INTO analysis_runs (track_id, analyzer, version, status, "
                "error, file_mtime_ns, ran_at, duration_ms, extra) "
                "VALUES (?, ?, ?, 'ok', NULL, ?, ?, ?, NULL)",
                (track_id, WaveformAnalyzer.name, WaveformAnalyzer.version, row["mtime_ns"],
                 utc_now(), ms),
            )  # fmt: skip
        return w
