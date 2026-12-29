"""Built-in analyzer plugins. Importing this package registers them."""

from cratewise.analyzers import (
    character,
    club,
    fileinfo,
    fingerprint,
    kick,
    loudness,
    quality,
    song_parts,
    tags,
    tempo_key,
    waveform,
)

__all__ = [
    "character",
    "club",
    "fileinfo",
    "fingerprint",
    "kick",
    "loudness",
    "quality",
    "song_parts",
    "tags",
    "tempo_key",
    "waveform",
]
