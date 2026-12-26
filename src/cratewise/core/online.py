"""Talking to online services (PLAN_ENRICH.md 11): one place for the rules every
service keeps.

- R1: a service that is switched off is never called (`ServiceOff`).
- R7: speed limits are shared through the database (`rate_limits`), so parallel jobs
  and restarts keep them.
- Retries: 429 / 503 / 5xx and network errors are retried with growing waits (honouring
  `Retry-After`), at most 5 attempts.
- Cache: answers are kept in `ext_cache` (zlib JSON); "not found" for 30 days, the rest
  for 180 days.
- R8 / R12: every request is logged (service, what, track, status, time), never keys.

Standard library only (urllib), like the Spotify client.
"""

from __future__ import annotations

import json
import random
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from cratewise import __version__
from cratewise.config import OnlineConfig
from cratewise.db import transaction, utc_now

PROJECT_URL = "https://github.com/fabiancannaheim/cratewise"
USER_AGENT = f"Cratewise/{__version__} ( {PROJECT_URL} )"
TIMEOUT_S = 30
MAX_ATTEMPTS = 5
MAX_WAIT_S = 120
CACHE_DAYS = 180
NOT_FOUND_DAYS = 30
LOG_KEEP = 20_000  # request_log rows kept

# Base URLs (tests point them at a local fake server).
ACOUSTID_URL = "https://api.acoustid.org/v2"
MUSICBRAINZ_URL = "https://musicbrainz.org/ws/2"
COVERART_URL = "https://coverartarchive.org"


@dataclass(frozen=True)
class Service:
    name: str
    label: str
    interval_s: float  # at most one request per interval (below the documented limit)


SERVICES = {
    "acoustid": Service("acoustid", "AcoustID", 0.5),  # documented 3/s, we use 2/s
    "musicbrainz": Service("musicbrainz", "MusicBrainz", 1.1),  # documented 1/s
    "coverart": Service("coverart", "Cover Art Archive", 1.0),  # no documented limit
}


class OnlineError(Exception):
    """A problem talking to a service; the message is meant for the user."""

    user_facing = True

    def __init__(self, message: str, status: int | None = None, code: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code  # the service's own error code, when it sends one


class ServiceOff(OnlineError):
    pass


def enabled(cfg: OnlineConfig, service: str) -> bool:
    return bool(getattr(cfg, service, False))


@contextmanager
def _write(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """A write transaction, or the caller's if one is already open."""
    if conn.in_transaction:
        yield conn
    else:
        with transaction(conn):
            yield conn


# ---------------------------------------------------------------------- speed limit


def reserve_slot(conn: sqlite3.Connection, service: str, interval_s: float) -> float:
    """Book the next free moment for `service`; returns how long to wait for it."""
    now = time.time()
    with _write(conn):
        row = conn.execute(
            "SELECT next_at FROM rate_limits WHERE service = ?", (service,)
        ).fetchone()
        at = max(now, float(row[0]) if row else now)
        conn.execute(
            "INSERT INTO rate_limits (service, next_at) VALUES (?, ?)"
            " ON CONFLICT (service) DO UPDATE SET next_at = excluded.next_at",
            (service, at + interval_s),
        )
    return max(0.0, at - now)


def slow_down(conn: sqlite3.Connection, service: str, seconds: float) -> None:
    """The service asked us to wait: nobody calls it for `seconds`."""
    until = time.time() + seconds
    with _write(conn):
        conn.execute(
            "INSERT INTO rate_limits (service, next_at) VALUES (?, ?)"
            " ON CONFLICT (service) DO UPDATE SET next_at = max(next_at, excluded.next_at)",
            (service, until),
        )


# ---------------------------------------------------------------------- cache


def cache_get(conn: sqlite3.Connection, source: str, key: str) -> tuple[int, Any] | None:
    """(status, data) of a fresh cached answer, or None."""
    row = conn.execute(
        "SELECT status, body, fetched_at FROM ext_cache WHERE source = ? AND key = ?",
        (source, key),
    ).fetchone()
    if row is None:
        return None
    days = NOT_FOUND_DAYS if row["status"] == 404 else CACHE_DAYS
    fetched = datetime.fromisoformat(row["fetched_at"])
    if datetime.now(UTC) - fetched > timedelta(days=days):
        return None
    data = json.loads(zlib.decompress(row["body"])) if row["body"] else None
    return int(row["status"]), data


def cache_put(conn: sqlite3.Connection, source: str, key: str, status: int, data: Any) -> None:
    body = zlib.compress(json.dumps(data).encode("utf-8")) if data is not None else None
    with _write(conn):
        conn.execute(
            "INSERT INTO ext_cache (source, key, fetched_at, status, body) VALUES (?,?,?,?,?)"
            " ON CONFLICT (source, key) DO UPDATE SET fetched_at = excluded.fetched_at,"
            " status = excluded.status, body = excluded.body",
            (source, key, utc_now(), status, body),
        )


# ---------------------------------------------------------------------- request log


def log_request(
    conn: sqlite3.Connection,
    service: str,
    what: str,
    track_id: int | None,
    status: int | None,
    ms: int,
) -> None:
    with _write(conn):
        cur = conn.execute(
            "INSERT INTO request_log (at, service, what, track_id, status, ms)"
            " VALUES (?,?,?,?,?,?)",
            (utc_now(), service, what[:300], track_id, status, ms),
        )
        if (cur.lastrowid or 0) % 1000 == 0:
            conn.execute(
                "DELETE FROM request_log WHERE id <= (SELECT max(id) FROM request_log) - ?",
                (LOG_KEEP,),
            )


def recent_requests(conn: sqlite3.Connection, limit: int = 200) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM request_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def request_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        r["service"]: r["n"]
        for r in conn.execute("SELECT service, COUNT(*) AS n FROM request_log GROUP BY service")
    }


# ---------------------------------------------------------------------- the client


class Client:
    """Requests to one or more services for one job (or one API call)."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        cfg: OnlineConfig,
        sleep: Callable[[float], None] = time.sleep,
        intervals: dict[str, float] | None = None,
    ) -> None:
        self.conn = conn
        self.cfg = cfg
        self.sleep = sleep
        self.intervals = intervals or {s: v.interval_s for s, v in SERVICES.items()}
        self.requests = 0

    def require(self, service: str) -> None:
        if not enabled(self.cfg, service):
            raise ServiceOff(f"{SERVICES[service].label} is switched off in Settings.")

    def request(
        self,
        service: str,
        url: str,
        *,
        what: str,
        track_id: int | None = None,
        form: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        raw: bool = False,
    ) -> tuple[int, Any]:
        """(status, JSON or bytes). 404 is returned (status 404, None), other errors
        raise OnlineError after the retries."""
        self.require(service)
        data = urllib.parse.urlencode(form).encode("utf-8") if form is not None else None
        hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*" if raw else "application/json"}
        if form is not None:
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        hdrs.update(headers or {})
        label = SERVICES[service].label
        for attempt in range(MAX_ATTEMPTS):
            wait = reserve_slot(self.conn, service, self.intervals.get(service, 1.0))
            if wait:
                self.sleep(wait)
            started = time.monotonic()
            status: int | None = None
            try:
                req = urllib.request.Request(url, data=data, headers=hdrs)
                with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                    body = resp.read()
                    status = int(resp.status)
                self._log(service, what, track_id, status, started)
                if raw:
                    return status, body
                return status, json.loads(body) if body else None
            except urllib.error.HTTPError as e:
                status = e.code
                body = e.read()
                self._log(service, what, track_id, status, started)
                if status == 404:
                    return 404, None
                if (status in (429, 503) or status >= 500) and attempt < MAX_ATTEMPTS - 1:
                    pause = _retry_after(e.headers.get("Retry-After"), attempt)
                    slow_down(self.conn, service, pause)
                    continue
                raise OnlineError(
                    _error_text(label, status, body), status, _error_code(body)
                ) from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                self._log(service, what, track_id, None, started)
                if attempt < MAX_ATTEMPTS - 1:
                    self.sleep(_backoff(attempt))
                    continue
                reason = getattr(e, "reason", e)
                raise OnlineError(
                    f"Can't reach {label} ({reason}). Check the internet connection."
                ) from e
        raise OnlineError(f"{label} didn't answer.")  # pragma: no cover

    def cached_json(
        self,
        service: str,
        cache_source: str,
        key: str,
        url: str,
        *,
        what: str,
        track_id: int | None = None,
    ) -> Any:
        """GET with the cache in front; None for "not found"."""
        hit = cache_get(self.conn, cache_source, key)
        if hit is not None:
            return hit[1]
        status, data = self.request(service, url, what=what, track_id=track_id)
        cache_put(self.conn, cache_source, key, status, data if status != 404 else None)
        return data if status != 404 else None

    def _log(
        self, service: str, what: str, track_id: int | None, status: int | None, started: float
    ) -> None:
        self.requests += 1
        log_request(
            self.conn, service, what, track_id, status, int((time.monotonic() - started) * 1000)
        )


def _backoff(attempt: int) -> float:
    return min(MAX_WAIT_S, (2.0**attempt) + random.uniform(0, 1))


def _retry_after(value: str | None, attempt: int) -> float:
    try:
        return min(MAX_WAIT_S, max(0.5, float(value))) if value else _backoff(attempt)
    except ValueError:
        return _backoff(attempt)


def _error_code(body: bytes) -> int | None:
    try:
        err = json.loads(body).get("error")
        code = err.get("code") if isinstance(err, dict) else None
    except (ValueError, AttributeError):
        return None
    return code if isinstance(code, int) else None


def _error_text(label: str, status: int, body: bytes) -> str:
    detail = ""
    try:
        data = json.loads(body)
        err = data.get("error")
        detail = str(err.get("message") if isinstance(err, dict) else err or "")
    except (ValueError, AttributeError):
        pass
    if status in (401, 403):
        return f"{label} refused the request ({detail or status}). Check the key in Settings."
    return f"{label} error {status}: {detail or 'no details'}"
