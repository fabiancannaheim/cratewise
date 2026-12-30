"""What goes on behind the API: jobs, the daily copy, the shared file. Started with the server,
and stopped and started again around a restore (D-149)."""

from __future__ import annotations

import logging
import threading

from fastapi import FastAPI

from cratewise.config import AppPaths, load_config
from cratewise.core import backup, genres, labels, share_folder, traits
from cratewise.core.cues import prepare_ahead
from cratewise.core.instance import AlreadyRunning
from cratewise.core.jobs import JobRunner
from cratewise.db import open_database

log = logging.getLogger(__name__)


class Work:
    def __init__(self, app: FastAPI, paths: AppPaths, run: bool = True) -> None:
        self._app, self._paths, self._run = app, paths, run
        self._stopping = threading.Event()
        self._threads: list[threading.Thread] = []
        self.closed = False  # the database can't be opened: only a restore helps
        self.damaged = False  # that, or something in it can't be read
        self.busy = False  # a restore is under way
        self._one = threading.Lock()

    def start(self) -> None:
        db_file = self._paths.db_file
        try:
            conn = open_database(db_file)  # create / migrate before serving
            try:
                genres.ensure_seeded(conn)  # the first genre tree, once (M15)
                labels.ensure_seeded(conn)  # mood, time of day, set role (M17)
                genres.ensure_layers(conn)  # what the world calls a song beside my word (D-128)
                traits.ensure(conn)  # how every song sounds, once (D-096)
            finally:
                conn.close()
        except Exception as e:
            if not backup.is_damage(e):
                raise
            log.exception("The database is damaged")
            self.closed = self.damaged = True
            return
        self.closed = self.damaged = False
        runner = JobRunner(db_file, lambda: load_config(self._paths.config_file))
        self._app.state.runner = runner
        if not self._run:
            return
        try:
            runner.start()
        except AlreadyRunning as e:
            self._app.state.problem = str(e)
            raise
        self._stopping = threading.Event()
        self._threads = [
            threading.Thread(target=self._copy, name="cw-backup", daemon=True),
            threading.Thread(
                target=share_folder.rounds,
                args=(db_file, self._stopping),
                name="cw-share",
                daemon=True,
            ),
        ]
        for t in self._threads:
            t.start()

    def _copy(self) -> None:
        try:
            backup.daily(self._paths.db_file)
        except backup.DamagedError:
            self.damaged = True

    def stop(self) -> None:
        self._stopping.set()
        prepare_ahead([])
        if runner := getattr(self._app.state, "runner", None):
            runner.stop()
        for t in self._threads:
            t.join(10)
        self._threads = []

    def restore(self, name: str) -> dict[str, bool]:
        """Everything rests, the copy becomes the database, everything starts again."""
        if not self._one.acquire(blocking=False):
            raise backup.RestoreError("A copy is being brought back already.")
        self.busy = True
        try:
            self.stop()
            try:
                return backup.restore(self._paths.db_file, name)
            finally:
                self.start()
        finally:
            self.busy = False
            self._one.release()
