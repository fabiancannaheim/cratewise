"""Sharing my library (M35): what is in the file, and that broken files do no harm."""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from cratewise.core import share
from cratewise.db import open_database

from .cleanup_helpers import insert_track

HEAD = share.Header("0" * 32, "Mira", "2026-12-27T10:00:00Z", 7)
# The list in docs/PLAN_SHARE.md, section 2. Changing it is a decision of the user.
SONG = {
    "artist", "title", "mix", "album", "label", "year", "genres", "bpm", "key", "energy",
    "duration", "format", "isrc",
}  # fmt: skip
HEADER = {"format", "version", "id", "name", "updated", "serial", "songs", "playlists"}


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "a.sqlite3")
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'x')")
    return c


def add(
    conn: sqlite3.Connection, name: str, artist: str, title: str, guessed: Any = (), **f: Any
) -> int:
    tid = insert_track(conn, 1, Path("/m") / name, artist=artist, title=title, **f)
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
        " VALUES (?, 'tags', 3, 'ok', ?)",
        (tid, json.dumps({"from_filename": list(guessed)})),
    )
    return tid


def lines(data: bytes) -> list[dict[str, Any]]:
    return [json.loads(x) for x in gzip.decompress(data).decode("utf-8").splitlines()]


def packed(*rows: Any, end: str | None = None) -> bytes:
    """A file made by hand, with a right checksum."""
    body = "".join(json.dumps(r) + "\n" for r in rows).encode()
    return gzip.compress(
        body + json.dumps({"end": end or hashlib.sha256(body).hexdigest()}).encode() + b"\n"
    )


def head(songs: int = 0, playlists: int = 0, **more: Any) -> dict[str, Any]:
    return {
        "format": "cratewise-share", "version": [1, 0], "id": "a" * 32, "name": "Oru",
        "updated": "2026-12-27T10:00:00Z", "serial": 1, "songs": songs, "playlists": playlists,
        **more,
    }  # fmt: skip


# ---------------------------------------------------------------------- nothing private


def test_no_private_field_is_ever_in_the_file(conn: sqlite3.Connection) -> None:
    """Every column of every table gets its own marker word; only allowed ones may come out.
    Works on whatever the database has, so a column added later is covered."""
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA ignore_check_constraints = ON")
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql NOT LIKE 'CREATE VIRTUAL%'"
            " AND name NOT LIKE 'tracks_fts%' AND name NOT LIKE 'sqlite_%'"
            " AND name != 'schema_migrations'"
        )
    ]
    markers = []
    for table in tables:
        conn.execute(f"DELETE FROM {table}")
        row: dict[str, Any] = {}
        for n, c in enumerate(conn.execute(f"PRAGMA table_xinfo({table})").fetchall()):
            if c["hidden"]:
                continue
            kind = (c["type"] or "").upper()
            if c["name"] == "id" or c["name"].endswith("_id"):
                row[c["name"]] = 1
            elif "TEXT" in kind or not kind:
                row[c["name"]] = f"MARK{table}{c['name']}".replace("_", "")
                markers.append(row[c["name"]])
            elif "BLOB" in kind:
                row[c["name"]] = b"MARKblob"
            else:
                row[c["name"]] = 987_000 + n
        cols = ", ".join(row)
        conn.execute(
            f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})", [*row.values()]
        )
    # Only what is needed for the song to be shared at all.
    conn.execute(
        "UPDATE tracks SET status = 'present', value_sources = NULL, ext = 'flac', year = 2020,"
        " bpm = 120, energy = 0.5, duration_s = 300, key_camelot = '8A', isrc = 'DEAB12000001'"
    )
    conn.execute("UPDATE analysis_runs SET analyzer = 'tags', extra = ?", ('{"x": "MARKextra"}',))
    conn.execute("UPDATE track_genres SET shown = 1")
    conn.execute("UPDATE library_roots SET enabled = 1")
    conn.execute("UPDATE playlists SET source = 'own'")
    conn.execute("UPDATE playlist_items SET artists = '[]'")
    conn.commit()

    data = share.pack(share.collect(conn, playlists=[1]), HEAD)
    raw = gzip.decompress(data).decode("utf-8")
    first, song, playlist, end = lines(data)
    assert len(markers) > 100
    allowed = {f"MARKtracks{f}" for f in ("artist", "title", "mix", "album", "label")}
    allowed |= {"MARKgenresname", "MARKplaylistsname"}
    assert {m for m in markers if f'"{m}"' in raw} == allowed
    assert raw.count("MARK") == len(allowed) and "987" not in raw
    assert set(song) == SONG == set(share.SONG)
    assert set(first) == HEADER
    assert set(playlist) == {"name", "songs"} and playlist["songs"] == [0]
    assert set(end) == {"end"}


def test_songs_named_by_their_file_are_left_out(conn: sqlite3.Connection) -> None:
    add(conn, "a.mp3", "Mira", "Tagged")
    add(conn, "b.mp3", "Mira", "From the name", guessed=["title", "mix"])
    add(conn, "c.mp3", "From the name", "Song", guessed=["artist"])
    known = add(conn, "d.mp3", "Oru", "Corrected", guessed=["artist", "title"])
    conn.execute(
        "UPDATE tracks SET value_sources = ? WHERE id = ?",
        ('{"artist": "user", "title": "musicbrainz"}', known),
    )
    insert_track(conn, 1, Path("/m/e.mp3"), artist="Not", title="Read yet")
    got = share.collect(conn)
    assert [s["title"] for s in got.songs] == ["Tagged", "Corrected"]
    conn.execute("UPDATE library_roots SET enabled = 0")
    assert share.collect(conn) == share.Shared([], [])  # nor from a folder switched off
    assert {x["title"] for x in got.left_out} == {"From the name", "Song", "Read yet"}


def test_one_entry_per_recording_without_a_hint_of_when_it_came(conn: sqlite3.Connection) -> None:
    z = add(conn, "z.mp3", "Zed", "Last", duration_s=200)
    small = add(conn, "s.mp3", "Mira", "One", duration_s=300.0, bitrate_kbps=128)
    add(conn, "s.flac", "Mira", "One", duration_s=300.4, is_lossless=1)
    add(conn, "long.mp3", "Mira", "One", duration_s=420.0)
    add(conn, "q.mp3", "Mira", "Away", status="quarantined")
    conn.execute(
        "INSERT INTO playlists (source, name, track_count, imported_at) VALUES ('own', 'P', 0, 'x')"
    )
    conn.executemany(
        "INSERT INTO playlist_items (playlist_id, position, title, artists, track_id)"
        " VALUES (1, ?, 't', '[]', ?)",
        [(0, z), (1, small)],
    )
    got = share.collect(conn, playlists=[1, 99])
    assert [(s["artist"], s["duration"], s["format"]) for s in got.songs] == [
        ("Mira", 300.4, "flac"), ("Mira", 420.0, "mp3"), ("Zed", 200.0, "mp3"),
    ]  # fmt: skip
    assert got.playlists == [{"name": "P", "songs": [2, 0]}]
    assert "left_out" not in gzip.decompress(share.pack(got, HEAD)).decode()


# ---------------------------------------------------------------------- there and back


def test_there_and_back(conn: sqlite3.Connection, tmp_path: Path) -> None:
    add(conn, "a.aif", "山田 & Ü", "夜明け 🌙", mix="Extended Mix", year=2021, bpm=124.004)
    mine = share.collect(conn)
    file = tmp_path / "Mira.cratewise-share"
    share.write(file, share.pack(mine, HEAD))
    share.write(file, share.pack(mine, HEAD))  # over the old one
    assert [p.name for p in tmp_path.iterdir() if "share" in p.name] == [file.name]
    header, theirs = share.read(file)
    assert header == HEAD
    assert theirs.songs == mine.songs and theirs.songs[0]["format"] == "aiff"


def test_values_out_of_range_are_dropped_and_text_is_made_plain(tmp_path: Path) -> None:
    song = {
        "artist": "A\u202eevil\x00\n b", "title": "T" * 9000, "bpm": 90000, "year": True,
        "key": "99Z", "energy": float("1e308"), "duration": -1, "format": "../x", "isrc": 5,
        "genres": ["House", 7, "\x07"], "path": "C:/secret", "album": {"a": 1},
    }  # fmt: skip
    f = tmp_path / "f"
    f.write_bytes(packed(head(1), song))
    (_, got) = share.read(f)
    assert got.songs == [{"artist": "Aevil b", "title": "T" * 500, "genres": ["House"]}]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "damaged"),
        (b"hello", "isn't a shared"),
        (gzip.compress(b"[]\n"), "damaged"),
        (packed({"format": "other"}), "isn't a shared"),
        (packed(head(version=[2, 0])), "newer Cratewise"),
        (packed(head(version=[])), "damaged"),
        (packed(head(version="x")), "damaged"),
        (packed(head(), end="0" * 64), "damaged"),
        (packed(head(2), {"artist": "a", "title": "b"}), "damaged"),
        (packed(head(1), {"artist": "a"}), "damaged"),
        (packed(head(1), []), "damaged"),
        (packed(head(id="../../x")), "damaged"),
        (packed(head(serial=1.5)), "damaged"),
        (packed(head(songs=10**9)), "damaged"),
        (packed(head(0, 1), {"name": "P", "songs": [0]}), "damaged"),
        (packed(head(0, 1), {"name": "P", "songs": "0"}), "damaged"),
        (gzip.compress(b"[" * 100_000 + b"\n"), "damaged"),
    ],
)
def test_bad_files_are_explained(tmp_path: Path, data: bytes, message: str) -> None:
    f = tmp_path / "f"
    f.write_bytes(data)
    with pytest.raises(share.ShareError, match=message):
        share.read(f)


def test_half_synced_or_changed_files_are_never_read(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    for i in range(40):
        add(conn, f"{i}.mp3", f"Artist {i}", f"Title {i}", bpm=100 + i)
    good = share.pack(share.collect(conn), HEAD)
    f = tmp_path / "f"
    for cut in range(0, len(good), 7):
        f.write_bytes(good[:cut])
        with pytest.raises(share.ShareError):
            share.read(f)
    for at in range(10, len(good), 11):  # the first ten bytes hold no content
        f.write_bytes(good[:at] + bytes([good[at] ^ 0x55]) + good[at + 1 :])
        with pytest.raises(share.ShareError):
            share.read(f)


def test_a_small_file_that_unpacks_to_a_huge_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(share, "MAX_UNPACKED", 1_000_000)
    f = tmp_path / "f"
    f.write_bytes(gzip.compress(b"0" * 20_000_000))
    with pytest.raises(share.ShareError, match="too large"):
        share.read(f)
    monkeypatch.setattr(share, "MAX_PACKED", 100)
    with pytest.raises(share.ShareError, match="too large"):
        share.read(f)
