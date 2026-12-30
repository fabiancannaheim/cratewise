"""Command-line interface."""

from __future__ import annotations

import sqlite3
import webbrowser
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from cratewise import __version__
from cratewise.config import AppPaths, Config, ConfigError, load_config
from cratewise.core.instance import AlreadyRunning, InstanceLock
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
    console.print(f"[red]Error:[/red] {escape(message)}")
    return typer.Exit(code=1)


def get_paths() -> AppPaths:
    try:
        return AppPaths.default()
    except ConfigError as e:
        raise fail(str(e)) from e


def get_config(paths: AppPaths) -> Config:
    try:
        return load_config(paths.config_file)
    except ConfigError as e:
        raise fail(f"{paths.config_file}: {e}") from e


@contextmanager
def database() -> Iterator[sqlite3.Connection]:
    paths = get_paths()
    try:
        conn = open_database(paths.db_file)
    except MigrationError as e:
        raise fail(str(e)) from e
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def alone() -> Iterator[None]:
    """Not while the app, or another terminal, works on the same library."""
    lock = InstanceLock(get_paths().data_dir)
    try:
        lock.acquire()
    except AlreadyRunning as e:
        raise fail(str(e)) from e
    try:
        yield
    finally:
        lock.release()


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
    from cratewise.launcher import CLOSE_CONNECTIONS_AFTER_S

    cfg = get_config(get_paths())
    port = cfg.server.port if port is None else port
    open_browser = cfg.server.open_browser if open_browser is None else open_browser

    url = f"http://{DEFAULT_HOST}:{port}"
    console.print(f"Cratewise running at {url}  (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    server = create_app()
    uvicorn.run(
        server,
        host=DEFAULT_HOST,
        port=port,
        log_level="info",
        timeout_graceful_shutdown=CLOSE_CONNECTIONS_AFTER_S,
    )
    if server.state.problem:
        raise fail(server.state.problem)


@app.command(name="app")
def desktop_app(
    no_window: Annotated[
        bool, typer.Option("--no-window", help="No control window; stop with Ctrl+C.")
    ] = False,
) -> None:
    """Start Cratewise like the downloadable app: server, browser and a small window."""
    from cratewise.launcher import main

    raise typer.Exit(main(["--no-window"] if no_window else []))


@app.command()
def assistant() -> None:
    """The door for AI assistants (MCP). Their program starts this; see Settings."""
    from cratewise.assistant_server import run

    run(get_paths().db_file)


@app.command()
def status() -> None:
    """Show where Cratewise keeps its data and what's in the library."""
    paths = get_paths()
    get_config(paths)  # report a broken config.toml early
    with database() as conn:
        st = library_status(conn)

    console.print(f"[bold]Cratewise {__version__}[/bold]")
    console.print(f"  Config file : {escape(str(paths.config_file))}")
    console.print(f"  Database    : {escape(str(paths.db_file))}")
    console.print(f"  Logs        : {escape(str(paths.log_dir))}")
    console.print(f"  Music folders: {st.roots}")
    console.print(f"  Tracks       : {st.tracks}")
    for name, count in st.tracks_by_status.items():
        console.print(f"    {name:<12} {count}")
    if st.roots == 0:
        console.print("\nNo music folders yet. Add one with: cratewise roots add <folder>")


MAX_PROBLEMS_SHOWN = 20


def run_cli_job(
    conn: sqlite3.Connection,
    kind: str,
    params: dict[str, Any],
    counting_label: str,
    bar_label: str,
) -> dict[str, Any]:
    """Run a job in this process with a progress bar; same bookkeeping as the server."""
    from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

    from cratewise.core.jobs import JobContext, create_job, get_job, run_job

    cfg = get_config(get_paths())
    job_id = create_job(conn, kind, params)
    with Progress(
        TextColumn("{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        console=console,
        transient=True,
    ) as bar:
        task = bar.add_task(counting_label, total=None)

        def on_progress(done: int, total: int | None) -> None:
            if total is None:
                bar.update(task, completed=done)
            else:
                bar.update(task, description=bar_label, completed=done, total=total)

        def on_phase(label: str) -> None:
            nonlocal bar_label
            bar_label = label
            bar.update(task, description=label, completed=0, total=None)

        def hook(ctx: JobContext) -> None:
            ctx.on_progress(on_progress)
            ctx.on_phase(on_phase)

        try:
            run_job(conn, job_id, cfg, ctx_hook=hook)
        except KeyboardInterrupt:
            bar.stop()
            console.print("Stopped. Work already done is kept; run it again to continue.")
            raise typer.Exit(code=130) from None
    job = get_job(conn, job_id)
    assert job is not None
    if job["status"] == "failed":
        raise fail(f"{kind} failed: {job['message']} (job #{job_id})")
    return job


def print_problems(conn: sqlite3.Connection, job: dict[str, Any]) -> None:
    from cratewise.core.jobs import list_job_errors

    items, total = list_job_errors(conn, job["id"], MAX_PROBLEMS_SHOWN)
    if not total:
        return
    console.print(f"[yellow]{total} problem(s):[/yellow]")
    for e in items:
        where = f" ({e['analyzer']})" if e["analyzer"] else ""
        console.print(f"  {escape(e['path'] or '')}{where}: {escape(e['error'] or '')}")
    if total > MAX_PROBLEMS_SHOWN:
        console.print(
            f"  … and {total - MAX_PROBLEMS_SHOWN} more (see job #{job['id']} in the app)"
        )


@app.command()
def scan(
    folders: Annotated[
        list[str] | None,
        typer.Argument(help="Only these music folders (number or path). Default: all."),
    ] = None,
) -> None:
    """Find audio files in the music folders. Read-only: never changes your files."""
    with alone(), database() as conn:
        params: dict[str, Any] = {}
        if folders:
            root_ids = []
            for ref in folders:
                root = find_root(conn, ref)
                if root is None:
                    raise fail(f"No music folder matches '{ref}'. See: cratewise roots list")
                root_ids.append(root.id)
            params["root_ids"] = root_ids
        elif not list_roots(conn):
            raise fail("No music folders yet. Add one with: cratewise roots add <folder>")

        job = run_cli_job(
            conn, "scan", params, "Looking for audio files", "Reading new/changed files"
        )
        res = job["result"] or {}
        n = len(res.get("roots_scanned", []))
        if job["status"] == "completed":
            console.print(
                f"[bold]Scanned {n} music folder{'s' if n != 1 else ''}[/bold] "
                f"in {res.get('seconds', 0):.1f} s"
            )
        rows = [
            ("Audio files found", "files_seen"),
            ("New", "new"),
            ("Changed", "changed"),
            ("Moved / renamed", "moved"),
            ("Unchanged", "unchanged"),
            ("Back again (were missing)", "returned"),
            ("Online-only (not downloaded)", "cloud_only"),
            ("Newly missing", "now_missing"),
            ("Unreadable", "unreadable"),
        ]
        for label, key in rows:
            value = res.get(key, 0)
            if value or key in ("files_seen", "new"):
                console.print(f"  {label:<30} {value}")
        for path in res.get("roots_offline", []):
            console.print(
                f"[yellow]Offline:[/yellow] {escape(path)} — not reachable, skipped. "
                "Its tracks were left as they were."
            )
        print_problems(conn, job)
    console.print("No files were changed.")


@app.command()
def analyze(
    cheap_only: Annotated[
        bool,
        typer.Option(
            "--cheap-only", help="Only the fast analyzers (file info and tags, no audio)."
        ),
    ] = False,
    retry_failed: Annotated[
        bool, typer.Option("--retry-failed", help="Try files that failed before again.")
    ] = False,
) -> None:
    """Analyze tracks: file info, tags, BPM, key, loudness, quality, fingerprint.

    Read-only: never changes your files. Only new or changed files are analyzed, so
    running it again is quick. Stop anytime with Ctrl+C; finished tracks are kept.
    """
    with alone(), database() as conn:
        (present,) = conn.execute(
            "SELECT COUNT(*) FROM tracks WHERE status IN ('present', 'unreadable')"
        ).fetchone()
        if not present:
            raise fail("No tracks yet. Run: cratewise scan")
        params = {"cheap_only": cheap_only, "retry_failed": retry_failed}
        job = run_cli_job(conn, "analyze", params, "Preparing", "Analyzing")
        res = job["result"] or {}
        seconds, analyzed = res.get("seconds") or 0, res.get("tracks_analyzed") or 0
        if job["status"] == "completed":
            console.print(
                f"[bold]Analyzed {analyzed} of {res.get('tracks_total', 0)} tracks[/bold] "
                f"in {seconds:.1f} s" + ("" if analyzed else " (everything was up to date)")
            )
        for name, c in (res.get("by_analyzer") or {}).items():
            console.print(
                f"  {name:<12} ok {c['ok']:<6} failed {c['failed']:<4} skipped {c['skipped']}"
            )
        if analyzed and seconds > 10:
            console.print(f"  Speed: {analyzed / seconds * 60:.0f} tracks/minute")
        if res.get("unreadable"):
            console.print(f"  [yellow]{res['unreadable']} file(s) can't be read[/yellow]")
        print_problems(conn, job)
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
    console.print(f"Added music folder #{root.id}: {escape(root.path)}")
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
        table.add_row(str(r.id), str(r.track_count), r.added_at, escape(r.path))
    console.print(table)


@roots_app.command("remove")
def roots_remove(
    ref: Annotated[str, typer.Argument(help="Folder number (from `roots list`) or path")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Don't ask for confirmation.")] = False,
) -> None:
    """Stop managing a music folder. Your files are not touched."""
    with alone(), database() as conn:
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
    console.print(f"Removed music folder #{root.id}: {escape(root.path)} (no files were touched)")
