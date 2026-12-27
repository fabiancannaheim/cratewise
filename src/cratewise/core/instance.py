"""Only one program works on a library at a time (D-059).

The app and a job started in the terminal use the same database. Two at once would take each
other's running jobs and file moves for leftovers of a crash. The lock belongs to the open
file, so the system frees it even when a program crashes.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

LOCK_FILE = "cratewise.lock"


class AlreadyRunning(RuntimeError):
    user_facing = True

    def __init__(self) -> None:
        super().__init__(
            "Cratewise is already working on this library, in another window or terminal. "
            "Close it there first, then try again."
        )


class InstanceLock:
    def __init__(self, data_dir: Path) -> None:
        self._file = data_dir / LOCK_FILE
        self._fd: int | None = None

    def acquire(self) -> None:
        if self._fd is not None:
            return
        self._file.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._file, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError) as e:  # somebody else holds it
            os.close(fd)
            raise AlreadyRunning from e
        except OSError:  # a file system without locks: better unguarded than unusable
            log.warning("can't lock %s", self._file, exc_info=True)
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)  # frees the lock too
            self._fd = None
