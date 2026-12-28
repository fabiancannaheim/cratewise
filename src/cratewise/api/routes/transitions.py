"""Hearing how one song goes over into the next (M37)."""

from __future__ import annotations

import base64
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.api.routes.cues import beats_of
from cratewise.config import AppPaths
from cratewise.core import cues, transitions
from cratewise.core.preview import PreviewError, clip, converted_preview, seeks_exactly
from cratewise.paths import long_path

router = APIRouter(prefix="/api", tags=["transitions"])
Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]
Shift = Annotated[int, Query(ge=-2000, le=2000)]
MOST_AHEAD = 100  # songs prepared in the background; well under what the cache keeps


def _side(conn: sqlite3.Connection, track_id: int, cue: str, d: dict[str, Any]) -> transitions.Side:
    turn = transitions.turn_in(d["parts"])
    if cue == "outro":  # of a song read only in part, the end isn't known
        turn = None if d["capped"] else transitions.turn_out(d["parts"])
    row = conn.execute("SELECT duration_s FROM tracks WHERE id = ?", (track_id,)).fetchone()
    seconds = max(float(row["duration_s"] or 0), d["seconds"]) if d["capped"] else d["seconds"]
    first, last = transitions.sounding(base64.b64decode(d["data"])[: d["points"]], d["per_second"])
    beats = [(int(ms), int(n)) for ms, n in d["beats"]] if d["sure"] else []
    if d["capped"]:  # only the first minutes were read
        beats, last = transitions.go_on(beats, d["bpm"], seconds), seconds
    at = [c["time_ms"] for c in cues.of_track(conn, track_id)
          if c["name"].strip().casefold() == cue]  # fmt: skip
    return transitions.Side(
        seconds, d["bpm"], beats, first, last,
        at[0] / 1000 if at and at[0] < seconds * 1000 else None, turn,
    )  # fmt: skip


class Ahead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(max_length=500)


@router.post("/transitions/ahead")
def transitions_ahead(body: Ahead, conn: Conn, paths: Paths) -> dict[str, int]:
    """Find the beats of these songs in the background, so hearing them needs no waiting.
    A new list takes the place of the one before."""
    songs = []
    for track_id in dict.fromkeys(body.track_ids[:MOST_AHEAD]):
        try:
            songs.append(beats_of(track_id, conn, paths))
        except HTTPException:
            continue  # gone, or without a tempo: said when it is asked for
    cues.prepare_ahead(songs)
    return {"songs": len(songs)}


@router.get("/transitions/{first}/{second}")
def transition_get(
    first: int, second: int, conn: Conn, paths: Paths,
    bars: Annotated[int, Query(ge=0, le=64)] = 16, shift_a: Shift = 0, shift_b: Shift = 0,
) -> dict[str, Any]:  # fmt: skip
    """How the first song goes over into the second. A few seconds for songs not seen before."""
    both = [beats_of(first, conn, paths), beats_of(second, conn, paths)]
    with cues.someone_waits(), ThreadPoolExecutor(2, thread_name_prefix="cw-beats") as pool:
        x, y = pool.map(lambda prepare: prepare(), both)
    a, b = _side(conn, first, "outro", x), _side(conn, second, "intro", y)
    return transitions.plan(a, b, bars, shift_a, shift_b)


@router.get("/tracks/{track_id}/clip")
def clip_get(
    track_id: int, conn: Conn, paths: Paths,
    start_s: Annotated[float, Query(ge=0, le=86_400)],
    seconds: Annotated[float, Query(gt=0, le=240)],
    tempo: Annotated[float, Query(ge=0.9, le=1.1)] = 1.0,
) -> Response:  # fmt: skip
    """A piece of a song as WAV, faster or slower without changing its key."""
    row = conn.execute(
        "SELECT path, ext, container, mtime_ns FROM tracks WHERE id = ?", (track_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No track {track_id}.")
    source = Path(row["path"])
    if not long_path(source).is_file():
        raise HTTPException(404, f"The file isn't there any more: {source}")
    try:
        with cues.someone_waits():
            if not seeks_exactly(row["container"], row["ext"]):
                source = converted_preview(
                    source, paths.data_dir / "preview-cache", track_id, int(row["mtime_ns"] or 0)
                )
            data = clip(source, start_s, seconds, tempo)
    except PreviewError as e:
        raise HTTPException(415, f"Can't play this file: {e}") from e
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-cache"})
