"""Spotify connection, imported playlists (docs/PLAN_V2.md) and own playlists (M22).

Login: POST /api/spotify/login returns Spotify's page; Spotify sends the browser back to
GET /api/spotify/callback, which stores the token and returns to the Playlists page.
Importing runs as a job (`spotify_import`). Nothing here changes the Spotify account.
"""

from __future__ import annotations

import html
import sqlite3
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths, ConfigError, load_config
from cratewise.core import (
    club,
    own_playlists,
    playlist_export,
    playlist_match,
    playlists,
    set_order,
    spotify,
)
from cratewise.core.usb import library

router = APIRouter(prefix="/api", tags=["playlists"])

Conn = Annotated[sqlite3.Connection, Depends(db)]
Paths = Annotated[AppPaths, Depends(app_paths)]

LOGINS = spotify.LoginStore()


def _client_id(paths: AppPaths) -> str:
    try:
        return load_config(paths.config_file).spotify.client_id.strip()
    except ConfigError as e:
        raise HTTPException(400, str(e)) from e


def _port(request: Request) -> int:
    return request.url.port or 80


def _client(paths: AppPaths) -> spotify.SpotifyClient:
    try:
        return spotify.SpotifyClient(paths.data_dir, _client_id(paths))
    except spotify.NotConnected as e:
        raise HTTPException(409, str(e)) from e


def _spotify_http_error(e: spotify.SpotifyError) -> HTTPException:
    return HTTPException(502 if e.status is None or e.status >= 500 else 400, str(e))


@router.get("/spotify/status")
def spotify_status(request: Request, paths: Paths) -> dict[str, Any]:
    client_id = _client_id(paths)
    token = spotify.load_token(paths.data_dir)
    stale = token is not None and bool(client_id) and token.client_id != client_id
    return {
        "client_id": client_id,
        "redirect_uri": spotify.redirect_uri(_port(request)),
        "connected": token is not None and not stale,
        "user": (token.user_name or token.user_id) if token and not stale else None,
        "needs_reconnect": stale,
    }


@router.post("/spotify/login")
def spotify_login(request: Request, paths: Paths) -> dict[str, str]:
    client_id = _client_id(paths)
    if not client_id:
        raise HTTPException(400, "Enter your Spotify Client ID in Settings first.")
    return {"url": LOGINS.start(client_id, spotify.redirect_uri(_port(request)))}


_DESKTOP_PAGE = """<!doctype html><html lang="en">
<head><meta charset="utf-8"><title>Cratewise</title></head>
<body style="font:16px/1.5 system-ui,sans-serif;background:#121314;color:#eceeee;
display:grid;place-content:center;min-height:90vh;text-align:center">
<h1 style="margin:0">{title}</h1><p style="color:#adb4b7">{text}</p></body></html>"""


def _back(request: Request, **params: str) -> Response:
    if request.app.state.desktop:
        # This is the user's normal browser; Cratewise itself is in its own window.
        failed = params.get("spotify_error")
        title = "Spotify isn't connected" if failed else "Spotify is connected"
        text = f"{failed} " if failed else ""
        text += "You can close this tab and go back to Cratewise."
        return HTMLResponse(_DESKTOP_PAGE.format(title=title, text=html.escape(text)))
    return RedirectResponse("/#/playlists?" + urllib.parse.urlencode(params), status_code=303)


@router.get("/spotify/callback", include_in_schema=False)
def spotify_callback(
    request: Request,
    paths: Paths,
    state: str = "",
    code: str | None = None,
    error: str | None = None,
) -> Response:
    """Where Spotify sends the browser after the user agreed (or didn't)."""
    login = LOGINS.take(state)
    if login is None:
        return _back(request, spotify_error="This Spotify login is too old or unknown. Try again.")
    if error or not code:
        reason = "You didn't agree on Spotify's page." if error == "access_denied" else error
        return _back(request, spotify_error=f"Spotify login cancelled: {reason or 'no code'}")
    try:
        token = spotify.exchange_code(code, login)
        spotify.save_token(paths.data_dir, token)
        user = spotify.SpotifyClient(paths.data_dir, login.client_id).remember_user()
    except spotify.SpotifyError as e:
        spotify.delete_token(paths.data_dir)
        return _back(request, spotify_error=str(e))
    return _back(request, connected=user.user_name or user.user_id or "yes")


class Leave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep: bool = True


@router.post("/spotify/disconnect")
def spotify_disconnect(
    paths: Paths, conn: Conn, body: Annotated[Leave | None, Body()] = None
) -> dict[str, Any]:
    """Forget the login and what was imported, as Spotify requires (D-129). On Spotify's side,
    access can be removed under Account → Apps."""
    with _friendly():
        gone = own_playlists.leave_spotify(conn, body is None or body.keep)
    return {"removed": spotify.delete_token(paths.data_dir), **gone}


@router.get("/spotify/playlists")
def spotify_playlists(paths: Paths, conn: Conn) -> dict[str, Any]:
    """The user's playlists on Spotify right now, marked if already imported."""
    client = _client(paths)
    try:
        lists = client.playlists()
        liked = client.liked_count()
    except spotify.SpotifyError as e:
        raise _spotify_http_error(e) from e
    imported = playlists.imported_spotify_ids(conn)

    def row(p: spotify.PlaylistInfo) -> dict[str, Any]:
        mine = imported.get(p.source_id)
        return {
            "id": p.source_id,
            "name": p.name,
            "owner": p.owner,
            "tracks": p.track_count,
            "image_url": p.image_url,
            "url": p.url,
            "imported_id": mine["id"] if mine else None,
            "changed": bool(mine and p.snapshot_id and mine["snapshot_id"] != p.snapshot_id),
        }

    liked_row = row(playlists.liked_info(liked))
    return {"user": client.token.user_name, "items": [liked_row] + [row(p) for p in lists]}


@router.get("/playlists")
def playlists_list(conn: Conn) -> list[dict[str, Any]]:
    """Imported playlists, each with how many tracks are owned / missing ..."""
    info = playlist_match.overviews(conn)
    return [
        {
            **p,
            "counts": info.get(p["id"], {}).get("counts"),
            "covers": info.get(p["id"], {}).get("covers", []),
            "shape": info.get(p["id"], {}).get("shape", []),
            "seconds": info.get(p["id"], {}).get("seconds", 0),
        }
        for p in playlists.list_playlists(conn)
    ]


class NewPlaylist(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=300)
    track_ids: list[int] = Field(default=[], max_length=own_playlists.MAX_TRACKS)
    from_playlist: int | None = None  # copy the songs of this one that are owned


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=300)


class AddTracks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: list[int] = Field(min_length=1, max_length=own_playlists.MAX_TRACKS)


class Arrange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    positions: list[int] = Field(max_length=own_playlists.MAX_TRACKS)
    expected: int  # how many entries the page showed


class SuggestOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shape: set_order.Shape = "smooth"
    keep_first: bool = False
    keep_last: bool = False


@contextmanager
def _friendly() -> Iterator[None]:
    try:
        yield
    except own_playlists.PlaylistChanged as e:
        raise HTTPException(409, str(e)) from e
    except playlists.PlaylistError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/playlists", status_code=201)
def playlist_create(body: Annotated[NewPlaylist, Body()], conn: Conn) -> dict[str, Any]:
    ids = list(body.track_ids)
    if body.from_playlist is not None:
        if playlists.get_playlist(conn, body.from_playlist) is None:
            raise HTTPException(404, f"No playlist {body.from_playlist}.")
        ids = own_playlists.owned_tracks(playlist_match.match_playlist(conn, body.from_playlist))
    with _friendly():
        return playlist_get(own_playlists.create(conn, body.name, ids), conn)


class CheckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playlists: list[int] = Field(min_length=1, max_length=1000)


@router.post("/playlists/check")
def playlists_check(body: CheckBody, conn: Conn) -> dict[str, Any]:
    """Club check (M20) of the files these playlists would put on a stick."""
    try:
        sel = library.gather(conn, body.playlists, uncertain=False)
    except library.ExportError as e:
        raise HTTPException(404, str(e)) from e
    out = club.check(conn, sel.ids)
    for f in out["found"]:  # another copy goes on the stick: which song of the playlist is it?
        f["instead_of"] = sel.instead_of.get(f["id"])
    return out


@router.patch("/playlists/{playlist_id}")
def playlist_rename(
    playlist_id: int, body: Annotated[Rename, Body()], conn: Conn
) -> dict[str, bool]:
    with _friendly():
        own_playlists.rename(conn, playlist_id, body.name)
    return {"renamed": True}


@router.post("/playlists/{playlist_id}/tracks")
def playlist_add(
    playlist_id: int, body: Annotated[AddTracks, Body()], conn: Conn
) -> dict[str, int]:
    with _friendly():
        return own_playlists.add(conn, playlist_id, body.track_ids)


@router.put("/playlists/{playlist_id}/tracks")
def playlist_arrange(
    playlist_id: int, body: Annotated[Arrange, Body()], conn: Conn
) -> dict[str, Any]:
    """New order; entries that aren't named leave the playlist."""
    with _friendly():
        own_playlists.arrange(conn, playlist_id, body.positions, body.expected)
    return playlist_get(playlist_id, conn)


@router.post("/playlists/{playlist_id}/suggest-order")
def playlist_suggest_order(
    playlist_id: int, body: Annotated[SuggestOrder, Body()], conn: Conn
) -> dict[str, Any]:
    """An order that mixes better (M32). Nothing is changed until the page saves it."""
    with _friendly():
        return own_playlists.suggest_order(
            conn, playlist_id, body.shape, body.keep_first, body.keep_last
        )


@router.get("/playlists/{playlist_id}")
def playlist_get(playlist_id: int, conn: Conn) -> dict[str, Any]:
    """The playlist with every track matched against the library (computed now)."""
    p = playlists.get_playlist(conn, playlist_id)
    if p is None:
        raise HTTPException(404, f"No playlist {playlist_id}.")
    p["items"] = playlist_match.match_playlist(conn, playlist_id)
    p["counts"] = playlist_match.summarize(p["items"])
    return p


def attachment(data: str | bytes, filename: str, media_type: str, **headers: str) -> Response:
    ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_").replace('"', "")
    quoted = urllib.parse.quote(filename, safe="")
    return Response(
        data if isinstance(data, bytes) else data.encode("utf-8"),
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}"
            ),
            **headers,
        },
    )


@router.get("/playlists/{playlist_id}/export.m3u8")
def playlist_export_m3u8(playlist_id: int, conn: Conn, uncertain: bool = False) -> Response:
    """Owned files in playlist order as M3U8, for Rekordbox (File > Import > Import Playlist)."""
    try:
        out = playlist_export.m3u8(conn, playlist_id, include_uncertain=uncertain)
    except playlist_export.ExportError as e:
        raise HTTPException(404, str(e)) from e
    return attachment(
        out.text, out.filename, "audio/x-mpegurl; charset=utf-8",
        **{"X-Cratewise-Tracks": str(out.tracks), "X-Cratewise-Skipped": str(len(out.skipped))},
    )  # fmt: skip


@router.get("/playlists/{playlist_id}/missing")
def playlist_missing(playlist_id: int, conn: Conn, uncertain: bool = False) -> JSONResponse:
    """The shopping list: missing songs with Beatport / Bandcamp search links."""
    try:
        rows = playlist_export.missing(conn, playlist_id, include_uncertain=uncertain)
    except playlist_export.ExportError as e:
        raise HTTPException(404, str(e)) from e
    return JSONResponse({"items": rows, "text": playlist_export.shopping_text(rows)})


@router.get("/playlists/{playlist_id}/missing.csv")
def playlist_missing_csv(playlist_id: int, conn: Conn, uncertain: bool = False) -> Response:
    try:
        rows = playlist_export.missing(conn, playlist_id, include_uncertain=uncertain)
        name = (playlists.get_playlist(conn, playlist_id) or {}).get("name") or "playlist"
    except playlist_export.ExportError as e:
        raise HTTPException(404, str(e)) from e
    filename = playlist_export.safe_filename(f"{name} - missing", "csv")
    return attachment(playlist_export.missing_csv(rows), filename, "text/csv; charset=utf-8")


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_id: int
    verdict: Literal["same", "not", "clear"]


@router.post("/playlists/{playlist_id}/items/{position}/decision")
def playlist_decide(
    playlist_id: int, position: int, body: Annotated[Decision, Body()], conn: Conn
) -> dict[str, Any]:
    """'This file is / isn't that song'. Remembered for the song in every playlist."""
    item = playlist_match.get_item(conn, playlist_id, position)
    if item is None:
        raise HTTPException(404, f"No track {position} in playlist {playlist_id}.")
    if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (body.track_id,)).fetchone() is None:
        raise HTTPException(404, f"No track {body.track_id} in the library.")
    try:
        playlist_match.decide(conn, item, body.track_id, body.verdict)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    updated = next(
        it for it in playlist_match.match_playlist(conn, playlist_id) if it["position"] == position
    )
    return updated


@router.delete("/playlists/{playlist_id}")
def playlist_delete(playlist_id: int, conn: Conn) -> dict[str, bool]:
    if not playlists.delete_playlist(conn, playlist_id):
        raise HTTPException(404, f"No playlist {playlist_id}.")
    return {"deleted": True}


class CsvImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=300)
    text: str = Field(max_length=20_000_000)


@router.post("/playlists/import-csv", status_code=201)
def playlist_import_csv(body: Annotated[CsvImport, Body()], conn: Conn) -> dict[str, Any]:
    try:
        playlist_id = playlists.import_csv(conn, body.name, body.text)
    except playlists.PlaylistError as e:
        raise HTTPException(400, str(e)) from e
    p = playlists.get_playlist(conn, playlist_id)
    assert p is not None
    return {k: v for k, v in p.items() if k != "items"}
