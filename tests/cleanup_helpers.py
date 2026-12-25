"""Small helpers shared by the cleanup tests (duplicates, issues, actions, API)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from cratewise.analyzers.fingerprint import to_blob
from cratewise.core.matching import match_key
from cratewise.paths import path_key

FP_LEN = 950  # ~120 s of Chromaprint frames


def make_fp(seed: int, n: int = FP_LEN) -> NDArray[np.uint32]:
    return np.random.default_rng(seed).integers(0, 2**32, n, dtype=np.uint32)


def noisy(fp: NDArray[np.uint32], flip: float, seed: int = 0) -> NDArray[np.uint32]:
    """The same fingerprint with a share of bits flipped (another encoding of the audio)."""
    rng = np.random.default_rng(seed)
    bits = rng.random((len(fp), 32)) < flip
    mask = (bits * (1 << np.arange(32, dtype=np.uint64))).sum(axis=1).astype(np.uint32)
    return fp ^ mask


def insert_track(
    conn: sqlite3.Connection,
    root_id: int,
    path: Path,
    root: Path | None = None,
    fingerprint: NDArray[np.uint32] | None = None,
    **fields: Any,
) -> int:
    row: dict[str, Any] = {
        "root_id": root_id,
        "path": str(path),
        "path_key": path_key(path),
        "filename": path.name,
        "ext": path.suffix.lstrip(".").lower(),
        "status": "present",
        "rel_path": str(path.relative_to(root)) if root else path.name,
        **fields,
    }
    if fingerprint is not None:
        row["fingerprint"] = to_blob(fingerprint.tolist())
    # The tag layer (M11): what the file says, unless a test sets it on purpose.
    for f in ("artist", "title", "mix", "album", "label", "catalog_no", "year", "isrc"):
        if f in row and f"tag_{f}" not in row:
            row[f"tag_{f}"] = row[f]
    if "match_key" not in row and row.get("artist") and row.get("title"):
        row["match_key"] = match_key(row["artist"], row["title"], row.get("mix"))
    if "size_bytes" not in row and path.is_file():
        row["size_bytes"] = path.stat().st_size
    cols = ", ".join(row)
    cur = conn.execute(
        f"INSERT INTO tracks ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values())
    )
    return int(cur.lastrowid or 0)


def write_file(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path
