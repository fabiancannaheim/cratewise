"""Facts from Discogs' free monthly data (M14). A small local server plays Discogs."""

from __future__ import annotations

import gzip
import sqlite3
import threading
from collections.abc import Iterator
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import discogs, genres, values
from cratewise.db import open_database
from cratewise.db.connection import utc_now


def release(rid: int, title: str = "Night EP", artist: str = "Aurora (3)", *,
            label: str = "Kiesel", catno: str = "KSL 012", year: str = "2014-05-01",
            tracks: str = "", styles: tuple[str, ...] = ("Deep House",), extra: str = "",
            formats: str = "") -> str:  # fmt: skip
    st = "".join(f"<style>{s}</style>" for s in styles)
    return (
        f'<release id="{rid}" status="Accepted"><artists><artist><id>1</id><name>{artist}</name>'
        f'</artist></artists><title>{title}</title><labels><label name="{label}" catno="{catno}"'
        f' id="7"/></labels>{extra}<formats><format name="Vinyl" qty="1"><descriptions>'
        f"{formats}</descriptions></format></formats><genres><genre>Electronic</genre></genres>"
        f"<styles>{st}</styles><country>CH</country><released>{year}</released>"
        f"<tracklist>{tracks}</tracklist></release>\n"
    )


def song(title: str, length: str = "6:30", artist: str = "") -> str:
    who = f"<artists><artist><id>2</id><name>{artist}</name></artist></artists>" if artist else ""
    return f"<track><title>{title}</title><duration>{length}</duration>{who}</track>"


class FakeDump:
    def __init__(self) -> None:
        self.body = b""
        self.break_at: list[int] = []  # cut the connection after this many bytes
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.months = ["20261101", "20261201"]

    def holds(self, *releases: str) -> None:
        self.body = gzip.compress(("<releases>\n" + "".join(releases) + "</releases>").encode())


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeDump]:
    fake = FakeDump()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            q = parse_qs(urlsplit(self.path).query)
            fake.requests.append((self.path, dict(self.headers.items())))
            if "prefix" in q:
                names = fake.months if q["prefix"] == ["data/2026/"] else []
                body = "".join(f"<a>discogs_{m}_releases.xml.gz</a>" for m in names).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            body = fake.body[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[: fake.break_at.pop(0)] if fake.break_at else body)

        def log_message(self, *a: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(discogs, "BASE_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(discogs, "WAIT_S", 0.0)
    yield fake
    server.shutdown()
    server.server_close()


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "t.sqlite3")
    c.execute(
        "INSERT INTO library_roots (path, path_key, added_at) VALUES ('C:/m', 'm', ?)", (utc_now(),)
    )
    c.commit()
    return c


def add(conn: sqlite3.Connection, title: str = "Drift", artist: str = "Aurora", **f: Any) -> int:
    n = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    row = {
        "root_id": 1, "path": f"C:/m/{n}.mp3", "path_key": f"{n}",
         "filename": f"{n}.mp3", "ext": "mp3",
        "size_bytes": 1, "mtime_ns": 1, "status": "present", "first_seen_at": utc_now(),
        "last_seen_at": utc_now(), "duration_s": 390.0, "tag_title": title, "tag_artist": artist,
        **{f"tag_{k}": v for k, v in f.items() if k in values.FIELDS},
        **{k: v for k, v in f.items() if k not in values.FIELDS},
    }  # fmt: skip
    have = {r[1] for r in conn.execute("PRAGMA table_info(tracks)")}
    row = {k: v for k, v in row.items() if k in have}
    cur = conn.execute(
        f"INSERT INTO tracks ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
        [*row.values()],
    )
    values.refresh_shown(conn, [int(cur.lastrowid or 0)])
    conn.commit()
    return int(cur.lastrowid or 0)


def run(conn: sqlite3.Connection) -> dict[str, Any]:
    return discogs.run(conn, lambda a, b: None, lambda: None)


def track(conn: sqlite3.Connection, tid: int) -> sqlite3.Row:
    row: sqlite3.Row = conn.execute("SELECT * FROM tracks WHERE id = ?", (tid,)).fetchone()
    return row


def test_fills_gaps_and_never_replaces_a_tag(conn: sqlite3.Connection, dump: FakeDump) -> None:
    empty = add(conn)
    tagged = add(conn, label="Kiesel Digital", year=2016)
    dump.holds(release(5, tracks=song("Drift")))
    out = run(conn)
    assert (out["dump"], out["found"]) == ("20261201", 2)
    t = track(conn, empty)
    assert (t["label"], t["catalog_no"], t["year"], t["album"]) == (
        "Kiesel",
        "KSL 012",
        2014,
        "Night EP",
    )
    t = track(conn, tagged)
    assert (t["label"], t["year"], t["catalog_no"]) == ("Kiesel Digital", 2016, "KSL 012")
    assert t["tag_catalog_no"] is None  # what the file says stays what the file says
    row = conn.execute("SELECT * FROM track_values WHERE track_id = ?", (empty,)).fetchone()
    assert row["url"] == "https://www.discogs.com/release/5"


def test_nothing_about_the_library_is_sent(conn: sqlite3.Connection, dump: FakeDump) -> None:
    add(conn)
    dump.holds(release(5, tracks=song("Drift")))
    run(conn)
    sent = repr(dump.requests)
    assert "Drift" not in sent and "Aurora" not in sent
    assert all("github" not in h.get("User-Agent", "") for _, h in dump.requests)


@pytest.mark.parametrize(
    ("mix", "on_disc", "same"),
    [
        (None, "Drift", True),
        ("Extended Mix", "Drift (Original Mix)", True),
        (None, "Drift (Selva Remix)", False),
        ("Selva Remix", "Drift", False),
        ("Selva Remix", "Drift (Selva Remix)", True),
        ("Selva Remix", "Drift (Oru Remix)", False),
        (None, "Drifting", False),
    ],
)
def test_a_remix_is_never_taken_for_the_original(
    conn: sqlite3.Connection, dump: FakeDump, mix: str | None, on_disc: str, same: bool
) -> None:
    add(conn, mix=mix)
    dump.holds(release(5, tracks=song(on_disc)))
    assert run(conn)["found"] == int(same)


def test_the_artist_must_agree(conn: sqlite3.Connection, dump: FakeDump) -> None:
    add(conn)
    dump.holds(
        release(5, artist="Someone", tracks=song("Drift")),
        # The user's artist is on this record, but with another song.
        release(6, artist="Various",
                tracks=song("Drift", artist="Other") + song("X", artist="Aurora")),
    )  # fmt: skip
    assert run(conn)["found"] == 0


def test_accents_apostrophes_and_ampersands(conn: sqlite3.Connection, dump: FakeDump) -> None:
    a = add(conn, "Don't Stop", "Björk & Søn")
    b = add(conn, "Þoka", "Aurora")
    c = add(conn, "(I Can't) Rest", "The Kiesel")
    dump.holds(
        release(1, artist="Björk", tracks=song("Don\u2019t Stop"), title="İ"),
        release(2, tracks=song("ÞOKA")),
        release(3, artist="Kiesel", tracks=song("(I Can't) Rest")),
    )
    run(conn)
    got = dict(conn.execute("SELECT track_id, release_id FROM discogs_matches").fetchall())
    assert got == {a: 1, b: 2, c: 3}


def test_the_best_of_many_releases(conn: sqlite3.Connection, dump: FakeDump) -> None:
    first = add(conn)
    known = add(conn, label="Palmengarten")
    dump.holds(
        release(1, "Hits", "Various", year="2001", tracks=song("Drift", artist="Aurora")),
        release(2, "Bootleg", year="2002", tracks=song("Drift"),
                formats="<description>Unofficial Release</description>"),
        release(3, year="2015", label="Palmengarten", tracks=song("Drift")),
        release(4, year="2014", tracks=song("Drift")),
    )  # fmt: skip
    run(conn)
    got = dict(conn.execute("SELECT track_id, release_id FROM discogs_matches").fetchall())
    assert got == {first: 4, known: 3}


def test_a_broken_download_goes_on_where_it_stopped(
    conn: sqlite3.Connection, dump: FakeDump
) -> None:
    add(conn)
    dump.holds(
        *(release(i, tracks=song(f"Other {i}")) for i in range(50)),
        release(99, tracks=song("Drift")),
    )
    dump.break_at = [100, 200]
    assert run(conn)["found"] == 1
    ranges = [h["Range"] for _, h in dump.requests if "Range" in h]
    assert ranges == ["bytes=100-", "bytes=300-"]


def test_damaged_or_short_data_changes_nothing(conn: sqlite3.Connection, dump: FakeDump) -> None:
    tid = add(conn)
    dump.holds(release(5, tracks=song("Drift")))
    run(conn)
    whole = dump.body
    for bad in (whole[:-20], whole[:60] + b"\xff" * 40 + whole[100:]):
        dump.body = bad
        with pytest.raises(discogs.DiscogsError):
            run(conn)
        assert track(conn, tid)["label"] == "Kiesel"
        assert discogs.status(conn)["found"] == 1


def test_running_again_keeps_the_users_decisions(conn: sqlite3.Connection, dump: FakeDump) -> None:
    mine, no = add(conn), add(conn)
    dump.holds(release(5, tracks=song("Drift")))
    run(conn)
    values.set_user_value(conn, [mine], "label", "My Label")
    (row,) = conn.execute(
        "SELECT id FROM track_values WHERE track_id = ? AND field = 'label'", (no,)
    ).fetchone()
    values.decide(conn, [row], False)
    run(conn)
    assert track(conn, mine)["label"] == "My Label"
    assert track(conn, no)["label"] is None
    discogs.forget(conn)
    assert track(conn, mine)["label"] == "My Label"
    assert track(conn, mine)["catalog_no"] is None
    assert discogs.status(conn) == {"dump": None, "found": 0, "tracks": 2}


def test_styles_give_a_genre_only_where_it_adds_something(
    conn: sqlite3.Connection, dump: FakeDump
) -> None:
    genres.ensure_seeded(conn)
    none = add(conn)
    broad = add(conn, genre_tag="House")
    other = add(conn, genre_tag="Techno")
    many = add(conn, "Many")
    dump.holds(
        release(5, tracks=song("Drift")),
        release(6, tracks=song("Many"), styles=("Deep House", "Techno", "Dub", "Ambient")),
    )
    genres.recompute(conn)
    run(conn)
    assert track(conn, none)["genre_names"] == "Deep House"
    assert track(conn, broad)["genre_names"] == "Deep House"
    assert track(conn, other)["genre_names"] == "Techno"
    assert track(conn, many)["genre_names"] is None


def test_newest_month_and_new_year(dump: FakeDump) -> None:
    assert discogs.latest_dump(date(2026, 12, 26)).name == "20261201"
    assert discogs.latest_dump(date(2027, 1, 1)).name == "20261201"  # nothing in 2027 yet
    dump.months = []
    with pytest.raises(discogs.DiscogsError, match="no monthly data"):
        discogs.latest_dump(date(2026, 12, 26))


def test_no_internet_is_said_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discogs, "BASE_URL", "http://127.0.0.1:9/")
    with pytest.raises(discogs.DiscogsError, match="Check the internet"):
        discogs.latest_dump()


def test_api(tmp_path: Path) -> None:
    app = create_app(paths=AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs"))
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as client:
        assert client.get("/api/discogs").json() == {"dump": None, "found": 0, "tracks": 0}
        assert client.delete("/api/discogs").status_code == 200


def test_a_genre_the_user_accepted_stays_as_it_is(conn: sqlite3.Connection, dump: FakeDump) -> None:
    genres.ensure_seeded(conn)
    tid = add(conn)
    (house,) = conn.execute("SELECT id FROM genres WHERE name = 'House'").fetchone()
    conn.execute(
        "INSERT INTO track_genres (track_id, genre_id, source, confidence, status, shown,"
        " created_at) VALUES (?, ?, 'user', 1, 'accepted', 1, ?)",
        (tid, house, utc_now()),
    )
    dump.holds(release(5, tracks=song("Drift")))
    run(conn)
    assert track(conn, tid)["genre_names"] == "House"


def test_forgetting_the_source_forgets_the_genres_too(
    conn: sqlite3.Connection, dump: FakeDump
) -> None:
    genres.ensure_seeded(conn)
    tid = add(conn)
    dump.holds(release(5, tracks=song("Drift")))
    run(conn)
    values.forget_source(conn, "discogs")
    assert track(conn, tid)["genre_names"] is None
    assert discogs.status(conn)["found"] == 0


def test_a_track_renamed_while_reading_gets_nothing(
    conn: sqlite3.Connection, dump: FakeDump
) -> None:
    tid = add(conn)
    dump.holds(release(5, tracks=song("Drift")))
    renamed: list[list[int]] = []

    def rename() -> None:
        if not renamed:
            renamed.append(values.set_user_value(conn, [tid], "title", "Something else"))

    discogs.run(conn, lambda a, b: None, rename)
    assert discogs.status(conn)["found"] == 0


def test_no_forgetting_while_it_reads(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    app = create_app(paths=paths, start_jobs=False)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as client:
        assert client.post("/api/jobs", json={"kind": "discogs", "params": {}}).status_code == 202
        r = client.delete("/api/discogs")
        assert r.status_code == 409 and "Jobs" in r.json()["detail"]
