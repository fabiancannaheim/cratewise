"""USB export from playlists (M18): sticks found and refused, Rekordbox grids matched by
name and waveform, playable copies used, the job and the preview."""

from __future__ import annotations

import plistlib
import sys
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import labels
from cratewise.core.library import add_root
from cratewise.core.usb import anlz, grid, pdb, rekordbox, sticks, tags
from cratewise.db import open_database, utc_now
from tests.cleanup_helpers import insert_track

R = 22050


def _song(seed: int, seconds: int = 40) -> np.ndarray:
    rng = np.random.default_rng(seed)
    loud = np.repeat(rng.uniform(0.05, 0.9, 40), seconds * R // 40)
    return (rng.standard_normal(len(loud)) * loud * 0.3).astype(np.float32)


def _rekordbox_file(folder: Path, name: str, samples: np.ndarray, first: float) -> None:
    beats = [anlz.Beat(first + i * 0.5, 120.0, i % 4 + 1) for i in range(70)]
    made = anlz.build(f"/x/{name}", samples, R, beats, len(samples))
    folder.mkdir(parents=True)
    (folder / "ANLZ0000.DAT").write_bytes(made.dat)


def test_rekordbox_grid_needs_the_same_name_and_the_same_music(tmp_path: Path) -> None:
    one, two = _song(1), _song(2)
    _rekordbox_file(tmp_path / "P001" / "A", "Señor.mp3", one, 0.25)
    _rekordbox_file(tmp_path / "P002" / "B", "Señor.mp3", two, 0.75)  # another song
    (tmp_path / "P003").mkdir()
    (tmp_path / "P003" / "ANLZ0000.DAT").write_bytes(b"PMAI broken")
    lib = rekordbox.read_library(tmp_path)
    assert lib.knows("SEN\u0303OR.MP3") and not lib.knows("other.mp3")
    assert lib.beats("señor.mp3", one, R)[0].time_s == 0.25
    assert lib.beats("señor.mp3", two, R)[0].time_s == 0.75
    assert lib.beats("señor.mp3", _song(3), R) == []  # same name, other music
    assert lib.beats("señor.mp3", one[: 20 * R], R) == []  # beats after its end
    assert lib.beats("other.mp3", one, R) == []


def test_custom_home_never_reads_the_real_rekordbox(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRATEWISE_HOME", "somewhere")
    assert rekordbox.default_folder() is None
    assert rekordbox.read_library(None).files == {}


def _mp3_head(encoder: bytes, id3: int = 0) -> bytes:
    tag = b"Info" + (15).to_bytes(4, "big") + bytes(4 + 4 + 100 + 4)
    delay = bytes([576 >> 4, (576 & 15) << 4, 0])
    lame = encoder.ljust(9, b"\0") + bytes(12) + delay
    frame = b"\xff\xfb\xe0\x00" + bytes(32) + tag + lame
    head = b""
    if id3:
        head = b"ID3\x04\0\0" + bytes([0, 0, id3 >> 7, id3 & 127]) + bytes(id3)
    return head + frame + bytes(3000)


def test_mp3_offset(tmp_path: Path) -> None:
    def offset(name: str, data: bytes) -> float:
        (tmp_path / name).write_bytes(data)
        return grid.mp3_offset_s(tmp_path / name)

    assert offset("a.mp3", _mp3_head(b"Lavc58.35")) == pytest.approx(1105 / 44100)
    assert offset("b.mp3", _mp3_head(b"LAME3.97", id3=500)) == pytest.approx(2257 / 44100)
    assert offset("c.mp3", b"\xff\xfb\xe0\x00" + bytes(3000)) == 0  # no encoder information
    assert offset("d.mp3", b"") == 0
    assert offset("e.wav", _mp3_head(b"LAME3.97")) == 0


def test_shifted_grid_keeps_its_ones() -> None:
    g = grid.Grid(120.0, 0.45, 3, 1.0)
    late = grid.shifted(g, 0.1)
    assert (late.first_beat_s, late.first_number) == (0.05, 2)
    ones = {round(b.time_s, 3) for b in late.beats(20) if b.beat_in_bar == 1}
    assert {round(b.time_s + 0.1, 3) for b in g.beats(19) if b.beat_in_bar == 1} <= ones


def test_sticks_are_described(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = ("plain", "theirs", "ours", "music")
    for n in names:
        (tmp_path / n).mkdir()
    (tmp_path / "theirs" / "PIONEER" / "rekordbox").mkdir(parents=True)
    (tmp_path / "ours" / "PIONEER").mkdir()
    (tmp_path / "ours" / "PIONEER" / sticks.MARKER).write_text(
        '{"playlists": ["Sunset"]}', encoding="utf-8"
    )
    library = tmp_path / "music" / "House"
    library.mkdir()
    volumes = [(tmp_path / n, n, "FAT32", n) for n in names]
    volumes.append((tmp_path / "plain", "big", "exFAT", "x"))
    system = {"win32": "_windows", "darwin": "_mac"}.get(sys.platform, "_linux")
    monkeypatch.setattr(sticks, system, lambda: volumes)
    monkeypatch.delenv(sticks.STICKS_ENV, raising=False)
    found = sticks.list_sticks([library])
    assert [s.made_by for s in found] == [None, "rekordbox", "cratewise", None, None]
    assert found[0].problem is None and found[2].problem is None
    assert found[2].playlists == ["Sunset"]
    assert "Rekordbox already exported" in str(found[1].problem)
    assert "music library" in str(found[3].problem)
    assert "exFAT" in str(found[4].problem)


def test_reading_the_system_lists() -> None:
    stick = {"VolumeName": "DJ", "FilesystemType": "msdos", "Internal": False}
    assert sticks.parse_diskutil(plistlib.dumps(stick)) == ("DJ", "FAT32", "")
    assert sticks.parse_diskutil(plistlib.dumps({**stick, "Internal": True})) is None
    assert sticks.parse_diskutil(b"") is None
    text = (
        "/dev/sda1 / ext4 rw 0 0\nproc /proc proc rw 0 0\n"
        "/dev/sdb1 /media/me/M\\303\\274sic\\040USB vfat rw 0 0\n"
    )
    assert sticks.parse_mounts(text) == [("/dev/sdb1", Path("/media/me/Müsic USB"), "FAT32")]


def test_listing_real_drives_works() -> None:
    assert isinstance(sticks.list_sticks([]), list)  # reads only; whatever is plugged in


# ---------------------------------------------------------------------- through the app

WRITE = {"X-Cratewise": "1"}


def _wav(path: Path, samples: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(R)
        w.writeframes((np.clip(samples, -1, 1) * 32000).astype("<i2").tobytes())
    return path


def _wait(client: TestClient, job_id: int) -> dict[str, object]:
    for _ in range(300):
        job: dict[str, object] = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in ("queued", "running", "paused"):
            return job
        time.sleep(0.1)
    raise AssertionError("the job didn't finish")


def test_pretend_sticks_hide_the_real_ones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def real() -> list[tuple[Path, str, str, str]]:
        raise AssertionError("looked at real drives")

    for name in ("_windows", "_mac", "_linux"):
        monkeypatch.setattr(sticks, name, real)
    monkeypatch.setenv(sticks.STICKS_ENV, str(tmp_path))
    assert [s.path for s in sticks.list_sticks()] == [str(tmp_path)]


def test_export_through_the_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two playlists sharing a song; one song only as FLAC with a WAV copy; one Rekordbox
    grid; one song missing. Then again with one playlist less."""
    music, stick, anlz_dir = tmp_path / "Mü", tmp_path / "STICK", tmp_path / "USBANLZ"
    for d in (music, stick, anlz_dir):
        d.mkdir()
    monkeypatch.setenv(sticks.STICKS_ENV, str(stick))
    x = _song(5)
    one = _wav(music / "one.wav", x)
    two = _wav(music / "two.wav", _song(6))
    flac = music / "two.flac"
    flac.write_bytes(b"not decoded")
    _rekordbox_file(anlz_dir / "P1", "one.wav", x, 0.25)

    paths = AppPaths.default()
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    paths.config_file.write_text(f"[usb]\nrekordbox_folder = '{anlz_dir}'\n", encoding="utf-8")
    conn = open_database(paths.db_file)
    root = add_root(conn, music)
    common: dict[str, Any] = {"duration_s": 40.0, "bpm": 120.0, "sample_rate": R, "bit_depth": 16}
    insert_track(conn, root.id, one, root=music, artist="Ann", title="One", mix="Dub Mix",
                 key_camelot="8A", **common)  # fmt: skip
    lossless = insert_track(conn, root.id, flac, root=music, artist="Bob", title="Two",
                            is_lossless=1, bitrate_kbps=900, **common)  # fmt: skip
    copy = insert_track(conn, root.id, two, root=music, artist="Bob", title="Two (copy)",
                        **common)  # fmt: skip
    conn.execute(
        "INSERT INTO duplicate_groups (id, kind, created_at) VALUES (1, 'same_audio', ?)",
        (utc_now(),),
    )
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id) VALUES (1, ?)", [(lossless,), (copy,)]
    )
    labels.ensure_seeded(conn)
    dark = conn.execute("SELECT id FROM labels WHERE name = 'Dark'").fetchone()[0]
    labels.set_label(conn, [copy], dark, "accepted")
    conn.close()
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in music.iterdir()}

    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as client:

        def playlist(name: str, rows: str) -> int:
            body = {"name": name, "text": "Artist,Title\n" + rows}
            r = client.post("/api/playlists/import-csv", json=body, headers=WRITE)
            return int(r.json()["id"])

        def start(params: dict[str, Any]) -> Any:
            body = {"kind": "usb_export", "params": params}
            return client.post("/api/jobs", json=body, headers=WRITE)

        warm = playlist("Warm up", "Ann,One (Dub Mix)\nBob,Two\nNobody,Nothing\n")
        late = playlist("Late ☾", "Ann,One (Dub Mix)\n")
        (found,) = [s for s in client.get("/api/usb/sticks").json() if s["path"] == str(stick)]
        assert found["problem"] is None and found["made_by"] is None

        body = {"playlists": [warm, late], "stick": str(stick)}
        p = client.post("/api/usb/preview", json=body, headers=WRITE).json()
        assert (p["tracks"], p["missing"], p["swapped"]) == (2, 1, ["Bob - Two"])
        assert p["changes"]["copy_tracks"] == 2 and p["changes"]["fits"]
        assert list(stick.iterdir()) == []  # looking changes nothing

        # A fault in the copy for the stick belongs to the playlist's own file.
        with open_database(paths.db_file) as own:
            own.execute(
                "INSERT INTO issues (track_id, kind, severity, details, created_at)"
                " VALUES (?, 'low_bitrate', 'warning', '{}', ?)",
                (copy, utc_now()),
            )
            own.commit()
        r = client.post("/api/playlists/check", json={"playlists": [warm]}, headers=WRITE).json()
        assert [(f["id"], f["instead_of"]) for f in r["found"]] == [(copy, lossless)]

        r = client.post(
            "/api/jobs",
            json={"kind": "usb_export", "params": {**body, "stick_id": found["id"]}},
            headers=WRITE,
        )
        job = _wait(client, r.json()["id"])
        assert job["status"] == "completed", job
        result = job["result"]
        assert isinstance(result, dict)
        assert (result["tracks"], result["copied"], result["grids_rekordbox"]) == (2, 2, 1)
        data = (stick / "PIONEER" / "rekordbox" / "export.pdb").read_bytes()
        assert not (stick / "PIONEER" / "rekordbox" / tags.FILE).exists()
        r = start({**body, "stick_id": found["id"], "tags": True})
        assert _wait(client, r.json()["id"])["status"] == "completed"
        names, links = tags.read((stick / "PIONEER" / "rekordbox" / tags.FILE).read_bytes())
        assert [names[n][1] for n in (1, 2, 3, 4)] == ["Genre", "Mood", "Time of day", "Set role"]
        assert [(t, names[g][1]) for t, g in links] == [(2, "Dark")]
        rows = pdb.read_rows(data)
        first, second = (pdb.read_track(row) for _p, row in rows[pdb.TRACKS])
        assert (
            first["title"] == "One (Dub Mix)"
            and second["file_path"] == "/Contents/Bob/UnknownAlbum/two.wav"
        )
        dat = stick.joinpath(*Path(str(first["analyze_path"])).parts[1:]).read_bytes()
        beats = anlz.read_beats(dict(anlz.read_tags(dat))["PQTZ"])
        assert beats[0].time_s == 0.25  # Rekordbox's own grid

        body = {"playlists": [late], "stick": str(stick)}
        p = client.post("/api/usb/preview", json=body, headers=WRITE).json()
        assert p["changes"] == {
            "copy_bytes": 0, "copy_tracks": 0, "remove_tracks": 1, "fits": True,
        }  # fmt: skip
        r = client.post(
            "/api/jobs",
            json={"kind": "usb_export", "params": {**body, "stick_id": found["id"]}},
            headers=WRITE,
        )
        result = _wait(client, r.json()["id"])["result"]
        assert isinstance(result, dict) and (result["removed"], result["already_there"]) == (1, 1)
        assert not (stick / "Contents" / "Bob").exists()

        # Another stick in the same port, and any other folder, are refused.
        other = {**body, "stick_id": "another"}
        r = start(other)
        assert r.status_code == 400 and "another stick" in r.text
        body = {"playlists": [late], "stick": str(music)}
        r = client.post(
            "/api/jobs",
            json={"kind": "usb_export", "params": {**body, "stick_id": found["id"]}},
            headers=WRITE,
        )
        assert r.status_code == 400
    assert {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in music.iterdir()} == before


def test_a_broken_settings_file_fails_the_job(tmp_path: Path) -> None:
    paths = AppPaths.default()
    open_database(paths.db_file).close()
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1") as client:
        paths.config_file.write_text("[nonsense]\n", encoding="utf-8")
        r = client.post("/api/jobs", json={"kind": "find_issues"}, headers=WRITE)
        job = _wait(client, r.json()["id"])
    assert job["status"] == "failed" and "nonsense" in str(job["message"])


def test_long_songs_have_beats_up_to_the_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The grid is found in the first minutes, but the player needs it everywhere."""
    from cratewise.core.usb import library

    from .test_cues import beat, write

    song = write(tmp_path / "long.wav", beat())
    row = {"path": str(song), "bpm": 125.0, "tag_bpm": None, "duration_s": 40.0}
    monkeypatch.setattr(library, "MAX_DECODE_SECONDS", 20)
    a = library._make_analyser(rekordbox.Library())(row, None)()  # type: ignore[arg-type]
    assert len(a.samples) / a.rate == pytest.approx(40, abs=0.1)
    assert a.grid == "own" and 39.4 < a.beats[-1].time_s <= 40
    monkeypatch.setattr(library, "WHOLE_SECONDS", 30)  # even longer: only the grid goes on
    b = library._make_analyser(rekordbox.Library())(row, None)()  # type: ignore[arg-type]
    assert len(b.samples) / b.rate == pytest.approx(30, abs=0.1)
    assert [x.time_s for x in b.beats] == [x.time_s for x in a.beats]
