"""Built-in analyzer plugins. Importing this package registers them."""

from cratewise.analyzers import (
    club,
    fileinfo,
    fingerprint,
    loudness,
    quality,
    tags,
    tempo_key,
    waveform,
)

__all__ = [
    "club",
    "fileinfo",
    "fingerprint",
    "loudness",
    "quality",
    "tags",
    "tempo_key",
    "waveform",
]
