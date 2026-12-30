"""M5 performance target: filtering/sorting a 50k-track library answers in < 300 ms."""

import os
import random
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest

from cratewise.core import anatomy, dimensions, ear, genres, labels, picture
from cratewise.core.explore import facets, song_map
from cratewise.core.stats import library_insights, library_stats
from cratewise.core.tracks import ALL_KEYS, TrackQuery, search_tracks
from cratewise.db import open_database

N_TRACKS = 50_000
LIMIT_S = 0.3
# Shared CI machines are slower and noisier than a desktop; they only get a sanity bound.
CI_FACTOR = 4 if os.environ.get("CI") else 1


def timed[T](run: Callable[[], T]) -> tuple[T, float]:
    """Result and seconds of the best of three runs, after one to warm the page cache.
    The best run shows what the code needs; the others show what else the PC was doing."""
    result = run()
    best = float("inf")
    for _ in range(3):
        start = time.perf_counter()
        result = run()
        best = min(best, time.perf_counter() - start)
    return result, best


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
# Genre tags like the test copy (M15): mostly the catch-all, some real ones, some none.
GENRE_TAGS = ["Elektronische Musik"] * 6 + [None, None, "Deep House", "Tech House",
    "Melodic House & Techno", "Organic House / Downtempo", "Afro House", "Indie Dance",
    "Deep House, Organic House", "Mystery Genre"]  # fmt: skip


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
                rnd.choice(GENRE_TAGS),
            )
        )  # fmt: skip
    conn.execute("BEGIN")
    conn.executemany(
        """INSERT INTO tracks (root_id, path, path_key, filename, ext, status, artist, title,
               mix, bpm, key_camelot, is_lossless, quality_verdict, year, size_bytes,
               duration_s, energy, mtime_ns, genre_tag)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.execute("COMMIT")
    start = time.perf_counter()
    genres.ensure_seeded(conn)  # seeds the tree and resolves all 50k tracks' genres
    print(f"genre recompute 50k: {time.perf_counter() - start:.1f} s")
    labels.ensure_seeded(conn)
    ids = [r[0] for r in conn.execute("SELECT id FROM labels")]
    conn.executemany(
        "INSERT OR IGNORE INTO track_labels (track_id, label_id, source, confidence, status,"
        " shown, created_at) VALUES (?, ?, 'rule', 0.7, 'auto', 1, 'now')",
        [(t, rnd.choice(ids)) for t in range(1, N_TRACKS + 1) for _ in range(4)],
    )
    conn.executemany(  # two attributes taught by ear
        "INSERT INTO track_ears (scale, track_id, place) VALUES (?, ?, ?)",
        [(s, t, rnd.random()) for s in ("dark", "own1") for t in range(1, N_TRACKS + 1)],
    )
    conn.commit()
    conn.execute("ANALYZE")
    conn.close()
    return db_file


QUERIES = {
    "first page": TrackQuery(),
    "sort by bpm desc": TrackQuery(sort="bpm", desc=True),
    "sort by title, deep page": TrackQuery(sort="title", offset=40_000),
    "sort by an attribute, shown": TrackQuery(sort="dim_dark", desc=True, show=["dark", "swing"]),
    "sort by an attribute, deep page": TrackQuery(sort="dim_swing", offset=40_000),
    "sort by ear, shown": TrackQuery(sort="dim_ear_dark", desc=True, show=["ear_own1"]),
    "two filters by ear": TrackQuery(dims=[("ear_dark", 0.8, None), ("ear_own1", None, 0.5)]),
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
    (items, total), elapsed = timed(lambda: search_tracks(conn, QUERIES[name]))
    conn.close()
    assert total > 0 and items
    assert elapsed < LIMIT_S * CI_FACTOR, f"{name}: {elapsed * 1000:.0f} ms"


def test_stats_speed_50k(big_db: Path) -> None:
    conn = open_database(big_db)
    stats, elapsed = timed(lambda: library_stats(conn))
    conn.close()
    assert stats["totals"]["tracks"] == N_TRACKS
    assert elapsed < 0.5 * CI_FACTOR, f"stats: {elapsed * 1000:.0f} ms"


def test_insights_speed_50k(big_db: Path) -> None:
    conn = open_database(big_db)
    ins, elapsed = timed(lambda: library_insights(conn))
    conn.close()
    assert ins["health"]["tracks"] == N_TRACKS
    assert elapsed < 0.5 * CI_FACTOR, f"insights: {elapsed * 1000:.0f} ms"


def _gid(conn: object, name: str) -> int:
    import sqlite3

    assert isinstance(conn, sqlite3.Connection)
    return int(conn.execute("SELECT id FROM genres WHERE name = ?", (name,)).fetchone()[0])


def test_genre_filters_and_tree_speed_50k(big_db: Path) -> None:
    conn = open_database(big_db)
    house, deep, tech = (_gid(conn, n) for n in ("House", "Deep House", "Tech House"))
    queries = {
        "house and below": TrackQuery(genres=[house]),
        "only deep house, by bpm": TrackQuery(genres_only=[deep], sort="bpm"),
        "house but not tech house": TrackQuery(genres=[house], genres_not=[tech]),
        "no genre": TrackQuery(genre_none=True),
        "sort by genre": TrackQuery(sort="genre"),
        "sort by public genre": TrackQuery(sort="genre_public"),
    }
    for name, q in queries.items():
        (items, total), elapsed = timed(partial(search_tracks, conn, q))
        assert total > 0 and items, name
        assert elapsed < LIMIT_S * CI_FACTOR, f"{name}: {elapsed * 1000:.0f} ms"
    tree, elapsed = timed(lambda: genres.tree_payload(conn))
    conn.close()
    assert tree["total"] == N_TRACKS
    assert elapsed < LIMIT_S * CI_FACTOR, f"genre tree: {elapsed * 1000:.0f} ms"


def test_two_layers_speed_50k(big_db: Path) -> None:
    """My ears, the world and where they part ways (D-128), with 5,000 songs of my own word."""
    conn = open_database(big_db)
    mine = _gid(conn, "Downtempo")
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO track_genres (track_id, genre_id, source, status, shown, created_at)"
        " SELECT id, ?, 'user', 'accepted', 1, '2026' FROM tracks ORDER BY id LIMIT 5000",
        (mine,),
    )
    world, tree_s = timed(lambda: genres.tree_payload(conn, "public"))
    parts, compare_s = timed(lambda: genres.compare_layers(conn))
    detail, detail_s = timed(lambda: genres.genre_detail(conn, mine))
    conn.rollback()
    conn.close()
    assert world["total"] == N_TRACKS and detail["address"]["by"] == "name"
    assert sum(parts[k] for k in ("same", "close", "different", "only_mine")) == 5000
    for name, s in {"the world": tree_s, "compare": compare_s, "a genre": detail_s}.items():
        assert s < LIMIT_S * CI_FACTOR, f"{name}: {s * 1000:.0f} ms"


def test_chart_counts_speed_50k(big_db: Path) -> None:
    """The Library's charts follow every filter change, so they have to keep up."""
    conn = open_database(big_db)
    house = _gid(conn, "House")
    for name, q in {
        "everything": TrackQuery(),
        "tempo": TrackQuery(bpm_min=122, bpm_max=126),
        "genre and search": TrackQuery(genres=[house], q="night"),
        "moods": TrackQuery(feel=[1, 2, 12]),
    }.items():
        counts, elapsed = timed(partial(facets, conn, q))
        assert counts["total"] > 0, name
        assert elapsed < 0.5 * CI_FACTOR, f"charts, {name}: {elapsed * 1000:.0f} ms"
        dots, elapsed = timed(partial(song_map, conn, q))
        assert dots["dots"], name
        assert elapsed < LIMIT_S * CI_FACTOR, f"song map, {name}: {elapsed * 1000:.0f} ms"
    conn.close()


def test_landscape_speed_50k(big_db: Path) -> None:
    """The first picture on the Overview, and the same one for one genre."""
    conn = open_database(big_db)
    house = _gid(conn, "House")
    for name, q in {"all": TrackQuery(), "house": TrackQuery(genres=[house])}.items():
        land, elapsed = timed(partial(dimensions.land, conn, q, "bpm", "energy"))
        assert land["cells"], name
        assert elapsed < LIMIT_S * CI_FACTOR, f"{name}: {elapsed * 1000:.0f} ms"
    # What was learned by ear stands in a table of its own; two of them at once are rare.
    for other, limit in {"bpm": LIMIT_S, "ear_own1": 0.5}.items():
        land, elapsed = timed(partial(dimensions.land, conn, TrackQuery(), "ear_dark", other))
        assert land["missing"] == 0
        assert elapsed < limit * CI_FACTOR, f"by ear, {other}: {elapsed * 1000:.0f} ms"
    conn.close()


def test_anatomy_speed_50k(big_db: Path) -> None:
    """Every attribute of every song at once."""
    conn = open_database(big_db)
    got, elapsed = timed(partial(anatomy.anatomy, conn, TrackQuery()))
    assert got["dims"]
    assert elapsed < 1.5 * CI_FACTOR, f"{elapsed * 1000:.0f} ms"
    conn.close()


def test_ear_speed_50k(big_db: Path) -> None:
    """The next two songs come at once; learning may take a moment."""
    conn = open_database(big_db)
    conn.execute("UPDATE tracks SET duration_s = 300 WHERE duration_s IS NULL OR duration_s < 60")
    conn.commit()
    for _ in range(45):
        a, b = (s["id"] for s in ear.ask(conn, "peak")["pair"])
        ear.answer(conn, "peak", a, b, "left" if a % 7 > b % 7 else "right")
    _, elapsed = timed(partial(ear.ask, conn, "peak"))
    assert elapsed < 0.15 * CI_FACTOR, f"{elapsed * 1000:.0f} ms"
    got, elapsed = timed(partial(ear.result, conn, "peak"))
    assert got["ready"]
    assert elapsed < 3 * CI_FACTOR, f"{elapsed * 1000:.0f} ms"
    conn.close()


def test_picture_speed_50k(big_db: Path) -> None:
    """The landscape for others, in all its views at once."""
    conn = open_database(big_db)
    got, elapsed = timed(partial(picture.collect, conn, picture.Wish()))
    assert got["views"]
    assert elapsed < 1.5 * CI_FACTOR, f"{elapsed * 1000:.0f} ms"
    conn.close()
