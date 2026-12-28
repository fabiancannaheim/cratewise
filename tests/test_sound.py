"""The optional sound models (M13). No test needs the real models or the internet: the
models are stand-ins, the download comes from a small local server."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers import sound as sound_analyzer
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import genres, sound, sound_map, sound_models
from cratewise.core.explore import song_map
from cratewise.core.library import add_root
from cratewise.core.pipeline import run_analysis
from cratewise.core.scanner import scan
from cratewise.core.tracks import TrackQuery, search_tracks
from cratewise.db import open_database

RATE = sound.RATE


# ---------------------------------------------------------------- what the models get


def tone(hz: float, seconds: float = 2.0, level: float = 0.5) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    return np.asarray(level * np.sin(2 * np.pi * hz * t), dtype=np.float32)


def test_silence_is_zero_and_frames_are_16_ms_apart() -> None:
    m = sound.mel(np.zeros(RATE, np.float32))
    assert m.shape == (RATE // sound.HOP + 1, 96)
    assert not m.any()


@pytest.mark.parametrize("hz", [200, 440, 1000, 3000, 6000])
def test_a_tone_lights_up_the_band_at_its_frequency(hz: float) -> None:
    top = sound._to_mel(np.array([RATE / 2]))[0]
    centres = sound._to_hz(np.linspace(0, top, 98))[1:-1]
    loudest = int(sound.mel(tone(hz)).mean(axis=0).argmax())
    assert abs(loudest - int(np.abs(centres - hz).argmin())) <= 1


def test_mel_scale_is_slaneys() -> None:
    # 1000 Hz is 15 mel, 6400 Hz is 42; and back again.
    assert sound._to_mel(np.array([0.0, 1000.0, 6400.0])) == pytest.approx([0, 15, 42])
    assert sound._to_hz(np.array([0.0, 15.0, 42.0])) == pytest.approx([0, 1000, 6400])


def test_patches_drop_the_rest() -> None:
    m = np.arange(300 * 96, dtype=np.float32).reshape(300, 96)
    p = sound.patches(m, 128, 128)
    assert p.shape == (2, 128, 96)
    assert np.array_equal(p[1], m[128:256])
    assert len(sound.patches(m[:100], 128, 128)) == 0


# ------------------------------------------------------------------------- download


class Site:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.agents: set[str] = set()


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    state = Site()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            state.asked.append(self.path)
            state.agents.add(self.headers["User-Agent"])
            body = state.files.get(self.path.lstrip("/"))
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args: Any) -> None: ...

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    good = {"a/one.onnx": b"one" * 50_000, "b/two.json": b'{"classes": []}'}
    state.files = dict(good)
    files = tuple(
        sound_models.ModelFile(p, len(d), hashlib.sha256(d).hexdigest()) for p, d in good.items()
    )
    monkeypatch.setattr(sound_models, "FILES", files)
    monkeypatch.setattr(sound_models, "BASE_URL", f"http://127.0.0.1:{server.server_port}/")
    yield state
    server.shutdown()
    server.server_close()


def test_download_then_only_what_is_missing(site: Site, tmp_path: Path) -> None:
    seen: list[tuple[int, int]] = []
    assert not sound_models.installed(tmp_path)
    res = sound_models.download(tmp_path, lambda a, b: seen.append((a, b)))
    assert res["downloaded"] == 2
    assert sound_models.installed(tmp_path)
    assert seen[-1][0] == seen[-1][1] == res["bytes"]
    assert all("@" not in a for a in site.agents)  # nothing personal in the request

    (sound_models.folder(tmp_path) / "two.json").unlink()
    site.asked.clear()
    assert sound_models.download(tmp_path, lambda a, b: None)["downloaded"] == 1
    assert site.asked == ["/b/two.json"]


@pytest.mark.parametrize("bad", [b"one" * 49_999 + b"two", b"short", b"one" * 90_000])
def test_a_changed_file_is_never_kept(site: Site, tmp_path: Path, bad: bytes) -> None:
    site.files["a/one.onnx"] = bad
    with pytest.raises(sound_models.ModelError, match="isn't the file"):
        sound_models.download(tmp_path, lambda a, b: None)
    assert list(sound_models.folder(tmp_path).iterdir()) == []


def test_missing_on_the_site_is_a_clear_error(site: Site, tmp_path: Path) -> None:
    del site.files["a/one.onnx"]
    with pytest.raises(sound_models.ModelError, match="error 404"):
        sound_models.download(tmp_path, lambda a, b: None)


def test_cancelling_leaves_no_half_file(site: Site, tmp_path: Path) -> None:
    def stop(done: int, total: int) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        sound_models.download(tmp_path, stop)
    assert list(sound_models.folder(tmp_path).iterdir()) == []


def test_remove_deletes_only_the_models(site: Site, tmp_path: Path) -> None:
    sound_models.download(tmp_path, lambda a, b: None)
    mine = sound_models.folder(tmp_path) / "mine.txt"
    mine.write_text("x", encoding="utf-8")
    sound_models.remove(tmp_path)
    assert [p.name for p in sound_models.folder(tmp_path).iterdir()] == ["mine.txt"]


def test_licence_must_be_accepted(site: Site, tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    with TestClient(
        create_app(paths=paths), base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}
    ) as client:
        assert client.get("/api/sound-models").json()["installed"] is False
        for params in ({}, {"accept_licence": False}):
            r = client.post("/api/jobs", json={"kind": "sound_models", "params": params})
            assert r.status_code == 422
        assert site.asked == []
        r = client.post(
            "/api/jobs", json={"kind": "sound_models", "params": {"accept_licence": True}}
        )
        assert r.status_code == 202
        for _ in range(200):
            job = client.get(f"/api/jobs/{r.json()['id']}").json()
            if job["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        assert job["status"] == "completed", job
        status = client.get("/api/sound-models").json()
        assert status["installed"] and status["licence"]["url"].startswith("https://")
        conn = sqlite3.connect(paths.db_file)
        assert conn.execute(
            "SELECT value FROM settings WHERE key = ?", (sound_models.ACCEPTED_KEY,)
        ).fetchone()
        conn.close()
        assert client.delete("/api/sound-models").json()["installed"] is False


# ------------------------------------------------------------ analyzer, map, suggestions


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return open_database(tmp_path / "app" / "db.sqlite3")


def heard(group: int, rng: np.random.Generator, style: str | None = None) -> sound.Sound:
    v = np.zeros(1280, np.float32)
    v[group * 10 : group * 10 + 10] = 1
    v += rng.normal(0, 0.05, 1280).astype(np.float32)
    v /= np.linalg.norm(v)
    return sound.Sound(
        values={c: 0.5 for c in sound.COLUMNS} | {"arousal": 4.0 + group},
        embedding=v,
        styles=np.zeros(400, np.float32),
        themes=np.zeros(56, np.float32),
    )


def fill(conn: sqlite3.Connection, groups: list[int], first: int = 1) -> None:
    rng = np.random.default_rng(1)
    if conn.execute("SELECT 1 FROM library_roots").fetchone() is None:
        conn.execute(
            "INSERT INTO library_roots (id, path, path_key, added_at) VALUES (1, 'M', 'm', '')"
        )
    for i, g in enumerate(groups, first):
        conn.execute(
            "INSERT INTO tracks (id, root_id, path, path_key, rel_path, filename, ext, status,"
            " artist, title, bpm, energy, arousal, first_seen_at, last_seen_at)"
            " VALUES (?, 1, ?, ?, ?, ?, 'mp3', 'present', ?, ?, 124, 0.5, ?, '', '')",
            (
                i,
                f"M/{i}.mp3",
                f"m/{i}.mp3",
                f"{i}.mp3",
                f"{i}.mp3",
                f"Artist {g}",
                f"Song {i}",
                4.0 + g,
            ),
        )
        conn.execute(
            "INSERT INTO track_blobs VALUES (?, 'sound', ?)",
            (i, sound_analyzer.pack(heard(g, rng))),
        )
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status, ran_at, extra)"
            " VALUES (?, 'sound', 1, 'ok', ?, '{\"styles\": [[\"Tech House\", 0.6]]}')",
            (i, str(i)),
        )


def test_blob_round_trip() -> None:
    h = heard(1, np.random.default_rng(0))
    back = sound_analyzer.unpack(sound_analyzer.pack(h))
    assert back is not None
    assert np.allclose(back.embedding, h.embedding, atol=1e-3)
    assert sound_analyzer.unpack(b"CWS1short") is None
    assert sound_analyzer.unpack(b"") is None


def test_similar_finds_the_same_kind_and_each_song_once(conn: sqlite3.Connection) -> None:
    fill(conn, [0] * 6 + [1] * 6)
    conn.execute("UPDATE tracks SET artist = 'A', title = 'Same' WHERE id IN (2, 3)")
    found = [i for i, _ in sound_map.similar(conn, 1, 4)]
    assert set(found) <= {2, 3, 4, 5, 6} and len(found) == 4
    assert len({2, 3} & set(found)) == 1
    assert sound_map.similar(conn, 999) == []
    rows, total = search_tracks(conn, TrackQuery(like=found, sort="like"))
    assert [r["id"] for r in rows] == found and total == 4
    assert search_tracks(conn, TrackQuery(like=[]))[1] == 0  # nothing alike is not "all"


def test_a_track_that_left_is_not_suggested(conn: sqlite3.Connection) -> None:
    fill(conn, [0] * 5)
    assert len(sound_map.similar(conn, 1)) == 4
    conn.execute("UPDATE tracks SET status = 'quarantined' WHERE id = 2")
    assert 2 not in dict(sound_map.similar(conn, 1))


def test_map_keeps_kinds_together_and_stays_put(conn: sqlite3.Connection) -> None:
    fill(conn, [i % 4 for i in range(200)])
    assert sound_map.update(conn) == 200

    def places() -> dict[int, np.ndarray]:
        return {
            r[0]: np.array(r[1:])
            for r in conn.execute("SELECT id, sound_x, sound_y FROM tracks WHERE sound_x NOT NULL")
        }

    before = places()
    pos = np.stack(list(before.values()))
    assert pos.min() >= 0 and pos.max() <= 1
    group = np.array([(i - 1) % 4 for i in before])
    d = np.linalg.norm(pos[:, None] - pos[None], axis=2)
    np.fill_diagonal(d, np.inf)
    assert (group[d.argmin(axis=1)] == group).mean() > 0.95
    assert sound_map.update(conn) == 0

    fill(conn, [2, 2, 2], first=201)
    assert sound_map.update(conn) == 3
    after = places()
    assert all(np.array_equal(after[i], p) for i, p in before.items())
    centre = np.median([p for i, p in before.items() if (i - 1) % 4 == 2], axis=0)
    others = [np.median([p for i, p in before.items() if (i - 1) % 4 == g], axis=0) for g in (0, 1)]
    assert all(np.linalg.norm(after[201] - centre) < np.linalg.norm(after[201] - o) for o in others)


def test_layout_is_repeatable_and_survives_tiny_or_equal_libraries() -> None:
    v = np.random.default_rng(3).normal(size=(40, 1280)).astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    assert np.array_equal(sound_map.layout(v), sound_map.layout(v))
    for n in (0, 1, 2, 3):
        assert np.isfinite(sound_map.layout(v[:n])).all()
    assert np.isfinite(sound_map.layout(np.repeat(v[:1], 30, axis=0))).all()


def test_map_area_filters_the_list_but_not_the_map(conn: sqlite3.Connection) -> None:
    fill(conn, [0] * 4)
    conn.executemany(
        "UPDATE tracks SET sound_x = ?, sound_y = 0.5 WHERE id = ?",
        [(0.1, 1), (0.2, 2), (0.8, 3), (None, 4)],
    )
    q = TrackQuery(sound_box=(0, 0, 0.5, 1))
    assert {r["id"] for r in search_tracks(conn, q)[0]} == {1, 2}
    drawn = song_map(conn, q, "sound_x", "sound_y")["dots"]
    assert [d["at"][0] for d in drawn] == [0.1, 0.2, 0.8]  # the fourth has no place


def test_styles_become_questions_never_answers(conn: sqlite3.Connection) -> None:
    genres.ensure_seeded(conn)
    fill(conn, [0, 0, 0])
    house = conn.execute("SELECT id FROM genres WHERE name = 'House'").fetchone()[0]
    tech = conn.execute("SELECT id FROM genres WHERE name = 'Tech House'").fetchone()[0]
    conn.execute("UPDATE tracks SET genre_tag = 'House' WHERE id = 2")
    conn.execute("UPDATE tracks SET genre_tag = 'Ambient' WHERE id = 3")
    genres.recompute(conn)

    def asked(tid: int) -> list[tuple[int, str]]:
        return [
            (r[0], r[1])
            for r in conn.execute(
                "SELECT genre_id, status FROM track_genres WHERE track_id = ? AND source = 'model'",
                (tid,),
            )
        ]

    assert asked(1) == [(tech, "review")]  # no genre yet
    assert asked(2) == [(tech, "review")]  # finer than House
    assert asked(3) == []  # another direction: the user's tag wins
    conn.execute("UPDATE tracks SET sound_x = 0.5, sound_y = 0.5")
    drawn = song_map(conn, TrackQuery(q="Song 3"))
    assert drawn["kinds"] == ["Ambient", "Tech House"]  # fixed, whatever is filtered
    assert [d["sounds_like"] for d in song_map(conn, TrackQuery())["dots"]] == [
        "Tech House", "Tech House", None,
    ]  # fmt: skip
    assert conn.execute("SELECT genre_names FROM tracks WHERE id = 1").fetchone()[0] is None
    assert conn.execute("SELECT genre_names FROM tracks WHERE id = 2").fetchone()[0] == "House"
    genres.set_track_genre(conn, [1], house, "rejected")
    genres.recompute(conn)
    assert asked(1) == []  # "not House" also answers Tech House


def test_analyzer_runs_in_the_pipeline(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fixtures_dir: Path
) -> None:
    models = tmp_path / "models"
    models.mkdir()
    (models / "discogs-effnet-bsdynamic-1.json").write_text(
        '{"classes": [' + ",".join(f'"Electronic---Style {i}"' for i in range(400)) + "]}",
        encoding="utf-8",
    )
    (models / "mtg_jamendo_moodtheme-discogs-effnet-1.json").write_text(
        '{"classes": [' + ",".join(f'"theme {i}"' for i in range(56)) + "]}", encoding="utf-8"
    )

    class Fake:
        def __init__(self, *sizes: int) -> None:
            self.sizes = sizes

        def get_inputs(self) -> list[Any]:
            return [type("I", (), {"name": "x"})]

        def run(self, _: Any, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
            n = len(next(iter(feed.values())))
            return [np.tile(np.linspace(0, 1, s, dtype=np.float32), (n, 1)) for s in self.sizes]

    fake = object.__new__(sound.Models)
    fake.effnet, fake.musicnn, fake.deam = Fake(400, 1280), Fake(50, 200), Fake(2)
    fake.moodtheme = Fake(56)
    fake.heads = [(h, Fake(2)) for h in sound.HEADS]
    monkeypatch.setattr(sound, "load_models", lambda folder: fake)

    add_root(conn, fixtures_dir)
    scan(conn)
    ids = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present' LIMIT 3")]
    run_analysis(
        conn, [sound_analyzer.SoundAnalyzer()], track_ids=ids, workers=1,
        options={sound_analyzer.OPTION: str(models)},
    )  # fmt: skip
    rows = conn.execute(
        "SELECT t.voice, t.mood_happy, t.valence, t.arousal, r.status, r.error, b.data"
        " FROM analysis_runs r JOIN tracks t ON t.id = r.track_id LEFT JOIN track_blobs b"
        " ON b.track_id = t.id AND b.name = 'sound' WHERE r.analyzer = 'sound'"
    ).fetchall()
    assert len(rows) == len(ids)
    ok = [r for r in rows if r["status"] == "ok"]
    assert ok, [r["error"] for r in rows]
    for r in ok:
        # The "yes" class of each head, and DEAM's order: valence first, then arousal.
        assert (r["voice"], r["mood_happy"], r["valence"], r["arousal"]) == (1, 0, 0, 1)
        assert sound_analyzer.unpack(r["data"]) is not None
    detail = sound_map.track_sound(conn, conn.execute(
        "SELECT track_id FROM analysis_runs WHERE analyzer = 'sound' AND status = 'ok'"
    ).fetchone()[0])  # fmt: skip
    assert detail is not None and detail["styles"][0] == ["Style 399", 1.0]


def test_a_track_heard_again_gets_a_new_place(conn: sqlite3.Connection) -> None:
    fill(conn, [i % 2 for i in range(60)])
    sound_map.update(conn)
    assert {"sound_x", "sound_y"} <= set(sound_analyzer.SoundAnalyzer.columns)  # reset by a re-run
    other = [i for i, _ in sound_map.similar(conn, 2, 5)]
    # The file of track 1 was replaced: same second, same number of tracks.
    blob = sound_analyzer.pack(heard(1, np.random.default_rng(9)))
    conn.execute("UPDATE track_blobs SET data = ? WHERE track_id = 1", (blob,))
    conn.execute("UPDATE tracks SET sound_x = NULL, sound_y = NULL WHERE id = 1")
    assert sound_map.update(conn) == 1
    assert {i % 2 for i, _ in sound_map.similar(conn, 1, 5)} == {0} == {i % 2 for i in other}


def test_a_swapped_model_file_is_noticed(site: Site, tmp_path: Path) -> None:
    sound_models.download(tmp_path, lambda a, b: None)
    assert sound_models.intact(tmp_path)
    path = sound_models.folder(tmp_path) / "one.onnx"
    path.write_bytes(b"x" * path.stat().st_size)
    assert sound_models.installed(tmp_path)
    assert not sound_models.intact(tmp_path)
