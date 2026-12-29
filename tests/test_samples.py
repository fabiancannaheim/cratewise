"""Samples (D-099): kinds by name and by sound, duplicates, and that files are only read."""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import samples
from cratewise.core.binaries import find_tool
from cratewise.core.keys import PITCHES
from cratewise.db import open_database
from tests.test_cues import write

RATE = 22050


def sound(kind: str, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(int(0.4 * RATE)) / RATE
    if kind == "kick":
        hz = 45 + seed / 2
        x = np.sin(2 * np.pi * (hz * t + 3 * (1 - np.exp(-t * 35)))) * np.exp(-t * 11)
    elif kind == "hat":
        x = np.diff(rng.normal(0, 1, len(t) + 1)) * np.exp(-t * (60 + seed))
    else:
        x = sum(np.sin(2 * np.pi * (300 + 9 * seed) * h * t) / h for h in (1, 2, 3)) * np.exp(-t)
    return np.asarray(x / np.abs(x).max() * 0.8, dtype=np.float32)


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    home = tmp_path / "home"
    return AppPaths(home / "config", home / "data", home / "logs")


@pytest.fixture
def packs(tmp_path: Path) -> Path:
    """Six packs with named sounds, one that says nothing, and one sound twice."""
    root = tmp_path / "Sämples"
    for p in range(6):
        for kind, word in (("kick", "Kick"), ("hat", "Closed Hat"), ("melodic", "Pluck")):
            for i in range(4):
                folder = root / f"Pack {p}"
                folder.mkdir(parents=True, exist_ok=True)
                write(folder / f"{word} {p}{i}.wav", sound(kind, p * 4 + i))
    other = root / "Unnamed"
    other.mkdir()
    for kind in ("kick", "hat", "melodic"):
        write(other / f"ZZ {kind[0]}x.wav", sound(kind, 30))
    write(other / "Kick again.wav", sound("kick", 0))
    (other / "broken.wav").write_bytes(b"no sound at all")
    (other / "notes.txt").write_text("x", encoding="utf-8")
    return root


@pytest.fixture
def conn(paths: AppPaths) -> sqlite3.Connection:
    return open_database(paths.db_file)


@pytest.mark.parametrize(
    ("name", "folders", "kind"),
    [
        ("SC_LP_conga_high_slap_red", ["one_shots"], "hand drum"),
        ("T_EAH2_kick_oneshot_single", [], "kick"),
        ("KickDrum01", [], "kick"),
        ("MADLIB_snare_rimshot_kali", [], "snare"),
        ("RKU_COD_Percussion_One_Shot_Rainstick_Hard", [], "shaker"),
        ("SFFY_female_vocal_chord", [], "vocal"),
        ("7_SKIES_99_A_", ["Hihat", "Kicks"], "hat"),
        ("Dark Garage 130 bpm", ["Full", "Drums", "Loops"], "drums"),
        ("what_is_this", ["packs"], None),
        ("that", [], None),
    ],
)
def test_the_name_says_what_it_is(name: str, folders: list[str], kind: str | None) -> None:
    assert samples.kind_by_name(name, folders) == kind


@pytest.mark.parametrize(
    ("name", "seconds", "folders", "bpm", "note"),
    [
        ("Loop_124_Bbmin", 7.7, "loops", 124, "A# minor"),
        ("Top 126bpm", 3.8, "", 126, None),
        ("GIO_duduk_note_shur_F", 2, "one_shots", None, "F"),
        ("Snare 120", 0.3, "", None, None),
        ("GrandPiano A3 p", 2, "", None, "A"),
        ("Smooth Synth - F#3 - 2", 2, "", None, "F#"),
        ("Banjo Arpeggio E Minor 100 bpm", 5, "", 100, "E minor"),
        ("A big Bass", 1, "", None, None),
    ],
)
def test_tempo_and_note_from_the_name(
    name: str, seconds: float, folders: str, bpm: float | None, note: str | None
) -> None:
    found = samples.facts_by_name(name, seconds, folders)
    assert (found["bpm"], found["note"]) == (bpm, note)


def test_reading_naming_and_finding(conn: sqlite3.Connection, packs: Path) -> None:
    before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in packs.rglob("*")}
    samples.add_folder(conn, str(packs))
    assert samples.read(conn) == {"read": 77, "failed": 1}
    assert {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in packs.rglob("*")} == before
    items = {i["name"]: i for i in samples.everything(conn)}
    assert len(items) == 76 and "broken" not in items
    assert (items["Kick 00"]["kind"], items["Kick 00"]["kind_from"]) == ("kick", "name")
    assert items["Kick 00"]["kick_hz"] == pytest.approx(45, rel=0.03)
    # The names say nothing: the sound does.
    for kind in ("kick", "hat", "melodic"):
        assert (items[f"ZZ {kind[0]}x"]["kind"], items[f"ZZ {kind[0]}x"]["kind_from"]) == (
            kind,
            "sound",
        )
    assert items["Kick again"]["twin"] == items["Kick 00"]["twin"] is not None
    assert items["Kick 01"]["twin"] is None
    assert all(0 <= i["x"] <= 1 and 0 <= i["y"] <= 1 for i in items.values())
    kinds = {i["id"]: i["kind"] for i in items.values()}
    near = samples.alike(conn, items["Kick 00"]["id"], 8)
    assert items["Kick again"]["id"] not in near and {kinds[i] for i in near} == {"kick"}

    # The user's word stays, also when the file is read again; gone files are forgotten.
    samples.set_kind(conn, [items["ZZ kx"]["id"]], "bass")
    write(packs / "Unnamed" / "ZZ kx.wav", sound("hat", 3))
    (packs / "Pack 0" / "Pluck 00.wav").unlink()
    assert samples.read(conn) == {"read": 1, "failed": 0}
    items = {i["name"]: i for i in samples.everything(conn)}
    assert (items["ZZ kx"]["kind"], items["ZZ kx"]["kind_from"]) == ("bass", "user")
    assert "Pluck 00" not in items
    samples.set_kind(conn, [items["ZZ kx"]["id"]], None)
    assert conn.execute("SELECT kind FROM samples WHERE name = 'ZZ kx'").fetchone()[0] is None
    assert samples.read(conn) == {"read": 0, "failed": 0}


@pytest.mark.parametrize("codec", ["pcm_s16le", "pcm_s24le", "pcm_s16be", "pcm_s24be"])
@pytest.mark.parametrize("channels", [1, 2])
def test_reading_without_ffmpeg_gives_the_same(tmp_path: Path, codec: str, channels: int) -> None:
    write(tmp_path / "a.wav", sound("melodic", 1))
    target = tmp_path / f"b.{'wav' if codec.endswith('le') else 'aiff'}"
    ffmpeg = find_tool("ffmpeg")
    left = "pan=stereo|c0=c0|c1=0.3*c0" if channels == 2 else "anull"
    args = ["-i", str(tmp_path / "a.wav"), "-af", left, "-ar", "44100", "-c:a", codec, str(target)]
    subprocess.run([str(ffmpeg), "-v", "error", *args], check=True)
    plain = samples._plain(target)
    assert plain is not None
    np.testing.assert_allclose(plain, samples._decoded(target), atol=2e-4)


def test_folders(conn: sqlite3.Connection, packs: Path, tmp_path: Path) -> None:
    first = samples.add_folder(conn, str(packs))
    for wrong in (packs, packs / "Pack 1", tmp_path, tmp_path / "nowhere", Path("relative")):
        with pytest.raises(samples.SampleError):
            samples.add_folder(conn, str(wrong))
    samples.remove_folder(conn, first)
    assert samples.folders(conn) == [] and len(list(packs.rglob("*.wav"))) == 77


def test_nothing_to_learn_from(conn: sqlite3.Connection, tmp_path: Path) -> None:
    write(tmp_path / "one.wav", sound("hat", 1))
    samples.add_folder(conn, str(tmp_path))
    samples.read(conn)
    assert samples.everything(conn)[0]["kind"] is None


def test_well_known_places(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CRATEWISE_SAMPLES", raising=False)
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    splice = tmp_path / "Documents" / "Splice" / "Samples"
    live = tmp_path / "ProgramData" / "Ableton"
    for version in ("Live 11 Suite", "Live 12 Suite"):
        (live / version / "Resources" / "Core Library" / "Samples").mkdir(parents=True)
    splice.mkdir(parents=True)
    found = [p for p in samples.suggestions(tmp_path) if p.is_relative_to(tmp_path)]
    assert found == [splice, live / "Live 12 Suite" / "Resources" / "Core Library" / "Samples"]


def test_over_the_api(
    paths: AppPaths, packs: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CRATEWISE_SAMPLES", str(tmp_path / "none"))
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as web:
        web.headers["X-Cratewise"] = "1"
        assert web.post("/api/samples/folders", json={"path": str(packs)}).status_code == 200
        assert web.post("/api/samples/folders", json={"path": str(packs)}).status_code == 400
        conn = open_database(paths.db_file)
        samples.read(conn)
        conn.close()
        got = web.get("/api/samples").json()
        assert len(got["items"]) == 76 and "kick" in got["kinds"]
        assert "path" not in got["items"][0]
        first = got["items"][0]["id"]
        assert Path(web.get(f"/api/samples/{first}/file").json()["path"]).is_relative_to(packs)
        audio = web.get(f"/api/samples/{first}/audio")
        assert audio.headers["content-type"] == "audio/wav" and audio.content[:4] == b"RIFF"
        assert len(web.get(f"/api/samples/{first}/alike?limit=5").json()) == 5
        assert (
            web.post("/api/samples/kind", json={"ids": [first], "kind": "nonsense"}).status_code
            == 400
        )
        assert web.post("/api/samples/kind", json={"ids": [first], "kind": "fx"}).status_code == 200
        for what in ("audio", "file", "alike"):
            assert web.get(f"/api/samples/99999/{what}").status_code == 404
        # A song made with one of the kicks leads to it.
        song = tmp_path / "My track.wav"
        x = np.zeros(int(48 * RATE), dtype=np.float32)
        hit, tick = sound("kick", 9), sound("hat", 5) * 0.2
        for beat in range(94):
            a = int(beat * 0.5 * RATE)
            x[a : a + len(hit)] += hit
            x[a + RATE // 4 : a + RATE // 4 + len(tick)] += tick
        write(song, x * 0.7)
        like = web.post("/api/samples/kicks", json={"path": str(song)}).json()
        names = {i["id"]: i["name"] for i in web.get("/api/samples").json()["items"]}
        assert like["clear"] and names[like["items"][0]["id"]] == "Kick 21"
        assert like["items"][0]["match"] > 0.9
        write(song, (0.1 * np.sin(np.arange(20 * RATE) / 9)).astype(np.float32))
        none = web.post("/api/samples/kicks", json={"path": str(song)}).json()
        assert none == {"clear": False, "items": []}
        assert web.post("/api/samples/fits", json={"path": str(song)}).json()["items"] is not None
        known = web.get("/api/samples/folders").json()
        folder = known["folders"][0]
        assert known["suggested"] == []
        assert (folder["samples"], folder["failed"]) == (77, 1)
        assert web.delete(f"/api/samples/folders/{folder['id']}").status_code == 200
        assert web.get("/api/samples").json()["items"] == []


def tonal(hz: float, overtones: tuple[float, ...], seed: int = 0) -> np.ndarray:
    t = np.arange(int(0.9 * RATE)) / RATE
    x = sum(a * np.sin(2 * np.pi * hz * (k + 1) * t + k) for k, a in enumerate(overtones))
    x = x + np.random.default_rng(seed).normal(0, 0.02, len(t))
    return np.asarray(x * np.exp(-t * 2) * 0.3, dtype=np.float32)


@pytest.mark.parametrize("overtones", [(1.0,), (1, 0.6, 0.4, 0.3, 0.2), (0.4, 1, 0.7, 0.5)])
def test_the_note_of_a_sound(overtones: tuple[float, ...]) -> None:
    for n in range(36, 72, 5):
        x = tonal(440 * 2 ** ((n - 69) / 12), overtones, n)
        assert samples.tone(x, RATE) == PITCHES[n % 12]


def test_no_clear_note() -> None:
    noise = np.random.default_rng(3).normal(0, 0.2, RATE).astype(np.float32)
    both = np.concatenate([tonal(220, (1, 0.5)), tonal(311, (1, 0.5))])
    for x in (noise, both, tonal(220, (1,))[:500]):
        assert samples.tone(x, RATE) is None


def test_what_fits_a_song(conn: sqlite3.Connection, tmp_path: Path) -> None:
    """124 BPM in A minor."""
    folder = tmp_path / "Pack"
    folder.mkdir()
    long = np.tile(sound("hat", 3), 8)
    for name in ("Hat Loop 125 bpm", "Hat Loop 62 bpm", "Hat Loop 140 bpm"):
        write(folder / f"{name}.wav", long)
    write(folder / "Synth Loop 124 bpm Emin.wav", long)
    write(folder / "Synth Loop 124 bpm Ebmin.wav", long)
    for name in ("Pluck A", "Pluck E", "Pluck C", "Pluck G#", "Closed Hat 1"):
        write(folder / f"{name}.wav", sound("hat", 5))
    write(folder / "Bass unnamed.wav", tonal(110, (1, 0.5, 0.3)))
    samples.add_folder(conn, str(folder))
    samples.read(conn)
    names = {i["id"]: i["name"] for i in samples.everything(conn)}
    found = [
        (names[i["id"]], i["why"]) for i in samples.fitting(conn, samples.SongFacts(124, "8A"))
    ]
    assert found == [
        ("Bass unnamed", "root"),
        ("Hat Loop 62 bpm", "62 BPM"),
        ("Pluck A", "root"),
        ("Hat Loop 125 bpm", "125 BPM"),
        ("Pluck E", "fifth"),
        ("Synth Loop 124 bpm Emin", "related key, 124 BPM"),
        ("Pluck C", "in the key"),
    ]
    only_tempo = samples.fitting(conn, samples.SongFacts(124, None))
    assert {names[i["id"]] for i in only_tempo} == {
        "Hat Loop 62 bpm", "Hat Loop 125 bpm", "Synth Loop 124 bpm Emin",
        "Synth Loop 124 bpm Ebmin",
    }  # fmt: skip
