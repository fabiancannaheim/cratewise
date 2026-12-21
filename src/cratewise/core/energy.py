"""Energy (0-1), relative to the user's own library (docs/ANALYSIS.md).

tempo_key stores three raw ingredients per track; here each one is turned into a
percentile within the library (0 = lowest of all tracks, 1 = highest) and combined:

    energy = 0.5 * loudness + 0.3 * onset density + 0.2 * brightness

So 0.8 means "more energetic than ~80 % of your tracks", not an absolute value.
Recomputed after every analysis job, because adding tracks shifts the distribution.
"""

from __future__ import annotations

import sqlite3

import numpy as np
from numpy.typing import NDArray

from cratewise.db import transaction

WEIGHTS = {"rms_db": 0.5, "onset_density": 0.3, "brightness_hz": 0.2}


def percentiles(values: NDArray[np.float64]) -> NDArray[np.float64]:
    """Rank of each value in 0..1 (ties share the average rank)."""
    n = len(values)
    if n == 1:
        return np.array([0.5])
    order = values.argsort(kind="stable")
    ranks = np.empty(n)
    ranks[order] = np.arange(n)
    # Average ranks for ties.
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    sums = np.bincount(inverse, weights=ranks)
    ranks = (sums / counts)[inverse]
    return ranks / (n - 1)


def update_energy(conn: sqlite3.Connection) -> int:
    """Recompute `tracks.energy` for all tracks with tempo_key results. Returns count."""
    rows = conn.execute(
        """
        SELECT r.track_id,
               json_extract(r.extra, '$.energy_raw.rms_db') AS rms_db,
               json_extract(r.extra, '$.energy_raw.onset_density') AS onset_density,
               json_extract(r.extra, '$.energy_raw.brightness_hz') AS brightness_hz
        FROM analysis_runs r JOIN tracks t ON t.id = r.track_id
        WHERE r.analyzer = 'tempo_key' AND r.status = 'ok' AND r.extra IS NOT NULL
          AND t.status IN ('present', 'cloud_only')
        """
    ).fetchall()
    rows = [r for r in rows if all(r[k] is not None for k in WEIGHTS)]
    if not rows:
        return 0
    energy = np.zeros(len(rows))
    for key, weight in WEIGHTS.items():
        energy += weight * percentiles(np.array([float(r[key]) for r in rows]))
    with transaction(conn):
        conn.executemany(
            "UPDATE tracks SET energy = ? WHERE id = ?",
            [(round(float(e), 3), r["track_id"]) for e, r in zip(energy, rows, strict=True)],
        )
    return len(rows)
