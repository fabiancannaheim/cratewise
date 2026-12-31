"""Club check (M20): dropouts, silence, bass lost in mono, and the check of a playlist."""

from __future__ import annotations

import json
import sqlite3
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.club import Club, dropouts, silences
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import club, issues, own_playlists
from cratewise.core.library import add_root
from cratewise.core.usb import library as usb
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file
from tests.test_audio_analyzers import context

SR = 44100


def music(seconds: float) -> np.ndarray:
    rng = np.random.default_rng(1)
    t = np.arange(int(seconds * SR)) / SR
    return (0.4 * np.sin(2 * np.pi * 60 * t) + 0.1 * rng.standard_normal(t.size)).astype("f4")


def test_a_hole_in_loud_music_is_a_dropout() -> None:
    x = music(10)
    assert dropouts(x, SR) == []
    x[4 * SR : 4 * SR + 4410] = 0  # 100 ms
    x[6 * SR : 6 * SR + 441] = 0  # 10 ms: too short to say
    assert dropouts(x, SR) == [[4.0, 100.0]]


def test_quiet_endings_are_no_dropouts() -> None:
    x = music(10)
    x[5 * SR :] *= np.linspace(1, 0, 5 * SR, dtype="f4") ** 6  # fades out ...
    x[9 * SR : 9 * SR + 4410] = 0
    y = music(10)
    y[3 * SR : 5 * SR] *= np.exp(-np.arange(2 * SR) / 6000).astype("f4")  # ... or dies away
    y[int(4.5 * SR) : 5 * SR] = 0  # before the drop
    assert dropouts(x, SR) == dropouts(y, SR) == []


def test_silences() -> None:
    x = music(30)
    assert silences(x, SR) == (0.0, [])
    x[: 6 * SR] = 0
    x[12 * SR : 16 * SR] = 0
    x[25 * SR :] = 0  # how it ends doesn't matter
    assert silences(x, SR) == (6.0, [[12.0, 4.0]])


@pytest.mark.parametrize(
    ("right", "low", "high"),
    [(1.0, 0, 0.3), (-1.0, 20, 300), (0.0, 2.5, 3.5), (None, 0, 0.3)],
    ids=["same", "inverted", "one side", "mono file"],
)
def test_bass_in_mono(tmp_path: Path, right: float | None, low: float, high: float) -> None:
    x = music(8)
    y = x[:, None] if right is None else np.stack([x, x * right], axis=1)
    f = tmp_path / "t.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(y.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    extra = Club().analyze(context(f)).extra
    assert low <= extra["mono_loss_db"] <= high
    assert extra["dropouts"] == 0


@pytest.fixture
def library(isolated_app_home: Path, tmp_path: Path) -> tuple[sqlite3.Connection, list[int]]:
    conn = open_database(AppPaths.default().db_file)
    root = tmp_path / "M"
    root.mkdir()
    add_root(conn, root)

    def add(name: str, club_extra: dict[str, object] | None, **extra: object) -> int:
        tid = insert_track(conn, 1, write_file(root / f"{name}.mp3", b"x"), root=root,
                           artist="A", title=name)  # fmt: skip
        for analyzer, e in (("club", club_extra), ("quality", extra or None)):
            if e is not None:
                conn.execute(
                    "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
                    " VALUES (?, ?, 1, 'ok', ?)",
                    (tid, analyzer, json.dumps(e)),
                )
        return tid

    ids = [
        add("Fine", {"dropouts": 0, "mono_loss_db": 0.2}),
        add("Holes", {"dropouts": 2, "holes": [[65.2, 40], [70.0, 50]], "silences": []}),
        add("Broken", {"dropouts": 0, "mono_loss_db": 12.0}, truncated=True),
        add("New", None),
    ]
    issues.find_issues(conn)
    return conn, ids


def test_check(library: tuple[sqlite3.Connection, list[int]]) -> None:
    conn, (fine, holes, broken, new) = library
    r = club.check(conn, [new, holes, fine, broken, fine])
    assert (r["tracks"], r["ready"], r["unchecked"]) == (4, 1, [new])
    assert [(f["id"], f["level"]) for f in r["found"]] == [(broken, "problem"), (holes, "look")]
    assert [w["kind"] for w in r["found"][0]["reasons"]] == ["truncated", "mono_bass_loss"]
    why = r["found"][1]["reasons"][0]
    assert (why["text"], why["at"]) == ("The sound drops out 2 times: at 1:05, 1:10.", 65.2)
    # Ignored on the Issues page: no longer held against it.
    conn.execute("UPDATE issues SET status = 'ignored' WHERE track_id = ?", (holes,))
    assert club.check(conn, [holes])["ready"] == 1


def test_api(library: tuple[sqlite3.Connection, list[int]]) -> None:
    conn, ids = library
    pid = own_playlists.create(conn, "Friday", ids)
    conn.commit()
    with TestClient(create_app(paths=AppPaths.default()), base_url="http://127.0.0.1:8765") as c:
        head = {"X-Cratewise": "1"}
        r = c.post("/api/playlists/check", headers=head, json={"playlists": [pid]})
        assert r.status_code == 200, r.text
        assert (r.json()["tracks"], len(r.json()["found"])) == (4, 2)
        r = c.post("/api/playlists/check", headers=head, json={"playlists": [999]})
        assert r.status_code == 404


def test_songs_with_faults_can_stay_off_the_stick(
    library: tuple[sqlite3.Connection, list[int]],
) -> None:
    conn, (fine, holes, broken, new) = library
    pid = own_playlists.create(conn, "Friday", [holes, fine, broken, new])
    sel = usb.gather(conn, [pid], False)
    assert (sel.ids, sel.left_out) == ([holes, fine, broken, new], [])
    sel = usb.gather(conn, [pid], False, leave_out="problems")
    assert (sel.ids, len(sel.left_out)) == ([holes, fine, new], 1)
    sel = usb.gather(conn, [pid], False, leave_out="all")
    assert (sel.ids, sel.playlists) == ([fine, new], [("Friday", [0, 1])])
    assert len(sel.left_out) == 2 and sel.missing == 0
    conn.commit()
    with TestClient(create_app(paths=AppPaths.default()), base_url="http://127.0.0.1:8765") as c:
        head = {"X-Cratewise": "1"}
        body = {"playlists": [pid], "leave_out": "all"}
        r = c.post("/api/usb/preview", headers=head, json=body)
        assert (r.json()["tracks"], len(r.json()["left_out"])) == (2, 2)
        r = c.post("/api/usb/preview", headers=head, json={**body, "leave_out": "some"})
        assert r.status_code == 422
