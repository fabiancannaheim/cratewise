"""AI gap filler (M16, D-050): only for picked tracks, only as suggestions, sources checked
by Cratewise, never into the home network, never over the monthly limit. No paid calls:
everything runs against tests/fake_anthropic.py."""

from __future__ import annotations

import contextlib
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cratewise.api.app import create_app
from cratewise.config import AppPaths, Config, OnlineConfig, save_config
from cratewise.core import gapfill, keystore, online, values, webcheck
from cratewise.core.library import add_root
from cratewise.db import open_database
from tests.cleanup_helpers import insert_track, write_file
from tests.fake_anthropic import FakeAnthropic, fact, message, serve

SECRET = "sk-ant-SECRET-1"
ON = OnlineConfig(anthropic=True)
WRITE = {"X-Cratewise": "1"}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeAnthropic]:
    with serve() as f:
        monkeypatch.setattr(gapfill, "ANTHROPIC_URL", f.root)
        monkeypatch.setattr(gapfill.Anthropic, "retries", 0)
        monkeypatch.setenv(keystore.env_name("anthropic"), SECRET)
        # The fake pages live on this computer, which the real check refuses.
        monkeypatch.setattr(webcheck, "public", lambda address: True)
        monkeypatch.setattr(webcheck, "PORTS", {None, 80, 443, f.port})
        yield f


@pytest.fixture
def paths() -> AppPaths:
    return AppPaths.default()


@pytest.fixture
def conn(paths: AppPaths) -> Iterator[sqlite3.Connection]:
    c = open_database(paths.db_file)
    yield c
    c.close()


@pytest.fixture
def add(conn: sqlite3.Connection, tmp_path: Path) -> Any:
    root = tmp_path / "music"
    root.mkdir()
    rid = add_root(conn, str(root)).id

    def make(name: str = "secret file name.mp3", **f: Any) -> int:
        row = {"artist": "Ada Moon", "title": "Glass Tide", "duration_s": 361.0, **f}
        return insert_track(conn, rid, write_file(root / name, name.encode()), root, **row)

    return make


def suggestions(conn: sqlite3.Connection, tid: int) -> dict[str, sqlite3.Row]:
    return {
        r["field"]: r for r in conn.execute("SELECT * FROM track_values WHERE track_id = ?", (tid,))
    }


def test_facts_become_suggestions_with_a_checked_source(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any
) -> None:
    tid = add()
    url = fake.page(
        "/r",
        "<h1>Ada Moon – Glass&nbsp;Tide</h1><p>Released by <b>Tidal Works</b>, cat. TW-014</p>",
    )
    fake.answers = [message([
        fact("label", "found", "Tidal Works", url, "Released by Tidal Works"),
        fact("catalog_no", "found", "TW-014", url, "Catalogue number: TW-014"),  # not on the page
        fact("year", "not_found"),
    ])]  # fmt: skip
    out = gapfill.run(conn, ON, [tid])
    assert (out["asked"], out["suggestions"], out["confirmed"], out["not_found"]) == (1, 2, 1, 1)
    got = suggestions(conn, tid)
    assert {f: r["status"] for f, r in got.items()} == {"label": "review", "catalog_no": "review"}
    assert got["label"]["confidence"] == gapfill.CONFIRMED
    assert got["catalog_no"]["confidence"] == gapfill.UNCONFIRMED
    assert got["label"]["url"] == url and got["label"]["quote"] == "Released by Tidal Works"
    # Never used on its own.
    assert conn.execute("SELECT label FROM tracks WHERE id = ?", (tid,)).fetchone()[0] is None
    values.decide(conn, [got["label"]["id"]], accept=True)
    shown = conn.execute("SELECT label FROM tracks WHERE id = ?", (tid,)).fetchone()[0]
    assert shown == "Tidal Works"


def test_an_answered_question_isnt_paid_for_twice(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any
) -> None:
    tid = add()
    fake.answers = [message([fact(f, "not_found") for f in gapfill.FIELDS])]
    gapfill.run(conn, ON, [tid])
    assert gapfill.run(conn, ON, [tid])["asked"] == 0
    assert len(fake.requests) == 1
    gapfill.forget(conn)
    assert len(gapfill.questions(conn, [tid])) == 1
    assert gapfill.spent_this_month(conn) > 0  # the bill isn't forgotten

    fake.answers = [message([fact(f, "not_found") for f in gapfill.FIELDS])]
    gapfill.run(conn, ON, [tid])
    values.forget_source(conn, "llm")  # the button in Settings -> found details
    assert len(gapfill.questions(conn, [tid])) == 1


def test_only_missing_or_disputed_facts_are_asked(conn: sqlite3.Connection, add: Any) -> None:
    full = add("a.mp3", label="L", catalog_no="C1", year=2001)
    part = add("b.mp3", title="Other", label="L", year=2001)
    untitled = add("c.mp3", title=None)
    own = add("d.mp3", title="Mine", label="L", year=2001)
    values.set_user_value(conn, [own], "catalog_no", "")  # "there is none"
    disputed = add("e.mp3", title="Two years", label="L", catalog_no="C2")
    for source, year in (("copy", "1999"), ("discogs", "2001")):
        values.add_found(conn, disputed, "year", year, source, "review")
    asked = gapfill.questions(conn, [full, part, untitled, own, disputed])
    assert [(q.track_ids, q.request.fields) for q in asked] == [
        ([part], ("catalog_no",)),
        ([disputed], ("year",)),
    ]
    assert asked[1].request.conflicts == {"year": ["1999", "2001"]}


def test_copies_are_asked_once(conn: sqlite3.Connection, fake: FakeAnthropic, add: Any) -> None:
    a, b = add("a.mp3"), add("b.flac", artist="ADA MOON")
    fake.answers = [message([fact("label", "uncertain", "Tidal Works")])]
    gapfill.run(conn, ON, [a, b])
    assert len(fake.requests) == 1
    assert suggestions(conn, a)["label"]["value"] == suggestions(conn, b)["label"]["value"]


def test_sound_facts_and_nonsense_are_dropped() -> None:
    rows = [
        {"field": "bpm", "status": "found", "value": "128", "url": "", "quote": ""},
        fact("year", "found", "around 2001"),
        fact("label", "found", "x" * 300),
        fact("catalog_no", "found", "A1", "javascript:alert(1)", "A1"),
        fact("catalog_no", "found", "A2"),
        "junk",
    ]
    import json

    got = {f.field: f for f in gapfill.parse_facts(json.dumps({"facts": rows}), gapfill.FIELDS)}
    assert set(got) == {"year", "label", "catalog_no"}
    assert got["year"].state == got["label"].state == "not_found"
    assert (got["catalog_no"].value, got["catalog_no"].url) == ("A1", "")
    with pytest.raises(gapfill.NoAnswer):
        gapfill.parse_facts("I think it's 2001", gapfill.FIELDS)


def test_what_is_sent(conn: sqlite3.Connection, fake: FakeAnthropic, add: Any) -> None:
    fake.answers = [message([])]
    gapfill.run(conn, ON, [add(label="Tidal Works")])
    sent = str(fake.requests[0])
    assert (
        "Glass Tide" in sent
        and "secret file name" not in sent
        and str(Path("music", "x"))[:-1] not in sent
    )
    assert [t["name"] for t in fake.requests[0]["tools"]] == ["web_search"]
    assert fake.requests[0]["tools"][0]["max_uses"] == 3
    log = [dict(r) for r in conn.execute("SELECT * FROM request_log")]
    assert log[0]["service"] == "anthropic" and SECRET not in str(log)


def test_costs_come_from_the_reported_numbers(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any
) -> None:
    fake.answers = [message([], searches=2, tokens=(10_000, 1_000))]
    gapfill.run(conn, ON, [add()])
    row = conn.execute("SELECT * FROM ai_spending").fetchone()
    assert (row["searches"], row["input_tokens"], row["output_tokens"]) == (2, 10_000, 1_000)
    assert row["usd"] == pytest.approx(0.02 + 0.001 + 0.0005)


def test_a_paused_answer_is_continued_and_both_parts_are_counted(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any
) -> None:
    tid = add()
    fake.answers = [
        message("…", stop="pause_turn", searches=2),
        message([fact("label", "uncertain", "Tidal Works")], searches=1),
    ]
    out = gapfill.run(conn, ON, [tid])
    assert out["suggestions"] == 1
    assert [m["role"] for m in fake.requests[1]["messages"]] == ["user", "assistant"]
    assert fake.requests[1]["messages"][1]["content"][3]["content"][0]["encrypted_content"] == "abc"
    assert conn.execute("SELECT searches FROM ai_spending").fetchone()[0] == 3


def test_the_monthly_limit_stops_a_run(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any
) -> None:
    tids = [add(f"{i}.mp3", title=f"Song {i}") for i in range(3)]
    fake.answers = [message([], searches=97) for _ in tids]  # 0.97 dollars each
    out = gapfill.run(conn, OnlineConfig(anthropic=True, ai_monthly_usd=1), tids)
    assert out["asked"] == 1 and "limit" in out["stopped"]
    assert len(fake.requests) == 1
    # Last month's bill doesn't count.
    conn.execute("UPDATE ai_spending SET at = '2020-01-31T10:00:00Z'")
    assert gapfill.spent_this_month(conn) == 0


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_an_unusable_answer_is_paid_but_can_be_asked_again(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any, stop: str
) -> None:
    tid = add()
    fake.answers = [message([fact("label", "found", "Wrong")], stop=stop)]
    out = gapfill.run(conn, ON, [tid])
    assert out["failed"] == 1 and not suggestions(conn, tid)
    assert gapfill.spent_this_month(conn) > 0
    assert len(gapfill.questions(conn, [tid])) == 1


def test_a_timeout_counts_as_spent(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import anthropic

    ai = gapfill.Anthropic(SECRET)

    def slow(**_: Any) -> Any:
        raise anthropic.APITimeoutError(request=None)  # type: ignore[arg-type]

    monkeypatch.setattr(ai._client.messages, "create", slow)
    monkeypatch.setattr(gapfill, "filler", lambda: ai)
    assert gapfill.run(conn, ON, [add()])["failed"] == 1
    row = conn.execute("SELECT usd, assumed FROM ai_spending").fetchone()
    assert (row["usd"], row["assumed"]) == (pytest.approx(ai.most_usd), 1)


@pytest.mark.parametrize(
    ("status", "text", "says"),
    [(401, "bad", "accept the key"), (400, "Your credit balance is too low", "no credit"),
     (429, "slow", "limit"), (400, "web search is not enabled", "not enabled")],
)  # fmt: skip
def test_account_problems_stop_the_run(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any, status: int, text: str, says: str
) -> None:
    tids = [add(f"{i}.mp3", title=f"Song {i}") for i in range(3)]
    fake.answers, fake.error_text = [status] * 3, text
    with pytest.raises(gapfill.AiError, match=says):
        gapfill.run(conn, ON, tids)
    assert len(fake.requests) == 1


def test_three_failures_in_a_row_stop_the_run(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any
) -> None:
    tids = [add(f"{i}.mp3", title=f"Song {i}") for i in range(5)]
    fake.answers = [500] * 5
    out = gapfill.run(conn, ON, tids)
    assert out["failed"] == 3 and out["stopped"]


def test_nothing_is_sent_when_off_or_without_a_key(
    conn: sqlite3.Connection, fake: FakeAnthropic, add: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    tid = add()
    with pytest.raises(online.ServiceOff):
        gapfill.run(conn, OnlineConfig(), [tid])
    monkeypatch.delenv(keystore.env_name("anthropic"))
    monkeypatch.setattr(keystore, "get_key", lambda name: None)
    with pytest.raises(gapfill.AiError, match="Settings"):
        gapfill.run(conn, ON, [tid])
    assert not fake.requests


# ---------------------------------------------------------------------- the page check


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1",
     "fe80::1%eth0", "fd00::1", "::ffff:192.168.1.1", "64:ff9b::c0a8:101", "2002:c0a8:101::1",
     "224.0.0.1", "nonsense"],
)  # fmt: skip
def test_home_network_addresses_are_not_public(address: str) -> None:
    assert not webcheck.public(address)


def test_public_addresses_are() -> None:
    assert webcheck.public("93.184.216.34") and webcheck.public("2606:2800:220:1::1")


@pytest.mark.parametrize(
    "url",
    ["file:///C:/x", "javascript:alert(1)", "ftp://a.com/x", "http://a.com:8080/", "//a.com",
     "https://me:pw@a.com/", "https://a.com/\nx", "", None, "http://[bad"],
)  # fmt: skip
def test_only_plain_web_addresses(url: Any) -> None:
    assert webcheck.web_url(url) is None


def test_this_computer_is_never_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    with serve() as f:
        url = f.page("/admin", "secret")
        monkeypatch.setattr(webcheck, "PORTS", {None, 80, 443, f.port})
        assert webcheck.fetch_text(url) is None
        assert webcheck.fetch_text(url.replace("127.0.0.1", "localhost")) is None
        assert not f.fetched  # refused before the request was sent


def test_a_page_cant_redirect_somewhere_else(fake: FakeAnthropic) -> None:
    fake.pages["/go"] = (302, {"Location": "http://127.0.0.1:9/admin"}, b"")
    fake.pages["/ok"] = (302, {"Location": "/target"}, b"")
    fake.page("/target", "hello")
    assert webcheck.fetch_text(fake.root + "/go") is None
    assert webcheck.fetch_text(fake.root + "/ok") == "hello"


def test_scripts_and_files_dont_count_as_page_text(fake: FakeAnthropic) -> None:
    url = fake.page("/s", "<script>var x='Tidal Works'</script><p>Nothing</p>")
    assert not webcheck.contains(webcheck.fetch_text(url) or "", "Tidal Works")
    assert webcheck.fetch_text(fake.page("/x", "x", "application/pdf")) is None


def test_the_quote_must_be_about_this_track(fake: FakeAnthropic) -> None:
    url = fake.page("/o", "Another song. Released by Tidal Works")
    f = gapfill.Fact("label", "found", "Tidal Works", url, "Released by Tidal Works")
    assert not gapfill.confirmed(f, "Glass Tide", webcheck.fetch_text)
    assert gapfill.confirmed(f, "Another Song", webcheck.fetch_text)


def test_a_hostile_page_cant_freeze_the_app() -> None:
    started = time.process_time()  # not the clock: other tests may keep the PC busy
    for nasty in (
        "<script " * 300_000,
        "<" * 3_000_000,
        "<script>" * 300_000,
        "</script" * 300_000,
    ):
        webcheck.page_text(nasty)
    assert time.process_time() - started < 20  # about 2 s; hours if it weren't one pass


def test_page_text() -> None:
    page = (
        "<p>A &amp; B</p><SCRIPT>no</SCRIPT ><style>no</style><!-- no -->"
        "<scripted>yes</scripted> 1 < 2"
    )
    assert webcheck.plain(webcheck.page_text(page)) == "a b yes 1 2"


def test_a_dripping_page_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    import threading

    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]

    def drip() -> None:
        peer, _ = server.accept()
        with peer, contextlib.suppress(OSError):
            peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n")
            for _ in range(100):
                peer.sendall(b"x")
                time.sleep(0.1)

    threading.Thread(target=drip, daemon=True).start()
    monkeypatch.setattr(webcheck, "public", lambda address: True)
    monkeypatch.setattr(webcheck, "PORTS", {port})
    monkeypatch.setattr(webcheck, "TOTAL_S", 0.5)
    started = time.monotonic()
    assert webcheck.fetch_text(f"http://127.0.0.1:{port}/") is None
    assert time.monotonic() - started < 3
    server.close()


def test_the_home_network_isnt_even_contacted(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def never(*_: Any, **__: Any) -> Any:
        raise AssertionError("connected")

    monkeypatch.setattr(socket, "create_connection", never)
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda *_a, **_k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.1", 443))],
    )  # fmt: skip
    assert webcheck.fetch_text("https://router.example.com/") is None


def test_an_unexpected_error_after_sending_counts_as_spent(
    conn: sqlite3.Connection, add: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken:
        model, typical_usd, most_usd = "x", 0.02, 0.1

        def ask(self, request: Any, usage: Any) -> Any:
            raise ValueError("odd answer")

    monkeypatch.setattr(gapfill, "filler", Broken)
    with pytest.raises(ValueError, match="odd"):
        gapfill.run(conn, ON, [add()])
    assert gapfill.spent_this_month(conn) == pytest.approx(0.1)


def test_the_margin_covers_the_dearest_answer() -> None:
    ai = gapfill.Anthropic
    requests = 1 + ai.max_resumes
    dearest = ai.max_searches * ai._search_usd + requests * (
        100_000 * ai._token_usd[0] + ai.max_tokens * ai._token_usd[1]
    )
    assert ai.most_usd >= dearest


# ---------------------------------------------------------------------- the API


def test_api(paths: AppPaths, fake: FakeAnthropic, conn: sqlite3.Connection, add: Any) -> None:
    tid = add()
    save_config(Config(online=ON), paths.config_file)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765", headers=WRITE) as c:
        st = c.get("/api/ai").json()
        assert st["enabled"] and st["key"] == "env" and SECRET not in str(st)
        assert "anthropic" not in c.get("/api/online").json()["keys"]
        est = c.post("/api/ai/estimate", json={"track_ids": [tid]}).json()
        assert est["questions"] == 1 and est["typical_usd"] == pytest.approx(0.02)
        assert not fake.requests
        assert c.post("/api/ai/check").json()["ok"]
        fake.answers = [401]
        assert c.post("/api/ai/check").status_code == 400
        assert c.delete("/api/ai").status_code == 200
        bad = c.put("/api/settings", json={"online": {"ai_monthly_usd": -1}})
        assert bad.status_code == 400
