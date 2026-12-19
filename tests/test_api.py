from pathlib import Path

from fastapi.testclient import TestClient

from cratewise import __version__
from cratewise.api.app import create_app


def test_health() -> None:
    client = TestClient(create_app())
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": __version__}


def test_placeholder_page_without_built_ui(tmp_path: Path) -> None:
    client = TestClient(create_app(static_dir=tmp_path))
    resp = client.get("/")
    assert resp.status_code == 200
    assert "UI has not been built" in resp.text


def test_serves_built_ui(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>built ui</h1>", encoding="utf-8")
    client = TestClient(create_app(static_dir=tmp_path))
    assert "built ui" in client.get("/").text
    # API routes still win over the static mount.
    assert client.get("/api/health").json()["status"] == "ok"
