"""Tracks API: the Library list, one track's detail, audio preview, artwork, waveform,
show in folder."""

from __future__ import annotations

import base64
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths
from cratewise.core import albums, anatomy, dimensions, moments, proof, sound_models, traits
from cratewise.core.artwork import thumbnail, thumbnail_of_file
from cratewise.core.audio import DecodeError
from cratewise.core.desktop import reveal
from cratewise.core.explore import facets, song_map
from cratewise.core.playlist_match import playlists_with_track
from cratewise.core.plugins import AnalyzerError
from cratewise.core.preview import (
    PreviewError,
    converted_preview,
    direct_media_type,
    seeks_exactly,
)
from cratewise.core.sound_map import similar, track_sound
from cratewise.core.stats import library_filled, library_insights, library_stats
from cratewise.core.tracks import (
    QueryError,
    TrackQuery,
    facet_values,
    parts_known,
    search_tracks,
    track_detail,
    track_ids,
)
from cratewise.core.waveforms import ensure_waveform, small_waveforms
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


def _genre_ids(values: list[str]) -> list[int]:
    return [int(v) for v in _split(values) if v.isdigit()]


def _old_genre(values: list[str]) -> str | None:
    """Saved views from before M15 filter `genre=<tag text>`: keep them working."""
    text = ",".join(values).strip()
    return text if text and not all(v.isdigit() for v in _split(values)) else None


def _dims(values: list[str]) -> list[tuple[str, float | None, float | None]]:
    try:
        return dimensions.parse(_split(values))
    except QueryError as e:
        raise HTTPException(400, str(e)) from e


def _box(text: str | None) -> tuple[float, float, float, float] | None:
    if not text:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in text.split(","))
    except ValueError as e:
        raise HTTPException(400, "sound_box must be four numbers") from e
    return x0, y0, x1, y1


def track_filters(
    conn: Conn,
    q: str = "",
    bpm_min: float | None = None,
    bpm_max: float | None = None,
    energy_min: float | None = None,
    energy_max: float | None = None,
    key: CsvList = [],  # noqa: B006 - FastAPI copies defaults per request
    compatible_with: CsvList = [],  # noqa: B006
    format: CsvList = [],  # noqa: B006
    lossless: bool | None = None,
    verdict: CsvList = [],  # noqa: B006
    has_issues: bool | None = None,
    in_duplicates: bool | None = None,
    not_analyzed: bool | None = None,
    has_cues: bool | None = None,
    intro_min: int | None = None,
    bass_in_min: int | None = None,
    outro_min: int | None = None,
    breaks_min: int | None = None,
    breaks_max: int | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    label: str | None = None,
    genre: CsvList = [],  # noqa: B006 - own genre ids, in or below
    genre_only: CsvList = [],  # noqa: B006
    genre_not: CsvList = [],  # noqa: B006
    genre_none: bool = False,
    genre_tag: str | None = None,
    feel: CsvList = [],  # noqa: B006 - label ids: mood, time of day, set role, own tags
    feel_all: bool = False,
    like: int | None = None,
    sound_box: str | None = None,
    dims: CsvList = [],  # noqa: B006 - "dark:0.8:", see core/dimensions.py
    root_id: int | None = None,
    ids: CsvList = [],  # noqa: B006
    status: CsvList = [],  # noqa: B006
) -> TrackQuery:
    """The Library's filters: the same for the list and for its charts."""
    return TrackQuery(
        q=q,
        bpm_min=bpm_min,
        bpm_max=bpm_max,
        energy_min=energy_min,
        energy_max=energy_max,
        keys=_split(key),
        compatible_with=_split(compatible_with),
        formats=_split(format),
        lossless=lossless,
        verdicts=_split(verdict),
        has_issues=has_issues,
        in_duplicates=in_duplicates,
        not_analyzed=not_analyzed,
        has_cues=has_cues,
        intro_min=intro_min,
        bass_in_min=bass_in_min,
        outro_min=outro_min,
        breaks_min=breaks_min,
        breaks_max=breaks_max,
        year_min=year_min,
        year_max=year_max,
        label=label or None,
        genre_tag=genre_tag or _old_genre(genre),
        genres=_genre_ids(genre),
        genres_only=_genre_ids(genre_only),
        genres_not=_genre_ids(genre_not),
        genre_none=genre_none,
        feel=_ids(feel),
        feel_all=feel_all,
        root_id=root_id,
        like=None if like is None else [i for i, _ in similar(conn, like)],
        sound_box=_box(sound_box),
        dims=_dims(dims),
        ids=_ids(ids),
        statuses=_split(status) or ["present"],
    )


Filters = Annotated[TrackQuery, Depends(track_filters)]


@router.get("/tracks")
def tracks_list(
    conn: Conn,
    query: Filters,
    sort: str = "artist",
    desc: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    show: Annotated[str, Query(max_length=2000)] = "",
) -> dict[str, Any]:
    """`show`: what songs are measured by ("dark,swing"), as `dims` of every row."""
    wanted = list(dict.fromkeys(k for k in show.split(",") if k))
    query = replace(query, sort=sort, desc=desc, limit=limit, offset=offset, show=wanted)
    try:
        items, total = search_tracks(conn, query)
    except QueryError as e:
        raise HTTPException(400, str(e)) from e
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/tracks/ids")
def tracks_ids(conn: Conn, query: Filters, sort: str = "artist", desc: bool = False) -> list[int]:
    """Every track under the current filters, in the order of the list ("select all")."""
    try:
        return track_ids(conn, replace(query, sort=sort, desc=desc))
    except QueryError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/tracks/parts")
def tracks_parts(conn: Conn) -> dict[str, int]:
    """In how many songs the parts were looked for: the filter offers to read the others."""
    return parts_known(conn)


@router.get("/tracks/moments")
def tracks_moments(conn: Conn, paths: Paths) -> dict[str, Any]:
    """How many songs were read for similar moments (S5), and whether the models are there."""
    return {**moments.known(conn), "models": sound_models.installed(paths.data_dir)}


@router.get("/tracks/{track_id}/moments")
def track_moments(
    track_id: int,
    conn: Conn,
    start_ms: Annotated[int, Query(ge=0)],
    end_ms: Annotated[int, Query(gt=0)],
    tempo: bool = False,
    key: bool = False,
) -> dict[str, Any]:
    """Songs with a moment like this stretch. `read`: false when this song wasn't read for it."""
    if end_ms <= start_ms:
        raise HTTPException(400, "The moment ends before it starts.")
    found = moments.find(conn, track_id, start_ms, end_ms, tempo=tempo, key=key)
    if not found:
        return {"read": found is not None, "items": []}
    rows, _ = search_tracks(conn, TrackQuery(like=[f["id"] for f in found], sort="like"))
    songs = {r["id"]: r for r in rows}
    return {
        "read": True,
        "items": [{**songs[f["id"]], "at_ms": f["at_ms"], "part": f["part"]} for f in found
                  if f["id"] in songs],
    }  # fmt: skip


@router.get("/tracks/facets")
def tracks_facets(conn: Conn, query: Filters) -> dict[str, Any]:
    """Counts for the Library's charts under the current filters."""
    try:
        return facets(conn, query)
    except QueryError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/tracks/dimensions")
def tracks_dimensions(conn: Conn) -> list[dict[str, Any]]:
    """What songs can be measured by: the axes of the pictures, and filters."""
    return dimensions.known(conn)


@router.get("/tracks/attributes")
def tracks_attributes(conn: Conn) -> dict[str, Any]:
    """How far each attribute can be trusted."""
    from cratewise.core import attribute_trust  # NumPy: not needed to start the program

    return attribute_trust.report(conn)


@router.get("/tracks/attributes/{key}")
def tracks_attribute_ends(key: str, conn: Conn) -> dict[str, Any]:
    """Songs from both ends of one attribute."""
    from cratewise.core import attribute_trust

    try:
        return attribute_trust.ends(conn, key)
    except QueryError as e:
        raise HTTPException(404, str(e)) from e


@router.get("/tracks/anatomy")
def tracks_anatomy(conn: Conn, query: Filters) -> dict[str, Any]:
    """Which attributes go together, and where the matching songs stand in each."""
    try:
        return anatomy.anatomy(conn, query)
    except QueryError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/tracks/land")
def tracks_land(conn: Conn, query: Filters, x: str = "bpm", y: str = "energy") -> dict[str, Any]:
    """How many matching songs lie where, for two dimensions."""
    try:
        return dimensions.land(conn, query, x, y)
    except QueryError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/tracks/map")
def tracks_map(
    conn: Conn, query: Filters, x: str = "bpm", y: str = "energy", z: str = "", c: str = ""
) -> dict[str, Any]:
    """Tracks as dots, placed by two or three dimensions; `c`: one more for their colour."""
    try:
        return song_map(conn, query, x, y, z, c)
    except QueryError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/tracks/waveforms")
def tracks_waveforms(conn: Conn, ids: CsvList = []) -> dict[str, str]:  # noqa: B006
    """Thumbnail waveforms for the list, base64 per track id. Only those already stored."""
    small = small_waveforms(conn, _ids(ids)[:500])
    return {str(i): base64.b64encode(data).decode("ascii") for i, data in small.items()}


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
    track = _track_or_404(conn, track_id)
    track["playlists"] = playlists_with_track(conn, track_id)
    return track


@router.get("/tracks/{track_id}/album")
def track_album(track_id: int, conn: Conn) -> dict[str, Any]:
    """The album this track is on, with every song of it in the library, in its order."""
    album = albums.of_track(conn, track_id)
    if album is None:
        raise HTTPException(404, "This song names no album.")
    return album


@router.get("/tracks/{track_id}/sound")
def track_sound_get(track_id: int, conn: Conn) -> dict[str, Any]:
    """What the sound models heard (`sound`: null when they haven't listened yet) and the
    tracks that sound most like this one."""
    sound = track_sound(conn, track_id)
    close = dict(similar(conn, track_id, 6)) if sound else {}
    items: list[dict[str, Any]] = []
    if close:
        rows, _ = search_tracks(conn, TrackQuery(like=list(close), sort="like"))
        items = [{**r, "likeness": close[r["id"]]} for r in rows]
    return {"sound": sound, "traits": traits.of_track(conn, track_id), "similar": items}


@router.get("/tracks/{track_id}/audio", response_model=None)
def track_audio(track_id: int, conn: Conn, paths: Paths, exact: bool = False) -> FileResponse:
    """The track's audio for the preview player. Supports seeking (HTTP range requests).
    `exact`: seeking must land on the very moment, for setting cues."""
    row = conn.execute(
        "SELECT path, ext, codec, container, mtime_ns FROM tracks WHERE id = ?", (track_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    source = Path(row["path"])
    if not long_path(source).is_file():
        raise HTTPException(404, f"The file isn't there any more: {source}")
    media_type = direct_media_type(row["container"], row["codec"], row["ext"])
    if media_type is not None and (not exact or seeks_exactly(row["container"], row["ext"])):
        return FileResponse(long_path(source), media_type=media_type)
    try:
        preview = converted_preview(
            source, paths.data_dir / "preview-cache", track_id, int(row["mtime_ns"] or 0)
        )
    except PreviewError as e:
        raise HTTPException(415, f"Can't play this file in the browser: {e}") from e
    return FileResponse(preview, media_type="audio/flac")


def _proof(conn: sqlite3.Connection, paths: AppPaths, track_id: int) -> tuple[dict[str, Any], Path]:
    row = conn.execute(
        "SELECT path, mtime_ns, quality_verdict, cutoff_hz, bitrate_kbps FROM tracks WHERE id = ?",
        (track_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    try:
        return proof.proof(
            Path(row["path"]), paths.data_dir / "proof-cache", track_id,
            int(row["mtime_ns"] or 0), row["quality_verdict"], row["cutoff_hz"],
            row["bitrate_kbps"],
        )  # fmt: skip
    except DecodeError as e:
        raise HTTPException(422, f"Can't read the audio: {e}") from e


@router.get("/tracks/{track_id}/proof")
def track_proof(track_id: int, conn: Conn, paths: Paths) -> dict[str, Any]:
    """Why the quality verdict is what it is: the spectrum, how sure it is, and where
    to listen. Computed on demand: a few seconds the first time."""
    return _proof(conn, paths, track_id)[0]


@router.get("/tracks/{track_id}/spectrogram.png")
def track_spectrogram(track_id: int, conn: Conn, paths: Paths) -> FileResponse:
    return FileResponse(
        _proof(conn, paths, track_id)[1],
        media_type="image/png",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/tracks/{track_id}/proof.wav")
def track_proof_audio(
    track_id: int,
    conn: Conn,
    start: Annotated[float, Query(ge=0, le=100_000)] = 0,
    above: Annotated[int | None, Query(ge=1000, le=21_000)] = None,
) -> Response:
    """20 seconds as WAV; with `above`, only the sound above that frequency, louder."""
    row = conn.execute("SELECT path FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    try:
        data = proof.excerpt_wav(Path(row["path"]), start, above)
    except DecodeError as e:
        raise HTTPException(422, f"Can't read the audio: {e}") from e
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-store"})


ART_CACHE = "private, max-age=3600"


@router.get("/tracks/{track_id}/artwork", response_model=None)
def track_artwork(
    track_id: int, conn: Conn, paths: Paths, size: Annotated[int, Query(ge=16, le=1024)] = 64
) -> Response:
    """Square JPEG of the cover (embedded, or cover.jpg / folder.jpg next to the file),
    cached. 404 if the track has none (the UI then shows its placeholder)."""
    row = conn.execute("SELECT path, mtime_ns FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    thumb = thumbnail(
        paths.data_dir / "artwork-cache", track_id, Path(row["path"]),
        int(row["mtime_ns"] or 0), size,
    )  # fmt: skip
    if thumb is None:  # no picture in or next to the file: a cover found online?
        from cratewise.core.identify import cover_file

        online_cover = cover_file(conn, paths.data_dir, track_id)
        if online_cover is not None:
            thumb = thumbnail_of_file(
                paths.data_dir / "artwork-cache", online_cover.stem, online_cover, size
            )
    if thumb is None:
        return Response(status_code=404, headers={"Cache-Control": ART_CACHE})
    return FileResponse(thumb, media_type="image/jpeg", headers={"Cache-Control": ART_CACHE})


@router.get("/tracks/{track_id}/waveform")
def track_waveform(track_id: int, conn: Conn) -> dict[str, Any]:
    """Overview waveform: `data` is base64 of `points` bytes each of peak, low, mid, high
    (0-255), covering the first `seconds` of the file. Computed on the spot (a second or
    two) if the analysis hasn't made it yet."""
    try:
        w = ensure_waveform(conn, track_id)
    except (DecodeError, AnalyzerError) as e:
        raise HTTPException(422, f"Can't read the audio: {e}") from e
    if w is None:
        raise HTTPException(404, f"No track {track_id}.")
    raw = b"".join(a.tobytes() for a in (w.peak, w.low, w.mid, w.high))
    return {
        "seconds": w.seconds,
        "capped": w.capped,
        "points": w.points,
        "data": base64.b64encode(raw).decode("ascii"),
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


@router.get("/stats/insights")
def stats_insights(conn: Conn) -> dict[str, Any]:
    return library_insights(conn)


@router.get("/stats/filled")
def stats_filled(conn: Conn) -> list[dict[str, Any]]:
    """Per detail: in the files, filled in since (and by what), still missing."""
    return library_filled(conn)
