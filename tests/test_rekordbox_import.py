"""Playlists, cues, loops and grids from Rekordbox's export file (M40, D-148). The file is made up
after the published description of the format; a real one is compared by hand."""

from __future__ import annotations

import builtins
import io
import sqlite3
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import quoteattr

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import cues, grids, own_playlists
from cratewise.core import rekordbox_import as rb

from .test_cues import HEADERS, add, conn, hot, paths, write  # noqa: F401 (fixtures)
from .test_usb_library import _mp3_head


def uri(path: Path | str) -> str:
    text = str(path).replace("\\", "/")
    return "file://localhost/" + quote(text.lstrip("/"), safe="/:")


def track(n: int, path: Path | str, inner: str = "", seconds: int = 40, size: int = 1) -> str:
    return (
        f'<TRACK TrackID="{n}" Name="S" Artist="A" Size="{size}" TotalTime="{seconds}"'
        f' AverageBpm="120.00" Location={quoteattr(uri(path))}>{inner}</TRACK>'
    )


def playlist(name: str, *keys: object, by: int = 0) -> str:
    inside = "".join(f"<TRACK Key={quoteattr(str(k))}/>" for k in keys)
    head = f'<NODE Name={quoteattr(name)} Type="1" KeyType="{by}" Entries="{len(keys)}">'
    return f"{head}{inside}</NODE>"


def folder(name: str, *inner: str) -> str:
    return f'<NODE Type="0" Name={quoteattr(name)} Count="{len(inner)}">{"".join(inner)}</NODE>'


def export(file: Path, tracks: list[str], *nodes: str) -> Path:
    file.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<DJ_PLAYLISTS Version="1.0.0">'
        '<PRODUCT Name="rekordbox" Version="7.0.0" Company="AlphaTheta"/>'
        f'<COLLECTION Entries="{len(tracks)}">{"".join(tracks)}</COLLECTION>'
        f"<PLAYLISTS>{folder('ROOT', *nodes)}</PLAYLISTS></DJ_PLAYLISTS>",
        encoding="utf-8",
    )
    return file


MARKS = (
    '<TEMPO Inizio="0.100" Bpm="120.00" Metro="4/4" Battito="1"/>'
    '<TEMPO Inizio="20.100" Bpm="90.50" Metro="4/4" Battito="3"/>'
    '<POSITION_MARK Name="Drop ü" Type="0" Start="4.100" Num="0" Red="40" Green="226" Blue="20"/>'
    '<POSITION_MARK Name="" Type="4" Start="8.100" End="10.100" Num="7"/>'
    '<POSITION_MARK Name="in" Type="0" Start="1.100" Num="-1"/>'
    '<POSITION_MARK Name="" Type="4" Start="12.100" End="12.777" Num="-1"/>'
)


def test_everything_arrives(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    music = tmp_path / "music"
    a = add(conn, music / "Größe 日本 & co #1.wav", bpm=120.0, duration_s=40.0)
    b = add(conn, music / "b.wav", duration_s=40.0)
    (music / "a").mkdir(parents=True)
    for t in conn.execute("SELECT path FROM tracks").fetchall():
        Path(t[0]).touch()
    file = export(
        tmp_path / "rb.xml",
        [track(7, music / "Größe 日本 & co #1.wav", MARKS), track(9, music / "b.wav")],
        playlist("Top", 9, 7, 9),
        folder("Sommer", folder("2026", playlist("Nacht & Tag", 7)), playlist("Leer")),
        playlist("By path", uri(music / "b.wav"), by=1),
    )
    p = rb.plan(conn, file)
    assert (p["songs"], p["found"], p["missing_count"]) == (2, 2, 0)
    assert [(x["name"], x["songs"], x["found"]) for x in p["playlists"]] == [
        ("Top", 3, 2), ("Sommer / 2026 / Nacht & Tag", 1, 1), ("Sommer / Leer", 0, 0),
        ("By path", 1, 1),
    ]  # fmt: skip
    assert (p["cues"], p["grids"], p["changing"]) == (1, 1, 1)
    assert conn.execute("SELECT count(*) FROM playlists").fetchone()[0] == 0  # only looked

    done = rb.run(conn, file, playlists=range(4), take_cues=True, take_grids=True)
    assert (done["playlists"], done["cues"], done["grids"]) == (3, 1, 1)
    lists = {
        r["name"]: rb._items(conn, r["id"]) for r in conn.execute("SELECT id, name FROM playlists")
    }
    assert lists == {"Top": [b, a], "Sommer / 2026 / Nacht & Tag": [a], "By path": [b]}
    got = cues.of_track(conn, a)
    assert [(c["slot"], c["time_ms"], c["end_ms"], c["beats"]) for c in got] == [
        (0, 4100, None, None), (7, 8100, 10_100, 4), (None, 1100, None, None),
        (None, 12_100, 12_777, None),
    ]  # fmt: skip
    assert (got[0]["name"], got[0]["color"], got[2]["name"]) == ("Drop ü", "green", "in")
    grid = grids.of_track(conn, a)
    assert grid and grids.as_lists(grid) == [[100, 120, 1], [20_100, 90.5, 3]]
    assert grids.source_of(conn, a) == "rekordbox"

    # The same file again brings nothing twice.
    p = rb.plan(conn, file)
    assert (p["cues"], p["grids"], p["other_cues"]) == (0, 0, [])
    assert [x["state"] for x in p["playlists"]] == ["same", "same", "new", "same"]
    again = rb.run(conn, file, playlists=range(4), take_cues=True, take_grids=True)
    assert again == {"playlists": 0, "cues": 0, "grids": 0, "again": []}

    assert rb.undo(conn, done["id"]) == {"kept": 0}
    assert conn.execute("SELECT count(*) FROM playlists").fetchone()[0] == 0
    assert cues.of_track(conn, a) == [] and grids.of_track(conn, a) is None
    assert conn.execute("SELECT bpm FROM tracks WHERE id = ?", (a,)).fetchone()[0] == 120
    with pytest.raises(LookupError):
        rb.undo(conn, done["id"])


@pytest.mark.parametrize("since", [False, True])
def test_what_was_measured_with_the_old_beats(
    conn: sqlite3.Connection,  # noqa: F811
    tmp_path: Path,
    since: bool,
) -> None:
    song = tmp_path / "music" / "a.wav"
    song.parent.mkdir()
    song.touch()
    tid = add(conn, song, duration_s=40.0)
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status)"
        " VALUES (?, 'parts', 7, 'ok')",
        (tid,),
    )
    done = rb.run(conn, export(tmp_path / "rb.xml", [track(1, song, MARKS)]), take_grids=True)
    assert done["again"] == [tid]
    if since:  # measured again with Rekordbox's beats: after the undo that is out of date
        conn.execute("UPDATE analysis_runs SET version = 7")
    rb.undo(conn, done["id"])
    assert grids.measured(conn, tid) == {"parts": 0 if since else 7}


def test_what_the_user_made_stays(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    song = tmp_path / "music" / "a.wav"
    song.parent.mkdir()
    song.touch()
    tid = add(conn, song, duration_s=40.0)
    mine = cues.save(conn, tid, [hot(2, 777)])
    grid = grids.save(conn, tid, [[50, 121, 1]])
    file = export(tmp_path / "rb.xml", [track(1, song, MARKS)], playlist("P", 1))
    own_playlists.create(conn, "P", [])
    p = rb.plan(conn, file)
    assert p["cues"] == 0 and p["grids"] == 0 and p["kept_grids"] == 1
    [both] = p["other_cues"]
    assert (both["song"]["id"], both["song"]["title"]) == (tid, "Song")
    assert (both["mine"], both["theirs"]) == (1, 4)
    assert p["playlists"][0]["state"] == "name"
    done = rb.run(conn, file, playlists=[0], take_cues=True, take_grids=True)
    assert cues.of_track(conn, tid) == mine and grids.of_track(conn, tid) == grid
    done = rb.run(conn, file, take_cues=True, replace=[tid])
    assert len(cues.of_track(conn, tid)) == 4
    rb.undo(conn, done["id"])
    assert cues.of_track(conn, tid) == mine


def test_undo_leaves_what_was_changed_since(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    song = tmp_path / "music" / "a.wav"
    song.parent.mkdir()
    song.touch()
    tid, other = add(conn, song, duration_s=40.0), add(conn, song.with_name("b.wav"))
    file = export(tmp_path / "rb.xml", [track(1, song, MARKS)], playlist("P", 1))
    done = rb.run(conn, file, playlists=[0], take_cues=True, take_grids=True)
    [pid] = [r[0] for r in conn.execute("SELECT id FROM playlists")]
    own_playlists.add(conn, pid, [other])
    mine = cues.save(conn, tid, [hot(0, 5)])
    grid = grids.save(conn, tid, [[60, 122, 1]])
    assert rb.undo(conn, done["id"]) == {"kept": 3}
    assert rb._items(conn, pid) == [tid, other]
    assert cues.of_track(conn, tid) == mine and grids.of_track(conn, tid) == grid


def test_songs_are_found_but_never_guessed(conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    m = tmp_path / "music"
    moved = add(conn, m / "new place" / "Song.wav", duration_s=200.4, size_bytes=10)
    add(conn, m / "x" / "twin.wav", duration_s=100.0, size_bytes=5)
    add(conn, m / "y" / "twin.wav", duration_s=100.0, size_bytes=5)
    big = add(conn, m / "x" / "size.wav", duration_s=100.0, size_bytes=8)
    add(conn, m / "y" / "size.wav", duration_s=100.0, size_bytes=9)
    add(conn, m / "x" / "edit.wav", duration_s=300.0)
    names = ["Song.wav", "twin.wav", "size.wav", "edit.wav", "gone.wav"]
    songs = [
        track(i, f"E:/old/{n}", seconds=200 if i == 0 else 100, size=8) for i, n in enumerate(names)
    ]
    data = rb.read(export(tmp_path / "rb.xml", songs))
    found, unsure = rb.match(conn, data.songs)
    assert found == {"0": moved, "2": big} and unsure == {"1"}
    p = rb.plan(conn, tmp_path / "rb.xml")
    assert p["missing"] == ["edit.wav", "gone.wav"] and p["unsure"] == ["twin.wav"]


def test_mp3_times_start_where_cratewise_does(
    conn: sqlite3.Connection,  # noqa: F811
    tmp_path: Path,
) -> None:
    song = tmp_path / "music" / "a.mp3"
    song.parent.mkdir()
    song.write_bytes(_mp3_head(b"LAME3.97"))  # Rekordbox hears it 51.2 ms later
    tid = add(conn, song, duration_s=40.0)
    rb.run(conn, export(tmp_path / "rb.xml", [track(1, song, MARKS)]), take_cues=True,
           take_grids=True)  # fmt: skip
    assert [c["time_ms"] for c in cues.of_track(conn, tid)] == [4049, 8049, 1049, 12_049]
    grid = grids.of_track(conn, tid)
    assert grid and grid[0].at_ms == pytest.approx(48.8, abs=0.1)


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("<html></html>", "isn't a collection"),
        ('<!DOCTYPE x [<!ENTITY a "b">]><DJ_PLAYLISTS>&a;</DJ_PLAYLISTS>', "isn't a collection"),
        ("<DJ_PLAYLISTS><COLLECTION>", "damaged"),
        ("", "isn't a collection"),
        ("<DJ_PLAYLISTS><PLAYLISTS>" + '<NODE Type="0">' * 400, "too deep"),
    ],
)
def test_other_and_damaged_files_are_refused(tmp_path: Path, text: str, says: str) -> None:
    file = tmp_path / "x.xml"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(rb.ImportFileError, match=says):
        rb.read(file)


def test_nonsense_inside_is_left_out(tmp_path: Path) -> None:
    bad = (
        '<TEMPO Inizio="x" Bpm="-3" Battito="9"/><TEMPO Inizio="1" Bpm="120" Metro="3/4"/>'
        '<POSITION_MARK Type="0" Start="nan" Num="0"/><POSITION_MARK Type="0" Start="1" Num="99"/>'
        '<POSITION_MARK Type="4" Start="5" End="2" Num="1"/>'
        + '<POSITION_MARK Type="0" Start="3" Num="-1"/>'
        * 3
    )
    data = rb.read(export(tmp_path / "x.xml", [track(1, "C:/a.wav", bad), "<TRACK/>"]))
    [song] = data.songs.values()
    assert song.path == "C:/a.wav" and song.grid == []
    assert [(c["slot"], c["time_ms"], c["end_ms"]) for c in song.cues] == [
        (1, 5000, None), (None, 3000, None),
    ]  # fmt: skip


def test_only_the_chosen_file_is_opened_and_only_to_read(
    conn: sqlite3.Connection,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    song = tmp_path / "music" / "a.wav"
    song.parent.mkdir()
    song.touch()
    add(conn, song, duration_s=40.0)
    file = export(tmp_path / "rb.xml", [track(1, song, MARKS)], playlist("P", 1))
    was = file.read_bytes()
    opened: list[tuple[str, str]] = []
    real = io.open

    def watch(f: Any, mode: str = "r", *a: Any, **k: Any) -> Any:
        opened.append((str(f), mode))
        return real(f, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", watch)
    monkeypatch.setattr(io, "open", watch)
    rb.plan(conn, file)
    rb.run(conn, file, playlists=[0], take_cues=True, take_grids=True)
    monkeypatch.undo()
    assert {Path(f).name for f, _ in opened} == {"rb.xml"} and {m for _, m in opened} == {"rb"}
    assert file.read_bytes() == was


def test_api(paths: AppPaths, conn: sqlite3.Connection, tmp_path: Path) -> None:  # noqa: F811
    song = tmp_path / "music" / "a.wav"
    song.parent.mkdir()
    song.touch()
    tid = add(conn, song, duration_s=40.0)
    file = export(tmp_path / "rb.xml", [track(1, song, MARKS)], playlist("P", 1))
    with TestClient(create_app(paths=paths), base_url="http://127.0.0.1", headers=HEADERS) as web:

        def job(r: Any) -> dict[str, Any]:
            assert r.status_code == 202, r.text
            for _ in range(200):
                j: dict[str, Any] = web.get(f"/api/jobs/{r.json()['job_id']}").json()
                if j["status"] not in ("queued", "running"):
                    return dict(j["result"])
                time.sleep(0.05)
            raise AssertionError("the job doesn't end")

        assert web.get("/api/rekordbox/last").json() is None
        assert "Rekordbox" in job(web.post("/api/rekordbox/open", content=b"<x/>"))["why"]
        p = job(web.post("/api/rekordbox/open", content=file.read_bytes()))
        want = {"token": p["token"], "playlists": [0], "cues": True, "grids": True}
        done = job(web.post("/api/rekordbox/import", json=want))
        assert (done["playlists"], done["cues"], done["grids"]) == (1, 1, 1)
        assert web.get("/api/rekordbox/last").json()["id"] == done["id"]
        assert web.get(f"/api/tracks/{tid}/cues").json()["cues"][0]["time_ms"] == 4100
        assert web.post("/api/rekordbox/import", json=want).status_code == 404  # used up
        assert list((paths.data_dir / "rekordbox-inbox").iterdir()) == []
        bad = web.post("/api/rekordbox/import", json={"token": "../../x"})
        assert bad.status_code == 422
        assert web.post(f"/api/rekordbox/undo/{done['id']}").json() == {"kept": 0}
        assert web.post(f"/api/rekordbox/undo/{done['id']}").status_code == 404


@pytest.mark.parametrize(
    ("rgb", "ours"),
    [((255, 55, 111), "pink"), ((69, 172, 219), "aqua"), ((125, 193, 61), "green"),
     ((170, 114, 255), "purple"), ((48, 210, 110), "green"), ((224, 100, 27), "orange"),
     ((48, 90, 255), "blue"), ((255, 140, 0), "orange"), ((230, 40, 40), "red"),
     ((195, 175, 4), "yellow")],
)  # fmt: skip
def test_the_colours_rekordbox_7_gives_hot_cues(rgb: tuple[int, int, int], ours: str) -> None:
    mark = ET.Element(
        "POSITION_MARK", dict(zip(("Red", "Green", "Blue"), map(str, rgb), strict=True))
    )
    assert rb._color(mark, 0) == ours
