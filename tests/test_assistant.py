"""What AI assistants see and may do (G7, D-124), through a real MCP client."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from cratewise.api.app import create_app
from cratewise.assistant_server import create
from cratewise.config import HOME_ENV, AppPaths
from cratewise.core import assistant, ear, genres, own_playlists, playlists, review
from cratewise.db import transaction
from tests.test_genre_hints import add, asked, conn, gid, hear  # noqa: F401 (fixture)

SECRET = "Geheim Ordner"
TOOLS = {
    "search_songs": True,
    "songs_that_sound_like": True,
    "list_genres": True,
    "taste_scales": True,
    "list_playlists": True,
    "read_playlist": True,
    "suggest_genre": False,
    "draft_playlist": False,
}


@pytest.fixture
def lib(conn: sqlite3.Connection) -> sqlite3.Connection:  # noqa: F811
    assistant.switch(conn, True)
    return conn


def file_of(conn: sqlite3.Connection) -> Path:  # noqa: F811
    return Path(conn.execute("PRAGMA database_list").fetchone()[2])


def call(conn: sqlite3.Connection, tool: str, **args: Any) -> tuple[bool, str]:  # noqa: F811
    """Did it work, and every word that came back."""

    async def go() -> tuple[bool, str]:
        async with Client(create(file_of(conn))) as c:
            r = await c.call_tool(tool, args)
            return not r.is_error, r.model_dump_json()

    return anyio.run(go)


def data(conn: sqlite3.Connection, tool: str, **args: Any) -> Any:  # noqa: F811
    ok, text = call(conn, tool, **args)
    assert ok, text
    return json.loads(text)["structured_content"]


def test_only_these_tools_exist(lib: sqlite3.Connection) -> None:
    """A new tool has to be thought about here. None deletes, moves, or answers a question."""

    async def go() -> dict[str, tuple[bool | None, bool | None]]:
        async with Client(create(file_of(lib))) as c:
            return {
                t.name: (t.annotations.read_only_hint, t.annotations.destructive_hint)
                for t in (await c.list_tools()).tools
                if t.annotations
            }

    got = anyio.run(go)
    assert {n: r for n, (r, _) in got.items()} == TOOLS
    assert all(destroys is False for n, (_, destroys) in got.items() if not TOOLS[n])


def test_off_from_the_start_and_at_once(conn: sqlite3.Connection) -> None:  # noqa: F811
    song = add(conn, "House")
    calls: dict[str, dict[str, Any]] = {
        "songs_that_sound_like": {"song": song},
        "read_playlist": {"playlist": 1},
        "suggest_genre": {"songs": [song], "genre": "House"},
        "draft_playlist": {"name": "X", "songs": [song]},
    }
    for tool in TOOLS:
        ok, text = call(conn, tool, **calls.get(tool, {}))
        assert not ok and "switched assistants off" in text
    assistant.switch(conn, True)
    assert data(conn, "search_songs")["total"] == 1
    assistant.switch(conn, False)
    assert not call(conn, "search_songs")[0]


def test_no_path_leaves(lib: sqlite3.Connection) -> None:
    a = add(lib, "House", title=None, artist="A")  # its only name is the file's
    b = add(lib, None, title="B", artist="A")
    for t, direction in ((a, 0), (b, 0)):
        hear(lib, t, direction)
    with transaction(lib):
        lib.execute(
            "UPDATE tracks SET path = ? || id || '.mp3', rel_path = ? || id, filename = ? || id,"
            " comment = ?",
            (f"C:\\{SECRET}\\", f"{SECRET}\\", f"{SECRET} ", f"{SECRET} comment"),
        )
    p = own_playlists.create(lib, "Mine", [a, b])
    calls: dict[str, dict[str, Any]] = {
        "songs_that_sound_like": {"song": a},
        "read_playlist": {"playlist": p},
        "suggest_genre": {"songs": [b], "genre": "Techno"},
        "draft_playlist": {"name": "X", "songs": [a, b]},
    }
    root = lib.execute("SELECT path FROM library_roots").fetchone()[0]
    for tool in TOOLS:
        ok, text = call(lib, tool, **calls.get(tool, {}))
        assert ok, text
        assert SECRET not in text and Path(root).parent.name not in text, tool
    assert set(data(lib, "search_songs")["songs"][0]) <= {
        "id", "artist", "title", "mix", "album", "label", "year", "genres", "bpm", "key",
        "energy_0_to_100", "length",
    }  # fmt: skip


def test_an_error_says_nothing_about_files(
    lib: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> Any:
        raise OSError(f"can't read C:\\{SECRET}\\x.mp3")

    monkeypatch.setattr(assistant, "genre_list", broken)
    ok, text = call(lib, "list_genres")
    assert not ok and SECRET not in text and "log" in text


def test_playlists_from_elsewhere_stay_hidden(lib: sqlite3.Connection) -> None:
    theirs = own_playlists.create(lib, "Spotify one", [add(lib, "House", title="From Spotify")])
    with transaction(lib):
        lib.execute("UPDATE playlists SET source = 'spotify' WHERE id = ?", (theirs,))
    mine = own_playlists.create(lib, "Mine", [add(lib, "House", title="Own")])
    assert [p["name"] for p in data(lib, "list_playlists")["playlists"]] == ["Mine"]
    assert data(lib, "read_playlist", playlist=mine)["songs"][0]["title"] == "Own"
    ok, text = call(lib, "read_playlist", playlist=theirs)
    assert not ok and "Spotify" not in text


def test_searching(lib: sqlite3.Connection) -> None:
    deep = add(lib, "Deep House", title="Blue", bpm=122.0)
    add(lib, "Techno", title="Red", bpm=135.0)
    assert [s["id"] for s in data(lib, "search_songs", genre="house")["songs"]] == [deep]
    assert data(lib, "search_songs", bpm_from=130)["total"] == 1
    assert data(lib, "search_songs", text="blue")["songs"][0]["bpm"] == 122
    assert "no genre called" in call(lib, "search_songs", genre="Schranzcore")[1]
    assert not call(lib, "search_songs", limit=5000)[0]
    assert "Camelot" in call(lib, "search_songs", mixes_with_key="H-Moll")[1]
    names = {g["name"] for g in data(lib, "list_genres")["genres"]}
    assert "Deep House" in names


def test_taste_scales(lib: sqlite3.Connection) -> None:
    a, b = add(lib, "House"), add(lib, "House")
    keys = {s["key"]: s["learned"] for s in data(lib, "taste_scales")["scales"]}
    assert keys["dark"] is False
    assert "hasn't been learned" in call(lib, "search_songs", taste_scale="dark")[1]
    assert "no taste scale" in call(lib, "search_songs", taste_scale="x' OR 1=1")[1]
    with transaction(lib):
        lib.execute(
            "INSERT INTO track_ears (scale, track_id, place)"
            " VALUES ('dark', ?, .2), ('dark', ?, .9)",
            (a, b),
        )
        lib.execute("INSERT INTO settings VALUES (?, '1')", (ear._setting("dark"),))
    got = data(lib, "search_songs", taste_scale="dark")["songs"]
    assert [s["id"] for s in got] == [b, a]
    got = data(lib, "search_songs", taste_scale="dark", least_first=True)["songs"]
    assert [s["id"] for s in got] == [a, b]


def test_a_genre_is_only_a_question(lib: sqlite3.Connection) -> None:
    song, no, said = (add(lib, "Electronic") for _ in range(3))
    house, deep = gid(lib, "House"), gid(lib, "Deep House")
    genres.set_track_genre(lib, [no], house, "rejected")
    genres.set_track_genre(lib, [said], gid(lib, "Techno"), "accepted")
    got = data(lib, "suggest_genre", songs=[song, no, said, 9999], genre="Deep House")
    assert got == {"waiting_on_review": 1, "left_out": 3}
    assert [n for n, _ in asked(lib, song)] == ["Deep House"]
    assert asked(lib, no) == asked(lib, said) == []
    shown = "SELECT genre_names FROM tracks WHERE id = ?"
    assert lib.execute(shown, (song,)).fetchone()[0] == "Electronic"
    genres.recompute(lib)  # a later analysis keeps the question
    q = next(q for q in review.questions(lib) if q["genre_id"] == deep)
    assert q["ids"] == [song] and q["why"][0]["source"] == "assistant"

    number = review.answer_genre(lib, deep, [], [song])
    assert number is not None and asked(lib, song) == []
    again = data(lib, "suggest_genre", songs=[song], genre="Deep House")
    assert again["waiting_on_review"] == 0  # a no is final
    review.undo(lib, number)
    assert [n for n, _ in asked(lib, song)] == ["Deep House"]
    kept = lib.execute("SELECT source FROM track_genres WHERE status = 'review'").fetchall()
    assert [r[0] for r in kept] == ["assistant"]


def test_a_playlist_is_only_a_draft(lib: sqlite3.Connection) -> None:
    a, b = add(lib, "House"), add(lib, "House")
    got = data(lib, "draft_playlist", name=" Warm  up ", songs=[b, a, b, 9999], why="Slow start")
    assert got == {"waiting_on_review": True, "songs": 2, "not_found": 1}
    assert playlists.list_playlists(lib) == []
    (d,) = assistant.drafts(lib)
    assert (d["name"], d["note"], [s["id"] for s in d["songs"]]) == (
        "Warm up",
        "Slow start",
        [b, a],
    )

    made = assistant.settle(lib, d["id"], True)
    assert made is not None and assistant.drafts(lib) == []
    assert data(lib, "read_playlist", playlist=made)["name"] == "Warm up"
    with pytest.raises(assistant.AssistantError):
        assistant.settle(lib, d["id"], True)
    assistant.ask_again(lib, d["id"])
    assert playlists.list_playlists(lib) == [] and len(assistant.drafts(lib)) == 1

    made = assistant.settle(lib, d["id"], True)
    assert made is not None
    own_playlists.add(lib, made, [add(lib, "House")])
    with pytest.raises(assistant.AssistantError, match="stays"):
        assistant.ask_again(lib, d["id"])
    assert len(playlists.list_playlists(lib)) == 1


def test_a_deleted_playlist_can_be_asked_again(lib: sqlite3.Connection) -> None:
    data(lib, "draft_playlist", name="X", songs=[add(lib, "House")])
    d = assistant.drafts(lib)[0]["id"]
    made = assistant.settle(lib, d, True)
    assert made is not None
    playlists.delete_playlist(lib, made)
    assistant.ask_again(lib, d)
    assistant.settle(lib, d, False)
    assistant.ask_again(lib, d)
    assert len(assistant.drafts(lib)) == 1


def test_there_is_a_limit(lib: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    song = add(lib, "Electronic")
    monkeypatch.setattr(assistant, "MOST_DRAFTS", 1)
    monkeypatch.setattr(assistant, "MOST_OPEN", 0)
    data(lib, "draft_playlist", name="X", songs=[song])
    assert "Too many" in call(lib, "draft_playlist", name="Y", songs=[song])[1]
    assert "Too many" in call(lib, "suggest_genre", songs=[song], genre="House")[1]


def test_the_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = AppPaths(tmp_path / "c", tmp_path / "d", tmp_path / "l")
    monkeypatch.setenv(HOME_ENV, str(tmp_path))
    with TestClient(create_app(paths=paths, start_jobs=False), base_url="http://127.0.0.1") as c:
        c.headers["X-Cratewise"] = "1"
        got = c.get("/api/assistants").json()
        assert got["on"] is False
        entry = got["setup"]["mcpServers"]["cratewise"]
        assert entry["args"][-1] == "assistant" and entry["env"] == {HOME_ENV: str(tmp_path)}
        assert c.put("/api/assistants", json={"on": True}).json() == {"on": True}
        assert c.get("/api/assistants").json()["on"] is True
        assert c.get("/api/assistants/drafts").json() == []
        assert c.post("/api/assistants/drafts/1", json={"take": True}).status_code == 409
        assert c.post("/api/assistants/drafts/1/undo").status_code == 409


def test_started_like_an_assistant_does(tmp_path: Path) -> None:
    """The program itself, over its input and output. Nothing but the protocol is printed."""
    env = {**os.environ, HOME_ENV: str(tmp_path)}

    async def go(mode: Any) -> tuple[str, str]:
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "cratewise", "assistant"], env=env
        )
        async with Client(stdio_client(params), mode=mode) as c:
            r = await c.call_tool("list_genres", {})
            return c.protocol_version, r.model_dump_json()

    for mode in ("legacy", "2026-07-28"):  # programs of before and after the new protocol
        version, text = anyio.run(go, mode)
        assert "no library yet" in text, version
