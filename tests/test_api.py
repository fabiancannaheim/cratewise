import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise import __version__
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core.library import add_root
from cratewise.db import open_database

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def client(paths: AppPaths) -> Iterator[TestClient]:
    with TestClient(create_app(paths=paths), base_url=BASE) as c:
        yield c


def wait_done(client: TestClient, job_id: int, timeout: float = 20) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in ("queued", "running", "paused"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


# ---------------------------------------------------------------------- basics


def test_health(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    got = resp.json()
    assert len(got.pop("library")) == 16
    assert got == {"status": "ok", "app": "cratewise", "version": __version__}


def test_an_update_is_seen_at_once(tmp_path: Path) -> None:
    """The start page is asked for every time; the files it names may be kept."""
    (tmp_path / "index.html").write_text("new", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc.js").write_text("x", encoding="utf-8")
    client = TestClient(create_app(static_dir=tmp_path), base_url=BASE)
    first = client.get("/?start=1")
    assert first.headers["cache-control"] == "no-cache"
    again = client.get("/", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/assets/index-abc.js").headers["cache-control"]


def test_placeholder_page_without_built_ui(tmp_path: Path) -> None:
    client = TestClient(create_app(static_dir=tmp_path), base_url=BASE)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "UI has not been built" in resp.text


def test_serves_built_ui(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>built ui</h1>", encoding="utf-8")
    client = TestClient(create_app(static_dir=tmp_path), base_url=BASE)
    assert "built ui" in client.get("/").text
    # API routes still win over the static mount.
    assert client.get("/api/health").json()["status"] == "ok"


# ---------------------------------------------------------------------- local-only guard


@pytest.mark.parametrize("host", ["localhost:8765", "127.0.0.1", "[::1]:8765", "localhost:5173"])
def test_local_hosts_are_allowed(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "192.168.1.20:8765"])
def test_foreign_hosts_are_refused(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 403


def test_writes_need_the_cratewise_header(client: TestClient) -> None:
    resp = client.post("/api/jobs", json={"kind": "scan"})
    assert resp.status_code == 403
    assert "X-Cratewise" in resp.json()["detail"]


# ---------------------------------------------------------------------- jobs


def test_scan_and_analyze_jobs(client: TestClient, paths: AppPaths, tmp_path: Path) -> None:
    music = tmp_path / "Music"
    music.mkdir()
    (music / "broken.mp3").write_bytes(b"not audio" * 100)
    conn = open_database(paths.db_file)
    add_root(conn, music)
    conn.close()

    resp = client.post("/api/jobs", json={"kind": "scan"}, headers=WRITE)
    assert resp.status_code == 202
    job = wait_done(client, resp.json()["id"])
    assert job["status"] == "completed"
    assert job["result"]["new"] == 1

    resp = client.post(
        "/api/jobs", json={"kind": "analyze", "params": {"cheap_only": True}}, headers=WRITE
    )
    job = wait_done(client, resp.json()["id"])
    assert job["status"] == "completed"
    assert job["params"] == {
        "cheap_only": True, "retry_failed": False, "club": False, "parts": False,
            "moments": False, "force": False,
    }  # fmt: skip
    assert job["errors"] == 1
    errors = client.get(f"/api/jobs/{job['id']}/errors").json()
    assert errors["total"] == 1
    assert errors["items"][0]["analyzer"] == "fileinfo"

    listing = client.get("/api/jobs").json()
    assert listing["total"] == 2
    assert [j["kind"] for j in listing["items"]] == ["analyze", "scan"]

    resp = client.post(f"/api/jobs/{job['id']}/pause", headers=WRITE)
    assert resp.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "dance"},
        {"kind": "scan", "params": {"root_ids": "all"}},
        {"kind": "analyze", "params": {"cheap_only": True, "typo": 1}},
        {"kind": "analyze", "params": {"force": True}},
    ],
)
def test_invalid_job_requests(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/api/jobs", json=body, headers=WRITE).status_code == 422


def test_unknown_job_and_action(client: TestClient) -> None:
    assert client.get("/api/jobs/99").status_code == 404
    assert client.post("/api/jobs/99/cancel", headers=WRITE).status_code == 404
    assert client.post("/api/jobs/99/dance", headers=WRITE).status_code == 422


def test_progress_stream(client: TestClient) -> None:
    job_id = client.post("/api/jobs", json={"kind": "scan"}, headers=WRITE).json()["id"]
    events = []
    with client.stream("GET", "/api/jobs/stream?until_idle=true&interval=0.05") as resp:
        assert resp.headers["content-type"].startswith("text/event-stream")
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[len("data: ") :]))
    assert events
    last = events[-1]["jobs"][0]
    assert (last["id"], last["status"]) == (job_id, "completed")
