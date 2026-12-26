"""A tiny fake of AcoustID, MusicBrainz and the Cover Art Archive for tests (no real
network). One local HTTP server serves all three URL roots.

AcoustID answers are chosen by the `duration` sent (each test track has its own).
`fail_next` answers the next request with 503 + Retry-After, like a busy MusicBrainz.
"""

from __future__ import annotations

import json
import threading
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _jpeg() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 40), (200, 30, 30)).save(out, "JPEG")
    return out.getvalue()


def credit(*names: str) -> list[dict[str, Any]]:
    return [
        {"name": n, "joinphrase": " & " if i < len(names) - 1 else "", "artist": {"name": n}}
        for i, n in enumerate(names)
    ]


RECORDINGS: dict[str, dict[str, Any]] = {
    "rec-strobe": {
        "id": "rec-strobe", "title": "Strobe (Radio Edit)", "length": 214_000,
        "artist-credit": credit("deadmau5"), "first-release-date": "2009-09-22",
        "isrcs": ["USUS11000001", "USUS11000099"],
        "releases": [
            {"id": "rel-comp", "title": "Ibiza Hits 2010", "status": "Official",
             "date": "2010-06-01", "artist-credit": credit("Various Artists"),
             "release-group": {"id": "rg-comp", "primary-type": "Album",
                               "secondary-types": ["Compilation"]}},
            {"id": "rel-single", "title": "Strobe", "status": "Official", "date": "2009-09-22",
             "artist-credit": credit("deadmau5"),
             "release-group": {"id": "rg-single", "primary-type": "Single"}},
        ],
    },
    "rec-heyhey-remix": {
        "id": "rec-heyhey-remix", "title": "Hey Hey (Dennis Ferrer remix)", "length": 400_000,
        "artist-credit": credit("Dennis Ferrer"), "first-release-date": "2009-01-01",
        "releases": [],
    },
    "rec-heyhey": {
        "id": "rec-heyhey", "title": "Hey Hey", "length": 400_000,
        "artist-credit": credit("Dennis Ferrer"), "first-release-date": "2008-01-01",
        "isrcs": ["GBAAA0800001"],
        "releases": [
            {"id": "rel-heyhey", "title": "Hey Hey", "status": "Official", "date": "2008",
             "release-group": {"id": "rg-heyhey", "primary-type": "EP"}},
        ],
    },
}  # fmt: skip

RELEASES: dict[str, dict[str, Any]] = {
    "rel-single": {
        "id": "rel-single", "title": "Strobe", "date": "2009-09-22",
        "release-group": {"id": "rg-single"},
        "label-info": [{"catalog-number": "MAU5001", "label": {"name": "mau5trap"}}],
    },
    "rel-comp": {"id": "rel-comp", "title": "Ibiza Hits 2010", "label-info": []},
    "rel-heyhey": {
        "id": "rel-heyhey", "title": "Hey Hey", "release-group": {"id": "rg-heyhey"},
        "label-info": [{"catalog-number": "[none]", "label": {"name": "Defected"}}],
    },
}  # fmt: skip


def hit(mbid: str, score: float) -> dict[str, Any]:
    rec = RECORDINGS[mbid]
    return {
        "id": f"aid-{mbid}",
        "score": score,
        "recordings": [
            {
                "id": mbid,
                "title": rec["title"],
                "duration": rec["length"] // 1000,
                "artists": [{"name": a["name"]} for a in rec["artist-credit"]],
            }
        ],
    }


class FakeOnline:
    def __init__(self) -> None:
        self.port = 0
        self.calls: list[str] = []
        self.forms: list[dict[str, str]] = []
        self.headers: list[dict[str, str]] = []
        self.acoustid: dict[int, list[dict[str, Any]]] = {}  # duration → results
        self.isrc: dict[str, list[str]] = {"USUS11000001": ["rec-strobe"]}
        self.covers = {"release/rel-single"}
        self.fail_next = 0
        self.bad_key = False
        self.error_in_answer: dict[str, Any] | None = None  # AcoustID: 200 with an error
        self.jpeg = _jpeg()

    @property
    def root(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def handle(self, method: str, path: str, form: dict[str, str]) -> tuple[int, Any, str]:
        self.calls.append(f"{method} {path}")
        if self.fail_next:
            self.fail_next -= 1
            return 503, {"error": "busy"}, "json"
        if path == "/acoustid/v2/lookup":
            self.forms.append(form)
            if self.bad_key:
                return (
                    400,
                    {"status": "error", "error": {"code": 4, "message": "invalid API key"}},
                    "json",
                )
            if self.error_in_answer:
                return 200, {"status": "error", "error": self.error_in_answer}, "json"
            results = self.acoustid.get(int(form.get("duration", "0")), [])
            return 200, {"status": "ok", "results": results}, "json"
        if path.startswith("/mb/recording/"):
            rec = RECORDINGS.get(path.rsplit("/", 1)[1])
            return (200, rec, "json") if rec else (404, {"error": "Not Found"}, "json")
        if path.startswith("/mb/release/"):
            rel = RELEASES.get(path.rsplit("/", 1)[1])
            return (200, rel, "json") if rel else (404, {"error": "Not Found"}, "json")
        if path.startswith("/mb/isrc/"):
            ids = self.isrc.get(path.rsplit("/", 1)[1])
            if not ids:
                return 404, {"error": "Not Found"}, "json"
            recs = [{k: RECORDINGS[i][k] for k in ("id", "title", "length", "artist-credit")}
                    for i in ids]  # fmt: skip
            return 200, {"recordings": recs}, "json"
        if path.startswith("/caa/"):
            kind_id = path.removeprefix("/caa/").removesuffix("/front-500")
            if kind_id in self.covers:
                return 200, self.jpeg, "jpeg"
            return 404, b"", "jpeg"
        return 404, {"error": "unknown"}, "json"


@contextmanager
def serve() -> Iterator[FakeOnline]:
    fake = FakeOnline()

    class Handler(BaseHTTPRequestHandler):
        def _go(self, method: str) -> None:
            url = urllib.parse.urlsplit(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length).decode() if length else ""
            form = dict(urllib.parse.parse_qsl(body))
            fake.headers.append(dict(self.headers.items()))
            status, data, kind = fake.handle(method, url.path, form)
            raw = data if kind == "jpeg" else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "image/jpeg" if kind == "jpeg" else "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if status == 503:
                self.send_header("Retry-After", "1")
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
