"""Value layers (M11, D-035): own values win and survive rescans, re-analysis and
resolve/undo; every value has a source; forget per source; review list; search finds
old tags. Only generated files in temporary folders are touched."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mutagen.id3 import ID3, TIT2, TPE1

from cratewise.analyzers.fileinfo import FileInfo
from cratewise.analyzers.tags import Tags
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, values
from cratewise.core.library import add_root
from cratewise.core.pipeline import run_analysis
from cratewise.core.scanner import scan
from cratewise.core.tracks import TrackQuery, search_tracks
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}


@pytest.fixture
def music(tmp_path: Path) -> Path:
    m = tmp_path / "Music"
    m.mkdir()
    return m


@pytest.fixture
def conn(tmp_path: Path, music: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "db.sqlite3")
    add_root(c, music)
    return c


def add(conn: sqlite3.Connection, music: Path, name: str, **fields: Any) -> int:
    return insert_track(conn, 1, write_file(music / name, name.encode()), root=music, **fields)


def row(conn: sqlite3.Connection, tid: int) -> sqlite3.Row:
    r: sqlite3.Row | None = conn.execute("SELECT * FROM tracks WHERE id = ?", (tid,)).fetchone()
    assert r is not None
    return r


def group(conn: sqlite3.Connection, keeper: int, *others: int) -> int:
    gid = conn.execute(
        "INSERT INTO duplicate_groups (kind, keeper_track_id, created_at)"
        " VALUES ('exact', ?, 'now')",
        (keeper,),
    ).lastrowid
    assert gid is not None
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id) VALUES (?, ?)",
        [(gid, t) for t in (keeper, *others)],
    )
    return gid


# ---------------------------------------------------------------------- rules


@pytest.mark.parametrize(
    ("field", "value", "junk"),
    [
        ("artist", "Unknown Artist", True),
        ("artist", "  ", True),
        ("artist", None, True),
        ("artist", "www.mp3-download.ru", True),
        ("title", "Track 01", True),
        ("title", "Titel 3", True),
        ("title", "Bonfire", False),
        ("artist", "Âme", False),
        ("label", "Various", False),  # only artist/title know "various"
    ],
)
def test_junk(field: str, value: str | None, junk: bool) -> None:
    assert values.is_junk(field, value) is junk


def test_clean_validates_and_normalizes() -> None:
    assert values.clean("artist", "  Âme \n Dixon ") == "Âme Dixon"
    assert values.clean("isrc", "gb-aye-06-01498") == "GBAYE0601498"
    assert values.clean("year", "") == ""
    for field, bad in (("year", "14"), ("year", "3014"), ("isrc", "nope"), ("bpm", "128")):
        with pytest.raises(values.BadValue):
            values.clean(field, bad)


def test_own_value_wins_and_comes_back_off(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", artist="Dj Wrong", title="Song", mix="Original Mix")
    values.set_user_value(conn, [t], "artist", "DJ Right")
    r = row(conn, t)
    assert (r["artist"], r["tag_artist"]) == ("DJ Right", "Dj Wrong")
    assert json.loads(r["value_sources"]) == {"artist": "user"}
    assert r["match_key"] == "dj right|song|original"
    values.set_user_value(conn, [t], "artist", None)  # back to the tag
    r = row(conn, t)
    assert (r["artist"], r["value_sources"]) == ("Dj Wrong", None)


def test_own_empty_value_hides_a_tag(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", artist="A", title="Song", album="Promo CD 2009")
    values.set_user_value(conn, [t], "album", "")
    assert row(conn, t)["album"] is None


def test_order_user_accepted_tag_auto(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", artist="Unknown Artist", title="Song", label="Tag Label")
    with conn:
        values.add_found(conn, t, "artist", "MB Artist", "musicbrainz", "auto", 0.95)
        values.add_found(conn, t, "artist", "Copy Artist", "copy", "auto", 0.9)
        values.add_found(conn, t, "label", "Discogs Label", "discogs", "auto", 0.9)
        values.refresh_shown(conn, [t])
    r = row(conn, t)
    assert r["artist"] == "MB Artist"  # junk tag: the best automatic value
    assert r["label"] == "Tag Label"  # a real tag beats an automatic value
    sources = json.loads(r["value_sources"])
    assert sources == {"artist": "musicbrainz"}
    # Accepting a suggestion beats the tag.
    with conn:
        vid = values.add_found(conn, t, "label", "Reviewed Label", "discogs", "review", 0.6)
    assert vid is not None
    values.decide(conn, [vid], accept=True)
    assert row(conn, t)["label"] == "Reviewed Label"
    # The user beats everything.
    values.set_user_value(conn, [t], "label", "My Label")
    assert row(conn, t)["label"] == "My Label"


def test_rejected_suggestion_is_not_offered_again(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", title="Song")
    with conn:
        vid = values.add_found(conn, t, "artist", "X", "copy", "review", 0.9, "7")
    assert vid is not None
    values.decide(conn, [vid], accept=False)
    with conn:
        assert values.add_found(conn, t, "artist", "X", "copy", "review", 0.9, "7") is None
    assert values.review_count(conn) == 0


def test_accepting_one_rejects_the_others(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", title="Song")
    with conn:
        a = values.add_found(conn, t, "artist", "A", "musicbrainz", "review", 0.7)
        b = values.add_found(conn, t, "artist", "B", "discogs", "review", 0.6)
    assert a is not None and b is not None
    values.decide(conn, [a], accept=True)
    statuses = dict(conn.execute("SELECT value, status FROM track_values").fetchall())
    assert statuses == {"A": "accepted", "B": "rejected"}
    assert row(conn, t)["artist"] == "A"


def test_forget_source(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", title="Song")
    with conn:
        values.add_found(conn, t, "artist", "From Discogs", "discogs", "auto")
        values.refresh_shown(conn, [t])
    values.set_user_value(conn, [t], "label", "Mine")
    assert row(conn, t)["artist"] == "From Discogs"
    counts = {c["source"]: c["n"] for c in values.source_counts(conn)}
    assert counts == {"user": 1, "discogs": 1}
    assert values.forget_source(conn, "discogs") == 1
    r = row(conn, t)
    assert (r["artist"], r["label"]) == (None, "Mine")


def test_every_value_has_a_source_and_date(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", title="Song")
    values.set_user_value(conn, [t], "year", "2014")
    with conn:
        values.add_found(conn, t, "label", "L", "discogs", "review", 0.5, url="https://x")
    for r in conn.execute("SELECT * FROM track_values"):
        assert r["source"] and r["fetched_at"] and r["confidence"] is not None
    assert row(conn, t)["year"] == 2014  # typed like the tag column


def test_file_name_guess_doesnt_beat_a_found_value(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "x.mp3", artist="Guess", title="Song")
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
        " VALUES (?, 'tags', 2, 'ok', ?)",
        (t, json.dumps({"from_filename": ["artist"]})),
    )
    with conn:
        values.add_found(conn, t, "artist", "Real", "musicbrainz", "auto")
        values.refresh_shown(conn, [t])
    assert row(conn, t)["artist"] == "Real"
    layers = values.track_layers(conn, t)
    assert layers is not None
    artist = next(f for f in layers["fields"] if f["field"] == "artist")
    assert (artist["tag"], artist["tag_guessed"], artist["source"]) == (
        "Guess",
        True,
        "musicbrainz",
    )


# ---------------------------------------------------------------------- copies


def test_copies_and_suggestions(conn: sqlite3.Connection, music: Path) -> None:
    tagged = add(
        conn, music, "tagged.flac", artist="Ben Böhmer", title="Beyond", label="Anjunadeep"
    )
    bare = add(conn, music, "01 Track.mp3", title="Track 01")
    alone = add(conn, music, "alone.mp3", title="Other")
    group(conn, tagged, bare)
    assert values.copies_of(conn, bare) == sorted([tagged, bare])
    assert values.copies_of(conn, alone) == [alone]
    # A title guessed from the file name that matches the copy's isn't suggested again.
    guessed = add(conn, music, "Beyond.wav", title="Beyond")
    conn.execute(
        "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra)"
        " VALUES (?, 'tags', 2, 'ok', ?)",
        (guessed, json.dumps({"from_filename": ["title"]})),
    )
    group(conn, tagged, guessed)
    # bare: artist, title (junk), label; guessed: artist, label (title already right)
    assert values.suggest_from_copies(conn) == 5
    assert values.suggest_from_copies(conn) == 0  # not twice
    assert row(conn, bare)["artist"] is None  # suggestions aren't shown as fact (R4)
    review = values.review_items(conn)
    assert review["total"] == 2
    item = next(i for i in review["items"] if i["track_id"] == bare)
    other = next(i for i in review["items"] if i["track_id"] == guessed)
    assert {s["field"] for s in other["suggestions"]} == {"artist", "label"}
    assert item["track_id"] == bare
    assert {s["field"]: s["value"] for s in item["suggestions"]} == {
        "artist": "Ben Böhmer", "title": "Beyond", "label": "Anjunadeep",
    }  # fmt: skip
    values.decide(conn, [s["id"] for s in item["suggestions"]], accept=True)
    r = row(conn, bare)
    assert (r["artist"], r["title"], r["label"]) == ("Ben Böhmer", "Beyond", "Anjunadeep")
    assert r["match_key"] == row(conn, tagged)["match_key"]


def test_resolve_moves_own_values_to_keeper_and_undo_takes_them_back(
    conn: sqlite3.Connection, music: Path
) -> None:
    keep = add(conn, music, "keep.flac", artist="A", title="Song")
    extra = add(conn, music, "extra.mp3", artist="A", title="Song")
    gid = group(conn, keep, extra)
    values.set_user_value(conn, [extra], "label", "Only On The MP3")
    values.set_user_value(conn, [extra], "artist", "Loses")  # keeper has its own artist
    values.set_user_value(conn, [keep], "artist", "Keeper Artist")
    plan = actions.plan_quarantine(conn, [extra], groups=[gid])
    actions.record_plan(conn, plan)
    actions.apply_batch(conn, plan.batch_id)
    r = row(conn, keep)
    assert (r["artist"], r["label"]) == ("Keeper Artist", "Only On The MP3")
    layers = values.track_layers(conn, keep)
    assert layers is not None
    label = next(f for f in layers["fields"] if f["field"] == "label")
    assert label["inherited"] is True
    actions.undo(conn, plan.batch_id)
    r = row(conn, keep)
    assert (r["artist"], r["label"]) == ("Keeper Artist", None)
    # The restored copy kept its own values all along.
    assert row(conn, extra)["label"] == "Only On The MP3"


# ---------------------------------------------------------------------- rescans


def test_own_value_survives_rescan_and_reanalysis(
    conn: sqlite3.Connection, music: Path, fixtures_dir: Path
) -> None:
    p = music / "song.mp3"
    shutil.copy(fixtures_dir / "formats" / "same_song_320.mp3", p)
    tags = ID3()
    tags.add(TPE1(encoding=3, text=["Tag Artist"]))
    tags.add(TIT2(encoding=3, text=["Tag Title (Extended Mix)"]))
    tags.save(p)
    scan(conn)
    tid = int(conn.execute("SELECT id FROM tracks").fetchone()[0])
    run_analysis(conn, [FileInfo(), Tags()])
    r = row(conn, tid)
    assert (r["artist"], r["title"], r["mix"]) == ("Tag Artist", "Tag Title", "Extended Mix")
    assert r["match_key"] == "tag artist|tag title|extended"

    values.set_user_value(conn, [tid], "artist", "My Artist")
    # The tag changes on disk (another program), then a rescan + forced re-analysis.
    tags = ID3(p)
    tags.add(TPE1(encoding=3, text=["New Tag Artist"]))
    tags.add(TIT2(encoding=3, text=["New Title"]))
    tags.save(p)
    scan(conn)
    run_analysis(conn, [FileInfo(), Tags()], force=True)
    r = row(conn, tid)
    assert (r["artist"], r["tag_artist"]) == ("My Artist", "New Tag Artist")
    assert (r["title"], r["mix"]) == ("New Title", None)  # no own value: follows the tag
    assert r["match_key"] == "my artist|new title|original"  # no mix = original


def test_search_finds_shown_and_tag_text(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "a.mp3", artist="Kolsch Typo", title="Grey")
    values.set_user_value(conn, [t], "artist", "Kölsch")
    for q in ("kolsch", "typo", "grey"):
        assert [r["id"] for r in search_tracks(conn, TrackQuery(q=q))[0]] == [t], q


def test_migration_moves_existing_tags_to_the_tag_layer(tmp_path: Path) -> None:
    """A database from before M11: the familiar columns held the tags."""
    from cratewise.db.connection import connect
    from cratewise.db.migrate import builtin_migrations, migrate

    db = tmp_path / "old.sqlite3"
    c = connect(db)
    migrate(c, [m for m in builtin_migrations() if m.version < 8])
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('/m', '/m', 'now')")
    c.execute(
        "INSERT INTO tracks (root_id, path, path_key, filename, ext, status, artist, title,"
        " year, first_seen_at, last_seen_at) VALUES (1, '/m/a.mp3', '/m/a.mp3', 'a.mp3',"
        " 'mp3', 'present', 'Âme', 'Rej', 2006, 'now', 'now')"
    )
    c.commit()
    c.close()
    conn = open_database(db)
    r = conn.execute("SELECT * FROM tracks").fetchone()
    assert (r["tag_artist"], r["tag_title"], r["tag_year"]) == ("Âme", "Rej", 2006)
    assert (r["artist"], r["title"]) == ("Âme", "Rej")
    hits = conn.execute("SELECT rowid FROM tracks_fts WHERE tracks_fts MATCH 'ame'").fetchall()
    assert [h[0] for h in hits] == [r["id"]]


# ---------------------------------------------------------------------- API


@pytest.fixture
def client(isolated_app_home: Path, tmp_path: Path) -> Iterator[tuple[TestClient, dict[str, int]]]:
    paths = AppPaths.default()
    music = tmp_path / "Lib"
    music.mkdir()
    conn = open_database(paths.db_file)
    add_root(conn, music)
    keep = insert_track(conn, 1, write_file(music / "k.flac", b"k"), root=music, artist="A",
                        title="Song")  # fmt: skip
    copy = insert_track(conn, 1, write_file(music / "c.mp3", b"c"), root=music, title="Song")
    group(conn, keep, copy)
    conn.commit()
    conn.close()
    with TestClient(create_app(paths=paths), base_url=BASE) as c:
        yield c, {"keep": keep, "copy": copy}


def test_api_edit_review_and_forget(client: tuple[TestClient, dict[str, int]]) -> None:
    c, ids = client
    assert [f["field"] for f in c.get("/api/fields").json()][:3] == ["artist", "title", "mix"]
    r = c.put(
        "/api/tracks/fields", headers=WRITE,
        json={"track_ids": [ids["keep"]], "field": "label", "value": "Kompakt"},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json() == {"tracks": 2, "copies": 1}  # the other copy too
    assert c.get(f"/api/tracks/{ids['copy']}").json()["label"] == "Kompakt"
    fields = c.get(f"/api/tracks/{ids['copy']}/fields").json()
    label = next(f for f in fields["fields"] if f["field"] == "label")
    assert (label["shown"], label["source"], label["user"]) == ("Kompakt", "user", "Kompakt")
    assert sorted(fields["copies"]) == sorted(ids.values())

    bad = c.put(
        "/api/tracks/fields", headers=WRITE,
        json={"track_ids": [ids["keep"]], "field": "year", "value": "86"},
    )  # fmt: skip
    assert bad.status_code == 400 and "four digits" in bad.json()["detail"]
    assert c.put(
        "/api/tracks/fields", headers=WRITE,
        json={"track_ids": [ids["keep"]], "field": "bpm", "value": "128"},
    ).status_code == 400  # fmt: skip

    # Only this file: the copy keeps its value.
    c.put(
        "/api/tracks/fields", headers=WRITE,
        json={"track_ids": [ids["keep"]], "field": "label", "value": None, "copies": False},
    )  # fmt: skip
    assert c.get(f"/api/tracks/{ids['keep']}").json()["label"] is None
    assert c.get(f"/api/tracks/{ids['copy']}").json()["label"] == "Kompakt"

    job = c.post("/api/jobs", headers=WRITE, json={"kind": "find_duplicates"}).json()
    for _ in range(200):
        j = c.get(f"/api/jobs/{job['id']}").json()
        if j["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    review = c.get("/api/review").json()
    for f in review["fields"]:
        only = c.get("/api/review", params={"field": f["field"]}).json()
        assert only["total"] == f["tracks"] == len(only["items"])
        assert {s["field"] for i in only["items"] for s in i["suggestions"]} == {f["field"]}
    assert c.get("/api/review", params={"field": "nonsense"}).json()["items"] == []
    assert c.get("/api/genres/suggestions/groups").json() == []
    assert c.get("/api/review/count").json() == {
        "tracks": review["total"],
        "genres": 0,
        "identify": 0,
        "questions": len(c.get("/api/review/questions").json()["questions"]),
    }
    sources = {s["source"] for s in c.get("/api/value-sources").json()}
    assert "user" in sources
    assert c.delete("/api/value-sources/user", headers=WRITE).json()["removed"] == 1
    assert c.get(f"/api/tracks/{ids['copy']}").json()["label"] is None
