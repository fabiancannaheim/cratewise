"""FastAPI app factory."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from cratewise import __version__

# Built UI (ui/dist) is copied here by the build; absent in a fresh dev checkout.
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

_NO_UI_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Cratewise</title></head>
<body style="font-family:sans-serif;background:#111;color:#ddd;padding:2rem">
<h1>Cratewise</h1>
<p>The API is running, but the UI has not been built yet.</p>
<p>Build it with <code>npm run build</code> in the <code>ui</code> folder,
or run <code>npm run dev</code> there for development.</p>
</body></html>"""


def create_app(static_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Cratewise", version=__version__)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    ui_dir = STATIC_DIR if static_dir is None else static_dir
    if (ui_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=ui_dir, html=True), name="ui")
    else:

        @app.get("/", response_class=HTMLResponse)
        def no_ui() -> str:
            return _NO_UI_PAGE

    return app
