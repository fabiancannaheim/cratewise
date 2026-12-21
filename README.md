# Cratewise

A local, cross-platform music library manager for DJs.

Cratewise scans your music folders, analyzes every track (format, quality, tags, BPM, key,
loudness, acoustic fingerprint), stores everything in a local SQLite database, and gives
you a browser UI to explore the library and clean it up: find duplicates, detect fake
lossless files and broken tags, and move unwanted files to a quarantine that can always
be undone.

It runs entirely on your own computer. No account, no cloud, no AI service required.

> Status: in early development. See [docs/PROGRESS.md](docs/PROGRESS.md).

## Platforms

Windows (primary), macOS, Linux.

## Documentation

| File | What's in it |
|---|---|
| [docs/PLAN.md](docs/PLAN.md) | Vision, users, scope of version 1, roadmap |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, plugin system, tech stack, cross-platform rules |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | SQLite schema and migrations |
| [docs/ANALYSIS.md](docs/ANALYSIS.md) | How each analyzer works (BPM, key, quality, fingerprint …) |
| [docs/CLEANUP.md](docs/CLEANUP.md) | Duplicate detection, issue detection, quarantine and undo |
| [docs/UI.md](docs/UI.md) | Screens and interactions |
| [docs/MILESTONES.md](docs/MILESTONES.md) | Step-by-step build plan with acceptance criteria |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Log of design decisions and why |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Current status, updated as work happens |
| [CLAUDE.md](CLAUDE.md) | Working rules for AI coding assistants on this repo |

## Using Cratewise (so far)

```powershell
uv run cratewise roots add "D:\Music"   # remember a music folder (nothing is read or changed)
uv run cratewise roots list             # show music folders
uv run cratewise scan                   # find audio files (read-only; rerun anytime)
uv run cratewise analyze --cheap-only   # read file info + tags only (fast, read-only)
uv run cratewise analyze                # + BPM, key, loudness, quality, fingerprint (read-only)
uv run cratewise roots remove 1         # forget folder #1 (files stay untouched)
uv run cratewise status                 # where data lives + counts
uv run cratewise serve                  # start the browser UI
```

Audio analysis (BPM, key, quality) comes next (see docs/MILESTONES.md).

## Development quick start

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org/) (LTS).
Node is only needed to build the UI; people using a released Cratewise need neither.
All commands below are for **PowerShell** and also work on macOS/Linux shells.

Install uv if you don't have it:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

One-time setup, from the repository folder:

```powershell
uv sync                              # installs Python 3.12 + all dependencies
uv run scripts/fetch_binaries.py     # downloads ffmpeg + fpcalc (checksum-verified)
uv run scripts/make_fixtures.py      # generates synthetic test audio (no real music)
cd ui; npm install; npm run build; cd ..
```

Run the app (opens http://127.0.0.1:8765 in your browser):

```powershell
uv run cratewise serve
```

Checks (all must pass before a commit):

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests scripts
```

Working on the UI with live reload: run `uv run cratewise serve --no-open` in one window
and `cd ui; npm run dev` in another, then open http://localhost:5173.
