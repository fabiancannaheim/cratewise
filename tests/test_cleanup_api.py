"""Cleanup API: duplicates review, issues, quarantine plan -> apply -> history -> undo.
Only generated files in temporary folders are moved."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import desktop
from cratewise.core.library import add_root
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}


@pytest.fixture
def paths(isolated_app_home: Path) -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def music(tmp_path: Path) -> Path:
    return tmp_path / "Music"


@pytest.fixture
def ids(paths: AppPaths, music: Path) -> dict[str, int]:
    """Two exact copies (keeper: the tidy name), one unique track with a missing tag."""
    music.mkdir()
    conn = open_database(paths.db_file)
    root = add_root(conn, music)
    keep = insert_track(
        conn, root.id, write_file(music / "A - Song.mp3", b"same"), root=music,
        content_hash="h", artist="A", title="Song", duration_s=300.0,
    )  # fmt: skip
    copy = insert_track(
        conn, root.id, write_file(music / "Copies" / "song copy.mp3", b"same"), root=music,
        content_hash="h", artist="A", title="Song", duration_s=300.0,
    )  # fmt: skip
    other = insert_track(
        conn, root.id, write_file(music / "untagged.mp3", b"other"), root=music,
        content_hash="o", title="Other", duration_s=300.0,
    )  # fmt: skip
    conn.executemany(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status)"
        " VALUES (?, 'tags', 1, 'ok')",
        [(keep,), (copy,), (other,)],
    )
    conn.close()
    return {"keep": keep, "copy": copy, "other": other}


@pytest.fixture
def client(paths: AppPaths, ids: dict[str, int]) -> Iterator[TestClient]:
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


def run_job(client: TestClient, kind: str) -> dict[str, Any]:
    resp = client.post("/api/jobs", json={"kind": kind}, headers=WRITE)
    assert resp.status_code == 202, resp.text
    job = wait_done(client, resp.json()["id"])
    assert job["status"] == "completed", job
    return job


def test_find_jobs(client: TestClient) -> None:
    assert run_job(client, "find_duplicates")["result"]["by_kind"] == {"exact": 1}
    assert run_job(client, "find_issues")["result"]["by_kind"] == {"missing_tags": 1}
    bad = client.post("/api/jobs", json={"kind": "apply_actions"}, headers=WRITE)
    assert bad.status_code == 422  # file actions only through plan/apply


def test_duplicates_review(client: TestClient, ids: dict[str, int]) -> None:
    run_job(client, "find_duplicates")
    data = client.get("/api/duplicates").json()
    assert data["total"] == 1
    group = data["items"][0]
    assert group["keeper_track_id"] == ids["keep"]
    assert [m["id"] for m in group["members"]] == [ids["keep"], ids["copy"]]
    assert group["members"][0]["reasons"]
    summary = client.get("/api/duplicates/summary").json()
    assert summary["counts"]["open"]["exact"] == 1
    assert summary["reclaimable_bytes"] == 4

    gid = group["id"]
    r = client.put(f"/api/duplicates/{gid}/keeper", json={"track_id": ids["copy"]}, headers=WRITE)
    assert r.status_code == 200
    group = client.get("/api/duplicates").json()["items"][0]
    assert (group["keeper_track_id"], group["keeper_source"]) == (ids["copy"], "user")
    bad = client.put(f"/api/duplicates/{gid}/keeper", json={"track_id": 999}, headers=WRITE)
    assert bad.status_code == 400

    client.put(f"/api/duplicates/{gid}/status", json={"status": "ignored"}, headers=WRITE)
    assert client.get("/api/duplicates").json()["total"] == 0
    assert client.get("/api/duplicates?status=ignored").json()["total"] == 1
    client.put(f"/api/duplicates/{gid}/status", json={"status": "open"}, headers=WRITE)
    assert client.get("/api/duplicates?kind=same_audio").json()["total"] == 0
    assert client.get("/api/duplicates?min_confidence=2").status_code == 422


def test_resolve_apply_history_undo(client: TestClient, ids: dict[str, int], music: Path) -> None:
    run_job(client, "find_duplicates")
    resp = client.post("/api/duplicates/plan", json={"kind": "exact"}, headers=WRITE)
    assert resp.status_code == 200, resp.text
    plan = resp.json()
    assert plan["count"] == 1 and plan["total_bytes"] == 4
    assert plan["moves"][0]["track_id"] == ids["copy"]
    assert plan["label"] == "Resolved 1 duplicate group"
    assert (music / "Copies" / "song copy.mp3").is_file()  # planning moves nothing

    resp = client.post("/api/actions/apply", json={"plan_id": plan["plan_id"]}, headers=WRITE)
    assert resp.status_code == 202, resp.text
    job = wait_done(client, resp.json()["job"]["id"])
    assert job["status"] == "completed", job
    assert job["result"]["done"] == 1 and job["result"]["groups_resolved"] == 1
    assert not (music / "Copies" / "song copy.mp3").exists()
    dst = Path(plan["moves"][0]["dst"])
    assert dst.read_bytes() == b"same"
    assert client.get("/api/duplicates?status=resolved").json()["total"] == 1

    again = client.post("/api/actions/apply", json={"plan_id": plan["plan_id"]}, headers=WRITE)
    assert again.status_code == 404  # a plan can only be used once

    batches = client.get("/api/actions/batches").json()
    assert len(batches) == 1
    b = batches[0]
    assert (b["batch_id"], b["files"], b["applied"], b["bytes"]) == (plan["batch_id"], 1, 1, 4)
    detail = client.get(f"/api/actions/batches/{b['batch_id']}").json()
    assert detail["files"][0]["status"] == "applied"
    assert detail["files"][0]["title"] == "Song"
    assert client.get("/api/actions/batches/nope").status_code == 404

    resp = client.post(f"/api/actions/batches/{b['batch_id']}/undo", json={}, headers=WRITE)
    assert resp.status_code == 202, resp.text
    job = wait_done(client, resp.json()["job"]["id"])
    assert job["status"] == "completed" and job["result"]["done"] == 1
    assert (music / "Copies" / "song copy.mp3").read_bytes() == b"same"
    assert client.get("/api/duplicates").json()["total"] == 1  # open again
    again = client.post(f"/api/actions/batches/{b['batch_id']}/undo", json={}, headers=WRITE)
    assert again.status_code == 400


def test_manual_quarantine(client: TestClient, ids: dict[str, int], music: Path) -> None:
    resp = client.post(
        "/api/actions/quarantine/plan", json={"track_ids": [ids["other"], 999]}, headers=WRITE
    )
    plan = resp.json()
    assert plan["count"] == 1 and len(plan["skipped"]) == 1
    resp = client.post("/api/actions/apply", json={"plan_id": plan["plan_id"]}, headers=WRITE)
    wait_done(client, resp.json()["job"]["id"])
    assert not (music / "untagged.mp3").exists()
    track = client.get(f"/api/tracks/{ids['other']}").json()
    assert track["status"] == "quarantined"
    # Quarantined tracks leave the library list and the issue list.
    assert ids["other"] not in [t["id"] for t in client.get("/api/tracks").json()["items"]]
    assert client.get("/api/issues").json()["total"] == 0


def test_plan_errors(client: TestClient) -> None:
    empty = client.post("/api/actions/quarantine/plan", json={"track_ids": []}, headers=WRITE)
    assert empty.status_code == 422
    none = client.post("/api/duplicates/plan", json={}, headers=WRITE)
    assert none.status_code == 400
    nothing = client.post("/api/duplicates/plan", json={"kind": "exact"}, headers=WRITE)
    assert nothing.status_code == 400  # no groups found yet
    gone = client.post("/api/actions/apply", json={"plan_id": "x"}, headers=WRITE)
    assert gone.status_code == 404
    no_header = client.post("/api/actions/apply", json={"plan_id": "x"})
    assert no_header.status_code == 403


def test_issues_api(client: TestClient, ids: dict[str, int]) -> None:
    run_job(client, "find_issues")
    summary = {s["kind"]: s for s in client.get("/api/issues/summary").json()}
    assert summary["missing_tags"]["open"] == 1
    assert summary["missing_tags"]["label"] == "Missing tags"
    data = client.get("/api/issues?kind=missing_tags").json()
    assert data["total"] == 1
    item = data["items"][0]
    assert item["track_id"] == ids["other"]
    assert item["details"]["text"] == "No artist tag."
    r = client.put(
        "/api/issues/status", json={"ids": [item["id"]], "status": "ignored"}, headers=WRITE
    )
    assert r.json() == {"changed": 1}
    assert client.get("/api/issues").json()["total"] == 0
    assert client.get("/api/issues?status=ignored").json()["total"] == 1
    assert client.get("/api/issues?kind=nope").status_code == 400


def test_quarantine_folder_endpoints(
    client: TestClient, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = client.get("/api/actions/quarantine").json()
    assert info == {"folder": str(music / "_cratewise_quarantine"), "exists": False}
    opened: list[Any] = []
    monkeypatch.setattr("cratewise.core.desktop.subprocess.Popen", lambda *a, **k: opened.append(a))
    assert client.post("/api/actions/quarantine/open", headers=WRITE).status_code == 404
    (music / "_cratewise_quarantine").mkdir()
    assert client.post("/api/actions/quarantine/open", headers=WRITE).status_code == 200
    assert opened


def test_tidy_folders(client: TestClient, ids: dict[str, int], music: Path) -> None:
    target = music.parent / "Library"
    bad = client.post("/api/actions/tidy/plan", json={"target": str(music.parent)}, headers=WRITE)
    assert bad.status_code == 400
    assert "contains your music folder" in bad.json()["detail"]
    plan = client.post(
        "/api/actions/tidy/plan", json={"target": str(target), "layout": "single"}, headers=WRITE
    ).json()
    assert plan["count"] == 3
    assert not target.exists()  # nothing happens before the yes
    res = client.post("/api/actions/apply", json={"plan_id": plan["plan_id"]}, headers=WRITE).json()
    assert wait_done(client, res["job"]["id"])["result"]["done"] == 3
    assert len(list(target.iterdir())) == 3
    assert str(target) in [r["path"] for r in client.get("/api/roots").json()]
    assert client.get("/api/actions/batches").json()[0]["action"] == "tidy"
    undo = client.post(
        f"/api/actions/batches/{res['batch_id']}/undo", json={}, headers=WRITE
    ).json()
    assert wait_done(client, undo["job"]["id"])["result"]["done"] == 3
    assert (music / "Copies" / "song copy.mp3").exists()


def test_open_folder_command() -> None:
    p = Path("/x/y")
    assert desktop.open_folder_command(p, "win32") == ["explorer", str(p)]
    assert desktop.open_folder_command(p, "darwin") == ["open", str(p)]
    assert desktop.open_folder_command(p, "linux") == ["xdg-open", str(p)]


def test_resolve_is_refused_when_the_copy_to_keep_is_gone(client: TestClient, music: Path) -> None:
    job = client.post("/api/jobs", json={"kind": "find_duplicates"}, headers=WRITE).json()
    wait_done(client, job["id"])
    (music / "A - Song.mp3").unlink()
    resp = client.post("/api/duplicates/plan", json={"kind": "exact"}, headers=WRITE)
    assert resp.status_code == 400
    assert "copy to keep isn't there" in resp.json()["detail"]
    assert (music / "Copies" / "song copy.mp3").is_file()
