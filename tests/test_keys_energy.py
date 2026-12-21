import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from cratewise.core import keys
from cratewise.core.energy import percentiles, update_energy
from cratewise.db import open_database, utc_now


@pytest.mark.parametrize(
    ("pitch", "minor", "camelot", "open_key", "name"),
    [
        (9, True, "8A", "1m", "A minor"),
        (0, False, "8B", "1d", "C major"),
        (6, True, "11A", "4m", "F# minor"),
        (1, False, "3B", "8d", "Db major"),
        (3, True, "2A", "7m", "Eb minor"),
        (2, True, "7A", "12m", "D minor"),
    ],
)
def test_key_tables(pitch: int, minor: bool, camelot: str, open_key: str, name: str) -> None:
    assert keys.camelot(pitch, minor) == camelot
    assert keys.open_key(camelot) == open_key
    assert keys.key_name(pitch, minor) == name
    assert keys.from_camelot(camelot) == (pitch, minor)


@pytest.mark.parametrize(
    ("text", "camelot"),
    [
        ("Am", "8A"),
        ("A minor", "8A"),
        ("8A", "8A"),
        ("08A", "8A"),
        ("1m", "8A"),
        ("1d", "8B"),
        ("C", "8B"),
        ("Cmaj", "8B"),
        ("F#m", "11A"),
        ("Gbm", "11A"),
        ("Bb", "6B"),
        ("Ebmin", "2A"),
        ("F♯m", "11A"),
        ("12B", "12B"),
        ("", None),
        ("H", None),
        ("Hello", None),
        (None, None),
    ],
)
def test_parse_key(text: str | None, camelot: str | None) -> None:
    assert keys.parse_key(text) == camelot


def test_compatible() -> None:
    assert keys.compatible("8A", "8A")
    assert keys.compatible("8A", "9A")
    assert keys.compatible("12A", "1A")
    assert keys.compatible("8A", "8B")
    assert not keys.compatible("8A", "10A")
    assert not keys.compatible("8A", "9B")


# ---------------------------------------------------------------------- energy


def test_percentiles() -> None:
    assert percentiles(np.array([3.0, 1.0, 2.0])).tolist() == [1.0, 0.0, 0.5]
    assert percentiles(np.array([1.0, 1.0, 2.0])).tolist() == [0.25, 0.25, 1.0]
    assert percentiles(np.array([5.0])).tolist() == [0.5]


def test_update_energy(tmp_path: Path) -> None:
    conn: sqlite3.Connection = open_database(tmp_path / "db.sqlite3")
    conn.execute(
        "INSERT INTO library_roots (id, path, path_key, added_at) VALUES (1, 'M', 'm', ?)",
        (utc_now(),),
    )
    raw = {1: (-20.0, 1.0, 1000.0), 2: (-10.0, 3.0, 3000.0), 3: (-15.0, 2.0, 2000.0)}
    for tid, (rms, onset, bright) in raw.items():
        conn.execute(
            "INSERT INTO tracks (id, root_id, path, path_key) VALUES (?, 1, ?, ?)",
            (tid, f"M/{tid}", f"m/{tid}"),
        )
        extra = json.dumps(
            {"energy_raw": {"rms_db": rms, "onset_density": onset, "brightness_hz": bright}}
        )
        conn.execute(
            "INSERT INTO analysis_runs (track_id, analyzer, version, status, extra) "
            "VALUES (?, 'tempo_key', 1, 'ok', ?)",
            (tid, extra),
        )
    assert update_energy(conn) == 3
    energy = dict(conn.execute("SELECT id, energy FROM tracks").fetchall())
    assert energy == {1: 0.0, 2: 1.0, 3: 0.5}
