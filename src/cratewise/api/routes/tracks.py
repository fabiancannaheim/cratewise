"""Tracks API: the Library list, one track's detail, audio preview, show in folder."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from cratewise.analyzers.quality import band_spectrum
from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths
from cratewise.core.audio import DecodeError, decode
from cratewise.core.desktop import reveal
from cratewise.core.preview import PreviewError, converted_preview, direct_media_type
from cratewise.core.stats import library_stats
from cratewise.core.tracks import (
    QueryError,
    TrackQuery,
    facet_values,
    search_tracks,
    track_detail,
)
from cratewise.paths import long_path

router = APIRouter(prefix="/api", tags=["tracks"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
CsvList = Annotated[list[str], Query()]


def _split(values: list[str]) -> list[str]:
    """Accept both `?key=8A&key=9A` and `?key=8A,9A`."""
    return [v.strip() for item in values for v in item.split(",") if v.strip()]


def _ids(values: list[str]) -> list[int]:
    try:
        return [int(v) for v in _split(values)]
    except ValueError as e:
        raise HTTPException(400, "ids must be track numbers") from e


@router.get("/tracks")
def tracks_list(
    conn: Conn,
    q: str = "",
    bpm_min: float | None = None,
    bpm_max: float | None = None,
    key: CsvList = [],  # noqa: B006 - FastAPI copies defaults per request
    compatible_with: CsvList = [],  # noqa: B006
    format: CsvList = [],  # noqa: B006
    lossless: bool | None = None,
    verdict: CsvList = [],  # noqa: B006
    has_issues: bool | None = None,
    in_duplicates: bool | None = None,
    not_analyzed: bool | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    label: str | None = None,
    genre: str | None = None,
    root_id: int | None = None,
    ids: CsvList = [],  # noqa: B006
    status: CsvList = [],  # noqa: B006
    sort: str = "artist",
    desc: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    query = TrackQuery(
        q=q,
        bpm_min=bpm_min,
        bpm_max=bpm_max,
        keys=_split(key),
        compatible_with=_split(compatible_with),
        formats=_split(format),
        lossless=lossless,
        verdicts=_split(verdict),
        has_issues=has_issues,
        in_duplicates=in_duplicates,
        not_analyzed=not_analyzed,
        year_min=year_min,
        year_max=year_max,
        label=label or None,
        genre=genre or None,
        root_id=root_id,
        ids=_ids(ids),
        statuses=_split(status) or ["present"],
        sort=sort,
        desc=desc,
        limit=limit,
        offset=offset,
    )
    try:
        items, total = search_tracks(conn, query)
    except QueryError as e:
        raise HTTPException(400, str(e)) from e
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/tracks/values/{column}")
def tracks_values(column: str, conn: Conn) -> list[dict[str, Any]]:
    try:
        return facet_values(conn, column)
    except QueryError as e:
        raise HTTPException(404, str(e)) from e


def _track_or_404(conn: sqlite3.Connection, track_id: int) -> dict[str, Any]:
    track = track_detail(conn, track_id)
    if track is None:
        raise HTTPException(404, f"No track {track_id}.")
    return track


@router.get("/tracks/{track_id}")
def track_get(track_id: int, conn: Conn) -> dict[str, Any]:
    return _track_or_404(conn, track_id)


@router.get("/tracks/{track_id}/audio", response_model=None)
def track_audio(track_id: int, conn: Conn, paths: Paths) -> FileResponse:
    """The track's audio for the preview player. Supports seeking (HTTP range requests)."""
    row = conn.execute(
        "SELECT path, ext, codec, container, mtime_ns FROM tracks WHERE id = ?", (track_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    source = Path(row["path"])
    if not long_path(source).is_file():
        raise HTTPException(404, f"The file isn't there any more: {source}")
    media_type = direct_media_type(row["container"], row["codec"], row["ext"])
    if media_type is not None:
        return FileResponse(long_path(source), media_type=media_type)
    try:
        preview = converted_preview(
            source, paths.data_dir / "preview-cache", track_id, int(row["mtime_ns"] or 0)
        )
    except PreviewError as e:
        raise HTTPException(415, f"Can't play this file in the browser: {e}") from e
    return FileResponse(preview, media_type="audio/flac")


@router.get("/tracks/{track_id}/spectrum")
def track_spectrum(track_id: int, conn: Conn) -> dict[str, Any]:
    """Average frequency spectrum (100 Hz bands, dB relative to the 2-10 kHz level) for
    the Quality section's plot. Computed on demand: decoding takes a second or two."""
    row = conn.execute("SELECT path, cutoff_hz FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    try:
        audio = decode(long_path(Path(row["path"])))
    except DecodeError as e:
        raise HTTPException(422, f"Can't read the audio: {e}") from e
    centres, level = band_spectrum(audio.samples, audio.sample_rate)
    mid = (centres >= 2000) & (centres <= 10000)
    ref = float(level[mid].mean()) if mid.any() else 0.0
    return {
        "hz": [int(c) for c in centres],
        "db": [round(max(float(v) - ref, -100.0), 1) for v in level],
        "cutoff_hz": row["cutoff_hz"],
    }


@router.post("/tracks/{track_id}/reveal")
def track_reveal(track_id: int, conn: Conn) -> dict[str, str]:
    """Open the folder containing the track, with the file selected."""
    row = conn.execute("SELECT path FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    try:
        reveal(Path(row["path"]))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    return {"status": "ok"}


@router.get("/stats")
def stats(conn: Conn) -> dict[str, Any]:
    return library_stats(conn)
