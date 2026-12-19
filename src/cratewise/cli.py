"""Command-line interface."""

from __future__ import annotations

import webbrowser
from typing import Annotated

import typer

from cratewise import __version__

app = typer.Typer(
    name="cratewise",
    help="Cratewise — local music library manager for DJs.",
    no_args_is_help=True,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


@app.command()
def version() -> None:
    """Print the Cratewise version."""
    typer.echo(__version__)


@app.command()
def serve(
    port: Annotated[int, typer.Option(help="Port to listen on.")] = DEFAULT_PORT,
    open_browser: Annotated[
        bool, typer.Option("--open/--no-open", help="Open the UI in the default browser.")
    ] = True,
) -> None:
    """Start the local web server (bound to 127.0.0.1 only)."""
    import uvicorn

    from cratewise.api.app import create_app

    url = f"http://{DEFAULT_HOST}:{port}"
    typer.echo(f"Cratewise running at {url}  (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(create_app(), host=DEFAULT_HOST, port=port, log_level="info")
