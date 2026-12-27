# CLAUDE.md — working rules for this repository

You are building **Cratewise**, a local music library manager for a DJ. Read this file fully
at the start of every session, then read `docs/PROGRESS.md` to see where things stand.

## Before writing any code

1. Read `docs/PLAN.md`, `docs/ARCHITECTURE.md` and `docs/MILESTONES.md` once per session.
2. Read the doc for the area you're touching (`DATA_MODEL.md`, `ANALYSIS.md`, `CLEANUP.md`, `UI.md`).
3. Work on **one milestone at a time**, in order. Don't start the next milestone until the
   current one meets its acceptance criteria and the user has agreed to move on.
4. At the start of a milestone, post a short plan (files, steps, open questions) and wait
   for the user's go-ahead if anything in it is a real design choice.

## The user's music library is sacred

These rules have no exceptions:

- **Never delete, move, rename or modify a file in the user's real music library** during
  development, testing or debugging. Not even "just to try it".
- Develop and test against generated fixtures (see `docs/MILESTONES.md`, M0) and against
  a **test copy** of a few hundred real tracks that the user provides, e.g. `D:\cratewise-test\`.
  Ask the user for its path; never guess it.
- Running the app's read-only scan/analyze on the real library is allowed **only after the
  user explicitly asks for it**.
- The app itself may only change files through the quarantine/undo action system described
  in `docs/CLEANUP.md`, and only after the user confirms in the UI.
- Never write tags into audio files in version 1. Tag writing is a later milestone.

## Platform rules (Windows first)

- The user develops on **Windows**. Assume PowerShell, not bash. Give commands that work
  in PowerShell. Don't rely on `make`, `sed`, `grep`, symlinks, or POSIX-only tools.
- All code must also work on macOS and Linux. CI runs the test suite on all three.
- Paths: always `pathlib.Path`. Never build paths with string concatenation or `/`
  literals. Never pass paths to a shell as strings; use argument lists with `subprocess`.
- Filenames contain Unicode (ü, é, ø, Japanese, emoji). Store paths as `str` in the DB
  exactly as the OS returns them. Normalize to NFC only for *comparison*, never for
  filesystem access. Test with Unicode fixtures.
- Windows paths can exceed 260 characters. See `docs/ARCHITECTURE.md` → Cross-platform.
- File comparisons on Windows/macOS are case-insensitive; on Linux they're not.
- Open text files with explicit `encoding="utf-8"`.

## Engineering rules

- **uv only. This is a hard requirement from the user.** Never use pip, pipx, conda,
  venv/virtualenv, poetry, pipenv or `python -m …` installs, and never suggest them.
  - Python version: managed by uv (`uv python install 3.12`, pinned in `.python-version`).
    Don't rely on a system Python.
  - Environment: `uv sync` (uses `uv.lock`, committed). Never activate venvs manually.
  - Dependencies: `uv add <pkg>`, `uv add --dev <pkg>`, `uv remove <pkg>`. Never edit
    dependency lists by hand without running `uv lock` afterwards.
  - Running anything: `uv run cratewise …`, `uv run pytest`, `uv run ruff check`,
    `uv run mypy src`. Scripts: `uv run scripts/make_fixtures.py`.
  - One-off tools: `uvx <tool>`.
  - Build: `uv build`. PyInstaller runs via `uv run pyinstaller …`.
  - CI: `astral-sh/setup-uv` action, then `uv sync --locked`.
  - If uv isn't installed on the user's machine, give the official installer command
    for PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`.
- Lint/format with **ruff**; type-check with **mypy** (or pyright) on `src/`.
- Tests with **pytest**. Every analyzer, action and API endpoint gets tests.
  A milestone isn't done until `uv run pytest` passes locally.
- Keep the core free of UI code; keep analyzers free of DB code (see plugin interfaces).
- Long-running work never blocks the API; it goes through the job system.
- Schema changes only through numbered migration files (`docs/DATA_MODEL.md`).
- Dependencies: prefer well-maintained, cross-platform packages with wheels for Windows,
  macOS and Linux. Before adding a dependency, check it installs on Windows. Record new
  major dependencies in `docs/DECISIONS.md`.
- Small, focused commits with clear messages (`feat(scanner): detect moved files`).
  Commit when a step works and tests pass. Push only when the user asks.

## Keeping the docs alive

- Update `docs/PROGRESS.md` at the end of each work session: what's done, what's next,
  known issues.
- When you make or change a design decision, add an entry to `docs/DECISIONS.md`.
- If the code and a doc disagree, fix one of them in the same change.

## When unsure

Ask the user. They are a DJ, not necessarily a programmer, so explain choices in plain
language with the practical consequence ("this makes the first scan ~2× slower but finds
more duplicates"). Don't ask about things that are already decided in these docs.

## Things the user has told us

- They have **not** used cue points so far, but want to set hot cues, memory points and loops in
  Cratewise and have them on the CDJ/XDJ (2026-12-27, docs/PLAN_CUES.md). They use Rekordbox mainly to
  quantize (beatgrids) and get BPM on their CDJs. Rekordbox metadata preservation is
  therefore not a priority.
- Their library is 10+ years old, disorganized, with many duplicates (MP3 vs lossless,
  re-downloads, differently named copies).
- They plan to re-download their Beatport purchases (lossless) into the library, which
  will create many duplicates on purpose; Cratewise should prefer the better copy.
- Music lives on local drives and in **kDrive** (Infomaniak cloud sync). They have a NAS
  (unused so far); network shares must work too. kDrive online-only files don't matter
  to them for now (parked in PLAN.md → "Potential things to implement later").
- **Top priority after v1's cleanup features:** Spotify playlist matching: pick a
  Spotify playlist, find the matching files in the library, rebuild the playlist from own
  files and report what's missing (roadmap version 2, D-014).
- Later they want: their own genre list, mood / time-of-day labels (morning, day, evening,
  night …), an inbox workflow for new downloads, Rekordbox playlist export, and integrations
  (Spotify playlists, Discogs/MusicBrainz, Beatport/Bandcamp shopping lists).
