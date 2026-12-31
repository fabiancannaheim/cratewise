"""Own genre tree (D-037): seed, loops, mapping, most specific, user wins, filters,
unmapped list, tempo hints, API. Only generated data."""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import genre_history, genres
from cratewise.core.genre_seed import TREE
from cratewise.core.library import add_root
from cratewise.core.tracks import TrackQuery, search_tracks
from cratewise.db import open_database, transaction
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
    genres.ensure_seeded(c)
    return c


def gid(conn: sqlite3.Connection, name: str) -> int:
    r = conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()
    assert r is not None, name
    return int(r[0])


_n = 0


def add(conn: sqlite3.Connection, music: Path, tag: str | None, bpm: float | None = None) -> int:
    global _n
    _n += 1
    tid = insert_track(
        conn, 1, write_file(music / f"t{_n}.mp3", b"x"), root=music, genre_tag=tag, bpm=bpm,
        title=f"T{_n}",
    )  # fmt: skip
    with transaction(conn):
        genres.recompute(conn, [tid])
    return tid


def shown(conn: sqlite3.Connection, tid: int) -> set[str]:
    return {g["name"] for g in genres.track_genres(conn, tid)["genres"]}


def ids(conn: sqlite3.Connection, **q: Any) -> set[int]:
    return {r["id"] for r in search_tracks(conn, TrackQuery(limit=1000, **q))[0]}


# ---------------------------------------------------------------------- seed


def test_seed_tree(conn: sqlite3.Connection) -> None:
    assert conn.execute("SELECT COUNT(*) FROM genres").fetchone()[0] == len(TREE)
    assert genres.check_tree(conn) == []
    two_parents = conn.execute(
        "SELECT COUNT(*) FROM (SELECT child_id FROM genre_parents GROUP BY child_id"
        " HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    assert two_parents == 7
    t = genres.load_tree(conn)
    slow = gid(conn, "Downtempo")  # no "Slow House" of its own (D-160)
    assert t.by_norm["schneckno"] == slow and t.by_norm["slow house"] == slow
    assert t.parents[slow] == {gid(conn, "Electronic")}
    assert t.parents[gid(conn, "Organic House")] == {gid(conn, "House")}  # D-161
    assert genres.ensure_seeded(conn) is False  # once only


def test_normalize() -> None:
    n = genres.normalize
    assert n("Drum & Bass") == n("drum and bass") == n("Drum-and-Bass")
    assert n("Hip-Hop") == n("hip hop")
    assert n("Café del Mar") == n("CAFÉ DEL MAR")
    assert n("Café del Mar") == n("Café del Mar")  # NFC
    assert n("クラブ") == "クラブ"


# ---------------------------------------------------------------------- loops


def test_loop_is_refused_with_the_path(conn: sqlite3.Connection) -> None:
    house, deep = gid(conn, "House"), gid(conn, "Deep House")
    with pytest.raises(genres.LoopError) as e:
        genres.add_parent(conn, house, deep)
    assert e.value.path == ["House", "Deep House"]
    assert "Deep House" in str(e.value) and "loop" in str(e.value)
    with pytest.raises(genres.LoopError):
        genres.add_parent(conn, house, house)
    electronic = gid(conn, "Electronic")
    with pytest.raises(genres.LoopError) as e:
        genres.add_parent(conn, electronic, gid(conn, "Deep Tech"))
    assert e.value.path[0] == "Electronic" and e.value.path[-1] == "Deep Tech"


def test_random_edits_never_make_a_loop(conn: sqlite3.Connection) -> None:
    rnd = random.Random(7)
    all_ids = [r[0] for r in conn.execute("SELECT id FROM genres")]
    refused = 0
    for _ in range(120):
        a, b = rnd.sample(all_ids, 2)
        action = rnd.random()
        try:
            if action < 0.5:
                genres.add_parent(conn, a, b)
            elif action < 0.8:
                genres.remove_parent(conn, a, b)
            else:
                genres.move(conn, a, None, b)
        except genres.LoopError:
            refused += 1
        assert genres.check_tree(conn) == []
    assert refused > 0


# ---------------------------------------------------------------------- mapping


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("Elektronische Musik", {"Electronic"}),
        ("Organic House / Downtempo", {"Organic House"}),
        ("Tech House/Deep House", {"Tech House", "Deep House"}),
        ("Minimal / Deep Tech", {"Deep Tech"}),  # Deep Tech is below Minimal? no: siblings
        ("Techno (Peak Time / Driving)", {"Peak Time / Driving Techno"}),
        ("Dance / Pop", {"Dance Pop"}),
        ("Downtempo", {"Downtempo"}),
        ("Slow House", {"Downtempo"}),
        ("Chill Out", {"Downtempo"}),
        ("Schneckno", {"Downtempo"}),
        ("House, Deep House", {"Deep House"}),  # most specific only
        ("Deep House, Organic House", {"Deep House", "Organic House"}),
        ("Elektronische Musik; Afro House", {"Afro House"}),
        ("Mystery Genre", set()),
        (None, set()),
    ],
)
def test_tag_mapping_and_most_specific(
    conn: sqlite3.Connection, music: Path, tag: str | None, expected: set[str]
) -> None:
    got = shown(conn, add(conn, music, tag))
    if tag == "Minimal / Deep Tech":
        # Minimal / Microhouse and Deep Tech aren't above each other: both stay.
        expected = {"Minimal / Microhouse", "Deep Tech"}
    assert got == expected


def test_other_sources_keep_the_shop_meaning(conn: sqlite3.Connection) -> None:
    genres.set_mapping(conn, "tag", "Downtempo", [gid(conn, "Deep House")])
    m = genres.Mapper(conn, genres.load_tree(conn))
    assert m.resolve("tag", "Downtempo").genres == [gid(conn, "Deep House")]
    assert m.resolve("discogs_style", "Downtempo").genres == [gid(conn, "Downtempo")]
    # An explicit mapping from another source helps a name nobody else knows.
    genres.set_mapping(conn, "tag", "Electronica / Dance", [gid(conn, "Electronica")])
    m = genres.Mapper(conn, genres.load_tree(conn))
    res = m.resolve("musicbrainz", "electronica dance")
    assert (res.genres, res.kind) == ([gid(conn, "Electronica")], "other_source")


def test_mapping_change_rename_merge_delete(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "Mystery Genre")
    assert genres.unmapped(conn)[0]["raw"] == "Mystery Genre"
    assert genres.preview_mapping(conn, "tag", "Mystery Genre", [gid(conn, "Lounge")]) == 1
    assert shown(conn, t) == set()  # the preview saved nothing
    assert genres.set_mapping(conn, "tag", "Mystery Genre", [gid(conn, "Lounge")]) == 1
    assert shown(conn, t) == {"Lounge"}
    assert genres.unmapped(conn) == []
    # Rename: the old name becomes an alias; tags keep mapping.
    lounge = gid(conn, "Lounge")
    genres.update(conn, lounge, name="Lounge Music")
    t2 = add(conn, music, "Lounge")
    assert shown(conn, t2) == {"Lounge Music"}
    # Merge into Balearic: tracks, aliases and mappings follow.
    balearic = gid(conn, "Balearic")
    genres.merge(conn, lounge, balearic)
    assert shown(conn, t) == shown(conn, t2) == {"Balearic"}
    assert genres.check_tree(conn) == []
    # Delete: the mapping goes, the name is unmapped again.
    genres.delete(conn, balearic)
    assert shown(conn, t) == set()
    assert {r["raw"] for r in genres.unmapped(conn)} == {"Mystery Genre", "Lounge"}


def test_ignore_and_name_conflicts(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "www.junk.example")
    genres.set_mapping(conn, "tag", "www.junk.example", [], kind="ignore")
    assert shown(conn, t) == set() and genres.unmapped(conn) == []
    with pytest.raises(genres.GenreError, match="already"):
        genres.create(conn, "deep house")
    with pytest.raises(genres.GenreError, match="another name"):
        genres.create(conn, "Schneckno")
    new = genres.create(conn, "Kölsch Techno", [gid(conn, "Techno")], ["Koelsch"])
    assert shown(conn, add(conn, music, "koelsch")) == {"Kölsch Techno"}
    assert genres.load_tree(conn).parents[new] == {gid(conn, "Techno")}


def test_unmapped_suggests_a_split(conn: sqlite3.Connection, music: Path) -> None:
    for _ in range(3):
        add(conn, music, "Afro House / Tribal House")
    add(conn, music, "Deep Hause")
    rows = {r["raw"]: r for r in genres.unmapped(conn)}
    split = rows["Afro House / Tribal House"]
    assert split["tracks"] == 3 and len(split["examples"]) == 3
    assert set(split["examples"][0]) >= {"id", "title", "mix", "duration_s", "has_artwork"}
    assert split["suggestions"][0]["names"] == ["Afro House", "Tribal House"]
    assert rows["Deep Hause"]["suggestions"][0]["names"] == ["Deep House"]


# ---------------------------------------------------------------------- the user wins


def test_user_rows_win_and_survive(conn: sqlite3.Connection, music: Path) -> None:
    t = add(conn, music, "Deep House")
    slow, techno = gid(conn, "Tribal House"), gid(conn, "Techno")
    genres.set_track_genre(conn, [t], slow, "accepted")
    assert shown(conn, t) == {"Tribal House"}  # the tag's word is only borrowed (D-128)
    # "Not House" removes the tag's Deep House, takes back the Tribal House and blocks
    # everything below House.
    genres.set_track_genre(conn, [t], gid(conn, "House"), "rejected")
    assert shown(conn, t) == set()
    # Saying "Tribal House" again takes back the "not House".
    genres.set_track_genre(conn, [t], slow, "accepted")
    assert shown(conn, t) == {"Tribal House"}
    genres.set_track_genre(conn, [t], techno, "rejected")
    before = conn.execute("SELECT * FROM track_genres ORDER BY genre_id, source").fetchall()
    with transaction(conn):
        assert genres.recompute(conn) == 0  # idempotent
    after = conn.execute("SELECT * FROM track_genres ORDER BY genre_id, source").fetchall()
    assert [tuple(r) for r in before] == [tuple(r) for r in after]
    user = conn.execute(
        "SELECT genre_id, status FROM track_genres WHERE source = 'user' ORDER BY genre_id"
    ).fetchall()
    assert [tuple(r) for r in user] == sorted([(slow, "accepted"), (techno, "rejected")])
    genres.set_track_genre(conn, [t], slow, None)
    assert shown(conn, t) == {"Deep House"}
    names = conn.execute("SELECT genre_names FROM tracks WHERE id = ?", (t,)).fetchone()[0]
    assert names == "Deep House"


def test_tempo_hint_suggests_a_genre(conn: sqlite3.Connection, music: Path) -> None:
    genres.create(conn, "Snail House", [gid(conn, "House")], bpm_hint=(88, 112))
    slow = add(conn, music, "Deep House", bpm=100)
    fast = add(conn, music, "Deep House", bpm=124)
    techno = add(conn, music, "Techno", bpm=100)  # a sibling of House: worth asking
    electronic = add(conn, music, "Elektronische Musik", bpm=100)  # too vague
    hiphop = add(conn, music, "Hip-Hop", bpm=100)  # another branch
    sugg = genres.track_genres(conn, slow)["suggestions"]
    assert [(s["name"], s["source"]) for s in sugg] == [("Snail House", "tempo")]
    assert genres.track_genres(conn, fast)["suggestions"] == []
    assert [s["name"] for s in genres.track_genres(conn, techno)["suggestions"]] == ["Snail House"]
    assert genres.track_genres(conn, electronic)["suggestions"] == []
    assert genres.track_genres(conn, hiphop)["suggestions"] == []
    # Suggestions don't filter; the review list shows them, one row per track.
    assert slow not in ids(conn, genres=[gid(conn, "Snail House")])
    listed = genres.suggestion_items(conn)
    assert {i["track_id"] for i in listed["items"]} == {slow, techno}
    assert listed["total"] == genres.suggestion_count(conn) == 2
    genres.set_track_genre(conn, [slow], gid(conn, "Snail House"), "rejected")
    assert genres.track_genres(conn, slow)["suggestions"] == []


def test_slow_house_of_an_older_tree_becomes_downtempo(
    conn: sqlite3.Connection, music: Path
) -> None:
    down, house = gid(conn, "Downtempo"), gid(conn, "House")

    def older() -> int:
        conn.execute("DELETE FROM settings WHERE key = ?", (genres.SLOW_KEY,))
        conn.execute("DELETE FROM genre_aliases WHERE alias_norm = 'slow house'")
        conn.commit()
        slow = genres.create(conn, "Slow House", [house])
        conn.execute("UPDATE genres SET created_by = 'seed' WHERE id = ?", (slow,))
        conn.commit()
        genres.set_mapping(conn, "tag", "Downtempo", [slow])
        return slow

    slow = older()
    tagged, mine, no = add(conn, music, "Downtempo"), add(conn, music, None), add(conn, music, None)
    genres.set_track_genre(conn, [mine], slow, "accepted")
    genres.set_track_genre(conn, [no], slow, "rejected")
    assert genres.drop_slow_house(conn) is True
    assert shown(conn, tagged) == {"Downtempo"} == shown(conn, mine)
    assert shown(conn, add(conn, music, "Slow House")) == {"Downtempo"}
    assert genres.load_tree(conn).parents[down] == {gid(conn, "Electronic")}  # not below House
    assert not conn.execute("SELECT 1 FROM track_genres WHERE track_id = ?", (no,)).fetchone()
    assert genres.drop_slow_house(conn) is False  # once: undoing it stays undone
    last = conn.execute("SELECT max(id) FROM genre_steps").fetchone()[0]
    genre_history.undo(conn, last)
    assert shown(conn, mine) == {"Slow House"} and genres.drop_slow_house(conn) is False


def test_a_slow_house_of_ones_own_stays(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM genre_aliases WHERE alias_norm = 'slow house'")
    conn.commit()
    own = genres.create(conn, "Slow House", [gid(conn, "House")])
    assert genres.drop_slow_house(conn) is False
    assert gid(conn, "Slow House") == own


def test_suggestions_by_genre(conn: sqlite3.Connection, music: Path) -> None:
    house, techno = gid(conn, "House"), gid(conn, "Techno")
    tracks = [add(conn, music, None) for _ in range(5)]

    def suggest(track: int, genre: int, source: str, sure: float) -> None:
        conn.execute(
            "INSERT INTO track_genres (track_id, genre_id, source, confidence, status, shown,"
            " created_at) VALUES (?, ?, ?, ?, 'review', 0, 'now')",
            (track, genre, source, sure),
        )

    for n, t in enumerate(tracks):
        suggest(t, house, "model", 0.5 + n / 10)
    suggest(tracks[0], house, "library", 0.95)  # a second hint for the same question
    suggest(tracks[0], techno, "model", 0.6)
    groups = [(g["name"], g["tracks"]) for g in genres.suggestion_groups(conn)]
    assert groups == [("House", 5), ("Techno", 1)]
    first = genres.suggestion_items(conn, house, limit=2)
    assert [(i["track_id"], i["source"]) for i in first["items"]] == [
        (tracks[0], "library"), (tracks[4], "model"),
    ]  # fmt: skip
    assert first["total"] == 5 and sorted(first["ids"]) == tracks
    rest = genres.suggestion_items(conn, house, limit=10, offset=2)
    assert [i["track_id"] for i in rest["items"]] == tracks[3:0:-1]


# ---------------------------------------------------------------------- filters


def test_filters(conn: sqlite3.Connection, music: Path) -> None:
    deep = add(conn, music, "Deep House")
    both = add(conn, music, "Deep House, Tech House")
    house = add(conn, music, "House")
    techno = add(conn, music, "Techno")
    none = add(conn, music, None)
    g = {n: gid(conn, n) for n in ("House", "Deep House", "Tech House", "Techno", "Electronic")}
    assert ids(conn, genres=[g["House"]]) == {deep, both, house}
    assert ids(conn, genres_only=[g["House"]]) == {house}
    assert ids(conn, genres=[g["House"]], genres_not=[g["Tech House"]]) == {deep, house}
    assert ids(conn, genre_none=True) == {none}
    assert ids(conn, genres=[g["Electronic"]]) == {deep, both, house, techno}
    tree = {n["name"]: n for n in genres.tree_payload(conn)["nodes"]}
    assert tree["House"]["tracks"] == 3  # `both` counts once
    assert tree["House"]["direct"] == 1
    top = {r["name"]: r["n"] for r in genres.top_level_counts(conn)}
    assert top == {"Electronic": 4}


# ---------------------------------------------------------------------- API


@pytest.fixture
def client(isolated_app_home: Path, tmp_path: Path) -> Iterator[tuple[TestClient, int]]:
    paths = AppPaths.default()
    music = tmp_path / "Lib"
    music.mkdir()
    c = open_database(paths.db_file)
    add_root(c, music)
    tid = insert_track(c, 1, write_file(music / "a.mp3", b"a"), root=music, title="A",
                       genre_tag="Elektronische Musik")  # fmt: skip
    c.commit()
    c.close()
    with TestClient(create_app(paths=paths), base_url=BASE) as cl:
        yield cl, tid


def test_api(client: tuple[TestClient, int]) -> None:
    c, tid = client
    tree = c.get("/api/genres").json()  # seeded at startup
    by_name = {n["name"]: n for n in tree["nodes"]}
    assert by_name["Electronic"]["tracks"] == 1 and tree["no_genre"] == 0
    house, deep = by_name["House"]["id"], by_name["Deep House"]["id"]
    loop = c.post(f"/api/genres/{house}/parents/{deep}", headers=WRITE)
    assert loop.status_code == 409 and loop.json()["detail"]["path"] == ["House", "Deep House"]
    new = c.post("/api/genres", headers=WRITE, json={"name": "Garbicz", "parents": [house]})
    assert new.status_code == 200, new.text
    body = {"track_ids": [tid], "genre_id": new.json()["id"], "verdict": "accepted"}
    r = c.put("/api/tracks/genres", headers=WRITE, json=body)
    assert r.json() == {"changed": 1}
    assert c.get(f"/api/tracks/{tid}/genres").json()["genres"][0]["name"] == "Garbicz"
    assert c.get("/api/tracks", params={"genre": str(house)}).json()["total"] == 1
    assert c.get("/api/tracks", params={"genre": str(deep)}).json()["total"] == 0
    assert c.get(f"/api/tracks/{tid}").json()["genre_names"] == "Garbicz"
    # Saved views from before M15 used the tag text.
    assert c.get("/api/tracks", params={"genre": "Elektronische Musik"}).json()["total"] == 1
    assert c.get("/api/genres/unmapped").json() == []
    detail = c.get(f"/api/genres/{deep}").json()
    assert detail["paths"] == [["Electronic", "House", "Deep House"]]
    assert c.get("/api/genres/99999").status_code == 404
    bad = c.post("/api/genres", headers=WRITE, json={"name": "deep  house"})
    assert bad.status_code == 400
    prev = c.post("/api/genre-map/preview", headers=WRITE,
                  json={"raw": "Elektronische Musik", "targets": [deep]})  # fmt: skip
    assert prev.json() == {"changed": 1}  # Deep House would join Garbicz (siblings)
    stats = c.get(f"/api/genres/{house}/stats").json()
    assert stats["tracks"] == 1 and stats["artists"] == []
    assert c.get(f"/api/genres/{deep}/stats", params={"only": True}).json()["tracks"] == 0
    assert c.get("/api/genres/suggestions").json() == {"items": [], "total": 0}


def test_universe_lists_every_track_once_per_genre(conn: sqlite3.Connection, music: Path) -> None:
    a = add(conn, music, "Deep House", bpm=122)
    b = add(conn, music, None)
    c = add(conn, music, "Minimal / Deep Tech")  # two genres: two stars
    u = genres.universe(conn)
    assert u["total"] == 4 and not u["sampled"]
    by_track: dict[int, list[int]] = {}
    for row in u["tracks"]:
        assert len(row) == 11 and row[10] is False
        by_track.setdefault(row[0], []).append(row[1])
    assert by_track[a] == [gid(conn, "Deep House")] and by_track[b] == [0]
    assert sorted(by_track[c]) == sorted(
        [gid(conn, "Minimal / Microhouse"), gid(conn, "Deep Tech")]
    )
    row_a = next(r for r in u["tracks"] if r[0] == a)
    assert row_a[3] == 122 and row_a[6].startswith("T")
    small = genres.universe(conn, limit=2)
    assert small["sampled"] and len(small["tracks"]) == 2 and small["total"] == 4
