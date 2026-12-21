# Progress

Update at the end of every work session.

## Current milestone

M3 — Job system + cheap analyzers (built locally; waiting for CI)

## Status

| Milestone | Status |
|---|---|
| M0 Project skeleton | ☑ done (CI green on Windows/macOS/Linux) |
| M1 Config, DB, migrations | ☑ done (CI green on Windows/macOS/Linux) |
| M2 Scanner | ☑ done (CI green on Windows/macOS/Linux) |
| M3 Jobs + cheap analyzers | ◐ done locally, CI pending |
| M4 Audio analyzers | ☐ |
| M5 Explore UI | ☐ |
| M6 Cleanup | ☐ |
| M7 Packaging & release | ☐ |

## Open questions for the user

- Approximate size of the library (tracks / GB)?

## Known issues

- Run `uv run mypy --platform linux|darwin|win32 src tests scripts` before committing
  platform-specific code; CI only type-checks each OS on its own runner.

## Session log

- 2026-12-19 — Planning docs written (README, CLAUDE.md, docs/*). No code yet.
- 2026-12-19 — M0 built: uv project (Python 3.12.16), `cratewise serve` + `/api/health`,
  Svelte UI scaffold building into `src/cratewise/static/`, `fetch_binaries.py`
  (ffmpeg 9.1, fpcalc 1.6.2, checksum-pinned), `make_fixtures.py` (23 files + manifest),
  CI workflow, README quick start, D-010…D-012. Local: 20 tests pass; ruff and mypy clean.
  License: MIT (confirmed). Node v26 installed; Svelte kept (D-010).
  Next: commit, push, get CI green on all three OSes → M0 done → M1.
- 2026-12-20 — CI fixes: pinned setup-uv to v10.4.2 (no floating major tag); guarded a
  Windows-only subprocess flag so mypy passes on macOS/Linux. CI green on all three → M0 done.
- 2026-12-20 — Decisions: roots only in DB (D-013); Spotify playlist matching becomes
  roadmap v2 (D-014); library is local + kDrive, NAS should work (docs updated).
- 2026-12-20 — M1 built: config.py (TOML, validation, CRATEWISE_HOME), paths.py (path_key,
  UNC/long paths, cloud placeholders for Windows + macOS), db/ (pragmas, migration runner
  with backup + too-new guard, 0001_initial.sql incl. FTS5), core/library.py, CLI
  `roots add|list|remove` and `status`. 83 tests pass; ruff + mypy (all 3 platforms) clean.
  Next: push, CI green → M1 done → M2 (scanner); needs the test-copy folder path.
- 2026-12-21 — CI green on all three → M1 done. User provided the test-copy folder
  (kept out of the repo; ~2000 files: mp3, wav, m4a). M2 started.
- 2026-12-21 — M2 built: core/scanner.py (walk with os.scandir, exclude globs, change
  detection, moved/renamed detection via size + quick hash, cloud placeholders, offline
  roots, unreadable folders/files, interrupt-safe), CLI `cratewise scan`. D-016.
  118 tests pass; ruff + mypy (all 3 platforms) clean. Real test copy (2028 audio files):
  first scan 2.2 s, rescan 0.1 s, files verified unchanged on disk.
  Next: push, CI green → M2 done → M3 (job system + cheap analyzers).
- 2026-12-21 — CI green → M2 done. kDrive online-only parked as "later" (user's call).
  M3 started; mutagen added for tags/file info.
- 2026-12-21 — M3 built: core/plugins.py (Analyzer base, registry), core/pipeline.py
  (what-to-run rules, threaded cheap analyzers, batched writes), core/jobs.py (job rows,
  JobRunner thread, pause/resume/cancel, interrupted-job recovery), analyzers fileinfo +
  tags (ID3/Vorbis/MP4/RIFF INFO, mix parsing, filename fallback), core/matching.py,
  API /api/jobs (+ /errors, actions, SSE /stream) with local-only guard, CLI `analyze`,
  `scan` now runs as a job. M4A fixture added. D-017.
  228 tests pass; ruff + mypy (3 platforms) clean. Test copy: scan + cheap analysis of
  2028 files, 0 errors, files verified unchanged; a tags version bump re-ran only tags.
  Next: push, CI green → M3 done → M4 (audio analyzers).
