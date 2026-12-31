# Working on Cratewise

## Quick start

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

Run the app (opens http://127.0.0.1:8766 in your browser). A run from source has a data folder of
its own and refuses to open the installed app's:

```powershell
$env:CRATEWISE_HOME = "$HOME\cratewise-dev"
uv run cratewise serve
```

Checks (all must pass before a commit):

```powershell
uv run pytest
cd ui; npm run e2e; cd ..   # browser and accessibility tests on a generated demo library
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests scripts
```

Working on the UI with live reload: run `uv run cratewise serve --no-open` in one window
and `cd ui; npm run dev` in another, then open http://localhost:5173.

Building the desktop app yourself needs [Rust](https://rustup.rs) too (on Windows with the
Microsoft C++ build tools), the built UI and the binaries from above:

```powershell
uv run --group build scripts/build_app.py   # -> installer in dist\
cd ui; node desktop-test/smoke.mjs ..\desktop\target\release\Cratewise.exe   # Windows: drives the real window
```

`uv run scripts/set_version.py 0.2.0` sets the version everywhere (`0.2.0-beta.1` for a test version, whose release is marked as one). Pushing the tag `v0.2.0`
builds and tests all installers and makes a **draft** release; it becomes public when someone
presses Publish on GitHub. Signing: [SIGNING.md](SIGNING.md).

## Command line

Everything above also works from a terminal in a development checkout, on data of its own
(set `$env:CRATEWISE_HOME` first, see below):

```powershell
uv run cratewise roots add "D:\Music"   # remember a music folder (nothing is read or changed)
uv run cratewise roots list             # show music folders
uv run cratewise scan                   # find audio files (read-only; rerun anytime)
uv run cratewise analyze --cheap-only   # read file info + tags only (fast, read-only)
uv run cratewise analyze                # + BPM, key, loudness, quality, fingerprint (read-only)
uv run cratewise roots remove 1         # forget folder #1 (files stay untouched)
uv run cratewise status                 # where data lives + counts
uv run cratewise serve                  # start the browser UI (server only)
```

## The documents

| File | What's in it |
|---|---|
| [DAILY_USE.md](DAILY_USE.md) | Short guide: starting with your real library, trying out versions, getting things back |
| [PLAN.md](PLAN.md) | Vision, users, scope of version 1, roadmap |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, plugin system, tech stack, cross-platform rules |
| [DATA_MODEL.md](DATA_MODEL.md) | SQLite schema and migrations |
| [ANALYSIS.md](ANALYSIS.md) | How each analyzer works (BPM, key, quality, fingerprint …) |
| [CLEANUP.md](CLEANUP.md) | Duplicate detection, issue detection, quarantine and undo |
| [UI.md](UI.md) | Screens and interactions |
| [MILESTONES.md](MILESTONES.md) | Step-by-step build plan with acceptance criteria |
| [DECISIONS.md](DECISIONS.md) | Log of design decisions and why |
| [PROGRESS.md](PROGRESS.md) | Current status, updated as work happens |
| [CLAUDE.md](../CLAUDE.md) | Working rules for AI coding assistants on this repo |
