# Decisions

A log of design decisions. Newest at the bottom. Format:

```
## D-NNN Title
Date · Status (accepted / superseded by D-xxx)
Context: why this came up
Decision: what we chose
Consequences: trade-offs, what it rules out
```

---

## D-001 Local app with a browser UI
2026-12-19 · accepted
Context: must run on Windows first, also macOS and Linux; one developer; UI needs a big
fast table, charts and audio playback.
Decision: Python process serving a local web UI on 127.0.0.1 (FastAPI + Svelte), packaged
with PyInstaller. No Electron/Tauri for now.
Consequences: one codebase for all OSes; the UI opens in the default browser. A native
window wrapper (e.g. pywebview) can be added later without changing the architecture.

## D-002 Independent, open source, no AI dependency
2026-12-19 · accepted
Context: user wants the project to be independent of any vendor.
Decision: public or private GitHub repo owned by the user; no runtime dependency on any AI
or cloud service. Optional online integrations come later as plugins and are off by default.

## D-003 SQLite with own migration runner
2026-12-19 · accepted
Decision: stdlib sqlite3, WAL, numbered SQL migrations, automatic backup before migrating.
No ORM.
Consequences: transparent SQL, no heavy dependency; queries written by hand.

## D-004 One row per file
2026-12-19 · accepted
Decision: `tracks` represents files. Duplicates are linked through duplicate groups.
Consequences: simple scanning and analysis. In v2, labels need a rule for which file
carries them (likely the group keeper, propagated on resolution).

## D-005 Never delete; quarantine with undo
2026-12-19 · accepted
Decision: v1 only moves files to a quarantine folder, logged before execution, undoable.
The user empties the quarantine manually.

## D-006 Rekordbox metadata is not a priority
2026-12-19 · accepted
Context: the user doesn't use cue points; only beatgrids/quantize, which Rekordbox
re-analyzes on import.
Decision: v1 doesn't read or preserve Rekordbox data. Rekordbox XML export comes in v3.

## D-007 Analysis libraries: librosa/numpy now, ONNX models later
2026-12-19 · accepted
Context: Essentia has no official Windows support.
Decision: v1 uses librosa, numpy, pyloudnorm, Chromaprint fpcalc and ffmpeg. Learned
models (genre/mood/better key) later via onnxruntime.

## D-008 uv for environment and dependency management
2026-12-19 · accepted
Context: explicit user requirement.
Decision: uv is the only tool for Python versions, environments, dependencies, running
and building. Committed `uv.lock` and `.python-version`; all commands via `uv run`/`uvx`;
CI uses `astral-sh/setup-uv` with `uv sync --locked`.
Consequences: pip, conda, poetry, pipenv and manual venvs are not used anywhere —
not in code, docs, scripts, CI or instructions to the user.

## D-009 Project name: Cratewise
2026-12-19 · accepted
Decision: the project is called **Cratewise** (display name). Technical identifier
`cratewise` is used for the Python package, CLI command, repo name, config/data folders,
DB file (`cratewise.sqlite3`) and quarantine folder (`_cratewise_quarantine`).

## D-010 Keep Svelte (Node.js as a developer-only tool)
2026-12-19 · accepted
Context: the user asked whether Node.js is really needed. The alternative was server-
rendered pages with HTMX (Python only, no build step).
Decision: keep Svelte 5 + Vite + TypeScript (D-001). The UI needs a 50k-row virtualized
table, a Camelot wheel picker, charts, live job progress and keyboard shortcuts, which are
much easier to do well in Svelte. `npm run build` writes directly into
`src/cratewise/static/` (git-ignored), which FastAPI serves; there is no separate copy step.
Consequences: developers need Node.js LTS; end users don't. CI has a separate UI build job.

## D-011 Pinned ffmpeg and fpcalc binaries
2026-12-19 · accepted
Context: decoding and fingerprinting need ffmpeg and fpcalc on all three OSes, with
reproducible versions.
Decision: `scripts/fetch_binaries.py` downloads exact versions and verifies a SHA-256
recorded in the script before installing into `src/cratewise/bin/` (git-ignored):
- ffmpeg 9.1, Windows x64: gyan.dev "essentials" release build
  (github.com/GyanD/codexffmpeg, tag 9.1); checksum matches gyan.dev's published one.
- ffmpeg 9.1, macOS arm64/x86_64 and Linux x86_64/arm64: static release builds from
  ffmpeg.martin-riedl.de; checksums match the site's published `.sha256` files.
- fpcalc 1.6.2, all platforms: official Chromaprint releases (github.com/acoustid/chromaprint).
Windows on ARM uses the x64 builds (emulated). To upgrade: change URLs + checksums in the
script and re-run with `--force`.
Consequences: these ffmpeg builds are GPL-licensed. Shipping them as separate executables
next to the MIT app is fine, but release packages (M7) must include their license texts
and a source link.

## D-012 Synthetic audio fixtures with a manifest
2026-12-19 · accepted
Decision: `scripts/make_fixtures.py` generates all test audio (seeded, deterministic) into
`tests/fixtures/gen/` (~40 MB, git-ignored) and writes `manifest.json` describing each
file's expected results (BPM, key, format, quality verdict, duplicate group, problem).
Analyzer tests read expectations from the manifest. Tests needing fixtures skip with a
hint if they haven't been generated; CI always generates them. Bump `GENERATOR_VERSION`
when the fixtures change.

## D-013 Library roots live only in the database
2026-12-20 · accepted
Context: roots were listed both in config.toml and in the `library_roots` table, which
could disagree.
Decision: `library_roots` is the single source of truth (tracks reference it by id).
config.toml keeps only settings (quarantine dir, excludes, analysis, server).
Consequences: roots are managed via `cratewise roots add|list|remove` and the Settings
screen, not by editing config.toml.

## D-014 Spotify playlist matching is version 2
2026-12-20 · accepted
Context: the user's most wanted feature after cleanup: choose a Spotify playlist,
rebuild it from own files, list what's missing.
Decision: moved from roadmap v4 to v2, directly after v1 (know & clean). Implemented as
an optional, off-by-default integration plugin (D-002). Matching uses ISRC when the file
has it, otherwise normalized artist/title/mix plus a duration tolerance; uncertain
matches are shown for confirmation, never silently accepted.
Consequences: v1 must store ISRC and normalized artist/title/mix (already planned in the
tags analyzer). Spotify's Web API access rules for personal apps must be re-checked when
v2 starts; a CSV playlist import is the fallback if API access is restricted.

## D-015 M1 details: config writing, test isolation, root rules
2026-12-20 · accepted
- `tomli-w` (tiny, pure Python) writes config.toml; reading uses stdlib `tomllib`.
  Unknown settings are an error naming the setting, so typos don't silently do nothing.
- `CRATEWISE_HOME` env var puts config/data/logs under one folder. Every test sets it
  (autouse fixture), so tests can never touch the real app data.
- Root paths are made absolute with `os.path.abspath`, not `Path.resolve()`: resolve
  would turn a mapped NAS drive (Z:\) into its UNC path and follow junctions.
- Nested roots are refused (a folder inside, or containing, an existing root), so no file
  can be scanned twice. Removing a root forgets its tracks in the DB; files are never
  touched. `action_log` rows survive (track_id set to NULL) so history is never lost.
- Statuses/kinds are validated in code, not via SQL CHECK constraints, so adding a value
  never requires rebuilding a table.

## D-016 M2 scanner rules
2026-12-21 · accepted
- Quick hash = BLAKE2b (stdlib, no new dependency) over file size + three 256 KB pieces
  (start, middle, end), stored as `b2q1:<hex>`. Was "first + last 1 MB": the middle piece
  is real audio, so tracks with identical tags/artwork at both ends still differ, and a
  first scan reads ~0.75 MB per file instead of 2 MB (matters on a NAS). The prefix lets the
  scheme change later without confusing old values.
- Moved/renamed = a new file with the same (size, quick hash) as a file that disappeared;
  the old row gets the new path, so analysis results are kept. Among identical copies the
  one with the same file name wins. A copy (original still there) is a new track.
- Online-only (kDrive/OneDrive …) files are never opened: status `cloud_only`, no hash;
  they are matched as "moved" only by size + file name, and only if exactly one fits.
- Never marked `missing` by mistake: offline roots (NAS off, drive unplugged), folders that
  can't be listed, and roots not included in this scan are left alone. Missing files are
  written only at the very end, so an interrupted scan marks nothing missing. Missing rows
  are kept and become `present` again when the file reappears.
- Symlinks and Windows junctions are not followed (no loops, no double counting). macOS
  `._*` sidecar files are ignored. Files newly matched by `exclude_globs` count as missing.
- Hashing runs in 8 threads (I/O-bound); DB writes happen in batches of 500.
- Measured on Windows (synthetic small files): rescan of 50k unchanged files 5 s; first
  scan 30 s (150 s if Defender is still checking freshly created files). With real
  music the first scan is bound by reading ~0.75 MB per file.

## D-017 M3: jobs, analyzer pipeline, tags
2026-12-21 · accepted
- **mutagen** reads file info and tags (pure Python, wheels everywhere). It handles all
  formats in scope; no ffprobe fallback in M3. Truncated files whose header is intact
  (e.g. a cut-off FLAC) still look fine here; decoding in M4 will catch them.
- No separate `hashing` analyzer: the scanner's quick hash already covers it (D-016).
- Cheap analyzers run in threads (I/O-bound); one mutagen parse per track is shared by
  `fileinfo` and `tags` through `AnalysisContext.cached`.
- Re-run rule: never ran / different version / file changed / a dependency re-runs.
  Failed or skipped runs are **not** retried automatically (a broken file would fail
  every time); `--retry-failed` (API: `retry_failed`) retries them.
- `fileinfo` failing marks the track `unreadable` (and `present` again once it succeeds).
  The scanner keeps that status while the file is unchanged.
- Analyzers own a declared list of `tracks` columns; a re-run writes all of them (missing
  values become NULL), so stale values never survive. Unknown columns are refused.
- Jobs: one at a time in a background thread (server) or in the foreground (CLI), same
  code and bookkeeping. Running/paused jobs become `interrupted` on restart; resume
  re-queues them and the pipeline skips finished work. Migration 0002 adds `jobs.result`.
- Progress stream (SSE) polls the database every 0.5 s, so CLI-started jobs show up too.
- Local-only API guard: Host check + required `X-Cratewise: 1` header on writes
  (replaces the per-session token idea: same protection, nothing to hand to the UI).
- `match_key`: featured artists dropped, multiple main artists sorted ("A & B" == "B, A"),
  accents removed incl. ø/æ/œ/ł, trailing "Mix" dropped ("Extended Mix" == "Extended"),
  no key when artist or title is unknown. Lives in `core/matching.py` for reuse by
  Spotify matching (v2).
- Test copy (2028 files): cheap analysis 4.9 s (~400 files/s), 0 failures; 74 files have
  no tags at all, 79 artists and 154 titles come from file names, 88 Beatport WAVs carry
  their Beatport id in the name but no artist (fingerprints in M4 will match those).
