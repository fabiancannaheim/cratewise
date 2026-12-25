"""Spotify Web API: login (PKCE), token storage and the read-only calls Cratewise needs.

docs/PLAN_V2.md. Standard library only. Each user registers their own Spotify app and
pastes its Client ID; there is no client secret (PKCE). Cratewise only reads: playlists,
their tracks and Liked Songs. The token lives in `spotify-token.json` in the data folder,
not in the database.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cratewise.analyzers.titles import MIX_WORDS, split_mix

ACCOUNTS_URL = "https://accounts.spotify.com"
API_URL = "https://api.spotify.com/v1"
SCOPES = ("playlist-read-private", "playlist-read-collaborative", "user-library-read")
TOKEN_FILE = "spotify-token.json"
CALLBACK_PATH = "/api/spotify/callback"
LOGIN_TTL_S = 600
TIMEOUT_S = 30
MAX_RETRIES = 4
MAX_RETRY_WAIT_S = 60
LIKED_ID = "liked"  # source_id of the "Liked Songs" pseudo-playlist


class SpotifyError(Exception):
    """A problem talking to Spotify; the message is meant for the user."""

    user_facing = True  # the job system shows the message as it is

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class NotConnected(SpotifyError):
    pass


def redirect_uri(port: int) -> str:
    # Spotify allows plain http only for the loopback IP (not "localhost").
    return f"http://127.0.0.1:{port}{CALLBACK_PATH}"


# ---------------------------------------------------------------------- login (PKCE)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_verifier() -> str:
    return _b64url(secrets.token_bytes(64))  # 86 characters, within PKCE's 43-128


def code_challenge(verifier: str) -> str:
    return _b64url(hashlib.sha256(verifier.encode("ascii")).digest())


@dataclass
class PendingLogin:
    verifier: str
    client_id: str
    redirect_uri: str
    created: float = field(default_factory=time.monotonic)


class LoginStore:
    """Logins started but not finished yet, by their random `state` (in memory)."""

    def __init__(self) -> None:
        self._items: dict[str, PendingLogin] = {}
        self._lock = threading.Lock()

    def start(self, client_id: str, redirect: str) -> str:
        """The Spotify page to send the user to."""
        state = secrets.token_urlsafe(24)
        login = PendingLogin(make_verifier(), client_id, redirect)
        with self._lock:
            now = time.monotonic()
            self._items = {k: v for k, v in self._items.items() if now - v.created < LOGIN_TTL_S}
            self._items[state] = login
        query = urllib.parse.urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": redirect,
                "code_challenge_method": "S256",
                "code_challenge": code_challenge(login.verifier),
                "scope": " ".join(SCOPES),
                "state": state,
            }
        )
        return f"{ACCOUNTS_URL}/authorize?{query}"

    def take(self, state: str) -> PendingLogin | None:
        with self._lock:
            login = self._items.pop(state, None)
        if login is None or time.monotonic() - login.created > LOGIN_TTL_S:
            return None
        return login


# ---------------------------------------------------------------------- token file


@dataclass
class Token:
    access_token: str
    refresh_token: str
    expires_at: float  # epoch seconds
    client_id: str
    scope: str = ""
    user_id: str | None = None
    user_name: str | None = None

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at - 60


def token_path(data_dir: Path) -> Path:
    return data_dir / TOKEN_FILE


def load_token(data_dir: Path) -> Token | None:
    try:
        raw = json.loads(token_path(data_dir).read_text(encoding="utf-8"))
        return Token(**raw)
    except (FileNotFoundError, ValueError, TypeError):
        return None


def save_token(data_dir: Path, token: Token) -> None:
    path = token_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(asdict(token), indent=2), encoding="utf-8")
    if sys.platform != "win32":
        tmp.chmod(0o600)  # only the user may read it
    tmp.replace(path)


def delete_token(data_dir: Path) -> bool:
    try:
        token_path(data_dir).unlink()
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------------- HTTP


_ERROR_HINTS = {
    "invalid_client": "Spotify doesn't know this Client ID. Check it in Settings.",
    "invalid_grant": "The Spotify login expired or was already used. Connect again.",
}


def _error_message(status: int, body: bytes) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    err = data.get("error")
    if isinstance(err, dict):  # Web API: {"error": {"status": 403, "message": "..."}}
        msg = str(err.get("message") or "")
    else:  # accounts service: {"error": "invalid_grant", "error_description": "..."}
        msg = _ERROR_HINTS.get(str(err), str(data.get("error_description") or err or ""))
    if status == 401:
        return "Spotify login expired or was revoked. Connect Spotify again."
    if status == 403:
        return (
            "Spotify refused access. For a personal Spotify app, your account must be "
            "added under 'User Management' in the Spotify developer dashboard, and the app "
            f"owner needs Premium. (Spotify: {msg or 'forbidden'})"
        )
    if status == 404:
        return (
            "Spotify says this doesn't exist or isn't available to personal apps "
            "(Spotify-made playlists like Discover Weekly are blocked; import them as CSV)."
        )
    return f"Spotify error {status}: {msg or 'no details'}"


def http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    form: dict[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """One request with JSON back; waits and retries when Spotify asks to (429, 5xx)."""
    data = urllib.parse.urlencode(form).encode("ascii") if form is not None else None
    hdrs = {"Accept": "application/json", **(headers or {})}
    if form is not None:
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                body = resp.read()
            return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            body = e.read()
            retry = e.code == 429 or e.code >= 500
            if retry and attempt < MAX_RETRIES:
                wait = _retry_after(e.headers.get("Retry-After"), attempt)
                if wait <= MAX_RETRY_WAIT_S:
                    sleep(wait)
                    continue
            raise SpotifyError(_error_message(e.code, body), e.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < MAX_RETRIES:
                sleep(2.0 * (attempt + 1))
                continue
            reason = getattr(e, "reason", e)
            msg = f"Can't reach Spotify ({reason}). Check the internet connection."
            raise SpotifyError(msg) from e
    raise SpotifyError("Spotify didn't answer.")  # pragma: no cover - loop always returns


def _retry_after(value: str | None, attempt: int) -> float:
    try:
        return max(0.5, float(value)) if value else 2.0 * (attempt + 1)
    except ValueError:
        return 2.0 * (attempt + 1)


def exchange_code(code: str, login: PendingLogin) -> Token:
    data = http_json(
        "POST",
        f"{ACCOUNTS_URL}/api/token",
        form={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": login.redirect_uri,
            "client_id": login.client_id,
            "code_verifier": login.verifier,
        },
    )
    return _token_from(data, login.client_id)


def refresh_token(token: Token) -> Token:
    data = http_json(
        "POST",
        f"{ACCOUNTS_URL}/api/token",
        form={
            "grant_type": "refresh_token",
            "refresh_token": token.refresh_token,
            "client_id": token.client_id,
        },
    )
    new = _token_from(data, token.client_id, old_refresh=token.refresh_token)
    new.user_id, new.user_name = token.user_id, token.user_name
    return new


def _token_from(data: dict[str, Any], client_id: str, old_refresh: str = "") -> Token:
    try:
        return Token(
            access_token=str(data["access_token"]),
            # Spotify may or may not send a new refresh token; keep the old one if not.
            refresh_token=str(data.get("refresh_token") or old_refresh),
            expires_at=time.time() + float(data.get("expires_in", 3600)),
            client_id=client_id,
            scope=str(data.get("scope", "")),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise SpotifyError("Spotify sent an unexpected login answer.") from e


# ---------------------------------------------------------------------- parsing


@dataclass
class PlaylistInfo:
    source_id: str
    name: str
    owner: str | None
    track_count: int
    snapshot_id: str | None = None
    url: str | None = None
    image_url: str | None = None
    description: str | None = None


@dataclass
class ItemInfo:
    external_id: str | None
    artists: list[str]
    title: str
    mix: str | None
    album: str | None
    isrc: str | None
    duration_s: float | None
    url: str | None
    added_at: str | None

    @property
    def artist(self) -> str:
        return ", ".join(self.artists)


def split_spotify_title(name: str) -> tuple[str, str | None]:
    """Spotify writes mixes as 'Title - Extended Mix'; files usually as '(Extended Mix)'.

    'Strobe - Radio Edit' -> ('Strobe', 'Radio Edit');
    'Hey Hey - Dennis Ferrer Remix' -> ('Hey Hey', 'Dennis Ferrer Remix');
    'Gecko (Overdrive) - Radio Edit' keeps '(Overdrive)' in the title.
    """
    head, sep, tail = name.rpartition(" - ")
    if sep and head.strip() and MIX_WORDS.search(tail):
        return head.strip(), tail.strip()
    return split_mix(name)


def _image(images: Any) -> str | None:
    if isinstance(images, list) and images and isinstance(images[0], dict):
        url = images[0].get("url")
        return str(url) if url else None
    return None


def parse_playlist(p: dict[str, Any]) -> PlaylistInfo:
    owner = p.get("owner") or {}
    # 2026 shape: "items": {"total": n}; older: "tracks": {"total": n}
    counts = p.get("items") if isinstance(p.get("items"), dict) else p.get("tracks")
    total = counts.get("total", 0) if isinstance(counts, dict) else 0
    return PlaylistInfo(
        source_id=str(p["id"]),
        name=str(p.get("name") or "(no name)"),
        owner=owner.get("display_name") or owner.get("id"),
        track_count=int(total or 0),
        snapshot_id=p.get("snapshot_id"),
        url=(p.get("external_urls") or {}).get("spotify"),
        image_url=_image(p.get("images")),
        description=p.get("description") or None,
    )


def parse_item(it: dict[str, Any]) -> ItemInfo | None:
    """One playlist / Liked Songs entry, or None for podcasts and empty slots.

    Spotify's 2026 shape puts the track under "item" ("track" became a boolean); older
    responses have it under "track". Both are accepted.
    """
    obj = it.get("item") if isinstance(it.get("item"), dict) else it.get("track")
    if not isinstance(obj, dict) or obj.get("type", "track") != "track":
        return None
    name = str(obj.get("name") or "").strip()
    if not name:
        return None
    artists = [str(a.get("name")) for a in obj.get("artists") or [] if a.get("name")]
    title, mix = split_spotify_title(name)
    ms = obj.get("duration_ms")
    return ItemInfo(
        external_id=obj.get("id") or None,  # None for local files
        artists=artists,
        title=title,
        mix=mix,
        album=(obj.get("album") or {}).get("name") or None,
        isrc=((obj.get("external_ids") or {}).get("isrc") or None),
        duration_s=round(ms / 1000, 2) if isinstance(ms, int | float) else None,
        url=(obj.get("external_urls") or {}).get("spotify"),
        added_at=it.get("added_at"),
    )


# ---------------------------------------------------------------------- client


class SpotifyClient:
    """Read-only Web API calls with automatic token refresh."""

    def __init__(
        self,
        data_dir: Path,
        client_id: str,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.data_dir = data_dir
        self.client_id = client_id
        self.sleep = sleep
        token = load_token(data_dir)
        if token is None:
            raise NotConnected("Spotify isn't connected. Connect it in Settings.")
        if client_id and token.client_id != client_id:
            raise NotConnected("The Spotify Client ID changed. Connect Spotify again.")
        self.token = token

    def _access(self, force_refresh: bool = False) -> str:
        if force_refresh or self.token.expired:
            self.token = refresh_token(self.token)
            save_token(self.data_dir, self.token)
        return self.token.access_token

    def get(self, path_or_url: str, params: dict[str, Any] | None = None) -> Any:
        url = path_or_url if path_or_url.startswith("http") else API_URL + path_or_url
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {self._access(force_refresh=attempt > 0)}"}
            try:
                return http_json("GET", url, headers=headers, sleep=self.sleep)
            except SpotifyError as e:
                if e.status == 401 and attempt == 0:
                    continue  # access token revoked early: refresh once
                raise
        raise SpotifyError("Spotify login failed.")  # pragma: no cover

    def _pages(self, path: str, params: dict[str, Any]) -> Iterator[dict[str, Any]]:
        page = self.get(path, params)
        while True:
            yield page
            nxt = page.get("next")
            if not nxt:
                return
            page = self.get(str(nxt))

    def me(self) -> dict[str, Any]:
        data: dict[str, Any] = self.get("/me")
        return data

    def remember_user(self) -> Token:
        me = self.me()
        self.token.user_id = me.get("id")
        self.token.user_name = me.get("display_name") or me.get("id")
        save_token(self.data_dir, self.token)
        return self.token

    def playlists(self) -> list[PlaylistInfo]:
        out = []
        for page in self._pages("/me/playlists", {"limit": 50}):
            out += [parse_playlist(p) for p in page.get("items") or [] if p and p.get("id")]
        return out

    def liked_count(self) -> int:
        return int(self.get("/me/tracks", {"limit": 1}).get("total") or 0)

    def liked_state(self) -> tuple[int, str | None]:
        """(number of liked songs, when the newest was liked): one cheap call."""
        page = self.get("/me/tracks", {"limit": 1})
        items = page.get("items") or []
        newest = items[0].get("added_at") if items and isinstance(items[0], dict) else None
        return int(page.get("total") or 0), newest

    def playlist(self, playlist_id: str) -> PlaylistInfo:
        quoted = urllib.parse.quote(playlist_id, safe="")
        return parse_playlist(self.get(f"/playlists/{quoted}"))

    def playlist_items(
        self, playlist_id: str, progress: Callable[[int, int], None] | None = None
    ) -> list[ItemInfo]:
        quoted = urllib.parse.quote(playlist_id, safe="")
        try:
            return self._items(f"/playlists/{quoted}/items", {"limit": 50}, progress)
        except SpotifyError as e:
            if e.status != 404:
                raise
            # Before Spotify's 2026 rename the route was /tracks.
            return self._items(f"/playlists/{quoted}/tracks", {"limit": 50}, progress)

    def liked(self, progress: Callable[[int, int], None] | None = None) -> list[ItemInfo]:
        return self._items("/me/tracks", {"limit": 50}, progress)

    def _items(
        self,
        path: str,
        params: dict[str, Any],
        progress: Callable[[int, int], None] | None,
    ) -> list[ItemInfo]:
        out: list[ItemInfo] = []
        for page in self._pages(path, params):
            for it in page.get("items") or []:
                if isinstance(it, dict) and (info := parse_item(it)) is not None:
                    out.append(info)
            if progress:
                progress(int(page.get("offset", 0)) + len(page.get("items") or []),
                         int(page.get("total") or 0))  # fmt: skip
        return out


def data_dir_of(conn: Any) -> Path:
    """The folder of the open database (= the app's data folder)."""
    for _seq, name, file in conn.execute("PRAGMA database_list"):
        if name == "main" and file:
            return Path(file).parent
    raise RuntimeError("in-memory database has no data folder")


def connected_user(data_dir: Path) -> str | None:
    token = load_token(data_dir)
    return (token.user_name or token.user_id or "") if token else None
