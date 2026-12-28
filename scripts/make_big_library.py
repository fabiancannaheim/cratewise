"""Make a big made-up library, to see how the pages cope with thousands of tracks.

    uv run scripts/make_demo_library.py --reset     (first: the small demo library)
    uv run scripts/make_big_library.py              (then: .demo/run/home-big)

It copies the demo library's database and repeats its rows: about 8,000 tracks, many genre
suggestions, duplicates, issues, playlists and old actions. No music files are made, so
playing and analyzing don't work there; it is only for looking (`npm run shots -- --big`)
and for the browser tests of long lists.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sqlite3
import sys
from pathlib import Path

from make_demo_library import friend_file

from cratewise.core import friends, genres, labels, share, traits
from cratewise.db import open_database, transaction

RUN = Path(__file__).resolve().parent.parent / ".demo" / "run"
STEP = 1000  # copy k of a track has the id of the original + k * STEP
WHEN = "2026-01-01T12:00:00+00:00"
MOODS = ["Warm-up", "Peak time", "Closing", "Sunrise", "Rooftop", "Basement", "Terrace", "B2B"]
PLACES = ["Zürich", "Berlin", "Lisbon", "Festival", "Radio show", "New in May", "Old favourites"]
ACTIONS = [("quarantine", "Exact copies"), ("quarantine", "Low quality"), ("tidy", "Tidy folders")]


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def repeat(conn: sqlite3.Connection, table: str, k: int, changes: dict[str, str]) -> None:
    """Insert every original row once more; `changes`: column -> SQL for its new value."""
    names = columns(conn, table)
    key = "group_id" if table == "duplicate_members" else "id"
    key = key if key in names else "track_id"
    values = ", ".join(changes.get(n, n) for n in names)
    conn.execute(
        f"INSERT INTO {table} ({', '.join(names)}) SELECT {values} FROM {table} WHERE {key} < ?",
        (STEP,),
    )


def grow(conn: sqlite3.Connection, copies: int) -> None:
    for k in range(1, copies + 1):
        off = k * STEP
        track = {"track_id": f"track_id + {off}"}
        own = {"id": f"id + {off}", **track}
        repeat(conn, "tracks", k, {
            "id": f"id + {off}", "path": f"path || '.{k}'", "path_key": f"path_key || '.{k}'",
            "rel_path": f"'Crate {k:02}/' || rel_path", "content_hash": f"content_hash || '{k}'",
            "title": f"title || ' {k + 1}'", "artist": f"artist || ' {chr(65 + k % 26)}{k}'",
            "bpm": f"bpm + {k % 7 - 3}",
        })  # fmt: skip
        repeat(conn, "track_genres", k, track)
        repeat(conn, "track_labels", k, track)
        repeat(conn, "issues", k, own)
        repeat(conn, "duplicate_groups", k, {
            "id": f"id + {off}", "keeper_track_id": f"keeper_track_id + {off}",
        })  # fmt: skip
        repeat(conn, "duplicate_members", k, {**track, "group_id": f"group_id + {off}"})
        repeat(conn, "track_values", k, {
            **own, "source_ref": f"iif(source = 'copy', source_ref + {off}, source_ref)",
        })  # fmt: skip


def ask_genres(conn: sqlite3.Connection, rng: random.Random) -> None:
    """Genre questions: a few genres with hundreds of tracks, many with only some. Like real
    ones they are for tracks without a genre, so a recount keeps them."""
    ids = [
        r[0] for r in conn.execute("SELECT DISTINCT child_id FROM genre_parents ORDER BY child_id")
    ]
    weights = [1 / (i + 1) for i in range(len(ids))]
    tracks = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present'")]
    for tid in rng.sample(tracks, 1500):
        conn.execute("UPDATE tracks SET genre_tag = NULL WHERE id = ?", (tid,))
        conn.execute("DELETE FROM track_genres WHERE track_id = ?", (tid,))
        conn.execute(
            "INSERT INTO track_genres (track_id, genre_id, source, raw_name, confidence, status,"
            " shown, created_at) VALUES (?, ?, 'library', ?, ?, 'review', 0, ?)",
            (tid, rng.choices(ids, weights)[0], rng.choice(("sound", "sound", "artist", "label")),
             round(rng.uniform(0.4, 0.95), 2), WHEN),
        )  # fmt: skip
    genres.recompute(conn)


def ask_recordings(conn: sqlite3.Connection, rng: random.Random) -> None:
    rows = conn.execute(
        "SELECT id, artist, title, duration_s FROM tracks WHERE artist NOT NULL ORDER BY id"
    ).fetchall()
    for tid, artist, title, length in rng.sample(rows, 300):
        found = [
            {"mbid": f"00000000-0000-4000-8000-{tid:08}{i:04}", "title": name, "artist": artist,
             "duration_s": (length or 300) + 7 * i, "score": 0.8 - 0.1 * i, "diff_s": 7 * i,
             "names_agree": i == 0, "verdict": "pass"}
            for i, name in enumerate((title, f"{title} (Extended)", f"{title} (Dub)"))
        ]  # fmt: skip
        conn.execute(
            "INSERT INTO identifications (track_id, state, recording_mbid, score, via, reason,"
            " candidates, looked_up_at) VALUES (?, 'review', ?, 0.8, 'acoustid', ?, ?, ?)",
            (tid, found[0]["mbid"], "Several recordings sound the same", json.dumps(found), WHEN),
        )


def add_playlists(conn: sqlite3.Connection, rng: random.Random) -> None:
    tracks = conn.execute(
        "SELECT id, artist, title, mix, duration_s FROM tracks WHERE title NOT NULL"
        " AND artist NOT NULL AND status = 'present' ORDER BY id"
    ).fetchall()
    for n in range(80):
        source = "own" if n % 2 else "spotify"
        name = f"{MOODS[n % len(MOODS)]} {PLACES[n % len(PLACES)]} {2017 + n % 10}"
        size = 900 if n < 2 else rng.randint(12, 140)
        pid = conn.execute(
            "INSERT INTO playlists (source, source_id, name, track_count, imported_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (source, f"big{n}", name, size, WHEN),
        ).lastrowid
        for pos, (tid, artist, title, mix, length) in enumerate(rng.sample(tracks, size)):
            gone = source == "spotify" and rng.random() < 0.3
            conn.execute(
                "INSERT INTO playlist_items (playlist_id, position, artist, artists, title, mix,"
                " duration_s, track_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, pos, artist, json.dumps([artist]), f"{title} lost" if gone else title, mix,
                 length, tid if source == "own" else None),
            )  # fmt: skip


def add_history(conn: sqlite3.Connection) -> None:
    for n in range(60):
        action, label = ACTIONS[n % len(ACTIONS)]
        batch, when = f"big-{n:03}", f"2026-{n % 12 + 1:02}-{n % 28 + 1:02}T20:00:00+00:00"
        conn.execute(
            "INSERT INTO action_batches (batch_id, action, label, created_at) VALUES (?, ?, ?, ?)",
            (batch, action, label, when),
        )
        conn.executemany(
            "INSERT INTO action_log (batch_id, action, track_id, src_path, dst_path, status,"
            " created_at, size_bytes) VALUES (?, ?, ?, ?, ?, 'applied', ?, 9000000)",
            [(batch, action, t, f"Crate/{t}.mp3", f"Moved/{t}.mp3", when)
             for t in range(1, 100)] * (5 if n == 0 else 1),
        )  # fmt: skip
        conn.execute(
            "INSERT INTO jobs (kind, params, status, total, done, created_at, started_at,"
            " finished_at) VALUES ('scan', '{}', 'completed', 8000, 8000, ?, ?, ?)",
            (when, when, when),
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--copies", type=int, default=80, help="how often each track is repeated")
    args = parser.parse_args(argv)
    small, big = RUN / "home-view", RUN / "home-big"
    if not small.is_dir():
        sys.exit("Make the demo library first: uv run scripts/make_demo_library.py --reset")
    if big.exists():
        shutil.rmtree(big)
    shutil.copytree(small, big)
    conn = open_database(big / "data" / "cratewise.sqlite3")
    rng = random.Random(7)
    genres.ensure_seeded(conn)  # what the app does when it starts
    labels.ensure_seeded(conn)
    with transaction(conn):
        grow(conn, args.copies)
        ask_genres(conn, rng)
        ask_recordings(conn, rng)
        add_playlists(conn, rng)
        add_history(conn)
    traits.update(conn)
    file = RUN / f"Lena{share.SUFFIX}"
    friend_file(
        file, "Lena with the enormous record collection from the old harbour", 50_000, "b", conn
    )
    friends.load(conn, file)
    n = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    conn.close()
    print(f"Big library ready: {n:,} tracks in {big}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
