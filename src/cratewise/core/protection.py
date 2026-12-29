"""The lock on the user's music files (docs/PLAN_GENRE_MAGIC.md, G0).

While it is on, Cratewise moves, renames and removes nothing in the library: no clean-up, no
upgrade, no tidy folders, no undo, no repair after a crash. Everything else works. On from the
start in the installed app, off in a run from source, where only made-up music is used.

`core/actions.py` is the only place that touches music files, and there every step needs a
`Permit`, which only `permit` gives. tests/test_protection.py watches for ways around it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from cratewise.config import source_run
from cratewise.db import transaction

SETTING = "files_protected"


class ProtectedError(ValueError):
    """Worded for the user."""

    user_facing = True

    def __init__(self) -> None:
        super().__init__(
            "Your files are protected, so nothing was moved. "
            "You can switch this off in Settings, under “Protect my files”."
        )


@dataclass(frozen=True)
class Permit:
    """Files may be moved. Only from `permit`; asked for again for every file."""


def is_on(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
    return not source_run() if row is None else row[0] != "0"


def switch(conn: sqlite3.Connection, on: bool) -> None:
    with transaction(conn):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (SETTING, "1" if on else "0"),
        )


def permit(conn: sqlite3.Connection) -> Permit:
    if is_on(conn):
        raise ProtectedError
    return Permit()
