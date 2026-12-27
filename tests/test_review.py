"""Review as questions, and an undo that restores exactly (U9, D-063)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths
from cratewise.core import genres, identify, online, review, values
from cratewise.core.library import add_root
from cratewise.db import open_database, transaction
from tests.cleanup_helpers import insert_track, write_file

BASE = "http://127.0.0.1:8765"
WRITE = {"X-Cratewise": "1"}


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = open_database(AppPaths.default().db_file)
    (tmp_path / "Music").mkdir()
    add_root(c, tmp_path / "Music")
    genres.ensure_seeded(c)
    return c


def add(conn: sqlite3.Connection, name: str, **fields: Any) -> int:
    root = Path(conn.execute("SELECT path FROM library_roots").fetchone()[0])
    path = write_file(root / f"{name}.mp3", name.encode())
    return insert_track(conn, 1, path, root=root, **{"artist": "Âme", "title": name, **fields})


def genre(conn: sqlite3.Connection, name: str) -> int:
    return int(conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()[0])


def hint(conn: sqlite3.Connection, gid: int, *tracks: int) -> None:
    conn.executemany(
        "INSERT INTO track_genres (track_id, genre_id, source, raw_name, confidence, status,"
        " created_at) VALUES (?, ?, 'library', 'artist', 0.7, 'review', 'x')",
        [(t, gid) for t in tracks],
    )


def state(conn: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    """Everything an answer may change."""
    return {
        t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3")]
        for t in ("track_genres", "track_values", "identifications")
    } | {
        "tracks": [
            tuple(r)
            for r in conn.execute(
                "SELECT id, artist, title, mix, album, label, year, genre_names, value_sources"
                " FROM tracks ORDER BY id"
            )
        ]
    }


def found(conn: sqlite3.Connection, tid: int, field: str, value: str, source: str = "copy",
          confidence: float = 0.9) -> int:  # fmt: skip
    values.add_found(conn, tid, field, value, source, "review", confidence)
    return int(conn.execute("SELECT MAX(id) FROM track_values").fetchone()[0])


def test_inner_transaction_takes_back_only_itself(conn: sqlite3.Connection) -> None:
    with transaction(conn):
        conn.execute("INSERT INTO settings (key, value) VALUES ('outer', '1')")
        with pytest.raises(RuntimeError), transaction(conn):
            conn.execute("INSERT INTO settings (key, value) VALUES ('inner', '1')")
            raise RuntimeError
    assert [r[0] for r in conn.execute("SELECT key FROM settings WHERE key IN ('outer', 'inner')")]\
        == ["outer"]  # fmt: skip


def test_genre_answer_and_undo(conn: sqlite3.Connection) -> None:
    deep, tech = genre(conn, "Deep House"), genre(conn, "Tech House")
    a, b, c = (add(conn, n) for n in "abc")
    genres.set_track_genre(conn, [b], tech, "rejected")  # an earlier word of the user's
    hint(conn, deep, a, b, c)
    before = state(conn)
    [q] = review.questions(conn)
    assert (q["key"], q["name"], sorted(q["ids"])) == (f"genre:{deep}", "Deep House", [a, b, c])
    assert q["why"] == [{"source": "library", "raw_name": "artist", "n": 3}]
    assert [i["id"] for i in review.items(conn, q["key"], [c, a])] == [c, a]

    number = review.answer_genre(conn, deep, [a, b], [c])
    assert number is not None
    names = dict(conn.execute("SELECT id, genre_names FROM tracks").fetchall())
    assert names[a] == "Deep House" and "Deep House" in names[b] and names[c] is None
    assert review.questions(conn) == []
    assert review.last_answer(conn) == {
        "id": number, "kind": "genre", "songs": 3,
        "created_at": conn.execute("SELECT created_at FROM review_answers").fetchone()[0],
    }  # fmt: skip

    assert review.undo(conn, number) == {"restored": 3, "skipped": 0}
    assert state(conn) == before
    with pytest.raises(review.ReviewError):
        review.undo(conn, number)
    assert review.last_answer(conn) is None


def test_undo_leaves_later_changes_alone(conn: sqlite3.Connection) -> None:
    deep, tech = genre(conn, "Deep House"), genre(conn, "Tech House")
    a, b = add(conn, "a"), add(conn, "b")
    hint(conn, deep, a, b)
    number = review.answer_genre(conn, deep, [a, b], [])
    assert number is not None
    genres.set_track_genre(conn, [b], tech, "accepted")
    assert review.undo(conn, number) == {"restored": 1, "skipped": 1}
    names = dict(conn.execute("SELECT id, genre_names FROM tracks").fetchall())
    assert names[a] is None and "Deep House" in names[b] and "Tech House" in names[b]


def test_a_song_settled_elsewhere_is_left_alone(conn: sqlite3.Connection) -> None:
    deep, techno = genre(conn, "Deep House"), genre(conn, "Techno")
    a, b = add(conn, "a"), add(conn, "b")
    hint(conn, deep, a)
    hint(conn, techno, b)
    assert review.answer_genre(conn, deep, [a, b], []) is not None  # b isn't asked about here
    names = dict(conn.execute("SELECT id, genre_names FROM tracks").fetchall())
    assert names == {a: "Deep House", b: None}
    assert review.answer_genre(conn, deep, [a], []) is None


def test_undo_when_the_genre_or_song_is_gone(conn: sqlite3.Connection) -> None:
    mine = genres.create(conn, "Rave Tools")
    gid = mine if isinstance(mine, int) else genre(conn, "Rave Tools")
    a, b = add(conn, "a"), add(conn, "b")
    hint(conn, gid, a, b)
    number = review.answer_genre(conn, gid, [], [a, b])
    assert number is not None
    conn.execute("DELETE FROM tracks WHERE id = ?", (b,))
    genres.delete(conn, gid)
    review.undo(conn, number)  # no crash, nothing half-restored
    assert conn.execute("SELECT COUNT(*) FROM track_genres").fetchone()[0] == 0


def test_details_are_grouped_and_undone(conn: sqlite3.Connection) -> None:
    a, b, c = add(conn, "a"), add(conn, "b", label="Old"), add(conn, "c")
    va = found(conn, a, "label", "Innervisions")
    found(conn, a, "label", "Innervisions Records")  # second choice for the same detail
    found(conn, a, "year", "2005")
    found(conn, b, "label", "Kompakt")
    found(conn, c, "album", "Maybe", "llm", 0.3)
    before = state(conn)
    qs = {q["key"]: q for q in review.questions(conn)}
    assert set(qs) == {"detail:copy:fill", "detail:copy:change", "detail:llm:check"}
    assert qs["detail:copy:fill"]["fields"] == [
        {"label": "Label", "n": 1},
        {"label": "Year", "n": 1},
    ]
    [item] = review.items(conn, "detail:copy:change", [a, b])
    assert item["id"] == b and item["values"][0]["now"] == "Old"
    assert [q["ids"] for q in review.questions(conn, "album")] == [[c]]

    number = review.answer_details(conn, "detail:copy:fill", [a], [])
    assert number is not None
    t = conn.execute("SELECT label, year FROM tracks WHERE id = ?", (a,)).fetchone()
    assert tuple(t) == ("Innervisions", 2005)
    assert conn.execute("SELECT status FROM track_values WHERE id = ?", (va,)).fetchone()[0]\
        == "accepted"  # fmt: skip
    no = review.answer_details(conn, "detail:copy:change", [], [b])
    assert no is not None
    assert conn.execute("SELECT label FROM tracks WHERE id = ?", (b,)).fetchone()[0] == "Old"
    assert review.answer_details(conn, "detail:copy:change", [b], []) is None  # nothing left
    assert review.undo(conn, no)["restored"] == review.undo(conn, number)["restored"] == 1
    assert state(conn) == before


def _ident(conn: sqlite3.Connection, tid: int) -> None:
    cand = '[{"mbid": "m1", "title": "Rej", "verdict": "pass"}, {"mbid": "m2", "verdict": "no"}]'
    conn.execute(
        "INSERT INTO identifications (track_id, state, recording_mbid, reason, candidates,"
        " looked_up_at) VALUES (?, 'review', 'm1', 'Two versions fit', ?, 'x')",
        (tid, cand),
    )


def test_recordings_answer_copies_together_and_undo(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    a, b = add(conn, "a"), add(conn, "b")
    _ident(conn, a)
    _ident(conn, b)
    values.add_found(conn, a, "album", "Earlier", identify.SOURCE, "auto", 0.8)
    values.refresh_shown(conn, [a])
    before = state(conn)
    [q] = review.questions(conn)
    assert q == {"key": f"recording:{a}", "kind": "recording", "ids": [a, b]}
    item = review.items(conn, q["key"], [a, b])[0]
    assert item["reason"] == "Two versions fit" and [c["mbid"] for c in item["candidates"]] == [
        "m1"
    ]

    def accept(client: Any, data_dir: Path, ids: list[int], mbid: str) -> int:
        """Answers for the first song, then the service fails."""
        with transaction(conn):
            identify.drop_found(conn, ids[0])
            identify.write_values(conn, ids[0], {"label": ["Innervisions"]}, 1.0, mbid)
            conn.execute(
                "UPDATE identifications SET state = 'accepted' WHERE track_id = ?", (ids[0],)
            )
            values.refresh_shown(conn, [ids[0]])
        raise online.OnlineError("MusicBrainz doesn't answer.")

    monkeypatch.setattr(identify, "accept", accept)
    with pytest.raises(online.OnlineError):
        review.answer_recording(conn, tmp_path, lambda: None, [a, b], "m1")  # type: ignore[arg-type,return-value]
    assert conn.execute("SELECT label FROM tracks WHERE id = ?", (a,)).fetchone()[0]\
        == "Innervisions"  # fmt: skip
    last = review.last_answer(conn)
    assert last is not None and last["songs"] == 1
    review.undo(conn, last["id"])
    assert state(conn) == before

    none = review.answer_recording(conn, tmp_path, lambda: None, [a, b], None)  # type: ignore[arg-type,return-value]
    assert none is not None and review.questions(conn) == []
    assert review.undo(conn, none)["restored"] == 2
    assert state(conn) == before


def test_api(conn: sqlite3.Connection) -> None:
    deep = genre(conn, "Deep House")
    a, b = add(conn, "a"), add(conn, "b")
    hint(conn, deep, a, b)
    v = found(conn, a, "label", "Innervisions")
    before = state(conn)
    with TestClient(create_app(paths=AppPaths.default()), base_url=BASE) as c:

        def post(path: str, **body: Any) -> Any:
            return c.post(f"/api/review/{path}", headers=WRITE, json=body)

        data = c.get("/api/review/questions").json()
        assert [q["kind"] for q in data["questions"]] == ["genre", "detail"]
        assert data["last"] is None
        assert len(post("items", key=f"genre:{deep}", ids=[a, b]).json()) == 2
        numbers = [
            post("answer", kind="genre", genre_id=deep, yes=[a], no=[b]).json()["answer"],
            post("answer", kind="values", accept=[v]).json()["answer"],
        ]
        assert c.get("/api/review/questions").json()["last"]["id"] == numbers[1]
        assert post("answer", kind="genre", yes=[a]).status_code == 400
        assert post("answer", kind="genre", genre_id=999_999, yes=[a]).json() == {"answer": None}
        assert post("answer", kind="detail").status_code == 400
        assert post("answer", kind="recording", no=[a]).json() == {"answer": None}
        # A new program start: the answers are still there to take back.
    with TestClient(create_app(paths=AppPaths.default()), base_url=BASE) as c:
        for n in reversed(numbers):
            r = c.post("/api/review/undo", headers=WRITE, json={"answer": n})
            assert r.json() == {"restored": 1 if n == numbers[1] else 2, "skipped": 0}
        assert c.post("/api/review/undo", headers=WRITE, json={"answer": n}).status_code == 409
    assert state(conn) == before
