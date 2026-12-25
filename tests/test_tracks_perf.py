"""M5 performance target: filtering/sorting a 50k-track library answers in < 300 ms."""

import os
import random
import time
from pathlib import Path

import pytest

from cratewise.core.stats import library_insights, library_stats
from cratewise.core.tracks import ALL_KEYS, TrackQuery, search_tracks
from cratewise.db import open_database

N_TRACKS = 50_000
LIMIT_S = 0.3
# Shared CI machines are slower and noisier than a desktop; they only get a sanity bound.
CI_FACTOR = 4 if os.environ.get("CI") else 1

WORDS = [
    "deep",
    "night",
    "house",
    "love",
    "dream",
    "sun",
    "city",
    "soul",
    "fire",
    "moon",
    "dance",
    "groove",
    "acid",
    "tribe",
]
EXTS = ["mp3", "mp3", "mp3", "wav", "flac", "aiff", "m4a"]
VERDICTS = ["ok", "ok", "ok", "low_bitrate", "fake_lossless", "suspicious", None]


@pytest.fixture(scope="module")
def big_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    db_file = tmp_path_factory.mktemp("perf") / "perf.sqlite3"
    conn = open_database(db_file)
    rnd = random.Random(5)
    conn.execute(
        "INSERT INTO library_roots (path, path_key, added_at) VALUES ('M:\\', 'm:\\', 'now')"
    )
    rows = []
    for i in range(N_TRACKS):
        artist = f"{rnd.choice(WORDS).title()} {rnd.choice(WORDS).title()} {i % 3000}"
        title = " ".join(rnd.choice(WORDS) for _ in range(3)).title()
        ext = rnd.choice(EXTS)
        path = f"M:\\{artist}\\{title} {i}.{ext}"
        rows.append(
            (
                1, path, path.lower(), f"{title} {i}.{ext}", ext, "present", artist, title,
                rnd.choice(["Original Mix", "Extended Mix", None]),
                round(rnd.uniform(90, 140), 2), rnd.choice(ALL_KEYS),
                int(ext in ("wav", "flac", "aiff")), rnd.choice(VERDICTS),
                rnd.randint(1990, 2026), rnd.randint(5, 80) * 1_000_000,
                rnd.uniform(150, 600), rnd.random(), 1_500_000_000_000_000_000 + i,
            )
        )  # fmt: skip
    conn.execute("BEGIN")
    conn.executemany(
        """INSERT INTO tracks (root_id, path, path_key, filename, ext, status, artist, title,
               mix, bpm, key_camelot, is_lossless, quality_verdict, year, size_bytes,
               duration_s, energy, mtime_ns)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.execute("COMMIT")
    conn.execute("ANALYZE")
    conn.close()
    return db_file


QUERIES = {
    "first page": TrackQuery(),
    "sort by bpm desc": TrackQuery(sort="bpm", desc=True),
    "sort by title, deep page": TrackQuery(sort="title", offset=40_000),
    "search": TrackQuery(q="deep hou"),
    "search + sort": TrackQuery(q="night", sort="bpm"),
    "bpm range + compatible key": TrackQuery(bpm_min=122, bpm_max=126, compatible_with=["8A"]),
    "lossless + verdict + year": TrackQuery(
        lossless=True, verdicts=["fake_lossless"], year_min=2010, sort="year"
    ),
    "not analyzed": TrackQuery(not_analyzed=True),
    "in duplicates": TrackQuery(in_duplicates=False, sort="size", desc=True),
}


@pytest.mark.parametrize("name", QUERIES)
def test_query_speed_50k(big_db: Path, name: str) -> None:
    conn = open_database(big_db)
    search_tracks(conn, QUERIES[name])  # warm the page cache, like a running app
    start = time.perf_counter()
    items, total = search_tracks(conn, QUERIES[name])
    elapsed = time.perf_counter() - start
    conn.close()
    assert total > 0 and items
    assert elapsed < LIMIT_S * CI_FACTOR, f"{name}: {elapsed * 1000:.0f} ms"


def test_stats_speed_50k(big_db: Path) -> None:
    conn = open_database(big_db)
    library_stats(conn)
    start = time.perf_counter()
    stats = library_stats(conn)
    elapsed = time.perf_counter() - start
    conn.close()
    assert stats["totals"]["tracks"] == N_TRACKS
    assert elapsed < 0.5 * CI_FACTOR, f"stats: {elapsed * 1000:.0f} ms"


def test_insights_speed_50k(big_db: Path) -> None:
    conn = open_database(big_db)
    library_insights(conn)
    start = time.perf_counter()
    ins = library_insights(conn)
    elapsed = time.perf_counter() - start
    conn.close()
    assert ins["health"]["tracks"] == N_TRACKS
    assert elapsed < 0.5 * CI_FACTOR, f"insights: {elapsed * 1000:.0f} ms"
