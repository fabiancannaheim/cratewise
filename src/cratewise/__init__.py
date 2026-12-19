"""Cratewise — local music library manager for DJs."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("cratewise")
except PackageNotFoundError:  # running from a source tree without install metadata
    __version__ = "0.0.0"

__all__ = ["__version__"]
