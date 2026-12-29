"""Libraries that are slow to load, loaded when they are first needed, by one thread at a time.

Two threads that load parts of SciPy at the same moment get in each other's way: one of them finds
a module that is only half there and fails with an ImportError (D-107)."""

from __future__ import annotations

import importlib
import threading

_one = threading.RLock()


def load(*names: str) -> None:
    """Call it right before `from scipy… import …` inside a function."""
    with _one:
        for name in names:
            importlib.import_module(name)
