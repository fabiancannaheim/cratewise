"""Mood, time of day and set role. The heard values are made up; no models needed."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cratewise.analyzers.sound import SIZES, pack
from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import actions, genres, labels
from cratewise.core.explore import facets
from cratewise.core.sound import COLUMNS, Sound
from cratewise.core.tracks import TrackQuery, search_tracks
from cratewise.db import open_database, utc_now


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(tmp_path / "data" / "cratewise.sqlite3")
    c.execute("INSERT INTO library_roots (path, path_key, added_at) VALUES ('C:/m', 'm', 'x')")
    c.commit()
    genres.ensure_seeded(c)
    labels.ensure_seeded(c)
    return c


def add(conn: sqlite3.Connection, path: Path | None = None) -> int:
    n = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    p = str(path or f"C:/m/{n}.mp3")
    size = path.stat().st_size if path else 1
    mtime = path.stat().st_mtime_ns if path else 1
    cur = conn.execute(
        "INSERT INTO tracks (root_id, path, path_key, filename, ext, size_bytes, mtime_ns, status,"
        " title) VALUES (1, ?, ?, ?, 'mp3', ?, ?, 'present', ?)",
        (p, p.casefold(), Path(p).name, size, mtime, f"T{n}"),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def library(conn: sqlite3.Connection, n: int = 60) -> list[int]:
    """Tracks from calm, slow and bright to intense, fast and dark."""
    rng = np.random.default_rng(3)
    ids = []
    for i in range(n):
        up = i / (n - 1)
        themes = rng.uniform(0, 0.02, SIZES[2]).astype(np.float32)
        themes[labels.THEMES.index("dark")] = 0.2 * up
        themes[labels.THEMES.index("relaxing")] = 0.2 * (1 - up)
        heard = {c: 0.5 for c in COLUMNS} | {
            "arousal": 4 + 3 * up, "valence": 7 - 2 * up, "voice": 0.1, "mood_party": up,
            "mood_relaxed": 1 - up, "mood_happy": 1 - up,
        }  # fmt: skip
        s = Sound(heard, np.zeros(SIZES[0], np.float32), np.zeros(SIZES[1], np.float32), themes)
        tid = add(conn)
        conn.execute(
            f"UPDATE tracks SET energy = ?, bpm = ?, {', '.join(f'{c} = ?' for c in COLUMNS)}"
            " WHERE id = ?",
            (up, 110 + 20 * up, *(heard[c] for c in COLUMNS), tid),
        )
        conn.execute(
            "INSERT INTO track_blobs (track_id, name, data) VALUES (?, 'sound', ?)", (tid, pack(s))
        )
        ids.append(tid)
    conn.commit()
    return ids


def label(conn: sqlite3.Connection, name: str) -> int:
    return int(conn.execute("SELECT id FROM labels WHERE name = ?", (name,)).fetchone()[0])


def names(conn: sqlite3.Connection, tid: int, key: str) -> list[str]:
    return next(
        [x["name"] for x in s["labels"]] for s in labels.track_labels(conn, tid) if s["key"] == key
    )


def found(conn: sqlite3.Connection, *label_ids: int) -> set[int]:
    items, _ = search_tracks(conn, TrackQuery(feel=list(label_ids), limit=1000))
    return {t["id"] for t in items}


def test_every_rule_names_something_that_exists() -> None:
    assert len(labels.THEMES) == SIZES[2]
    known = {*labels.THEMES, *labels._COLUMNS}
    for s in labels.SETS:
        for x in s.labels:
            assert {n.lstrip("~") for n in x.rule} <= known, x.name


def test_guesses_compare_with_the_rest_of_the_library(conn: sqlite3.Connection) -> None:
    ids = library(conn)
    assert labels.guess(conn) > 30
    assert names(conn, ids[0], "time") == ["Morning"]
    assert names(conn, ids[-1], "role") == ["Peak"]
    assert "Dark" in names(conn, ids[-1], "mood")
    for t in ids:
        assert len(names(conn, t, "time")) <= 1 and len(names(conn, t, "role")) <= 1
        assert len(names(conn, t, "mood")) <= 2
    before = conn.execute("SELECT track_id, label_id, confidence FROM track_labels").fetchall()
    labels.guess(conn)
    after = conn.execute("SELECT track_id, label_id, confidence FROM track_labels").fetchall()
    assert sorted(map(tuple, before)) == sorted(map(tuple, after))


def test_too_few_or_unheard_tracks_get_no_guess(conn: sqlite3.Connection) -> None:
    assert labels.guess(conn) == 0
    library(conn, 10)
    assert labels.guess(conn) == 0


def test_the_users_word_wins_and_survives_guessing_again(conn: sqlite3.Connection) -> None:
    ids = library(conn)
    labels.guess(conn)
    last = ids[-1]
    labels.set_label(conn, [last], label(conn, "Closing"), "accepted")  # replaces the guess
    labels.set_label(conn, [last], label(conn, "Dark"), "rejected")
    labels.set_label(conn, [last], label(conn, "Warm"), "accepted")
    for _ in range(2):
        assert names(conn, last, "role") == ["Closing"]
        mood = names(conn, last, "mood")
        assert "Dark" not in mood and mood[0] == "Warm"
        labels.guess(conn)
    labels.set_label(conn, [last], label(conn, "Closing"), None)
    assert names(conn, last, "role") == ["Peak"]


def test_filter_any_within_a_list_and_every_list(conn: sqlite3.Connection) -> None:
    a, b, c = add(conn), add(conn), add(conn)
    warm, dark, night = label(conn, "Warm"), label(conn, "Dark"), label(conn, "Night")
    labels.set_label(conn, [a, b], warm, "accepted")
    labels.set_label(conn, [c], dark, "accepted")
    labels.set_label(conn, [b, c], night, "accepted")
    assert found(conn, warm) == {a, b}
    assert found(conn, warm, dark) == {a, b, c}
    assert found(conn, warm, night) == {b}
    assert found(conn, 9999) == set()  # a saved view with a deleted label finds nothing
    n = {f["value"]: f["n"] for f in facets(conn, TrackQuery(feel=[warm]))["feel"]}
    # The mood chart ignores its own choice, the time chart doesn't.
    assert n == {warm: 2, dark: 1, night: 1}


def test_own_tags_any_of_them_or_all(conn: sqlite3.Connection) -> None:
    a, b, c = add(conn), add(conn), add(conn)
    organic, ethnic = labels.add(conn, "own", "organic"), labels.add(conn, "own", "ethnic")
    warm = label(conn, "Warm")
    labels.set_label(conn, [a, b], organic, "accepted")
    labels.set_label(conn, [b, c], ethnic, "accepted")
    labels.set_label(conn, [a, c], warm, "accepted")

    def every(*ids: int) -> set[int]:
        items, _ = search_tracks(conn, TrackQuery(feel=list(ids), feel_all=True, limit=1000))
        return {t["id"] for t in items}

    assert found(conn, organic, ethnic) == {a, b, c}
    assert every(organic, ethnic) == {b}
    assert every(organic, warm) == {a}
    assert every(warm, label(conn, "Dark")) == {a, c}  # only own tags are asked for together
    assert every(organic, ethnic, warm) == set()


def test_what_was_said_before_can_be_put_back(conn: sqlite3.Connection) -> None:
    a, b, c = add(conn), add(conn), add(conn)
    tag = labels.add(conn, "own", "organic")
    labels.set_label(conn, [a], tag, "accepted")
    labels.set_label(conn, [b], tag, "rejected")
    assert labels.said(conn, [a, b, c], tag) == {"accepted": [a], "rejected": [b]}


def test_own_tags_come_to_a_library_that_has_the_other_lists(conn: sqlite3.Connection) -> None:
    labels.add(conn, "own", "organic")
    conn.execute("DELETE FROM label_sets WHERE key = 'own'")  # as before own tags
    conn.commit()
    labels.ensure_seeded(conn)
    labels.ensure_seeded(conn)
    assert [(s["key"], len(s["labels"]) > 0) for s in labels.lists(conn)] == [
        ("mood", True), ("time", True), ("role", True), ("own", False)
    ]  # fmt: skip


def test_guessing_leaves_own_tags_alone(conn: sqlite3.Connection) -> None:
    ids = library(conn)
    tag = labels.add(conn, "own", "Dark")  # named like a mood that is guessed
    labels.set_label(conn, ids[:2], tag, "accepted")
    labels.guess(conn)
    assert found(conn, tag) == set(ids[:2])


def test_editing_the_lists(conn: sqlite3.Connection) -> None:
    tid = add(conn)
    own = labels.add(conn, "mood", "  Kiesgrube  open air ")
    assert labels.lists(conn)[0]["labels"][-1]["name"] == "Kiesgrube open air"
    labels.set_label(conn, [tid], own, "accepted")
    with pytest.raises(labels.LabelError, match="already"):
        labels.add(conn, "mood", "WARM")
    with pytest.raises(labels.LabelError):
        labels.rename(conn, own, " ")
    labels.move(conn, own, -1)
    assert labels.lists(conn)[0]["labels"][-2]["id"] == own
    labels.delete(conn, own)
    assert names(conn, tid, "mood") == []
    labels.ensure_seeded(conn)  # a deleted label doesn't come back
    assert conn.execute("SELECT 1 FROM labels WHERE id = ?", (own,)).fetchone() is None
    with pytest.raises(LookupError):
        labels.rename(conn, own, "x")


def test_a_renamed_label_is_still_guessed(conn: sqlite3.Connection) -> None:
    ids = library(conn)
    labels.rename(conn, label(conn, "Peak"), "Prime time")
    labels.guess(conn)
    assert names(conn, ids[-1], "role") == ["Prime time"]


def cleanup(conn: sqlite3.Connection, tmp_path: Path, n: int = 1) -> tuple[int, list[int], int]:
    """A kept file, n copies of it, and their duplicate group."""
    music = tmp_path / "music"
    music.mkdir()
    root = (str(music), str(music).casefold())
    conn.execute("UPDATE library_roots SET path = ?, path_key = ?", root)
    ids = []
    for name in ("keep.mp3", *(f"extra{i}.mp3" for i in range(n))):
        (music / name).write_bytes(name.encode() * 50)
        ids.append(add(conn, music / name))
    gid = conn.execute(
        "INSERT INTO duplicate_groups (kind, confidence, keeper_track_id, status, created_at,"
        " updated_at) VALUES ('same_audio', 1, ?, 'open', ?, ?)", (ids[0], utc_now(), utc_now()),
    ).lastrowid  # fmt: skip
    conn.executemany(
        "INSERT INTO duplicate_members (group_id, track_id, score) VALUES (?, ?, 1)",
        [(gid, t) for t in ids],
    )
    conn.commit()
    return ids[0], ids[1:], int(gid or 0)


def quarantine(conn: sqlite3.Connection, ids: list[int], gid: int) -> str:
    plan = actions.plan_quarantine(conn, ids, groups=[gid])
    actions.record_plan(conn, plan)
    actions.apply_batch(conn, plan.batch_id)
    return plan.batch_id


def genre(conn: sqlite3.Connection, name: str) -> int:
    return int(conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()[0])


def shown_genres(conn: sqlite3.Connection, tid: int) -> str | None:
    row = conn.execute("SELECT genre_names FROM tracks WHERE id = ?", (tid,)).fetchone()
    return None if row[0] is None else str(row[0])


@pytest.mark.parametrize("how", ["merge", "delete"])
def test_an_own_genre_outlives_the_undo_when_genres_are_merged(
    conn: sqlite3.Connection, tmp_path: Path, how: str
) -> None:
    keep, (extra,), gid = cleanup(conn, tmp_path)
    house, deep = genre(conn, "House"), genre(conn, "Deep House")
    genres.set_track_genre(conn, [keep], deep, "accepted")
    genres.set_track_genre(conn, [extra], house, "accepted")
    batch = quarantine(conn, [extra], gid)
    if how == "merge":
        genres.merge(conn, deep, house)
    else:
        genres.delete(conn, deep, "up")
    actions.undo(conn, batch)
    assert shown_genres(conn, keep) == "House"


def test_an_inherited_genre_respects_the_kept_files_no(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    keep, (extra,), gid = cleanup(conn, tmp_path)
    genres.set_track_genre(conn, [keep], genre(conn, "House"), "rejected")
    genres.set_track_genre(conn, [extra], genre(conn, "Deep House"), "accepted")
    quarantine(conn, [extra], gid)
    assert shown_genres(conn, keep) is None


def test_undo_of_one_copy_keeps_what_the_other_copy_said(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    keep, (a, b), gid = cleanup(conn, tmp_path, 2)
    labels.set_label(conn, [a, b], label(conn, "Warm"), "accepted")
    first = quarantine(conn, [a], gid)
    second = quarantine(conn, [b], gid)
    actions.undo(conn, first)
    assert names(conn, keep, "mood") == ["Warm"]
    actions.undo(conn, second)
    assert names(conn, keep, "mood") == []


def test_duplicate_cleanup_keeps_labels_and_genres_and_undo_takes_them_back(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    keep, (extra,), gid = cleanup(conn, tmp_path)
    (house,) = conn.execute("SELECT id FROM genres WHERE name = 'House'").fetchone()
    warm, dark = label(conn, "Warm"), label(conn, "Dark")
    labels.set_label(conn, [extra], warm, "accepted")
    labels.set_label(conn, [extra], dark, "accepted")
    labels.set_label(conn, [keep], dark, "rejected")  # the kept file has its own answer
    genres.set_track_genre(conn, [extra], house, "accepted")
    batch = quarantine(conn, [extra], gid)
    assert names(conn, keep, "mood") == ["Warm"]
    q = "SELECT genre_names FROM tracks WHERE id = ?"
    assert conn.execute(q, (keep,)).fetchone()[0] == "House"
    actions.undo(conn, batch)
    assert names(conn, keep, "mood") == []
    assert conn.execute(q, (keep,)).fetchone()[0] is None
    assert names(conn, extra, "mood") == ["Warm", "Dark"]
    assert conn.execute(q, (extra,)).fetchone()[0] == "House"


def test_api(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path / "data", tmp_path / "logs")
    app = create_app(paths=paths)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Cratewise": "1"}) as client:
        sets = client.get("/api/labels").json()
        assert [s["key"] for s in sets] == ["mood", "time", "role", "own"]
        first = sets[0]["labels"][0]["id"]
        r = client.post("/api/labels", json={"list": "mood", "name": "Raw"})
        assert r.status_code == 201 and r.json()[0]["labels"][-1]["name"] == "Raw"
        assert client.post("/api/labels", json={"list": "mood", "name": "raw"}).status_code == 400
        assert client.post("/api/labels", json={"list": "x", "name": "y"}).status_code == 404
        assert client.patch(f"/api/labels/{first}", json={"move": 1}).status_code == 200
        assert client.delete(f"/api/labels/{first}").status_code == 200
        assert client.delete(f"/api/labels/{first}").status_code == 404
        assert client.get("/api/tracks/1/labels").status_code == 404
        body = {"track_ids": [1], "label_id": first, "verdict": "accepted"}
        assert client.put("/api/tracks/labels", json=body).status_code == 404
