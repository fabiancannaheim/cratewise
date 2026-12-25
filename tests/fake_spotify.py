"""A tiny fake of Spotify's accounts service and Web API for tests (no real network).

Serves both URL roots from one local HTTP server. Behaves like Spotify in the ways
Cratewise depends on: PKCE code exchange, token refresh, paging with `next`, the 2026
playlist-item shape ("item") and the older one ("track"), 401 for an expired access
token, 429 with Retry-After, 404 for Spotify-made playlists.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def track(
    tid: str, name: str, artists: list[str], isrc: str | None, ms: int = 400_000
) -> dict[str, Any]:
    return {
        "type": "track", "id": tid, "name": name, "duration_ms": ms,
        "artists": [{"name": a} for a in artists], "album": {"name": f"{name} EP"},
        "external_ids": {"isrc": isrc} if isrc else {},
        "external_urls": {"spotify": f"https://open.spotify.com/track/{tid}"},
    }  # fmt: skip


PLAYLISTS = [
    {"id": f"pl{i}", "name": f"Playlist {i}", "owner": {"display_name": "DJ"},
     "snapshot_id": f"snap{i}", "items": {"total": 3}, "images": [{"url": "https://img"}]}
    for i in range(3)
]  # fmt: skip
PL0_TRACKS = [
    track("t1", "Strobe - Radio Edit", ["deadmau5"], "USUS11000001", 214_000),
    track("t2", "Hey Hey - Dennis Ferrer Remix", ["Dennis Ferrer"], None),
    track("t3", "Jóga (Ø Remix)", ["Björk", "Ø"], "GBAAA9700001"),
]
LIKED = [track(f"l{i}", f"Liked {i}", ["Artist"], f"ISRC{i:08d}") for i in range(120)]


class FakeSpotify:
    def __init__(self) -> None:
        self.verifiers: dict[str, str] = {}  # code -> expected challenge
        self.access = "access-1"
        self.refresh = "refresh-1"
        self.refreshes = 0
        self.expire_next = False  # answer the next API call with 401
        self.rate_limit_next = False  # answer the next API call with 429
        self.forbid = False  # 403 for every API call (user not added to the app)
        self.calls: list[str] = []
        self.port = 0
        # what's on "Spotify" right now; tests change these to test refreshing
        self.playlists = [dict(p) for p in PLAYLISTS]
        self.pl0_tracks = list(PL0_TRACKS)
        self.liked = [{"added_at": "2026-01-01T00:00:00Z", "track": t} for t in LIKED]

    @property
    def accounts_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/accounts"

    @property
    def api_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def approve(self, authorize_url: str) -> tuple[str, str]:
        """What Spotify's page does when the user clicks Agree: (code, state)."""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(authorize_url).query))
        code = f"code-{len(self.verifiers)}"
        self.verifiers[code] = q["code_challenge"]
        return code, q["state"]

    # ------------------------------------------------------------------ routes

    def handle(self, method: str, path: str, query: dict[str, str], form: dict[str, str],
               auth: str) -> tuple[int, dict[str, Any], dict[str, str]]:  # fmt: skip
        self.calls.append(f"{method} {path}")
        if path == "/accounts/api/token":
            return self.token(form)
        if not path.startswith("/v1/"):
            return 404, {}, {}
        if self.rate_limit_next:
            self.rate_limit_next = False
            return 429, {"error": {"status": 429, "message": "slow down"}}, {"Retry-After": "0"}
        if self.expire_next or auth != f"Bearer {self.access}":
            self.expire_next = False
            return 401, {"error": {"status": 401, "message": "The access token expired"}}, {}
        if self.forbid:
            return 403, {"error": {"status": 403, "message": "user not registered"}}, {}
        return self.api(path[3:], query)

    def token(self, form: dict[str, str]) -> tuple[int, dict[str, Any], dict[str, str]]:
        if form.get("grant_type") == "authorization_code":
            challenge = self.verifiers.pop(form.get("code", ""), None)
            verifier = form.get("code_verifier", "").encode()
            expected = base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).rstrip(b"=")
            if challenge is None or challenge.encode() != expected:
                return 400, {"error": "invalid_grant", "error_description": "bad code"}, {}
        elif form.get("grant_type") == "refresh_token":
            if form.get("refresh_token") != self.refresh:
                return 400, {"error": "invalid_grant", "error_description": "revoked"}, {}
            self.refreshes += 1
            self.access = f"access-{self.refreshes + 1}"
        else:
            return 400, {"error": "unsupported_grant_type"}, {}
        body = {"access_token": self.access, "token_type": "Bearer", "expires_in": 3600,
                "refresh_token": self.refresh, "scope": "playlist-read-private"}  # fmt: skip
        return 200, body, {}

    def page(self, path: str, items: list[Any], query: dict[str, str]) -> dict[str, Any]:
        limit, offset = int(query.get("limit", 20)), int(query.get("offset", 0))
        end = offset + limit
        nxt = f"{self.api_url}{path}?limit={limit}&offset={end}" if end < len(items) else None
        return {"items": items[offset:end], "total": len(items), "offset": offset,
                "limit": limit, "next": nxt}  # fmt: skip

    def api(self, path: str, query: dict[str, str]) -> tuple[int, dict[str, Any], dict[str, str]]:
        items: list[Any]
        if path == "/me":
            return 200, {"id": "dj123", "display_name": "DJ Test"}, {}
        if path == "/me/playlists":
            return 200, self.page(path, self.playlists, query), {}
        if path == "/me/tracks":  # older item shape, newest first
            return 200, self.page(path, self.liked, query), {}
        if path == "/playlists/pl0":
            return 200, self.playlists[0], {}
        if path == "/playlists/pl0/items":  # 2026 shape: "item" + a boolean "track"
            items = [{"added_at": None, "item": t, "track": True} for t in self.pl0_tracks]
            items.append({"item": {"type": "episode", "id": "e1", "name": "A podcast"}})
            items.append({"item": None, "track": None})
            return 200, self.page(path, items, query), {}
        if path == "/playlists/old":
            return 200, {**self.playlists[1], "id": "old"}, {}
        if path == "/playlists/old/tracks":  # before the 2026 rename only /tracks exists
            items = [{"track": t} for t in PL0_TRACKS[:1]]
            return 200, self.page(path, items, query), {}
        if path == "/playlists/discover":
            return 404, {"error": {"status": 404, "message": "Resource not found"}}, {}
        return 404, {"error": {"status": 404, "message": "not found"}}, {}


@contextmanager
def running(fake: FakeSpotify) -> Iterator[FakeSpotify]:
    class Handler(BaseHTTPRequestHandler):
        def _go(self, method: str) -> None:
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length).decode() if length else ""
            form = dict(urllib.parse.parse_qsl(body))
            status, data, headers = fake.handle(
                method, url.path, query, form, self.headers.get("Authorization", "")
            )
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            self._go("GET")

        def do_POST(self) -> None:
            self._go("POST")

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
