"""Built-in analyzer plugins. Importing this package registers them."""

from cratewise.analyzers import fileinfo, fingerprint, loudness, quality, tags, tempo_key, waveform

__all__ = ["fileinfo", "fingerprint", "loudness", "quality", "tags", "tempo_key", "waveform"]
