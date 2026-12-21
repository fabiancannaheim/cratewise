"""Command-line interface."""

from __future__ import annotations

import sqlite3
import webbrowser
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from cratewise import __version__
from cratewise.config import AppPaths, Config, ConfigError, load_config
from cratewise.core.library import (
    RootError,
    add_root,
    find_root,
    library_status,
    list_roots,
    remove_root,
)
from cratewise.db import MigrationError, open_database

app = typer.Typer(
    name="cratewise",
    help="Cratewise — local music library manager for DJs.",
    no_args_is_help=True,
)
roots_app = typer.Typer(
    help="Manage the music folders Cratewise looks at. Never changes your files.",
    no_args_is_help=True,
)
app.add_typer(roots_app, name="roots")

# soft_wrap: let the terminal wrap long paths instead of inserting line breaks
# (keeps them copy-pasteable).
console = Console(highlight=False, soft_wrap=True)
DEFAULT_HOST = "127.0.0.1"


def fail(message: str) -> typer.Exit:
    console.print(f"[red]Error:[/red] {message}")
    return typer.Exit(code=1)


def get_config(paths: AppPaths) -> Config:
    try:
        return load_config(paths.config_file)
    except ConfigError as e:
        raise fail(f"{paths.config_file}: {e}") from e


@contextmanager
def database() -> Iterator[sqlite3.Connection]:
    paths = AppPaths.default()
    try:
        conn = open_database(paths.db_file)
    except MigrationError as e:
        raise fail(str(e)) from e
    try:
        yield conn
    finally:
        conn.close()


@app.command()
def version() -> None:
    """Print the Cratewise version."""
    typer.echo(__version__)


@app.command()
def serve(
    port: Annotated[
        int | None, typer.Option(help="Port to listen on (default: from config, 8765).")
    ] = None,
    open_browser: Annotated[
        bool | None,
        typer.Option("--open/--no-open", help="Open the UI in the default browser."),
    ] = None,
) -> None:
    """Start the local web server (bound to 127.0.0.1 only)."""
    import uvicorn

    from cratewise.api.app import create_app

    cfg = get_config(AppPaths.default())
    port = cfg.server.port if port is None else port
    open_browser = cfg.server.open_browser if open_browser is None else open_browser

    url = f"http://{DEFAULT_HOST}:{port}"
    console.print(f"Cratewise running at {url}  (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(create_app(), host=DEFAULT_HOST, port=port, log_level="info")


@app.command()
def status() -> None:
    """Show where Cratewise keeps its data and what's in the library."""
    paths = AppPaths.default()
    get_config(paths)  # report a broken config.toml early
    with database() as conn:
        st = library_status(conn)

    console.print(f"[bold]Cratewise {__version__}[/bold]")
    console.print(f"  Config file : {paths.config_file}")
    console.print(f"  Database    : {paths.db_file}")
    console.print(f"  Logs        : {paths.log_dir}")
    console.print(f"  Music folders: {st.roots}")
    console.print(f"  Tracks       : {st.tracks}")
    for name, count in st.tracks_by_status.items():
        console.print(f"    {name:<12} {count}")
    if st.roots == 0:
        console.print("\nNo music folders yet. Add one with: cratewise roots add <folder>")


MAX_PROBLEMS_SHOWN = 20


@app.command()
def scan(
    folders: Annotated[
        list[str] | None,
        typer.Argument(help="Only these music folders (number or path). Default: all."),
    ] = None,
) -> None:
    """Find audio files in the music folders. Read-only: never changes your files."""
    from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

    from cratewise.core.scanner import PHASE_WALK
    from cratewise.core.scanner import scan as run_scan

    cfg = get_config(AppPaths.default())
    with database() as conn:
        root_ids: list[int] | None = None
        if folders:
            root_ids = []
            for ref in folders:
                root = find_root(conn, ref)
                if root is None:
                    raise fail(f"No music folder matches '{ref}'. See: cratewise roots list")
                root_ids.append(root.id)
        elif not list_roots(conn):
            raise fail("No music folders yet. Add one with: cratewise roots add <folder>")

        with Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            console=console,
            transient=True,
        ) as bar:
            walk_task = bar.add_task("Looking for audio files", total=None)
            hash_task = bar.add_task("Reading new/changed files", total=None, visible=False)

            def on_progress(phase: str, done: int, total: int | None) -> None:
                if phase == PHASE_WALK:
                    bar.update(walk_task, completed=done)
                else:
                    bar.update(walk_task, visible=False)
                    bar.update(hash_task, completed=done, total=total, visible=True)

            try:
                res = run_scan(conn, cfg.library.exclude_globs, root_ids, on_progress)
            except KeyboardInterrupt:
                console.print("Scan stopped. Nothing was marked missing; run it again anytime.")
                raise typer.Exit(code=130) from None

    n = len(res.roots_scanned)
    console.print(
        f"[bold]Scanned {n} music folder{'s' if n != 1 else ''}[/bold] in {res.seconds:.1f} s"
    )
    rows = [
        ("Audio files found", res.files_seen),
        ("New", res.new),
        ("Changed", res.changed),
        ("Moved / renamed", res.moved),
        ("Unchanged", res.unchanged),
        ("Back again (were missing)", res.returned),
        ("Online-only (not downloaded)", res.cloud_only),
        ("Newly missing", res.now_missing),
        ("Unreadable", res.unreadable),
    ]
    for label, value in rows:
        if value or label in ("Audio files found", "New"):
            console.print(f"  {label:<30} {value}")
    for path in res.roots_offline:
        console.print(
            f"[yellow]Offline:[/yellow] {path} — not reachable, skipped. "
            "Its tracks were left as they were."
        )
    if res.problems:
        console.print(f"[yellow]{len(res.problems)} problem(s):[/yellow]")
        for p in res.problems[:MAX_PROBLEMS_SHOWN]:
            console.print(f"  {p.path}: {p.message}")
        if len(res.problems) > MAX_PROBLEMS_SHOWN:
            console.print(f"  … and {len(res.problems) - MAX_PROBLEMS_SHOWN} more")
    console.print("No files were changed.")


@roots_app.command("add")
def roots_add(
    folder: Annotated[str, typer.Argument(help="Music folder, e.g. D:\\Music")],
) -> None:
    """Add a music folder. Only remembers it; nothing is read or changed."""
    with database() as conn:
        try:
            root = add_root(conn, folder)
        except RootError as e:
            raise fail(str(e)) from e
    console.print(f"Added music folder #{root.id}: {root.path}")
    console.print("Next: cratewise scan")


@roots_app.command("list")
def roots_list() -> None:
    """List the music folders."""
    with database() as conn:
        roots = list_roots(conn)
    if not roots:
        console.print("No music folders yet. Add one with: cratewise roots add <folder>")
        return
    table = Table("#", "Tracks", "Added (UTC)")
    # Full paths matter: wrap long ones instead of cutting them off with "…".
    table.add_column("Folder", overflow="fold")
    for r in roots:
        table.add_row(str(r.id), str(r.track_count), r.added_at, r.path)
    console.print(table)


@roots_app.command("remove")
def roots_remove(
    ref: Annotated[str, typer.Argument(help="Folder number (from `roots list`) or path")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Don't ask for confirmation.")] = False,
) -> None:
    """Stop managing a music folder. Your files are not touched."""
    with database() as conn:
        root = find_root(conn, ref)
        if root is None:
            raise fail(f"No music folder matches '{ref}'. See: cratewise roots list")
        if root.track_count and not yes:
            typer.confirm(
                f"Forget {root.track_count} tracks Cratewise knows in {root.path}? "
                "(The files themselves stay where they are.)",
                abort=True,
            )
        remove_root(conn, root.id)
    console.print(f"Removed music folder #{root.id}: {root.path} (no files were touched)")
