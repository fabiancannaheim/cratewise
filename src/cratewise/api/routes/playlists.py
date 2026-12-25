"""Spotify connection and imported playlists (docs/PLAN_V2.md).

Login: POST /api/spotify/login returns Spotify's page; Spotify sends the browser back to
GET /api/spotify/callback, which stores the token and returns to the Playlists page.
Importing runs as a job (`spotify_import`). Nothing here changes the Spotify account.
"""

from __future__ import annotations

import sqlite3
import urllib.parse
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from cratewise.api.deps import app_paths, db
from cratewise.config import AppPaths, ConfigError, load_config
from cratewise.core import playlist_match, playlists, spotify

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


def _back(**params: str) -> RedirectResponse:
    return RedirectResponse("/#/playlists?" + urllib.parse.urlencode(params), status_code=303)


@router.get("/spotify/callback", include_in_schema=False)
def spotify_callback(
    paths: Paths,
    state: str = "",
    code: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Where Spotify sends the browser after the user agreed (or didn't)."""
    login = LOGINS.take(state)
    if login is None:
        return _back(spotify_error="This Spotify login is too old or unknown. Try again.")
    if error or not code:
        reason = "You didn't agree on Spotify's page." if error == "access_denied" else error
        return _back(spotify_error=f"Spotify login cancelled: {reason or 'no code'}")
    try:
        token = spotify.exchange_code(code, login)
        spotify.save_token(paths.data_dir, token)
        user = spotify.SpotifyClient(paths.data_dir, login.client_id).remember_user()
    except spotify.SpotifyError as e:
        spotify.delete_token(paths.data_dir)
        return _back(spotify_error=str(e))
    return _back(connected=user.user_name or user.user_id or "yes")


@router.post("/spotify/disconnect")
def spotify_disconnect(paths: Paths) -> dict[str, bool]:
    """Forget the login (on Spotify's side, access can be removed under Account → Apps)."""
    return {"removed": spotify.delete_token(paths.data_dir)}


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
        }
        for p in playlists.list_playlists(conn)
    ]


@router.get("/playlists/{playlist_id}")
def playlist_get(playlist_id: int, conn: Conn) -> dict[str, Any]:
    """The playlist with every track matched against the library (computed now)."""
    p = playlists.get_playlist(conn, playlist_id)
    if p is None:
        raise HTTPException(404, f"No playlist {playlist_id}.")
    p["items"] = playlist_match.match_playlist(conn, playlist_id)
    p["counts"] = playlist_match.summarize(p["items"])
    return p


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
