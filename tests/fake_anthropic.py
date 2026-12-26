"""A fake of Anthropic's Messages API plus a few "web pages", on one local server.
Answers are recorded shapes from the public docs; nothing here is a real, paid call."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def fact(
    field: str, status: str, value: str = "", url: str = "", quote: str = ""
) -> dict[str, Any]:
    return {"field": field, "status": status, "value": value, "url": url, "quote": quote}


def message(
    facts: list[dict[str, Any]] | str,
    *,
    stop: str = "end_turn",
    searches: int = 2,
    tokens: tuple[int, int] = (10_000, 1_000),
) -> dict[str, Any]:
    text = facts if isinstance(facts, str) else json.dumps({"facts": facts})
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": "I'll search for it."},
            {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search",
             "input": {"query": "x"}},
            {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                {"type": "web_search_result", "url": "https://example.com", "title": "x",
                 "encrypted_content": "abc", "page_age": None}]},
            {"type": "text", "text": text},
        ],
        "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1],
                  "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                  "server_tool_use": {"web_search_requests": searches}},
    }  # fmt: skip


class FakeAnthropic:
    def __init__(self) -> None:
        self.port = 0
        self.answers: list[dict[str, Any] | int] = []  # an int = that HTTP error
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.pages: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.fetched: list[str] = []
        self.error_text = "nope"

    @property
    def root(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def page(self, path: str, body: str, kind: str = "text/html; charset=utf-8") -> str:
        self.pages[path] = (200, {"Content-Type": kind}, body.encode())
        return self.root + path


@contextmanager
def serve() -> Iterator[FakeAnthropic]:
    fake = FakeAnthropic()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, headers: dict[str, str], body: bytes) -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: Any) -> None:
            self._send(status, {"Content-Type": "application/json"}, json.dumps(data).encode())

        def _error(self, status: int) -> None:
            self._json(
                status, {"type": "error", "error": {"type": "x", "message": fake.error_text}}
            )

        def do_GET(self) -> None:
            if self.path.startswith("/v1/models/"):
                fake.headers.append(dict(self.headers.items()))
                if fake.answers and isinstance(fake.answers[0], int):
                    return self._error(fake.answers.pop(0))  # type: ignore[arg-type]
                return self._json(
                    200,
                    {
                        "id": "claude-haiku-5-5",
                        "type": "model",
                        "display_name": "x",
                        "created_at": "2026-01-01T00:00:00Z",
                    },
                )
            fake.fetched.append(self.path)
            self._send(*fake.pages.get(self.path, (404, {"Content-Type": "text/html"}, b"")))

        def do_POST(self) -> None:
            fake.headers.append(dict(self.headers.items()))
            fake.requests.append(
                json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            )
            answer = fake.answers.pop(0) if fake.answers else 500
            if isinstance(answer, int):
                return self._error(answer)
            self._json(200, answer)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
