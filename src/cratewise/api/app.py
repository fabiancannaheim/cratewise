"""FastAPI app factory."""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from cratewise import __version__
from cratewise.api.routes import (
    answers,
    assistants,
    cleanup,
    cues,
    ear,
    friends,
    games,
    jobs,
    new_releases,
    online,
    picture,
    playlists,
    reference,
    review,
    samples,
    sets,
    settings,
    tracks,
    transitions,
    upgrades,
    usb,
    values,
    versions,
    views,
    yardstick,
)
from cratewise.api.routes import genres as genre_routes
from cratewise.api.routes import labels as label_routes
from cratewise.config import AppPaths, library_id, load_config
from cratewise.core import backup, genres, labels, share_folder, traits
from cratewise.core.cues import prepare_ahead
from cratewise.core.instance import AlreadyRunning
from cratewise.core.jobs import JobRunner
from cratewise.core.protection import ProtectedError
from cratewise.db import open_database

# Built UI (ui/dist) is copied here by the build; absent in a fresh dev checkout.
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Only the local machine may talk to the server (also blocks "DNS rebinding" tricks).
ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
# Requests that change something must carry this header. Browsers don't let other web
# sites add custom headers to requests to us, so a random web page can't start jobs
# (or later: move files) through your browser.
CSRF_HEADER = "X-Cratewise"
# What our page may load: only itself. Styles may be inline (bar widths, colours); scripts
# never. Pictures may also come from Spotify (playlist covers). "ipc:" is how the desktop
# window is asked for a folder or an update.
CONTENT_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https://*.scdn.co https://*.spotifycdn.com; "
    "media-src 'self' blob:; font-src 'self' data:; "
    "connect-src 'self' ipc: http://ipc.localhost; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_NO_UI_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Cratewise</title></head>
<body style="font-family:sans-serif;background:#111;color:#ddd;padding:2rem">
<h1>Cratewise</h1>
<p>The API is running, but the UI has not been built yet.</p>
<p>Build it with <code>npm run build</code> in the <code>ui</code> folder,
or run <code>npm run dev</code> there for development.</p>
</body></html>"""


def _host_name(host_header: str) -> str:
    if host_header.startswith("["):
        return host_header.split("]", 1)[0] + "]"
    return host_header.rsplit(":", 1)[0] if host_header.count(":") == 1 else host_header


class UiFiles(StaticFiles):
    """The built UI. A browser may keep the files in assets/ (their names change with their
    content) but must ask for the start page every time: kept, it shows the old program
    after an update."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        asset = Path(path).parts[:1] == ("assets",) and response.status_code == 200
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if asset else "no-cache"
        )
        return response


def create_app(
    static_dir: Path | None = None,
    paths: AppPaths | None = None,
    start_jobs: bool = True,
    desktop: bool = False,
) -> FastAPI:
    app_paths = paths or AppPaths.default()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        conn = open_database(app_paths.db_file)  # create / migrate before serving
        try:
            genres.ensure_seeded(conn)  # the first genre tree, once (M15)
            labels.ensure_seeded(conn)  # mood, time of day, set role (M17)
            genres.ensure_layers(conn)  # what the world calls a song beside my word (D-128)
            traits.ensure(conn)  # how every song sounds, once (D-096)
        finally:
            conn.close()
        runner = JobRunner(app_paths.db_file, lambda: load_config(app_paths.config_file))
        app.state.runner = runner
        saving: threading.Thread | None = None
        stopping = threading.Event()
        sharing: threading.Thread | None = None
        if start_jobs:
            try:
                runner.start()
            except AlreadyRunning as e:
                app.state.problem = str(e)
                raise
            saving = threading.Thread(
                target=backup.daily, args=(app_paths.db_file,), name="cw-backup", daemon=True
            )
            saving.start()
            sharing = threading.Thread(
                target=share_folder.rounds,
                args=(app_paths.db_file, stopping),
                name="cw-share",
                daemon=True,
            )
            sharing.start()
        try:
            yield
        finally:
            stopping.set()
            prepare_ahead([])
            runner.stop()
            if saving is not None:
                saving.join(10)
            if sharing is not None:
                sharing.join(10)

    app = FastAPI(title="Cratewise", version=__version__, lifespan=lifespan)
    app.state.paths = app_paths
    app.state.problem = None  # why the server couldn't start, in words for the user
    app.state.desktop = desktop  # shown in the app's own window, not in a browser

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if _host_name(request.headers.get("host", "")) not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "Cratewise only accepts local requests."}, 403)
        if (
            request.method not in _SAFE_METHODS
            and request.url.path.startswith("/api/")
            and request.headers.get(CSRF_HEADER) != "1"
        ):
            return JSONResponse({"detail": f"Missing {CSRF_HEADER} header."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/api/health")
    def health() -> dict[str, str]:
        # "app" lets a second start of the desktop app recognise a running Cratewise.
        # "library" tells it whether that one works on the same data folder.
        return {
            "status": "ok",
            "app": "cratewise",
            "version": __version__,
            "library": library_id(app_paths),
        }

    @app.exception_handler(ProtectedError)
    async def protected(request: Request, exc: ProtectedError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, 409)

    app.include_router(jobs.router)
    app.include_router(tracks.router)
    app.include_router(settings.router)
    app.include_router(cleanup.router)
    app.include_router(upgrades.router)
    app.include_router(playlists.router)
    app.include_router(values.router)
    app.include_router(review.router)
    app.include_router(genre_routes.router)
    app.include_router(label_routes.router)
    app.include_router(ear.router)
    app.include_router(yardstick.router)
    app.include_router(games.router)
    app.include_router(views.router)
    app.include_router(picture.router)
    app.include_router(online.router)
    app.include_router(usb.router)
    app.include_router(cues.router)
    app.include_router(cues.all_router)
    app.include_router(answers.router)
    app.include_router(assistants.router)
    app.include_router(friends.router)
    app.include_router(sets.router)
    app.include_router(transitions.router)
    app.include_router(reference.router)
    app.include_router(versions.router)
    app.include_router(samples.router)
    app.include_router(friends.share_router)
    app.include_router(friends.wish_router)
    app.include_router(new_releases.router)

    ui_dir = STATIC_DIR if static_dir is None else static_dir
    app.state.static_dir = ui_dir
    if (ui_dir / "index.html").is_file():
        app.mount("/", UiFiles(directory=ui_dir, html=True), name="ui")
    else:

        @app.get("/", response_class=HTMLResponse)
        def no_ui() -> str:
            return _NO_UI_PAGE

    return app
