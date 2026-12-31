# Decisions

A log of design decisions. Newest at the bottom. "The user" is anyone who uses Cratewise. M-numbers (M12 …) are
steps of the development plan, G- and S-numbers its parts. Format:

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
Context: the project should be independent of any vendor.
Decision: GitHub repository; no runtime dependency on any AI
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
2026-12-19 · accepted; cue points: changed by D-065
Context: the first version is made for DJs who don't use cue points; only beatgrids/quantize, which Rekordbox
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
not in code, docs, scripts, CI or instructions.

## D-009 Project name: Cratewise
2026-12-19 · accepted
Decision: the project is called **Cratewise** (display name). Technical identifier
`cratewise` is used for the Python package, CLI command, repo name, config/data folders,
DB file (`cratewise.sqlite3`) and quarantine folder (`_cratewise_quarantine`).

## D-010 Keep Svelte (Node.js as a developer-only tool)
2026-12-19 · accepted
Context: is Node.js really needed? The alternative was server-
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
Context: the most wanted feature after cleanup: choose a Spotify playlist,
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

## D-018 M4: audio analyzers
2026-12-21 · accepted (tuning may change after the Rekordbox spot-check)
- **No librosa, no pyloudnorm.** librosa pulls in numba/llvmlite (big, slow first import,
  occasional Windows wheel lag). Everything is numpy + **scipy** (both have wheels for all
  three OSes). Loudness comes from ffmpeg's `ebur128` filter (stereo-correct, true peak).
- **One decode per track:** ffmpeg `asplit` → loudness + mono 44.1 kHz PCM; max 600 s.
  fpcalc gets the decoded PCM on stdin instead of reading the file again.
- **Process pool** (spawn) for audio analyzers, threads for cheap ones. Auto worker count
  for audio = **half the CPU cores** (not cores − 1): the first test-copy run with 7
  workers plus a parallel test run made the PC run out of memory. Per-worker memory was
  cut from ~220 MB to ~70 MB (chunked STFT, no double copy of the decoded audio).
- **Re-runs:** a dependency re-running no longer re-runs every dependent. An analyzer
  opts in with `rerun_with_deps` (none of the built-ins do; fixing tag parsing must not
  trigger hours of audio analysis). Runs skipped because a dependency failed resume
  automatically once the dependency succeeds.
- **BPM** (test copy, 455 tracks with Beatport BPM tags): 98.5 % within ±0.5 BPM, 98.7 %
  counting half/double. The remaining misses were 2:3 errors (121 → 80.67); adding 3:2
  candidates fixed 6/6 of them with no regressions on 80 correct tracks (tempo_key v2).
- **Key:** agreement with tag keys is low. On 700 tagged tracks (5-fold checked): first
  version (plain chroma, Krumhansl) ~25 % exact; harmonic/percussive separation + spectral
  peaks → **39.9 % exact, 56.6 % same-or-neighbour** (Krumhansl). Temperley / EDM
  profiles were worse, and a profile learned from the tags only reached 41.6 %, so the
  standard profile is kept. Part of the gap is the tags themselves: 18 % of tagged tracks
  say "A minor", and many of those (minimal/tech house, 2014 Beatport) are centred on G#
  or barely tonal. The Rekordbox spot-check decides whether this is good enough.
- **Quality thresholds:** cliff = ≥ 25 dB drop staying ≥ 8 dB down, searched 21.8–11 kHz;
  fake lossless ≤ 19.5 kHz, suspicious ≤ 20.5 kHz, lossy low bitrate < 256 kbps or cliff
  < 17 kHz, VBR ≥ 200 kbps with cutoff ≥ 18.5 kHz is ok. Fixtures: fake-lossless WAV found
  (cutoff 17.0 kHz), real WAV/FLAC/AIFF/M4A ok (no cliff), MP3 320 ok (20.4 kHz).
- **Energy** = 0.5 · RMS + 0.3 · onset density + 0.2 · brightness, each as a library
  percentile; recomputed after every analyze job.
- **Speed** (test copy, 4-core i5-10210U laptop, 4 workers): first version 22 tracks/min;
  now **41 tracks/min** (2028 tracks in 50 min, 0 failures). Gains: sample peak instead of
  true peak (`peak_db`, migration 0003; true peak alone cost ~1.2 s/track), resampling only
  the excerpts used, key chroma at hop 2048 with a 21-step filter (2.7× faster, same
  accuracy on 150 tagged tracks). More workers don't help on a 4-core laptop chip: it slows
  down when all cores are busy (1 → 4 workers = 1.7×).
- **Bug found on real files:** the decoder clipped samples to ±1.0. 93 % of the test copy
  peaks above 0 dBFS, so clipping added broadband distortion that buried MP3 cutoffs.
  Decoded audio is no longer clipped (only the 16-bit copy for fpcalc is).
- **Quality cutoff rule** (quality v2, tuned on 410 test-copy files: 102 WAV, 58 AAC, 250
  MP3): flat floor above (± 4 dB, ≥ 500 Hz) and music ≥ 20 dB above it, search 21.3–8 kHz,
  near-silence (−60 dB) counts as flat. 12/15 dB variants found a few more lossy cutoffs
  but flagged clearly more WAVs; 20 dB was chosen to avoid false "fake lossless" alarms.
  Verdict thresholds unchanged.
- **Full test-copy results:** BPM 99.2 % agree with tags (half/double counted), key 39.3 %
  exact / 54.1 % same-or-neighbour. Quality: 3 WAVs `fake_lossless` (16–17 kHz cutoffs:
  "Can't Stop" and two DJ-set recordings), 10 WAVs `suspicious` (19.7–20.4 kHz); 305 MP3s
  `low_bitrate`, including ~150 files labelled 320 kbps whose cutoff is 15–17 kHz (made
  from 128 kbps sources); all 58 AACs `low_bitrate`. 1803 tracks peak above 0 dBFS.


## D-019 M5: browsing API

- **Track list**: filters become one SQL `WHERE` (FTS5 for text: every word must match as
  a word prefix, words are quoted so user text can't break the query). Sorting puts empty
  values last in both directions; ids are sorted first and the page's columns fetched
  afterwards, so deep pages stay fast. 50k synthetic tracks: every filter/sort < 80 ms,
  Overview numbers ~260 ms (`tests/test_tracks_perf.py`; target < 300 ms).
- **"Added"** (sort and Overview chart) is the file's date on disk, not the scan date:
  the first scan sees the whole library at once.
- **Preview audio**: files browsers can play (MP3, FLAC, PCM WAV, AAC, Ogg) are sent as
  they are, with range requests for seeking. Others (AIFF, ALAC, MP3-in-WAV, WMA …) are
  converted once by ffmpeg into a 16-bit FLAC copy in `<data>/preview-cache/` (max 1 GB,
  oldest removed first). FLAC because it's lossless, always built into ffmpeg and plays in
  every current browser; a whole file (not a live stream) so seeking works.
- **Show in folder**: `explorer /select,"<path>"` on Windows (Explorer needs the quotes
  after the comma, so this one call uses a command line; Windows paths can't contain
  quotes), `open -R` on macOS, `xdg-open <folder>` on Linux.
- **UI preferences** (columns, saved filters) are JSON values in the `settings` table
  under `ui.<name>`; config.toml values are changed through `PUT /api/settings`.
- **UI**: hash routes with the filters in the URL (bookmarkable, back button works);
  the Library table is virtualized (only visible rows exist, pages of 200 fetched while
  scrolling). "Re-analyze" on selected tracks sends `force: true` (re-runs even
  up-to-date analyzers; only allowed together with `track_ids`). Energy (stored 0–1 as a
  rank within the library) is shown as 0–10.
- **DB connections in the API** are opened with `check_same_thread=False`: FastAPI may
  open a request's connection in one worker thread and run the endpoint in another. Each
  connection still serves one request only.


## D-020 M6: cleanup (duplicates, issues, quarantine)

- **Fingerprint matching**: similarity = share of identical bits between two Chromaprint
  fingerprints over the aligned overlap (random audio ≈ 0.5). On a test library of real files
  every real duplicate scored ≥ 0.92 and every different song ≤ 0.84, so the threshold
  is **0.90** (CLEANUP.md said "start at ~0.85"). Confidence 0.80 at the threshold up to
  0.99 for identical audio. Different mix names ("Original" vs "Radio Edit") need
  **≥ 0.97** (near-identical audio, e.g. the same file retagged), on top of the length
  guard (±3 s or ±2 %).
- **Candidate search** without comparing every pair: each track is indexed by ~15 s of
  fingerprint values (low 4 bits dropped) plus an 8-second length bucket; pairs sharing
  ≥ 4 values are compared at small shifts (±3 frames) and at the most common shift
  (different silence at the start). Shared values rarely line up at one shift, so
  counting per shift (first try) missed real duplicates. 50k synthetic tracks: ~13 s;
  the test copy (2,028 tracks): 0.5 s, 473 groups (439 exact copies, 33 same audio, 1
  same name).
- **same_metadata**: confidence 0.7 if a fingerprint is missing; if both exist but don't
  match, 0.5–0.7 by similarity (the audio argues against it, so it is shown, not
  auto-resolved: "Resolve all ≥ 95 %" never includes these).
- **Groups**: union-find, strongest links first, so kind/confidence are the weakest link
  actually needed. Recompute keeps a group's id, "not duplicates" status and the user's
  keeper when its members are unchanged; a new copy makes it a new open group.
- **Keeper scoring** as in CLEANUP.md, with: cutoff points capped at the file's Nyquist
  frequency (a missing cutoff = full range), "tidy filename" not for names ending in
  "(2)"/"copy", ties broken by the shorter path. New `[cleanup]` config section:
  `preferred_formats` (default aiff, flac, wav, mp3 → +10/+8/+6/+2) and
  `preferred_folders` (+5), editable in Settings.
- **Issues**: `clipping` only from 10 % clipped samples (loud club masters: median 2.8 %
  on the test copy, so a lower limit would flag most of the library); `missing_tags`
  only after the tags were read (right after a scan every track would look untagged).
  Each issue stores a ready sentence (`details.text`), e.g. "Says 320 kbps, but the sound
  stops at 16.1 kHz (typical of a 128 kbps MP3): probably re-encoded from a worse file."
- **Quarantine engine** (`core/actions.py`): plan (nothing changes) → user confirms →
  `planned` rows written in one transaction → a job moves the files. Each file goes
  `planned → moving → applied|failed`, undo `applied → restoring → undone` (or back to
  `applied` with an error). Startup recovery looks where each `moving`/`restoring` file
  really is; never-started `planned` rows become `failed` ("nothing changed"). Between
  drives: copy to `<name>.cratewise-partial`, compare size + full hash, rename, then
  remove the original; if the original can't be removed (file in use), the copy is
  removed again. Nothing is ever overwritten: plan targets get " (2)", restores to a taken
  spot get " (restored)" and the track row follows the new path. Empty batch folders are
  removed after an undo (only empty folders). New table `action_batches` (one row per
  user action: label, folder, duplicate groups to mark resolved) — migration 0004.
- **File-action job lane**: moving files is a job (progress, errors, cancel), but runs in
  its own lane so it doesn't wait behind a 50-minute analysis. Scans and file actions
  share a lock and never overlap (a scan could otherwise take a file being moved for a
  missing one). Analysis may run alongside; it no longer overwrites a track status that
  changed meanwhile. File-action jobs can't be resumed after a restart (their files were
  already marked "not moved"); the user starts them again.
- **Plans** live in server memory for an hour and can be used once.
- After an analysis (whole library), duplicates and issues are recomputed automatically;
  issues also after a scan and after moving files.


## D-021 M7: packaging and release

- **Control window, not a tray icon** (they
  were away, so this default was picked and can be swapped): double-clicking the app
  starts the server, opens the browser and shows a small "Cratewise is running" window
  with **Open Cratewise** / **Quit** and a "Show log files" link. Built with Tk, which
  comes with Python: no extra dependency, behaves the same on Windows, macOS and Linux.
  A tray icon (pystray) needs Pillow plus per-OS quirks (main thread on macOS,
  AppIndicator on Linux). Closing the window = Quit; if a job is running it asks first
  (work done is kept; quarantine moves stay undoable). Without a screen it serves until
  Ctrl+C. `cratewise app` starts the same thing from a checkout.
- **Single instance**: `/api/health` now says `"app": "cratewise"`. Starting again while
  it runs just opens the browser. If the configured port is used by another program,
  the next free one (up to +19) is taken.
- **Windowed app, logs to file**: no console window; `cratewise.log` in the log folder
  (rotating, 5 MB × 4). stdout/stderr go to the same file.
- **PyInstaller one-folder build** (`packaging/cratewise.spec`, `scripts/build_app.py`):
  the UI, migrations, ffmpeg/fpcalc and the window icon inside; `.app` bundle on macOS.
  PyInstaller and Pillow are a separate `build` dependency group, so normal installs
  and CI tests don't get them. Analysis worker processes work thanks to
  `multiprocessing.freeze_support()` in `packaging/cratewise_app.py`.
- **Self-test before packing**: the built app runs `--self-test` in a throw-away data
  folder: start the server, load the UI, scan and fully analyze one generated test tone
  with 2 worker processes. The build fails if any analyzer fails. Found a real problem
  on the first try (a module missing from the build), so it stays.
- **Archives**: `Cratewise-<version>-<os>-<arch>.zip` (`.tar.gz` on Linux, so file
  permissions survive) containing the app, "Read me first.txt" (with the SmartScreen /
  Gatekeeper steps) and `LICENSES/`. Windows x64 ~115 MB. macOS: Apple-chip build only
  (GitHub's Intel Mac runners are being retired); unsigned, ad-hoc signed by PyInstaller.
- **Licenses**: `LICENSES/` holds Cratewise's MIT license, GPL-3.0 (FFmpeg), Chromaprint's
  license + LGPL-2.1, Python's license and every bundled Python package's license files,
  listed in `THIRD-PARTY-NOTICES.md` (generated from the installed package metadata).
  Note: **mutagen** (tag reading) is GPL-2.0-or-later and is linked into the app, so the
  packaged app as a whole is distributed under GPL terms. That's fine for a free,
  open-source app (the source is public); Cratewise's own code stays MIT. If the app
  were ever sold closed-source, mutagen would have to be replaced.
- **Release workflow** (`release.yml`): a tag `v*` builds on Windows, macOS and Linux,
  checks the tag matches `pyproject.toml`'s version, and publishes a GitHub *pre-release*
  (version 0.x) with the archives. "Run workflow" by hand makes test builds (archives
  attached to the run, no release).
- **Icon**: a record in a crate, teal on dark (`scripts/make_icon.py`, same drawing as
  `ui/public/favicon.svg`, which replaces Vite's placeholder logo).


## D-022 Version 2 starts: Spotify match
2026-12-24 · accepted
Context: Spotify playlists should be compared with the library right after v1. They
have Spotify Premium; Spotify's rules changed in Feb 2026 (personal/"development" apps
need a Premium owner, max 5 users; Spotify-made playlists stay blocked; playlist items
moved to `/playlists/{id}/items` with a new item shape).
Decision: each user registers their own Spotify app and pastes its Client ID; login via
PKCE on the loopback redirect URI; read-only scopes; CSV import as fallback for blocked
playlists. "Owned" follows a simple rule: other *edits* of the same song count (radio ↔
extended ↔ original), remixes / other remixers / dub / instrumental don't (shown as
"other version owned"). Liked Songs importable. Milestones M8–M10.
Consequences: no new dependency (stdlib HTTPS); tokens in a separate file; a third job
lane for network work.

## D-023 M8: Spotify connection and playlist import
2026-12-24 · accepted
- HTTP with `urllib` only; retries on 429 (honours Retry-After up to 60 s) and 5xx; an
  expired/revoked access token (401) is refreshed once, then the call is retried.
- Playlist items: `/playlists/{id}/items` first, `/tracks` on 404 (pre-2026 route); the
  parser accepts both item shapes (`item` object, or `track` object). Podcasts and empty
  slots are skipped.
- Spotify titles carry the mix after " - " ("Opus - Extended Mix"); it is split into
  `mix` only when the tail contains a mix word (same list as the title analyzer), so
  "Stay - Bonus" stays whole.
- Login state (PKCE verifier) is kept in memory for 10 minutes; the callback always
  redirects back to `#/playlists` with `connected=` or `spotify_error=`.
- Errors the user can fix (not connected, 403 user not added, 404 Spotify-made playlist)
  carry `user_facing = True`, so the job shows the plain message instead of a traceback
  name. One failing playlist doesn't stop the others in the same import.
- The token is tied to the Client ID; changing the ID in Settings asks to reconnect.
- CSV import: Exportify columns or any file with artist + title (also `;`/tab separated,
  `m:ss` durations), max 20 000 rows.

## D-024 M9: playlist matching computed live
2026-12-24 · accepted
- Match results are computed when a playlist (or the list of playlists) is requested,
  from an in-memory index of the library that is rebuilt when tracks change (cheap
  signature query). 2028 tracks: index 0.2–0.3 s, matching 2000 entries 0.2 s. Nothing
  goes stale after scans, quarantine moves or undo, and there is no re-match job.
- Only the user's decisions are stored (`playlist_decisions`, migration 0006), keyed by
  Spotify id / ISRC / normalized artist-title-mix, so they apply in every playlist.
- "Version" = the mix name minus edit words (original, extended, radio, edit, club,
  remaster, years …). Same version = the same production; remixer names,
  dub, instrumental, VIP, live, acapella, someone's "Edit"/"Re-Edit" stay different.
- Same artist + title + version but a different length counts as another edit (owned),
  not as uncertain: on the test library this is almost always an unlabeled radio edit.
- Checked on the test library (scratch DB copy): every tagged track (1954) finds itself
  from a Spotify-style entry; a made-up remix of each is never counted as owned.

## D-025: look and player
2026-12-25 · accepted
- Chosen: "Studio at night"; key colours everywhere,
  always with the key as text too; artwork in the library list on by default; waveform
  "as beautiful as possible, as complex as necessary" → three frequency bands in their
  own colours; order: U1 + U2 first.
- Inter (variable, SIL OFL) via `@fontsource-variable/inter` and Lucide icons
  (`@lucide/svelte`, ISC, tree-shaken per icon) are bundled into the UI build, so the app
  looks the same offline. Licences in `packaging/licenses/`.
- Key colours: the 12 Camelot numbers go once around the OKLCH hue circle (neighbours
  on the wheel look alike), A darker than B; theme-aware via CSS variables.
- The bottom bar is now only the player; the running job moved to the sidebar, together
  with live counts (duplicates to review, open issues, playlist songs to check).
- Status messages became toasts (`lib/toast.svelte.ts`) instead of text lines in pages.

## D-026 Waveforms and cover art
2026-12-25 · accepted
- New audio analyzer `waveform` (v1): 1000 slices of the decoded audio (≤ 600 s), per
  slice the sample peak and three band levels (< 200 Hz, 200 Hz–2 kHz, > 2 kHz) from a
  Hann-windowed FFT padded to a fast length. Each band scaled to its own 99th percentile
  but at most 20 dB boost (a track without highs mustn't show noise as highs). 8-bit,
  ~4 KB per track. ~0.3 s per track on top of ~2 s decoding.
- Stored in a new table `track_blobs` (migration 0007), not in `tracks`, so list queries
  and `SELECT *` stay small. Analyzers declare `blobs = (...)` like `columns`.
- The player asks `/api/tracks/{id}/waveform`; if the analysis hasn't reached the track
  yet, the server decodes it on the spot (1–3 s) and stores the result with an analysis
  run, so the next analysis job skips it.
- Drawing (UI): bands layered low → mid → high at 100 / 60 / 32 % of the height with a
  1.6 gamma, peak outline behind; compared on real tracks against the raw values, this
  shows kicks, breaks and drops much more clearly.
- Cover art: embedded picture (ID3 APIC, FLAC, Vorbis/Opus, MP4 `covr`; front cover
  preferred) or `cover/folder/front.jpg` next to the file, made into square JPEG
  thumbnails (64 / 160 / 512 px) with **Pillow, now a runtime dependency** (was only in
  the build group). Cached in `<data>/artwork-cache/`, a `.none` marker for files
  without art. Library files are only read.

## D-027 U3: library list and track drawer
2026-12-25 · accepted
- New default columns: cover (26 px thumbnail) first, energy as a 5-segment meter after
  the key. Saved column layouts get a version (`v: 2`); older ones get the cover column
  added once (artwork is on by default), everything else is kept.
- Key as a coloured chip, format as a badge (lossless in the accent colour), quality as
  an icon only (quiet grey tick when fine, amber / red when not; the word on hover):
  half the test library is "low bitrate", and the pills were louder than the music.
- Rows 32 px (room for the cover), still dense. Right-click menu on rows: play, details,
  show in folder, copy paths, analyze again, quarantine (acts on the selection).
- Track details became a full-height drawer (420 px): cover over a blurred copy of
  itself, waveform, six tiles (BPM, key, energy, loudness, quality, file), other copies
  of the song (from duplicate groups, click to open), playlists the file stands for a
  song in (`GET /api/tracks/{id}` → `playlists`, computed with the playlist matcher),
  open issues; the rest folded away (sound quality / spectrum, key details, file, tags,
  analysis runs).
- The key wheel (filter and Overview) uses the key colours too.

## D-028 U4: Overview dashboard
2026-12-25 · accepted
- Top: a **health card**. Score = share of present tracks that are analyzed, have no
  quality problem (fake lossless, low bitrate, suspicious), have artist + title, and
  aren't an extra copy in an open duplicate group. Next to it the three most important
  next steps (duplicates → fake lossless → not analyzed → suspicious → low bitrate →
  missing tags, those with a count > 0), the rest as links, and four plain facts.
- Charts follow the bundled dataviz method: thin columns with rounded tops, hairline
  grid, hover/keyboard values on every chart, a "table" switch on every card, one
  y-axis. Tempo: histogram with house / techno / DnB zones; drag (or click) opens the
  library at that BPM range. Years released: same, drag opens years. Keys: the coloured
  wheel, share as brightness, hover readout in the middle. Formats and quality: one
  segmented bar each with share inside and a legend. Growth: running total per month of
  file dates (line + wash, crosshair). Genres and labels: top 12 ranked bars.
- Format colours are fixed per format (MP3, FLAC, WAV, AIFF, M4A, then "other" grey),
  never by rank; the 5 hues were checked for colour-blind separation on both surfaces
  (`--series-*` in app.css). Quality uses the state colours (ok, warn, a new
  `--serious`, bad).
- New endpoint `GET /api/stats/insights` (health, genres, labels, added per month),
  separate from `/api/stats` so neither gets slow; both < 0.5 s at 50k tracks.

## D-029 Enrich plan (version 3 + database part of version 5)
2026-12-25 · **proposed**
- Order: finish the user's open checks (above all the M7 real-library run), U5–U7 and
  M10 first; then M11 value layers + review → M12 identify (AcoustID, MusicBrainz, Cover
  Art Archive) → M13 sound models → M14 Discogs → M15 own genres / mood / time-of-day →
  M16 LLM gap filler. (Changed by D-033: the genre tree M15 now comes right after M11,
  and mood / time-of-day / set-role labels become M17.)
- Three value layers per field: tag (existing `tracks` columns, owned by analyzers), found
  (`track_values` with source, confidence, status, date, link + quote), own (same table,
  `source = user`, never touched by jobs). Shown value: own > tag (unless empty or junk)
  > accepted found value by per-field source priority. Materialized in `track_display`;
  search indexes shown + tag values.
- Fingerprints: the stored raw 120 s values are compressed in Python to AcoustID's format
  (checked identical to fpcalc's output); no re-decoding.
- Identification: auto-accept only with score ≥ 0.90, length within 3 s, no version
  conflict (D-024 rule) and agreeing or missing names; ask in between; reject on version
  conflict or low score. Year = recording's first release date; release chosen by tag
  match, then official single/EP, non-compilation, earliest.
- Found values per file, shared through a per-entity cache; own values offered for all
  copies; on resolve they move to the keeper (undoable).
- Sound models: official Essentia ONNX files (EffNet + heads, MusiCNN + DEAM), downloaded
  on request with license acceptance (CC BY-NC-ND/SA, non-commercial), never bundled.
  Arousal is a new field; `energy` keeps its library-relative meaning.
- LLM: provider-neutral, user-triggered only, structured answer with URL + quote per
  value, "not found" valid, every source re-checked by Cratewise, never auto-accepted, no
  audio values, cost estimate + monthly limit.
- Online services off by default, each switched on separately; keys in the OS credential
  store; a request log shows what was sent.

## D-030 U5: duplicate comparison cards, issues by problem
2026-12-25 · accepted
- Duplicates: one card per group with the copies side by side (cover, keep button,
  play, mini waveform scaled to the copy's length, the keeper's reasons) and rows for
  track, format, sound, length, size, tags, cover, BPM/key, folder (relative to the music
  folder), file name. Rows where all copies agree are greyed out; only differences stand
  out. Waveforms load for the selected card only (they may need a decode). A progress
  ring shows reviewed groups and space freed so far (`freed_bytes` in the summary:
  non-keepers of resolved groups now in quarantine).
- Issues: grouped by problem in a side list, each with a plain explanation and a
  suggested fix, plus the actions that fit (copy as shopping list for quality problems,
  quarantine for broken / fake / tiny files, ignore). With nothing selected the actions
  apply to the whole group; ignoring more than one that way asks first.
- Suggested fix for missing tags (`suggestion` on issue items): the tags of another copy
  of the same song (duplicate group), and for Beatport downloads named
  `<id>_<Title>_(<Mix>)` a link to `beatport.com/track/-/<id>`. On the test copy 68 of
  74 untagged files get the link. Shown only; tag writing stays later. Beatport blocks
  scripts, so the link format was checked by hand (works, 2026-12-25).

## D-031 U6: set flow chart and cover mosaics for playlists
2026-12-25 · accepted
- Set flow on the playlist page: BPM and energy of your own files in playlist order, as
  two stacked charts sharing one x-axis (not one chart with two y-scales). BPM dots wear
  their key colour; a dashed amber mark sits between two **neighbouring** owned tracks
  whose keys don't mix (same rule as `core/keys.compatible`: same key, ±1, or relative
  major/minor). No mark across a missing song: the mix there is still unknown. Missing
  songs break the lines. Hover / arrow keys show the track, click / Enter plays it, and
  there's a table view.
- Playlists without an image (CSV) get a 2×2 mosaic of the covers of the first four
  owned files with artwork (`covers` in `GET /api/playlists`; matched files now carry
  `bpm`, `key_camelot`, `energy`, `has_artwork`). The match index cache also notices
  changes to those columns.

## D-032 U7: command palette, shortcut sheet, undo message, accessibility pass
2026-12-25 · accepted
- **Ctrl+K / ⌘K** (also the "Search…" button in the sidebar): one box to jump to a page
  or problem group, find a track (opens it in the library and plays it), or run an
  action (scan, analyze, search duplicates, check issues, play/pause, theme, sidebar).
  Matching is by word start, so "jamie" finds tracks, not pages.
- **?** shows every keyboard shortcut. Page shortcuts stay quiet while an overlay is open.
- After moving files to quarantine without problems, no dialog to click away: a message
  "Moved N files (size) to quarantine" with **Undo** (same as Undo in History). With
  failures the dialog stays and shows them.
- Playlists: Yes / "Use it" show the answer immediately (optimistic), reload after,
  and roll back on error.
- Motion: pages fade in (160 ms); everything respects the system's "reduce motion".
- Accessibility: axe-core on every page in both themes now reports **no violations**.
  To get there: `--faint` text brightened (dark) / darkened (light) to ≥ 4.5:1; light
  accent, ok and warn darkened so they read as text (teal `#087268`, also on teal tints);
  status fills carry white text in light mode (`--on-status`); grid cells, chart sliders
  and empty table headers got proper roles/names; links inside text are underlined;
  skip-to-content link; dialogs keep focus and return it when closed.

## D-033 Own genre tree, genre map and separate labels
2026-12-25 · **accepted** (some details are settled while
building)
- Genres form an editable hierarchy with several parents and aliases. Loops are refused
  in the application (closure lookup inside the write transaction; SQLite triggers can't
  recurse), with a startup self-check and a property test.
- Tracks store only their most specific accepted genres (`track_genres`), each with
  source, confidence and status. User additions and removals are never recomputed; a
  removal also blocks the genre's descendants.
- Outside names (file tags, Discogs genres/styles, MusicBrainz genres, the model's 400
  Discogs styles) go through one `genre_map`; unmapped names are listed with counts and
  examples. The model reuses the Discogs style mappings.
- Filters: a genre includes its descendants (`genre_closure`), with "only this genre",
  exclusions (one match excludes) and "no genre".
- Mood, time of day and set role are separate flat label lists, never genres (M17).
- Seen as a zoomable sunburst with drill-down to genre pages; the outline is the editor
  and the table view.
- Order: M15 genre tree comes right after M11 (works with file tags alone); the old
  M15 label part becomes M17.
- The seed tree adds **Slow House** under House (aliases Schneckno, Keta Pop, Slow-mo
  House, Downtempo House), for the slow (90–110 BPM), percussive Berlin / Garbicz house
  some call "downtempo". The word "downtempo" is handled by per-source mappings
  (own tags → Slow House, Discogs / model → Downtempo) and by tempo hints on genres,
  which only ever *suggest* a genre.

## D-034 M10: Rekordbox export, shopping list, refresh
2026-12-25 · accepted
- **M3U8** (`GET /api/playlists/{id}/export.m3u8`): `#EXTM3U`, `#PLAYLIST:<name>`, then
  `#EXTINF:<seconds>,<artist> - <title> (<mix>)` and the file's full path as stored, in
  playlist order, UTF-8, downloaded by the browser (Downloads folder; the server writes
  nothing). Included: owned, other edit owned, confirmed; "please check" only when the
  user ticks it. Files gone since the last scan are skipped and counted
  (`X-Cratewise-Skipped`). File names: Windows-safe, Unicode kept, reserved names
  prefixed. Rekordbox: File → Import → Import Playlist.
- **Shopping list** (`/missing` JSON + text, `/missing.csv`): missing songs (optionally
  the ones to check) in playlist order with Beatport and Bandcamp *search* links
  (`beatport.com/search?q=`, `bandcamp.com/search?q=…&item_type=t`), up to two artists +
  title, plus the mix unless it's a plain one (Original / Extended / Radio …). CSV is
  UTF-8 with a byte order mark (Excel shows umlauts), comma-separated.
- **Refresh** (`spotify_import` with `only_changed`): one metadata call per playlist;
  unchanged snapshot ids are skipped without fetching tracks. Liked Songs has no snapshot
  id, so Cratewise stores `liked:<count>:<newest added_at>`. The result says per playlist
  how many songs were added / removed. Decisions survive because they're stored per song.

## D-035 M11: value layers stored in place (tag columns + shown columns)
2026-12-25 · accepted
- **Tag layer:** the tags analyzer now writes `tag_artist`, `tag_title`, `tag_mix`,
  `tag_album`, `tag_label`, `tag_catalog_no`, `tag_year`, `tag_isrc` (migration 0008
  copies the old values there).
- **Shown values stay in the familiar columns** (`artist`, `title`, …, plus `match_key`),
  recomputed by `core/values.py` whenever a layer changes. This replaces the planned
  `track_display` table. Why: every list, filter, sort, search,
  duplicate and playlist matcher already reads these columns, so they all follow the
  user's edits with no join and no speed cost. `value_sources` (JSON) says which shown
  values don't come from the tag.
- **Found and own values:** `track_values` (source, confidence, status, dates, url/quote,
  `inherited_from`). One own value per file and field.
- **Order:**
  1. own value;
  2. a suggestion the user accepted;
  3. the tag, unless empty, junk ("Unknown Artist", "Track 01", web addresses) or only
     guessed from the file name;
  4. a value accepted automatically, best source first;
  5. the guess / junk tag.

  An accepted suggestion beats the tag because accepting is the user's decision.
- **Editable fields:** text details only (artist, title, mix, album, label, catalogue
  no., year, ISRC). BPM/key stay measured-only.
- **Editing:**
  - "Also for the other copies" is on by default; it writes one own row per file of the
    song's duplicate groups.
  - An empty own value hides a wrong tag.
  - A resolve copies the removed copies' own values and accepted decisions to the
    keeper (fields where it has none); undo removes them again.
- **First source:** `copy`. After "Find duplicates", an untagged or junk-tagged file gets
  the details of a tagged copy of the same song as suggestions. Suggestions equal to what
  is already shown are skipped, and rejected ones are never offered again.
- **Not yet (M12):**
  - `ext_cache`;
  - conflicts between a real tag and a found value;
  - playlist matching against old tag text too;
  - a per-cell source marker in the library (the drawer shows it).
- **Speed (50,000 tracks):** first full recompute about 11 s (once, during the first
  tag read); bulk edit of 5,000 tracks 1.4 s; the library list is unchanged.

## D-036 USB export for CDJs / XDJs (M18)
2026-12-25 · proposed
- Cratewise playlists should go on a USB stick that the XDJ-1000MK2 reads like a
  Rekordbox export. - **Target format:** `PIONEER/rekordbox/export.pdb` plus per-track ANLZ files (.DAT /
  .EXT) and `Contents/`. Not the newer Device Library Plus (the XDJ-1000MK2 doesn't
  read it). File systems: FAT32 or HFS+; Cratewise never formats a stick.
- **Beatgrid, in order of preference:**
  1. a read-only copy of the grid the installed Rekordbox already has;
  2. a new Cratewise beatgrid analyzer, calibrated against those grids;
  3. none, with the track listed in the report.
- **Writer:** chosen after a spike (rekordbox-pdb in Python, or our own writer from the
  crate-digger spec, with cdj-export and rekordcrate as references). Verified against a
  Rekordbox-made reference stick and on an XDJ-1000MK2.
- Dedicated sticks only at first; a Rekordbox-made stick is refused, not modified.
- **Order:** after "Identify online".
- **Answers (2026-12-26):** WAV and MP3 (Q-U1); write `export.pdb` + ANLZ only, no
  `exportExt.pdb`, to be confirmed in the spike (Q-U2); dedicated empty sticks only
  (Q-U3); Rekordbox 7, grids for some files only, so both grid sources are built (Q-U5).

## D-037 M15: own genre tree, genre map, track genres
2026-12-25 · built
- **Tables** (migration 0009): `genres`, `genre_parents` (several parents, no loops),
  `genre_aliases`, `genre_closure` (rebuilt after every tree edit), `genre_map` (outside
  name per source → genre / label / ignore), `track_genres` (one row per track, genre and
  source; status auto / review / accepted / rejected; `shown` marks the most specific
  ones) and `tracks.genre_names` (the shown names, for the column and sorting).
- **Seed:** about 67 genres (Slow House included) and a tag
  map for the compound Beatport names, written once (settings key `genres_seeded`); the
  user's edits are never overwritten.
- **Lookup order differs from plan 5.2:** a genre's own name or alias comes *before* a
  mapping made for another source. Reason: "Deep House" as a tag should land on Deep
  House even if a Discogs "Deep House" was once mapped elsewhere; the explicit mapping
  for the same source still wins over everything.
- **Most specific across all sources** (Q-G7): an ancestor is hidden when a descendant
  is present, whatever the sources; siblings stay. Shown names are ordered: the user's
  first, then by confidence, then by name.
- **The user wins:** accepting a genre removes the user's own rejections of its
  ancestors; rejecting one removes the user's accepts of its descendants (rejecting
  House drops an accepted Slow House) and blocks it and everything below from all sources.
- **Tempo hints** suggest a genre with a BPM range when the track's BPM fits and a
  shown genre is its parent, a sibling, or a sibling of its parent (so "Techno at 100"
  and "Electronica at 95" get "Slow House?"; "Electronic" alone and other branches
  don't). Only 60–200 BPM. Suggestions never filter; they show in the drawer and on
  Review, grouped by genre with Yes / No to all.
- **Library column:** two names, then "+n" (Q-G6); the old tag text is its own column
  "Genre tag". Filters: genre (with the ones below), only this, leave out, no genre yet,
  genre tag contains. Old saved views with `genre=<text>` still work (read as the tag).
- **Genre map:** a zoomable sunburst; colour follows the first-ring genre (slots 1–8,
  validated in both themes; slots 6–8 added to app.css), deeper rings are lighter
  steps, hatched arcs are tracks with no more specific genre, grey is no genre. The
  table view lists the tree. Keyboard: arrows, Enter to zoom, Backspace to go up.
- **Speed (50,000 tracks):** full recompute 2.2 s; genre filters and the tree payload
  under 300 ms.

## D-038 M12: identify online (AcoustID, MusicBrainz, Cover Art Archive)
2026-12-26 · accepted
- **Switches:** `[online]` in config.toml: `acoustid`, `musicbrainz`, `coverart`, all off
  by default (R1, tested). MusicBrainz is required to identify; AcoustID is needed for
  files without an ISRC tag.
- **Keys:** the user pastes both AcoustID keys (the application
  key of the app they registered, and their own user key) in Settings. They are stored
  in the system password store through the new dependency **`keyring`** (pure Python,
  wheels for all platforms; Windows Credential Manager). Fallback: environment variables
  `CRATEWISE_ACOUSTID_CLIENT` / `CRATEWISE_ACOUSTID_USER`. No key is built into release
  builds for now. Keys are never in the database, config, logs or the request log.
- **Fingerprints:** the stored raw values are compressed in Python (`core/fpcompress.py`),
  identical to fpcalc's output (test). No audio is decoded again. Q1 (do our fingerprints
  give the same answers as `fpcalc <file>`) is still to check on the test copy with the
  user's keys.
- **Order of lookups:** the file's own ISRC (tag or the user's value; never one found
  online) → MusicBrainz `isrc/`; otherwise AcoustID. Copies with the same fingerprint
  share one lookup. Files with nothing to look up with (not analysed yet, or AcoustID
  off and no ISRC) are skipped, not marked "not found", so they are picked up later.
- **Rules:** (accept ≥ 0.90 and ≤ 3 s and names agree and one
  production; ask ≥ 0.70; reject other versions, > 30 s and > 10 % length difference,
  low scores). Release choice 6.3 (file's album, official, single/EP, not compilation /
  DJ-mix / live / remix, not Various Artists, digital for store downloads, earliest).
- **Values:** source `musicbrainz`, status `auto`, confidence `min(s, 1 − d/30)` (1.0
  after the user's yes). They fill only empty or junk tags and never replace a real tag
  or the user's value (D-035 order). **Deviation from 3.3:** a real tag that disagrees
  with a found value does **not** create a review item yet: on a library of real tags it
  would flood Review. The drawer shows both; the user can edit. Revisit with real data.
- **The user's say:** Review → "Is this the right recording?" (pick one, or none of
  these; copies answer together). Drawer → "Found online": the recording, release,
  "Not this recording" (values removed, never looked up again), "Look up again". A file
  the user decided is never looked up again unless the user asks.
- **Tables (migration 0010):** `identifications` (one row per file), `ext_cache` (zlib
  JSON; 180 days, "not found" 30 days), `rate_limits` (shared speed limits, R7),
  `request_log` (R12; last 20,000 kept). No separate queue table: the per-file state is
  the queue, so a cancelled run resumes with the files not done yet (R6).
- **Speed limits:** AcoustID 2/s, MusicBrainz 1 per 1.1 s, Cover Art Archive 1/s; 429 /
  503 / 5xx retried up to 5 times with growing waits, honouring Retry-After.
  About 3 s per new recording (AcoustID + recording + release lookups); ~2,500 tracks
  (a typical collection) take about 2 hours the first time.
- **Covers:** only for files without an embedded picture; kept in
  `<data>/online-covers/`, served when the file and its folder have no picture.
- **Playlist matching:** every ISRC found for a file counts (a recording can have several).
- **User-Agent:** `Cratewise/<version> ( <project URL> )`, the public repository; never
  the user's email.

## D-039 M18: own export.pdb / ANLZ writer, own beat grid
2026-12-26 · accepted (spike stage; hardware test pending)
- **No library dependency.** No maintained Python package writes `export.pdb`
  (`rekordbox-pdb` and `rekordcrate` aren't on PyPI; `pyrekordbox` reads ANLZ and
  master.db but doesn't write the device database). Cratewise has its own writer in
  `core/usb/pdb.py` and `core/usb/anlz.py`, from the crate-digger Kaitai spec and Deep
  Symmetry's analysis. Third-party exports were used as data only (never run).
- **Checked byte for byte** against real Rekordbox exports during development: an empty
  export is reproduced exactly; track, artist, label and key rows, and the fixed ANLZ
  tags (header, path, seek index, beat grid, empty cue lists), match. Real export files
  aren't in the repo (licence); repo tests use our own reader.
- **What's written:** `export.pdb` (no `exportExt.pdb`), ANLZ `.DAT` + `.EXT` (no
  `.2EX`, no song structure: the XDJ-1000MK2 doesn't use them), the files under
  `Contents/<artist>/<album>/`, and `PIONEER/cratewise-export.json`.
- **Waveform colours** are Cratewise's approximation (low/mid/high from three filter
  bands); players draw bytes 3–5 of the colour preview, which is what's filled
  meaningfully. Looks may differ from Rekordbox; the grid is what matters.
- **Own beat grid** (`core/usb/grid.py`): constant tempo, lined up with the bass attacks
  (all attacks would sit on off-beat hi-hats), round tempo preferred, downbeat by bass
  energy. Rekordbox's own grids (D-036 option 1) come next and win when present.
- **Safety:** sources only read; Rekordbox sticks refused; temp name + rename,
  database last; same-size files not copied again.

## D-040 Genre map: "Universe" view
2026-12-26 · accepted
- **Form:** zoomable circle packing (genres nested as bubbles, area = songs) with every
  song drawn as a dot inside its most specific genre; the sunburst stays as "Rings".
  Packing keeps every name inside its own shape, so labels fit; songs as dots make the
  map something to play with, not just to read.
- **Canvas 2D, not SVG or THREE.js:** thousands of dots, glow and smooth zoom at 60 fps
  without a 3D engine (~600 KB) whose perspective would distort the sizes that carry
  the meaning. Layout by **`d3-hierarchy`** (ISC, ~15 KB, no dependencies; UI build
  only).
- **Colour:** the validated series palette (both themes pass the six checks; light mode
  has a contrast WARN → names on every bubble, darker outlines, the genre buttons and the
  table view). Families are the top-level genres; a top-level genre with more than half
  the songs (and 2+ children) is an umbrella drawn neutral, its children are the
  families. The 8 biggest families get colours (by id among them), the rest "other".
  Dot brightness and size = energy (sequential, one hue).
- **Data:** `GET /api/genre-universe`: one compact row per song and shown genre; above
  8,000 rows an even sample (bubble sizes always count every song).
- **Accessibility:** the canvas is described by a label; the genres inside the current
  bubble are real buttons under it (keyboard path and legend); Esc / Backspace go up;
  table view; reduced motion skips the fly animation.

## D-041 Better files: proof, club check, upgrade loop
2026-12-26 · accepted
- Four things: close the upgrade loop, proof you can see and hear,
  a "will this sound bad in a club?" check, and version families (dropped
  the same day).
- **Proof before deleting:** every quality verdict gets a confidence and a way to hear
  it: a high-passed, boosted excerpt above the cutoff, sent as WAV (an MP3 would cut the
  very highs it's meant to prove), with A/B against the original or the other copy.
- **Club check as issue types** (`truncated`, `quiet`, `mono_bass_loss`, `dropouts`,
  `clicks`, `long_silence`) and a club-ready summary per track and playlist. Stereo
  data comes from an extra output of the existing decode, not a second decode.
- **Upgrades never loosen the duplicate rules:** same recording means same audio and
  same mix (or same ISRC); "better" is measured, not assumed; a fake purchase is
  flagged. Swapping is one undoable batch: playlists repoint, the user's own values
  move along, the old file goes through the normal quarantine plan.
- **Order:** after the whole Enrich plan and M18: quick win, M19 proof, M20 club check,
  M21 upgrades.
- **Chosen:** bought files are spotted in any scanned folder; the old file is
  quarantined in the same confirmation (undoable, per-row "keep for now"); mono-bass
  loss is a warning (club systems unknown); `quiet` is a warning with the gain needed
  (no auto gain in use); a Spotify radio edit may use the owned extended mix (already
  so).

## D-042 AcoustID keys: saved without a Save click, checked with AcoustID
2026-12-26 · accepted
- A test failed: the pasted keys were never stored (a Save click per key
  was needed and was easy to miss). Keys are now saved when the field is left, on Enter,
  or when the page is left; the password store is read back to confirm.
- "Check key" sends one lookup by track id (no fingerprint) so AcoustID checks the key;
  error codes 4 / 6 / 21 (application key / user key / user key required) are reported
  as "not accepted", separate from "missing". A missing key refuses the identify job
  before it starts. Both keys are required (AcoustID needs the user key for lookups from
  1 January 2027, Q12).

## D-043 Safety net: demo library, browser tests, screenshots
2026-12-26 · accepted
Context: the redesign and the desktop app touch every page; the UI had no tests.
Decision:
- `scripts/make_demo_library.py` generates 100 short invented tracks with covers, copies and
  problems into `.demo/` (git-ignored, cached). It only ever wipes a folder it made itself.
- Playwright (`@playwright/test`) and axe (`@axe-core/playwright`), development only. Locally
  they use the installed Edge, in CI Chromium. Three apps run side by side, so tests that
  change things never disturb the ones that only look.
- Demo and test runs switch the password store off (`PYTHON_KEYRING_BACKEND` = null):
  `CRATEWISE_HOME` separates the data, but the store is shared by the whole computer.
- Speed tests take the best of three runs; the limits stay.
- `library_stats` reads the tracks once and counts in Python.
Consequences: Edge/Chromium only; the web views of macOS and Linux are checked in Phase 2.

## D-044 The "Deck" design: charts that filter, tokens, one component set
2026-12-26 · accepted (direction A of three designs, with C's key wheel and all statistics)
Context: DJ / studio software that invites to explore visually.
Decision:
- **Charts are filters.** The Library has three views: List, Split (charts above the list) and
  Explore (song map and all charts). `GET /api/tracks/facets` counts every chart without its own
  filter, so a selection never empties the chart it was made in. `GET /api/tracks/map` gives
  tempo, energy and key per track (at most 6,000 dots). The song map and the tempo chart share
  one tempo axis. All charts work with the keyboard.
- **The deck** replaces the side drawer: the loaded track sits below the list with cover,
  waveform and tabs. The small player bar appears only when the deck shows another track.
- **Tokens** in `ui/src/app.css`: 8 type sizes, 9 spacings, 3 radii, 2 durations, named colours.
  `ui/scripts/check-design.mjs` (part of `npm run check`) refuses other values and native
  selects, confirms and prompts.
- **Accent** means primary action or current selection. Data has its own colours: lows blue,
  mids orange, energy in five steps, keys around the wheel, genre families in fixed slots.
- **Font:** Archivo (`@fontsource-variable/archivo`, SIL OFL, bundled) replaces Inter.
- List waveforms come from stored data only (`GET /api/tracks/waveforms`): scrolling never
  starts decoding.
- The saved theme is applied before anything is drawn (charts drew dark colours in the light
  theme after a reload).
Consequences: saved column layouts are upgraded once (new waveform column, new widths). The old
Histogram and StackedBar charts are gone. Supersedes the look described in D-025 to D-032.

## D-045 Desktop app: Tauri 2 window around the Python backend
2026-12-26 · accepted (spike and installer tested on Windows)
- `desktop/` is a small Rust program: it starts the frozen backend (PyInstaller, one folder),
  shows a start page, then loads `http://127.0.0.1:<port>`. All logic stays in Python.
- **They talk over stdin / stdout**, one JSON line per message (`desktop_backend.py`). If the
  window dies in any way, stdin closes and the backend stops. Worker processes watch their
  parent and end with it. So there are no orphans, on every OS, without extra tricks.
- **The page may ask the window for three things:** pick a folder, look for an update, install
  it. Everything else is refused. Outside links and the Spotify login open in the normal
  browser. Pages get a strict content policy (own files; pictures also from Spotify).
- **Install folder on Windows is `%LOCALAPPDATA%\Programs\Cratewise`**, not Tauri's default
  `%LOCALAPPDATA%\Cratewise`: that is where the library data already lives. This needs our own
  copy of the installer template (one line differs).
- **Updates** need the owner's key (docs/SIGNING.md). Without it the build works but can't
  update itself. Order: download, check the signature, refuse while a job runs, copy the
  database (`cratewise.db.before-update`), stop the backend, install.
- A tag makes a draft release; a person publishes it; publishing updates the lists.
- If Cratewise already runs in a terminal (`cratewise serve`), the app says so instead of
  starting a second server on the same database.
- scipy is loaded when the analysis needs it: start 2.9 s -> 1.3 s.
- Stopping no longer waits for open pages (was up to 30 s).
Consequences: Rust is needed to build the app, not to work on the rest. The zip downloads and
the small Tk window are gone from the packaged app. Supersedes D-021.

## D-046 USB export: Rekordbox's grids by file name and waveform, a list on the stick
2026-12-26 · accepted (hardware test open)
Context: M18 needs the grids Rekordbox 7 made, and an export that can be repeated safely.
Decision:
- **`master.db` isn't used, no new dependency.** Rekordbox's analysis files hold everything
  needed (grid, small waveform, file name). A track is found by file name, and its loudness
  curve must agree with Rekordbox's preview (correlation ≥ 0.7; the same song has 0.77 or more
  on 99 % of 196 tracks, different songs stay below 0.57).
- **The app reads Rekordbox's own `USBANLZ` folder directly**, read-only: these are finished
  files, not an open database, so a copy first adds nothing. Not when `CRATEWISE_HOME` is set;
  `[usb] rekordbox_grids = false` switches it off.
- **MP3s are 25 or 51 ms late on the player**, because Rekordbox plays the silence an encoder
  adds and ffmpeg skips it. Our grids and waveforms are moved by that.
- **`PIONEER/cratewise-export.json` lists what Cratewise put on the stick**, with size and a
  hash of both ends of each file. Only files that still match may be replaced or deleted.
- **What the database on the stick points at never changes under it.** A changed track gets a
  new file name; the old file goes after the new database is written.
- **A stick is recognised as Rekordbox's** when its database has tracks Cratewise didn't write
  or files only Rekordbox makes. The database may differ otherwise: players add their history.
- The history a player wrote is lost at a re-export, as the database is written new.
- Its own job lane: a long analysis never holds up an export.
Consequences: only FAT32, FAT and HFS+ sticks. Sticks are recognised by the system's "removable"
flag (Windows: also FAT32 USB disks).

## D-047 Sound models: own columns, a sound map, and speed over overlap
2026-12-26 · accepted
Context: M13. Q4: opt-in download, never bundled.
Decision:
- **New dependency `onnxruntime`** (MIT; wheels for Windows, macOS arm64 and Linux; about 17 MB on
  Windows). It is imported only when the models run.
- **15 files, 29 MB, from essentia.upf.edu**, each pinned by SHA-256. The licence must be accepted
  first; the app stores when. The files sit in the data folder and can be deleted in Settings.
- **Outputs go into columns of `tracks`, not `track_values`** (the plan said found values): they
  are measurements like BPM and energy, have no tag to compete with, and must be sortable. The
  user's own mood labels come with M17.
- **All 400 styles, the 56 themes and the embedding are kept** per track (3.5 KB, blob `sound`),
  so later features need no second listening (Q7).
- **The mel spectrogram is our own code** with the settings from Essentia's source (Slaney mel,
  linear triangles of equal area, `log10(1 + 10000 x)`) and the fade-out of its resampler
  (7.0-7.75 kHz). It agrees with the values in Essentia's own test to 0.012
  (`scripts/check_sound_mel.py`). Answers Q5; no Linux run needed.
- **Pieces don't overlap** (Essentia's do). 1.2 s instead of 4 s per track (3.2 s when four
  tracks run at once on a laptop); the embedding stays
  0.9996 alike, arousal and valence move by 0.06 and 0.04 on average (scale 1-9).
- **A style only ever asks** ("Tech House?" on Review), from 30 % sure, when the track has no genre
  or the style is a finer one below its genre. It never sets a genre.
- **Colours on the sound map** are the 8 most common genres of the whole library, and a finer genre
  the models heard counts before a tag like "Electronic" (shown as "sounds like").
- **The sound map** is our own small layout (nearest neighbours, after UMAP) in numpy instead of
  `umap-learn`, which would bring numba and LLVM (over 100 MB). 2 s for 2,500 tracks, 25 s for
  30,000. New tracks slot in beside the ones they sound like; the map is only drawn again when
  more than 15 % are new, so places the user knows stay put.
Consequences: `sound` isn't in the analyzer registry; the analyze job adds it when the models are
there. Danceability and "electronic" say almost nothing in a DJ's library (nearly all 1.0), so the
app doesn't show them.

## D-048 Discogs: the free monthly data, read once while it downloads
2026-12-26 · accepted
Context: M14, Q2. Answers from Discogs' API may not be shown when older than 6 hours, so they
can't be kept in a library. The monthly data is CC0 and has everything we need: label, catalogue
number, year and styles.
Decision:
- **One pass over `discogs_<month>_releases.xml.gz`** (11.4 GB in December 2026), unpacked and
  searched in memory while it downloads. No account, no speed limit, no search quality to worry
  about, and Discogs learns nothing about the library. Price: a long download, once in a while.
- **Fast search first:** a plain text search for the user's titles, then artists, and only those
  releases are parsed. 42 MB (61,000 releases) take 5.7 s.
- **Best release per track:** same catalogue number, then same label, then same album, official
  before unofficial, single or EP before compilation, length that fits, earliest year.
- **Values are `auto`** (shown only where the tag is empty). Styles stay in `discogs_matches` and
  go through the user's genre tree; releases with more than 3 styles are left out, because they
  say little about one track.
- **The User-Agent has no contact address**: a file download needs none.
Measured 2026-12-26 on 427 tracks of the test copy: the whole pass took 34 minutes and found 256
tracks (60 %).
Consequences: new releases are found after the next monthly data and another pass.

## D-049 Labels: guesses relative to the library, shown at once
2026-12-26 · accepted
Context: M17. The models' values lie close together in one DJ's library
(arousal 4.8-6.7 for nine of ten tracks), so fixed limits would give nearly every track the same
label.
Decision:
- **A rule adds up places in the library** (how many tracks are calmer, darker, slower ...), and a
  label is given to tracks that stand out: 1 standard deviation for moods (at most two), 0.5 for
  time of day and set role (at most one). The rules are in `core/labels.py`.
- **Guesses count at once** (filters, charts) and are drawn dashed; they are not a review list.
  Answering thousands of questions would help nobody. The user's own label replaces the guess in
  the one-per-track lists.
- **All guesses are made again after each analysis** (0.2 s for 450 tracks), so they can shift a
  little when the library grows. What the user said never does.
- The filter is called `feel` in the address, because `label` is the record label.
- **Duplicate cleanup now also carries over genres the user set**, which it didn't before
  (`track_genres.inherited_from`).
Consequences: with fewer than 20 heard tracks there are no guesses. Sending a tag name such as
"Sunset" to a label list (`target_kind = label`) is not built: no such tag exists in the test copy.

## D-050 AI fact search: Anthropic, three facts, only as suggestions
2026-12-26 · accepted
Context: M16. Anthropic first. No paid call was made
while building; everything is tested against a fake server.
Decision:
- **Claude Haiku 5.5 with the web search tool**, at most 3 searches per track, about $0.02 each.
  The basic search tool, not the newer filtering one: its search cap, and so the price, is firm.
- **Three facts: label, catalogue number, year**, only where empty and nothing waits on Review, or
  where two sources disagree. The rest of section 10.2 (remixer, credits, samples, background) has
  no field in Cratewise yet.
- **Always a suggestion.** Cratewise opens the named page itself: the quote and the track's title
  must be there and the quote must contain the value. If not, it says "Not confirmed", and
  "Accept all" leaves it out.
- **Page addresses come from strangers' text**, so `core/webcheck.py` connects only to public
  addresses, ports 80 and 443, checks redirects again, and gives up after 25 seconds or 3 MB.
- **Money:** every request is booked from the reported usage before anything else happens; one
  without an answer is booked at the most it can have cost. A run stops 10 cents before the limit.
- **New dependency: `anthropic`**, the official package (pure Python plus two small wheels for all
  three systems). It handles retries and new API versions; our own client would have to follow.
Consequences: OpenAI and Google can be added behind `GapFiller`. Whether the answers are good is
unknown until it is tried with a real key.

## D-051 Proof: worked out when opened, played beside the normal player
2026-12-26 · accepted
Context: M19.
Decision:
- **On demand, not in the analysis.** The confidence, picture and spectrum cost one decode (a few
  seconds) when opened, then come from `proof-cache` (400 tracks). Nothing has to be analyzed again
  and there is no new column; M21 can store the confidence when it needs it for many tracks.
- **Confidence** (0-100): is the cliff in every sixth of the track (60 %), how far the music stands
  above the empty part (20 %), how steep the edge is (20 %). "As good as it claims" is only clear if
  no part shows a cliff and there is sound at 19 kHz at all: a dark track can't prove it.
- **The filter works on the spectrum of the excerpt** (numpy), not ffmpeg's `highpass`: nothing from
  below leaks through and sounds like "air". Boost +20 dB, less if the peak would pass 0.8.
- **Its own small player** in the proof, not the player bar: it stops the bar and the bar stops it,
  so an excerpt can't be mistaken for the track.
- `GET /api/tracks/{id}/spectrum` became `/proof`; new `/spectrogram.png` and `/proof.wav`.
Consequences: a few seconds of waiting the first time per track.

## D-052 Own playlists name files; imported ones name songs
2026-12-26 · accepted
Context: only imported playlists existed, and those hold many songs one doesn't own.
Decision:
- **Same tables, `source = 'own'`,** so matching, set flow, M3U8 and USB export work unchanged. An
  entry has a `track_id`; that file is "owned" without any guessing.
- **The switch to the kept copy is stored** when a duplicate group is resolved, with `swapped_from`
  for undo. Working it out from the group each time would break when a later search deletes it.
- **A file that is gone** may only be replaced by the same recording, never by another edit: here the
  user chose one exact file.
- **A track is in an own playlist once.** Adding it again is reported, not done.
- **Reordering sends the whole order plus how many entries the page showed,** so an old page can't
  throw out tracks added elsewhere.
- **Pointer events, not HTML drag and drop:** a desktop window can keep the latter for files.
- **The USB dialog became a page.** What the stick holds starts ticked, since the export removes the
  rest.
Consequences: Spotify playlists stay read-only copies of Spotify.

## D-053 Tidy folders: one main folder, by year, through the action system
2026-12-26 · accepted (for messy folders with duplicates in and between them)
Context: genre, mood and playlists live in Cratewise, so folders only need to be simple.
Decision:
- **One folder per year the file was got,** not per genre or artist: it never changes, needs no
  tags, and new downloads just go into the current year. "All together" is the other choice.
- **The year is the older of "created" and "changed"**: copying renews the first, tagging the second.
- **Same moves, log, recovery and undo as the quarantine,** action `tidy`. No second mover.
- **A main folder that contains a music folder is refused** (music folders never overlap); a new
  folder beside them becomes a music folder after the user's yes.
- **Tidied files live among the user's own,** unlike in the quarantine. So undo first checks that the
  file is still that track, recovery removes an original only if a copy between drives was made, and
  on Linux and macOS a move uses a second name instead of a rename, which could overwrite.
Consequences: Rekordbox has to be pointed to the moved files once; the page says so.

## D-054 Genre questions come from the user's own library first
2026-12-26 · accepted (too many tracks were still only "Electronic")
Context: after Discogs 146 of 427 test tracks were still "Electronic". The first idea, letting the
sound models choose among the styles of releases with more than three, reaches about 10 tracks and
was right for 1 of the 3 that could be checked. Not built.
Measured on 466 test tracks with a known genre (hidden, then guessed; exactly right / right family):
same album 96 / 100 %, same label 64 / 98 %, same artist 53 / 97 %, nine nearest by sound 66 / 95 %;
the sound models' best style alone 29 / 89 %.
Decision:
- **`core/genre_hints.py` asks for tracks with no genre or only a top one:** another copy, album,
  artist, label, then sound; the first with a clear majority. Songs vote, not files. Album names
  repeat ("Remixes"), so the label or artist must fit too.
- **Always a question on Review,** never an answer: at best two of three are exactly right.
- **One question per track.** The library's comes before the sound models'.
- **When no style is clear, the wider genre is asked** ("House?"), from 50 % together.
- It runs after an analysis, Discogs and online identification, and from Review → Suggest genres:
  every yes makes the next round better.
- **Overview → What got filled** counts per detail what the files said, what was added and by whom.
  Values read from the file name, junk, and "Electronic" alone count as missing before.
Result on the 178 test tracks without a real genre: a question for 153 instead of 113.

## D-055 Club check: without clicks, and only on request for finished tracks
2026-12-26 · accepted
- **No `clicks`.** Clicks were added to 10 decoded test tracks: the best version found 49 % of the loud
  ones and 14 % of the skips, and named 15 in a track that most likely has none. Drums look the same.
- **`dropouts` is a warning, not a problem:** some producers cut to silence on purpose. It must be loud
  right before and after, so fade-outs don't count.
- **Bass in mono** is measured in 4 of every 20 seconds: same result to 0.01 dB in two tracks, about
  0.15 s per minute of music more, instead of 0.8 s.
- **Silence at the end isn't reported;** it harms nobody.
- **Finished tracks are read again only on request** (`on_request` analyzers), per playlist or all.
- **No new columns:** results stay in `analysis_runs.extra`; nothing filters by them yet.
- **The check of a playlist uses the open issues,** so ignoring one counts there too.
Limits: only 10 real tracks could be measured (none had a fault), so the limits rest on made-up
faults.

## D-056 Pages for big libraries: one pattern for long lists
2026-12-26 · accepted (1,000 suggestions hid the other categories; groups couldn't fold)
- **The cause was our test data:** 99 demo tracks never show a long list. `scripts/make_big_library.py`
  makes 8,100 (3 s, database only, no music files), and `ui/e2e/big.spec.ts` tests on it.
- **Different kinds are tabs, never one below the other.** Tabs show their count and stay in view.
- **Groups fold** (`Section.svelte`) and stay the way they were left, on this computer only.
- **Lists show a first part** and "Show more" or "Show all". From about 10 entries there is a search.
- **What you act with stays in view:** filter, bulk buttons, the USB stick beside its playlists.
- **Answering 20 or more genre questions at once asks first.** "All" means all, not only the listed ones.
- **Playlist matching runs once** for all who ask at the same moment and is kept until library, answers
  or playlist change. Before, the sidebar and the page each worked it out (3 s each at 80 playlists).

## D-057 Switching the music folder: a scan in which everything old counts as moved
2026-12-27 · accepted (answers given on a test copy should not be lost)
- **Same files keep their row,** found by size and quick hash exactly like a moved file. So every
  answer, edit, label, playlist entry and result comes along without copying any of them.
- **The old folder is switched off, not forgotten.** Tracks only found there become "missing": they
  leave all lists, and switching back brings them back with their answers.
- **Written in one go at the end,** folders included. Stopped, failed, folder empty or not reachable:
  nothing changed.
- **A new folder around the old one is refused** while the old one still exists, because its files
  would show up twice.
- **Files waiting to be moved, and files in quarantine, stay with the old folder,** so undo works.
- **Limit:** a file whose tags were changed since the copy was made has other bytes and counts as new.
- Fixed on the way: a damaged file that was moved or renamed no longer counts as fine.

## D-058 USB export: the stick that froze the player, and a check against real exports
2026-12-27 · accepted, but **the cause named here was wrong**: the player froze again. See D-060.
Context: the first real export (64 tracks) froze an XDJ-1000MK2 as soon as it was plugged in.
What the stick showed: the player had made its own folders and changed the database's header (counter
one higher, lowest bit of the field before it cleared), and nothing else. So it most likely stopped in
the middle of its first write. The file system had no faults.
Found by comparing with 9 exports Rekordbox made (up to 3,886 tracks):
- **The sync record (table 19) said 0 tracks.** In every real export it is the number of tracks. This is
  the most likely cause; only the player can prove it. It was missed because the writer had been
  compared byte for byte with an *empty* export, where 0 is right.
- **The analysis folders had names of our own.** Players work them out from the track's path, so grid and
  waveform would not have been found. Now Rekordbox's rule.
- Smaller differences, now also as in real exports: long plain text, cover names (`00001/a1.jpg`), three
  fields of unknown meaning, a smallest size for track rows.
Decision:
- **`pdb.problems` checks every database before it goes onto a stick:** page chains, space, references,
  the sync record, analysis folders. A faulty one is never written; the earlier one stays.
- **The rules are calibrated on real exports** (`scripts/check_export.py`): one that those break is wrong.
- Covers keep their number at a re-export, so one the earlier database points at never changes.
- A stick written before is repaired by exporting again; the music isn't copied again.
Still different: no `exportExt.pdb`, no `*SETTING.DAT`. Older exports lack them too.

## D-059 Findings of the review: what happens when things go wrong
2026-12-27 · accepted, after a review of the whole code.
- **Copies are only removed while the copy to keep is there.** Checked in the plan and again right
  before each file: known as present, and the file exists. Before, a group whose keeper was deleted or
  on an unplugged drive lost all its other copies to quarantine.
- **A move to another drive waits until the copy is really on it** (`fsync`) before the original goes.
- **History lists every action,** not the newest 200: what isn't listed can't be undone in the app.
- **A clean-up that ends before it began frees its files at once,** not at the next start.
- **A file that crashes the analysis is found and left out.** The tracks that were under way are tried
  again one at a time. After 10 crashes without one success the job stops: then it isn't the files.
  "Retry failed" tries them again. With `workers = 1` the analysis runs inside the app, without this.
- **A scan or analysis goes on by itself after the app was closed.** Once: after a crash the user
  resumes it. Other jobs need a stick, the internet or money, so they wait on Jobs.
- **One program per library** (`core/instance.py`, a lock on `cratewise.lock` in the data folder).
  `cratewise scan`, `analyze` and `roots remove` say so while the app is open.
- **A moved file with another date keeps its results;** file info and tags are read again. A new date at
  the same place still counts as an edit, because the hash only samples three parts of a file.
- **Writes wait 30 s for each other** instead of 5, and a progress number that can't be written is skipped.
- **A copy of the database once a day** in `backups` in the data folder, the newest 5. Not when the drive
  would have under 1 GB left. It is on the same drive, so it helps against mistakes, not a dead drive.

## D-060 USB export: long texts start on a multiple of 4
2026-12-27 · accepted, confirmed on an XDJ-1000MK2 the same day (stick without tags). Corrects D-058, D-046 and D-039.
Context: the second stick, written with the fixes of D-058, froze the XDJ-1000MK2 as well.
- **The fault:** a text over 126 letters, or with any letter outside ASCII (ü, é), is stored in a long
  form, and that has to start on a multiple of 4 bytes. Ours started right behind the text before it.
  Both sticks that froze the player had such texts among the tracks, artists and albums.
- **Why we believe it this time:** in the real exports looked at, one of them a stick that works on the
  players it was compared on, every one of about 1,600 long texts keeps the rule, and the zeros before them explain
  the place of all 88,000 track texts. Others tested it on hardware: two XDJ-700 loaded an aligned
  stick and froze on the same one unaligned (rbxport issue 483), and a CDJ-2000 stopped freezing with
  the same fix (DjManager issue 3). An XDJ-1000MK2 now plays such a stick.
- **Why it was missed:** the exports compared byte for byte in D-046 and D-058 had no such text, and
  reading our own file back works with any start.
- Also as in Rekordbox now: which rows of a page were written last, the order of the fixed tables, and the
  short form up to 126 letters (123 before). None of these is known to matter.
Decision:
- `pdb.problems` refuses a database with a long text in the wrong place. It finds the fault in both
  sticks that froze and nothing in the real exports.
- The writer is compared with real exports row by row, not only with an empty one.
- **Rows had no spare room.** Rekordbox gives a track, artist or album row every text in steps of 4 bytes
  and 4 bytes more; true for all 7,000 such rows of the real exports. Ours were packed tight. A track
  without any text gets 224 bytes by this rule, exactly the limit below which rekordlib's authors saw
  players crash. So this may be a second cause. `pdb.problems` now checks it as well.
- Every row of six real exports, written again by us, now differs only in checksums, two numbers that change
  with each Rekordbox installation, play counts, ISRC and similar notes.
- **Names have 48 letters at most**, ending included, for files and folders. No name of the 4,192 exported
  tracks we could look at is longer; ours had up to 109. We don't know that a player minds, so this
  only removes a difference. Tracks with a longer name on a stick are copied again once.
- Covers carry no comment from the original picture any more, for the same reason.
- Rehearsed on a copy of the stick that froze: 27 files renamed, 37 kept, nothing left over, no fault.

## D-061 A suggested order for playlists
2026-12-27 · accepted
- **Where:** a button on own playlists. A Spotify playlist becomes an own one first ("Make my own").
- **How it works:** every step between two tracks has a cost: tempo in percent (half and double tempo count
  as the same, with a small charge), key on the wheel, energy, sound if the sound models ran, and the
  same artist twice in a row. The search changes the order bit by bit and keeps what gets cheaper. It starts
  from the order the user has as well, so the result is never worse by this measure.
- **Shapes:** Smooth (only the steps count), Rise, Peak (up to three quarters, then half way down) and Wind
  down. Energy is compared inside the playlist. For Peak the set roles count too: an opener goes first.
- **The user decides:** the first and last track can stay, the page shows the numbers before and after, and
  nothing is saved before "Use this order". Then there is an undo.
- The same playlist gets the same answer. Up to 1,000 tracks.
- The weights are our judgement, not measured. Whether it is a good set, only a DJ can say.

## D-062 Tags on the USB stick for the Track Filter
2026-12-27 · accepted, confirmed on an XDJ-1000MK2 the same day: the tags appear and filter. On by default since then
- The XDJ-1000MK2 filters tracks by Rekordbox's "My Tag". Those are in a second file on the stick,
  `exportExt.pdb`, with four columns. Ours are Genre, Mood, Time of day and Set role: only tags that a track
  on the stick has.
- The file is checked like the main one before it is written. Written from the contents of a real one it is
  the same byte for byte, but for write counters. No export we have holds a *tagged* track, so that table
  follows rbxport's comparison with one (pull request 320), whose published bytes we match. We found no
  report of anyone trying a home-made one on this player.
- So it is a switch, off at first. First the stick has to work without tags.
- The file carries a mark of ours, so a stick Rekordbox wrote to is still recognised and refused.

## D-063 UI round 2: calmer pages, a choice of density, Review as questions with a real undo
2026-12-27 · accepted (chosen from three working prototypes)
- **Text and space:** seven sizes instead of eight, body 16 px and nothing under 13. Who wants more rows
  picks Cozy or Compact (about the old look). One setting for the whole app, kept on this computer like the theme.
- **Menu:** names and numbers beside the icons, 9 entries instead of 13. No page was removed.
- **Review:** suggestions with the same answer are one question. The menu counts questions: 37 can be done, 815
  can't. Unconfirmed web findings are never answered in bulk.
- **Undo:** every answer stores the rows it touched before and after (`review_answers`, the last 1,000).
  Undo works after a restart. A song that changed since the answer stays as it is: the newer word wins.
  Suggestions from the library are stored too, because an answer deletes them for good.
- **An answer for a group** only touches songs still asked about; another answer may have settled one.
- `transaction()` can be nested now: an answer and its undo record are saved together or not at all.
- Left out: answering many recordings at once. Two files with the same best guess still go together.

## D-064 Library: a list with a song panel instead of 16 columns and a deck
2026-12-27 · accepted (direction C; selecting many was a condition)
- **Seven columns instead of 16.** Saved column choices stay; only who never changed them gets the new ones.
- **The panel replaces the deck below the list.** One place for a song instead of two, and the list keeps its
  height. Everything the deck showed is there, folded; tabs became folds.
- **It starts as a list;** charts are one click away (Split, Explore). Who had picked a view keeps it.
- **Double click plays** (it opened the deck). The song under the cursor is in the panel anyway.
- **The music goes on** while moving through the list: selecting songs for a playlist must not cut off what plays.
- **After an edit or a job the list keeps its place** and the selection (before: back to the top).

## D-065 Hot cues, memory points and loops become a milestone (M34)
2026-12-27 · accepted (replaces the part of D-006 about cue points)
- **Set in Cratewise, written to the stick by the export.** Audio files stay untouched; cues live in our database.
- **Own page like Review,** one song at a time, because a cue needs a zoomed waveform and the beat grid.
- **Writing to the stick comes last,** after the stick without cues has passed on the player, off by
  default, and compared with a stick from Rekordbox first. Same way as the tags (D-062).
-
## D-066 Overview first; Duplicates and Issues one at a time; honest loading
2026-12-27 · accepted
- **Overview leads the menu.** The program still opens on the Library, where the work happens.
- **One song or one problem fills the page,** the rest waits in a list beside it, instead of a column of cards
  and a mixed table. Everything the old pages could do is still there.
- **A track counts once per genre chart,** for its strongest genre. The genre rings still count every genre.
- **Bars in the tempo and year charts grow with the square root,** as before: otherwise a few tempos
  flatten the rest. The colours show the shares within a bar.
- **Columns are dragged by their name;** the arrows in the column list and a right-click menu do the same
  without dragging.

## D-067 Playlists: covers first, one row per song, less common actions in a menu
2026-12-27 · accepted
- **The playlist song and your file share a row.** They are the same in most rows; the difference is said in
  words ("Yours: Extended Mix, 1:20 longer"). The path is in the tooltip of the title.
- **Rekordbox export, shopping list, rename and delete are in "…".** Four buttons stay: what is done most.
- **Exports with uncertain songs** are menu entries of their own instead of a tick box that was easy to miss.
- **Energy per playlist** comes from the server in at most 24 steps, kept with the other playlist numbers.
- **Songs, not tracks,** in what these pages say. The other pages follow with their step.

## D-068 The last pages: one question or one topic at a time
2026-12-27 · accepted
- **A click on a playlist opens it,** its round button plays it (the cover used to play).
- **Settings show one topic,** not twelve in one scroll. "Advanced" is a topic too, no longer a fold.
- **"Look for new music" scans and analyzes.** Nobody wants the one without the other; both single steps are in "…".
- **Folders: the picture of before and after comes first,** the list of single files behind a click.
- **An unknown genre name takes the best guess with one click,** without a preview, because Undo takes it back.
  Any other choice still shows first how many songs change.
- **Of equally good copies the suggested one stands first** on Duplicates (before: the one scanned first).

## D-069 The window never keeps an old start page
2026-12-27 · accepted (after an update the old design was still shown)
- The server sent no rule for keeping files, so the window reused the start page of the version before, and that
  names the old scripts. Now the start page is asked for every time; files in `assets/` may be kept for good.
- The desktop window opens the page under a new address at every start, which also gets past pages kept already.

## D-070 Sharing with friends: a checked text file with a fixed list of fields
2026-12-27 · accepted, with ISRC, without songs known only by their file name, after the hot cues
- Compressed JSON lines with a checksum at the end, not a database file: easy to check, and half a file is noticed.
- Friends' songs live in tables of their own, so nothing about my own library can include them by mistake.
- Artist and title read from a file name are not shared: that would be part of the file name.
- A shopping list that lasts is new; so far it was worked out per playlist.

## D-071 Movable dividers and a page for an album
2026-12-27 · accepted
- **Dividers** size the song panel, the lists on Duplicates and Issues, and the menu. By mouse, by arrow keys,
  back to normal with a double click. Kept on this computer. The other side always keeps enough room.
- **An album is found from one of its songs,** as there is no table of albums and names repeat ("Remixes").
  Songs belong together by album artist; where the tags have none, by a shared artist or folder.
- **Its order needs track numbers,** which were not read so far: the tags analyzer (version 3) notes them in
  `extra`. Tags are read once more for every file with the next analysis; the sound is not analyzed again.
- A song owned twice is one row with "2 copies". Only owned songs are listed; what is missing isn't known.

## D-072 The cue page, exact audio, and the beat at the very start
2026-12-27 · accepted
- `#/cues?of=<id>`; the line in the middle of the large waveform is what is heard and where a cue goes. Several
  songs (a selection or a playlist) are prepared one after another; the list lives until the program closes.
- **MP3 and bare AAC are played from a FLAC copy there** (`/audio?exact=true`, the preview cache): browsers only
  estimate positions in them. A few seconds the first time per song.
- **A file cut right on its first beat** was measured a few ms before 0, the beat was dropped and the bar counted
  from the second one, on the USB stick too. The beat now counts, at 0. Sticks written before keep the old grid
  for such songs until they are exported again.
- **"Hear the difference" failed for copies with sound up to 22 kHz**: it asked for "above 21.05 kHz", more than the
  API allows. Such files are now heard above 16 kHz, and the moment is one that the shortest copy has too.

## D-073 DJ sets: three milestones after cues and sharing
2026-12-27 · accepted by the user
- Order: choosing songs for a set (M36), hearing transitions (M37), a page for sets with the player's history (M38).
  They come after M34 and M35.
- **Marks for cues come from one short list** (`/api/cues/counts`, only prepared songs), not from every library
  row, so the list stays as fast as it was. Column "Cues" (off by default), the question "Without cues".

## D-074 Friends' libraries: their own tables, their own list, one page to share from
2026-12-27 · default picked while building M35 (F1 to F4)
- **A new version of a friend's library is written in steps of 2,000 songs under a new number; one short step
  then switches to it.** 50,000 songs take about 7 s, in a queue of their own, and nothing else waits. A load
  that was cut off is never seen and is cleaned up by the next one.
- **Their songs get a table component of their own** (`FactRows`), not the library's. A friend's song number can
  be the same as one of mine, so play, edit and drag must not be there at all.
- **Sharing is one page instead of three steps**: choices on the left, the exact content on the right. The file is
  made from the preview that was shown, never collected again. After a new preview the old one can't be saved.
- **Playlists of a friend** keep their songs as one list of positions, not as a table of items: they are only read whole.
- **Name of the file:** only plain letters, so that every mail program and cloud takes it. The name inside is as typed.

## D-075 Cues on the stick, sticks that Rekordbox opened, and the player's history
2026-12-27 · from two real sticks, only read
- **The cue lists are written exactly as Rekordbox divides them.** For a song with hot cues A to H (names,
  colours, a 4-beat loop) and a memory point, our bytes equal Rekordbox's. `.DAT`, older form: A to C and
  the memory points; `.EXT`, older form: D to H; `.EXT`, newer form: all, with names and colours.
  Not seen on a stick: several memory points (chained as the published description says) and colours from the numbered
  palette (Rekordbox left the number 0 and wrote only the colour itself).
- **"With cues" is off by default** until they work on the XDJ. Lists are read back before they are written.
- **Changing cues doesn't analyse a song again**: only the lists in its two files are replaced.
- **Rekordbox writes its own databases onto any stick it sees**, also ours. Such a stick was refused from then on. Now only
  songs or playlists that aren't ours count as an export by Rekordbox. Its databases, out of date after our
  export, are renamed to `.old`.
- **An export replaces the player's list of played songs, so it is read and kept first** (`played_lists`). If it can't be read,
  the export stops.
- **All songs on a stick get their grid again once** (analysis version 2). Without that, the fix for a beat at the very start
  (D-072) reached only new songs.

## D-076 Comparing with a friend, and a shopping list that lasts
2026-12-27 · M35 F6
- **The playlist rules decide**, the user's own decisions included. Another edit counts as "We both", another version (a remix, a
  dub) as "Only they", with a note naming what I have.
- **"Only I" counts songs, not files**: copies of one song are one row, and one copy they know is enough.
- **A job, and its result is kept** until my library, a decision or their file changes. Opening the friend's page starts it.
  Measured with made-up songs, half of them shared: 50,000 against 50,000 in 24 s.
- **`wishlist` copies the facts of a song**, so the list stays when a friend goes or sends a newer file. A song moves to "You have
  these now" only when exactly this edit is in the library: somebody may want the Extended Mix although they have the Radio Edit.
- **The list is reached from Friends, not from the menu**, as long as only friends' songs are on it.
- Not done: saying "same" or "not the same" for songs under "Not sure" on that page.

## D-077 Building a set
2026-12-27 · accepted, M36
- **Length:** the wanted minutes divided by "per song, minutes" (5 to start with, changeable). A shorter song counts with its own length.
- **What stays out:** other tempos (half and double time count as the same), copies and other edits of a song in the set, under 45 seconds,
  over 20 minutes (recordings), banned ones. The page says how many and why. From more than 500 songs a fair share from calm to intense is drawn.
- **Choosing and ordering are one search** with the costs of D-061, plus a charge for the same artist twice in a set and for staying in one
  key. Checked against "Suggest an order" when all songs are used: as good. 90 minutes out of 50,000 songs took about a second.
- **"Another draft"** gives every song and step a little random liking. Without it the search found the same set again. If it still does, chance gets a
  bigger say, up to five times; if there is no other set, the page says so.
- **What the user does by hand stays:** a swapped, moved or added song is kept in every later draft. "Never" fills only that place, and means the
  song: no other copy or edit of it comes instead.
- **A bridge** comes from the whole library, whatever the tempo range, and only if both its steps are easy.
- **A draft isn't stored**; it lasts until the app is closed. "Use this" makes an ordinary own playlist.
- The weights are our judgement, not measured. Whether it is a good set, only a DJ can say.

## D-078 Hearing a transition
2026-12-27 · built, M37
- **Where:** cues named "Outro" and "Intro" decide, else the last and first bars that sound. Both can be moved by 8 bars. Lengths: cut,
  8, 16 (to start with) or 32 bars, with 4 bars before and after.
- **On the beat:** the server cuts both pieces exactly and stretches the second to the first one's tempo without changing its key
  (ffmpeg `atempo`). The browser starts both on one clock. Test: kicks within 15 ms of each other over 16 bars at 125 and 129 BPM.
- **A simple blend:** the bass changes over in the middle. It is an impression, not a DJ.
- More than 8 % apart, or beats that aren't clear: a straight cut, and the page says why.
- Finding the beats takes 4 to 5 seconds per full-length song, once. Both songs are read at the same time. A set that has stood
  for 3 seconds, or an open transitions window, has its songs (up to 100) prepared in the background, one by one; a new set takes the
  place of the old list, and leaving the page ends it. It pauses while the user waits for something, and its ffmpeg has low priority. The next transition is loaded while one plays. The cache keeps 400 songs (about 120 MB).
- Nothing is saved and no file is changed. MP3s are read from the converted copy in the app's cache, as for cues.

## D-079 Ideas around the sound wave, also for producing
2026-12-27 · ideas. Suggested order: S1 the parts of a song, S3 own track against
references, then S5. Stems only after a trial.

## D-080 The start screen
2026-12-27 ·
- A record made of sound, drawn in `desktop/page/scene.js` without any library: bass in the middle, highs at the edge, a kick at 124 BPM
  that runs outwards. It uses the colours of the waveform.
- It never makes the start longer: Cratewise opens the moment it is ready. No progress is shown, because none is known.
- An exception from "no glows": only here, not on the pages. With reduced motion it is one still picture. A slow computer gets fewer grooves.

## D-081 Slow answers, and 50,000 songs
2026-12-27 · accepted (bug hunt, transitions without waiting, full library)
- **Late answers:** a page drops an answer that no longer belongs to what is shown, and empties a list whose buttons would act on the
  wrong songs. `SLOW=1` (ui/e2e/slow.ts) delays and mixes up every answer; GitHub runs all click-through tests that way on Linux.
- **Library index:** after a change only changed songs are read again. Measured with 50,100 made-up songs: 1.1 s instead of 4 s.
- **Titles:** a bound that is never lower than difflib's ratio (letters in common in the same order) sorts out most pairs first. The
  results are the same as before (7,760 playlist entries and 60,000 pairs compared).
- Library page with 50,100 songs: ready after 2.7 s, before 14 s. Fast scrolling: 35 to 60 pictures a second in every density.
  Measured on a laptop with made-up songs, not with the real library.

## D-082 The parts of a song
2026-12-28 · built (S1, first half),
- **How:** the loudness of 27 frequency bands on every beat of the grid. All borders are chosen together (few parts, alike inside,
  lengths mostly multiples of 8 or 4 bars, never under 4), then named from the bass and from how full a part is against the song's own
  loudest bars. No model, no download, under a second on top of finding the beats. Without a sure grid there are no parts.
- **Measured** against Rekordbox's phrase analysis in a copy of real Rekordbox data, 213 songs, beats from Rekordbox. That is another
  program's guess, not the truth. Within one bar: 68 % of the places where Rekordbox's kind of phrase changes are found, 51 % of our borders are such
  a place (a border every 8 bars: 70 % and 29 %). Of the bars we call break or build-up, 1 % are "chorus" there; of our drops, 78 % are.
- **Cues are only suggested**, for free letters, never saved by themselves. None at the very beginning: the player starts there anyway, and a cue
  named "Intro" would decide where a transition starts.
- **Transitions:** if no cue decides, the bass changes over where the first song's bass stops and the second one's starts. With bass in the
  outro, the blend starts as it begins; with bass in the intro, it ends as that ends. Otherwise as before (D-078).
- **For the whole library:** the analyzer `parts` (`on_request`, as the club check). New songs get it with their analysis; older ones are read again
  only when the user asks, in the Library under Filters, "Intro and breaks". Filters and columns: intro, bars before the bass, outro, breaks.
  It uses Cratewise's own beat grid. "Set cues" may use Rekordbox's, so the two can differ by a beat or bar.
- **Finding the beats takes half the time** (scipy's FFT instead of numpy's, a direct lookup instead of `np.interp`), with the same grids on
  every test song compared.

## D-083 My track against references (S3, 2026-12-28)

- **A menu item "Studio"**, because S2, S4 and S6 are for producers too and will live there.
- **The own track can be any audio file**, not only one from the library: a fresh bounce lies in a project folder. It isn't added to the library.
- **Frequencies are compared as if all songs were equally loud** (level per band minus LUFS), in 29 bands of a third of an octave and six ranges.
  Pauses and fades (20 dB below the average) don't count.
- **Compared with the span of the references**, not with their average: inside it nothing is said. Small differences (`MARGIN`) aren't mentioned.
  The margins are chosen by judgement, not measured.
- **It says what differs, never what is right.**
- **Listening:** the loudest 20 seconds of each song, turned down to the quietest one, on one clock. Switching doesn't interrupt.
- The numbers are kept in the data folder (`reference-cache`, 400 songs) by path, date and size. Nothing goes into the database or a job:
  about 6 s per song while the page says which one it is at.

## D-084 Arrangement map (S2, 2026-12-28)

- **Part of "Studio"**, below the comparison and for the same songs, so nothing has to be chosen twice. It loads after the rest: finding the
  beats takes a few seconds per song, and nobody has to wait for it.
- **In bars, all songs on one scale from bar 0.** Bass, mids and highs per bar, measured against the song's own loud bars (`STRENGTH_DB`), not against
  the other songs.
- Files outside the library get their tempo the way the analysis finds it. Without a sure beat the page says so.
- **No markers for Ableton Live yet.** "Copy as text" gives the parts with bar and time. Live projects are never opened or changed.

## D-085 Loops for the studio (S6, 2026-12-28)

- **In "Set cues", at a cue with a loop:** loops already sit on the beat grid there. No second place to mark them.
- **Cut to the sample from the original**, at its own rate and channels: 24 bit from lossless files, 32-bit float from lossy ones, because their
  peaks can go above full scale and would clip. Checked against a decode of the whole song for MP3, M4A, FLAC and AIFF: 0 samples off.
- **The length comes from the tempo**, not from the cue's whole milliseconds, so the loop stays in time.
- Tempo, key, length and place are in the file name. No tags are written.
- **Never overwrites** (a number is added) **and never writes into a library folder:** the next scan would take the loop for a song.
- The page says that using it in a release needs permission. It doesn't check that.

## D-086 Versions of own tracks (S4, 2026-12-28)

- **In the Studio, as "Its versions"** beside "References". A folder of bounces is chosen once; audio files are only read, project files
  never opened, Ableton's sample and backup folders left out.
- **Versions belong together by name:** "v3", "final", dates, "(2)" and the like don't count. "Idea 12" and "Idea 13" stay apart. A name that
  says nothing ("final.wav") takes the folder's. Any other file can be chosen by hand.
- **Lined up piece by piece** (`core/versions.py`): hits and levels in bass, mids and highs, 100 times a second; the way through all possible
  shifts that fits best. So eight added bars are said as such, and what follows is still compared with its counterpart.
- **Measured** on made-up versions of songs from the test copy (quieter, bars added, bars taken out, later start with 3 dB more bass in one
  part, limiter): with the final settings no fault in 60 cases. Bars from another song: no fault in 10. With another passage mixed over the
  whole song, 3 of 12 had parts called "different"; none was put in a wrong place. Real bounces of a producer haven't been tried yet.
- Limits: where the same loop goes on, the exact place of added bars can't be known. Changes under 1.5 dB or 3 seconds aren't listed.
- **Notes** are in Cratewise's database (migration 0023), under the track's name, so they stay for the next bounce.
- Both players of the Studio share one (`lib/together.svelte.ts`).

## D-087: The database counts changes itself (2026-12-28)

- To notice that the library has changed, the matching compared sums and text lengths of all tracks. That took 0.2 s at 50,000 songs with every
  look, and it missed a change of the same length ("Bjork" to "Björk"): playlists went on with the old name.
- Now triggers raise a number (`library_version`, migration 0024) with every change that matters for matching. A scan that finds nothing new
  doesn't raise it. An index built inside an open transaction isn't kept, because the transaction may be taken back.
- After the update every comparison with a friend is made once more.

## D-088: Long songs are read up to 20 minutes where their end matters (2026-12-28)

- Audio is read for 10 minutes at most. For the stick that meant: no beat grid after 10:00, a waveform that didn't fit the length, and
  Rekordbox's own grid was refused because it was longer. On the cue page a cue after 10:00 landed at 10:00.
- The stick and the cue page now read 20 minutes (`WHOLE_SECONDS`). The grid is still found in the first 10, so nothing changes for shorter songs.
  For even longer ones the beats go on to the end, but the waveform still covers only the first 20 minutes: a whole hour would need too much memory.
- Tracks of 10 minutes and more get new analysis files with the next export. All others stay as they are on the stick.
- The waveforms are worked out in pieces and all four at once: the same bytes, 1.9 GB down to 0.7 GB and 7.7 s down to 3.8 s for 15 minutes.
- Not yet tried on a player.

## D-089: Wider genres are tags on the stick too (2026-12-28)

- All house songs should be found on the player with one tag. With each genre the stick now also gets all those above it in the
  genre tree: Deep House also has "House". Melodic Techno has both "House" and "Techno", because the tree puts it under both.
- Not "Electronic": nearly every song would have it. A song of which nothing else is known keeps it.
- Only the tags for the Track Filter change. The player's GENRE menu still has one genre per song; files and the library stay as they are.

## D-090: A drop ends, a song opens beside its playlist, cues are on by default (2026-12-28)

Tried on an XDJ-1000MK2: genres as tags, a 15-minute song and hot cues work.
- **"With cues" is on by default** now. Who switched it off keeps it off.
- **A drop ends** where the sound changes, after 32 bars at the latest; up to the next break it is groove. Before, everything with bass after a
  break was "drop". Measured on 205 songs against Rekordbox's phrases (another program's guess, not the truth): of our drops 85 % of the bars are "chorus"
  there, before 78 %. It gets worse with every 8 bars after 32.
- **Break and build-up** stay as they are: no fixed share. A break is where kick and bass are gone; its last 4 to 16 bars are a build-up only if
  the sound gets fuller there and a drop follows. In 87 of 443 breaks that is so. The strip says what each word means.
- **Songs read before** keep their old parts in the library until "Find the parts" (Filters, "Intro and breaks") is run again; it offers itself. "Set cues" uses
  the new ones at once.
- **In a playlist a click on a song opens the Library's panel beside the list** instead of leaving the page. It is in the address, so "Back" from
  "Set cues" returns to it. "Set cues" takes the whole playlist along, and "Next song" adds no step to "Back".
- **Cues belong to the song, not to a playlist.** The stick has each song once with one set of cues, as Rekordbox does, so a player couldn't show
  others for another playlist.
- **Studio** says that it is for music one makes oneself; before, that wasn't clear.

## D-091: The key wheel, drawn anew (2026-12-28)

The song count filled the pieces up from the inside: half-filled, muddy pieces, with the edge running through the names.
- **The rings are a colour wheel** and always look the same: major outside, minor inside, dark names on the full colours of the keys.
- **How many songs a key has is told by 120 marks**, one every 6 degrees like on a record, outwards for major and inwards for minor. The length is in
  proportion (before: the square root). A key without songs keeps five dots, so the circle stays closed.
- **What mixes is what one sees:** a frame turns to the key under the pointer and holds the four that fit, the others step back. The middle
  says the key, its songs and how many more songs mix with it.
- **One stop for the Tab key** instead of 24; arrows go around the wheel and between the rings.
- Checked: every name against its ground at 4.5 or more in both themes, musical names, small sizes, uneven numbers.

## D-092: "Is it the same song?" for a friend's songs, and a faster Overview (2026-12-28)

- **Under "Not sure" every song shows my copy** (title, length, tempo, key) with Listen, "Same song" and "Not the same". The genre, album and label
  columns make room for it. The answer is the one playlists use too (`playlist_decisions`), so nothing is asked twice.
- **An answered song stays in its place** until the list is opened again, so nothing jumps; pressing the button again takes the answer back. Later
  the arrow beside "I have it" or "Not the same" does that.
- The song and the counts follow at once, "Only I" with the next comparison, which starts when the page is opened.
- Migration 0025: a comparison keeps which file of mine it means. Existing comparisons are made again once, by themselves.
- **Overview:** health, top genres and labels, growth and the two tempo and year charts read all tracks once instead of eight times. Measured with
  50,100 made-up songs: 2.7 s to 0.4 s, the same figures. "What was filled in": 1.5 s to 1.0 s. A genre or label written in several ways is
  shown the way most files write it.

## D-093: The Overview comes alive (2026-12-28)
- **The library as a landscape** (`TempoLand.svelte`, drawn on a canvas without a library): tempo from left to right, energy from the calm front to
  the intense back, height = songs (smoothed, and not in proportion: a big hill must not flatten the rest; the readout has the numbers). It
  replaces the bars of tempo and energy. A genre family can shape it alone; a click or a drag opens those tempos in the Library.
- **What moves means something:** every tempo sways at its own speed, so they drift apart and meet again; the song that plays is a light beating
  in its tempo; the hill of a genre beats in the tempo most of its songs have.
- **Charts answer each other:** the family under the pointer lights up in the rings, the tempo hills and the years.
- **An exception, only on this page,** from "no glows" and "120 to 250 ms": light on the landscape, and charts that build themselves up once
  (0.8 s, `--enter`, `lib/inview.ts`). Everything can be used while it moves. With reduced motion all of it is still.
- **It rests when it can:** 30 pictures a second while nobody touches it, none when it isn't on the screen, and a button holds it still (remembered).
- API: `tempo` in `stats/insights` ([genre, BPM, energy in ten steps, songs]) replaces `tempo_energy` and `tempo_genre`.

## D-094: Upgrades are duplicates with a clear winner (M21, 2026-12-28)
- **No second system.** A better copy is an open duplicate group whose copy to keep beats the others; swapping is the quarantine
  plan with that group. So playlists, cues, values, genres and labels move along, and undo works, with code that is tested already.
- **Stricter than Duplicates** (`core/upgrades.py`): each old file is compared with the new one itself, not through a third copy; different
  version names, a sound that wasn't compared, a quieter, clipped or suspicious new file mean "have a look first" and aren't ticked. A file
  without a version name counts as different from one that has one: we can't know. A fake, poor or cut-off file is never an upgrade.
- **How sure the verdict is** (M19) isn't used: it takes seconds per file. "Possibly fake" is "have a look", and "Hear the difference" shows it.
- **Left out of the plan:** `quality_snapshots`. Counts per day also change when more is analyzed or found, so "41 to 0" could mislead. The
  page counts what was really replaced (`upgrades` + `action_log`). "Keep the old file for now" is leaving the song unticked.
- **A cut-off file loses 200 points** as the copy to keep: a broken FLAC was suggested over a whole MP3.
- **A plan is refused per file** if the file is the copy to keep by now, or its group is gone because duplicates were searched again.
- **One better or different copy keeps the whole group out:** a swap takes every other copy away, so each must be worse than or equal to the new file.
- **From the safety review**, for every duplicate, not only upgrades: "this file is that playlist song" follows to the kept file and comes back with
  undo; edits and playlist places follow also if a third copy is missing; "not duplicates" said after the plan counts; the duplicate search
  and file moves take turns; cues that can't follow are said in the message.
- Migration 0026: `wanted_upgrades`, `upgrades`, `playlist_decisions.inherited_from`.

## D-095: Songs with a similar moment (S5, 2026-12-28)
- **Where:** "Similar moments" (F) on the cue page. Looked for: the chosen loop, the part at the line, or 8 bars from there. Each song is played from
  its place; "Tempo fits" (6 %, also half and double) and "Key fits" narrow it down. Each song once, closest first; no percentage is shown.
- **Checked before building**, on 110 songs of the test copy, read only: marking a stretch without bass, the ten closest songs had no bass at the
  found place in 79 to 88 % of the cases; by chance it would be 13 %, and with today's "sounds like this" (one value per song) it is 13 %. This says that it
  finds the same kind of moment, not that a DJ finds it similar: that is for ears.
- **Small enough to keep:** half of the patches and 128 numbers instead of 1280 cost little of that (87 to 82 %). NumPy's `RandomState` makes the projection,
  because its numbers never change between versions.
- **Reads stored values only**, so looking needs no model. About 3 s with 50,000 songs of 7.5 minutes (measured, 0.3 GB), done while reading straight
  through the table; looking songs up one by one took 25 s.
- Reading a song for it takes 2.5 s on top of decoding. New songs get it with the analysis, the others when the user asks.

## D-096: The library in 3D, by any two or three attributes (2026-12-28)
No visible flaws in the landscape, cut a piece out in both directions, choose the axes, as many attributes as possible, and
the same pictures in Explore and on the Overview.
- **One picture for both pages** (`components/charts/Space.svelte`, `lib/space/`), instead of the landscape (D-093) and the song map. As a landscape
  (height = songs) or with every song as a light (a third attribute is the height, a fourth the colour). Six ready views; every axis can be chosen.
- **WebGL 2, written by hand** (one file of shaders, no library): the old picture was thirty lines on a flat canvas, and its flaws came from where their
  pieces overlapped. Without WebGL 2 the same picture is a flat map on a normal canvas.
  So it is without a graphics chip: the processor would draw every point, and the page lagged (found on GitHub's computers). If pictures still
  come late, it draws fewer points, then moves only when touched. Some computers name a chip and are as slow (a Mac at GitHub), so the first pictures are timed too.
- **Dragging cuts a piece out**, which lifts up; the right mouse button or the buttons turn the picture. In Explore the piece is the filter at once; on the
  Overview "Open in the Library" does it. Cells and filters use the same steps, so a piece holds exactly the songs it says (tested).
- **Attributes are places in the user's own library** (`core/traits.py`, 0 to 1), not the models' numbers: those learned from all kinds of music, and
  half of 450 songs of the test copy were 0.998 to 1.0 "danceable". So "80 to 100 %" means the top fifth of these songs. One new song moves the others a little,
  so all are placed again after each analysis (5 s for 50,000 songs), from stored values: no song has to be read again.
- **What there is:** tempo, energy, year, length, breaks, intro; danceability, positivity, excitement, party, happy, sad, relaxed, aggressive, dark,
  dreamy, emotional, groovy; vocals, acoustic, loudness, bass, dynamics, busyness, brightness. Compared with Spotify's list there is no speechiness,
  liveness or popularity. Not measured: how well these match what a person hears. "Melodic" was left out: the model puts
  Melodic House at both ends.
- **Cost** (built-in Intel graphics, 50,000 songs): one processor thread 6 % busy while it moves (18 % before), 26 % under the pointer, none when
  held still or out of sight. An index (`idx_tracks_axes`) reads the first picture without the songs' wide rows. It starts with the tempo: with the status first,
  SQLite took it for other questions too, and the genre tree needed twice as long (measured).

## D-097: The tone of the kick (S5, 2026-12-28)
- **What:** the note a song's kick comes to rest on, and its length. In the song panel, as two more axes for the pictures (D-096), and in the Studio, where
  an own track stands beside its references.
- **Checked before building**: right within half a semitone in about 85 % of made-up kicks where it is sure, within one in 95 %. So the
  app says "around G", and nothing where it isn't sure: the beats must resemble each other and both halves of the song must agree.
- **Read together with the parts,** which need the beats of the whole song too: one click, one reading. A song counts as read when both are known.
- Not built: which songs go together in the low end. That would be a rule about taste, and nothing here measures it.

## D-098: Measured attributes: groove, bass, tones and course (2026-12-29)
As many attributes as are more or less reliable, to explore in the pictures.
- **29 more attributes, measured from the audio without any model** (`core/character.py`): swing, kick on every beat, clap, hats, triplets, percussion, pumping; sub, rumble,
  bass notes, off-beat bass; melodic, fast notes, moving filter, chord changes, major or minor, tension, warmth, presence, air, noise, punch, width; hypnotic or
  changing, filter rides, drop impact, time without bass, loudest moment. They are places in the library like all others (D-096), so nothing else had to change.
- **Two checks before one gets in:** made-up songs where the right answer is known (swing right within 0.08 of a triplet, bass notes counted), and real songs that
  were cut at the start, made quieter and turned into a 128 kbit/s MP3. On 24 songs of the test copy 27 kept the songs in nearly the same order (rank correlation 0.96 to 1.00),
  the clap 0.90. Width was only checked for one channel. Not every attribute has a made-up song yet.
- **Left out because they failed:** loop length (0.56), the time of the first drop (0.68), growth (0.93, but the songs differ by a tenth of a dB).
- **That is stability, not taste:** "pumping" is a level that rises towards the next beat, whatever causes it.
- **Read together with parts and kick,** which need the same beats. Songs read before count as not read until this is done too; parts and kick aren't read again.
- **The filter has five groups, one open at a time,** measured ones first, the sound models' guesses last and named as such. The guessed labels are often wrong; rules
  for mood, time of day and set role (D-049) were never checked against a person. What to do with them is open.

## D-099: Samples by sound (2026-12-29)
For DJs who also produce: sort samples by sound, "more like this", duplicates, later what fits a track, a kick like in a song, and dragging into Ableton.
- **Folders are chosen by the user and only read.** Splice's and Ableton Live's folders are offered if they exist. They have nothing to do with the music folders: samples are
  never songs. Taking a folder out forgets its samples, the files stay.
- **What a sample is: the name first, then the sound.** Tried on 200 Splice samples and 2,496 labelled Ableton one-shots: learned from Ableton alone, the sound named 55 % of the Splice samples
  correctly (70 % of the half it was surest about); within Ableton 79 %. File and folder names say it for 193 of the 200. So the sound only names what the names leave open, and only where
  it was right 85 % of the time on packs it hadn't learned from. Everything else is "Not sure", and the user's word beats both.
- **It learns on this computer, from the user's own named samples.** Nothing from Splice or Ableton is shipped with Cratewise or sent anywhere.
- **32 numbers per sample** (balance of the bands, attack, decay, brightness, tone; `core/samples.py`), no sound model needed. The map is drawn like the one of the songs (D-049): alike
  sounds lie close together. "More like this" compares the numbers themselves, not the places on the map.
- **Tempo and note come from the name;** a kick's tone is measured (D-097). Notes of other sounds aren't measured yet.
- **Equal means the same sound, sample by sample in 16 bits,** whatever the file is called and whether it is WAV or AIFF.
- **WAV and AIFF at 44.1 kHz are read directly,** everything else with ffmpeg. Both give the same numbers (150 real files, largest difference 0.0000001). 3,767 samples take 56 seconds on a laptop.
- **The map is a flat canvas, not the 3D stage of D-096:** it needs no graphics chip and has no ground or height to show. 3,766 stars are drawn in under 17 ms. Eight colours for 14 kinds: kinds
  used alike share one, names stand on the map. The list beside it has the same samples for the keyboard and screen readers.
- **"A kick like in a song"** lays all beats on top of each other (D-097), which leaves the low end of the kick, and compares its shape with every kick sample. In 60 made-up songs (a real kick
  with bass, hats and claps on top) the right one of 406 kicks came first 55 times and was always among the first ten. For 12 of 13 real songs it found a kick to compare; how good those
  suggestions are only the ear can tell. It knows nothing of the click above 220 Hz. Below a likeness of 0.85 the page says that none is very close.

## D-100: Dragging a sample into Ableton (2026-12-29)
- **Only in the desktop app:** a browser can't hand a file on the disk to another program. New Rust dependency `drag` (Apache-2.0/MIT, by CrabNebula, works on Windows, macOS and Linux).
- **Always a copy.** The other program is offered "copy" and nothing else, so dropping a sample in the Explorer can't move the original away.
- **The page can only hand out existing audio files** (`desktop/src/dragging.rs`), and only the page of the local server may ask for it.

## D-101: What fits a song, and the notes of samples (2026-12-29)
- **"What fits a song…"** takes a song from the library or a file, like a fresh bounce, and lists loops within 6 % of its tempo (also at half and double) and sounds whose note is in its key: the root
  first, then the fifth, then the rest. Sounds with their own mode ("Dmin") have to be in the same or a related key. Drum hits without a note fit anything and aren't listed.
- **It is theory, not taste:** it says what won't clash, not what sounds good together.
- **Notes come from the name; where it has none, bass and melodic sounds are measured.** Tried on 478 samples that have their note in the name: the measurement answers for 77 % and is right for
  91 % of those. Some of the misses are sounds whose name isn't their loudest note. Measured notes carry a "≈". Chords and loops aren't measured.

## D-102: The structure of a song as a new Ableton Live set (2026-12-29)
- **Studio → "Structure of a song…"** saves a new `.als` to the Downloads folder: empty, with the song's tempo and a marker at each part ("Drop, 32 bars").
- **Made from the empty set the installed Live ships with**, so it fits that version and nothing of Ableton's is shipped with Cratewise. That file is only read; no project is opened or changed.
- **The format isn't documented.** The form of a marker was read from sets that come with Live 12. If a version looks different, Cratewise refuses instead of writing something half right.
- **Not a MIDI file with markers:** nothing found says that Live takes them over.
- Only the build-up is taken, no sound and no notes of the song. The parts are a guess of the ear (D-084) and assume four beats to a bar.

## D-103: Ten more measured attributes (2026-12-29)
- **Tuning** in cents from 440 Hz (a song at 432 Hz is at -32), from the tones that stand out of what is around them; without enough tones that agree there is none. **Syncopation, same every bar,
  chopped tones; kick up front; low or high tones, clear pitches; risers, full breaks, quiet to loud.** Also the length of the outro, which was known but couldn't be chosen.
- **The same two checks as D-098.** Made-up songs: the tuning is right within 2 cents, quiet to loud within half a dB. 24 real songs, cut, made quieter and turned into a poor MP3: rank correlation 0.95 to 1.00.
- **Left out:** tempo drift (up to 30 ms in tracks made by machines: it heard the bass line), how loosely the kicks land (the same), a half-time snare (0.52), wobbling bass and echoing
  room (wrong on made-up songs), rolling bass and dotted echoes (worked, but the test copy has almost no song with a rolling bass, and the echoes came out much like swing). Mono compatibility says the same as width.
- **"Find the parts" has to run once more** for songs read with the first version.

## D-104: One song as a landscape (2026-12-29)
- **Time from left to right, bass in front, highs at the back, loudness upwards**, on the 3D stage of D-096. The parts (D-084) and the time stand along the front edge, a light runs over the hills
  with the song, and a click plays from there. Whole song, 32 bars or 8 bars; closer up the picture goes along with the song and lifts with the beat.
- **Real sound, not decoration:** 60 bands from 30 Hz to 16 kHz every 46 ms, 60 dB from flat ground to the top, highs raised by 3 dB per octave because music gets quieter there.
- **Read when it is opened** (about 3 seconds for a song of 8 minutes on a laptop), then kept in `relief-cache` for the last 100 songs. The file is only read.
- **For the keyboard and screen readers it is a slider** through the song that names the time and the part. Without 3D graphics it is the same picture flat, from above.
- **When checking, keep the peaks:** songs stored in 16 bits after resampling were clipped, and "moving filter" fell from 0.96 to 0.81.

## D-105: A playlist or set as a flight over the library (2026-12-29)
- **The land is the user's own music, every stop a song in its order**, a bow from each to the next; red where keys clash or the tempo jumps (the rule of "Build a set"). Views: sounds alike (at first,
  where a sound model has listened), tempo and energy, mood, groove, breaks and drops. Except in "Sounds alike" only the land around the songs is shown: a set often stays within a few BPM.
- **"Fly through"** plays ten seconds of every song from its middle; files that can't be played are skipped.
- **The strip of covers below has the same songs** for the keyboard and screen readers. At most 300 songs.
- **One base for these pictures** (`charts/Ground.svelte`, `lib/space/pace.ts`): turning, slow computers and the flat picture without 3D work the same as in the picture of the Overview.

## D-106: The anatomy of the library (2026-12-29)
- **All known attributes in one ring.** Bars show where a song, a genre or any filtered songs stand in the whole library (the middle one of them; outwards more than usual, inwards less). Lines
  inside join attributes that go together in the user's own music: rank correlation of at least 0.3 over at least 30 songs, the 70 strongest.
- **No lines between two attributes a sound model guessed** (D-103 and before): that would say more about the model than about the music. In the panel, guessed attributes are named as such.
- **The panel beside it says the same in words** and is the way for the keyboard and screen readers: what stands out, what goes together, hear the songs at either end, open them in the Library.
- It shows what is common, not why, and the page says so.

## D-107: Slow libraries are loaded by one thread at a time (2026-12-29)
- **What happened:** SciPy is loaded when it is first needed, so that the app starts fast. Two threads that needed different parts of it at the same moment got in each other's way: one failed with
  an ImportError. Seen on a Mac on GitHub, where a waveform was drawn while the first songs were analyzed; easy to repeat on Windows.
- **Now** `core/lazy.py` does the loading behind a lock. A test repeats the clash, another one finds any place that loads SciPy without it.

## D-108: Your ear: comparing instead of rating (2026-12-29)
Context: the guessed labels didn't look reasonable. First it has to be known how good they are.
- **Two songs, one question ("Which one is more peak time?").** Comparing is easier and steadier than giving marks. One question to begin with; another is one line in `core/ear.py`, a rule to compare
  with and a column.
- **The numbers are honest:** pairs are drawn at random; what was learned is only tested on answers it hasn't seen, without any pair that shares a song; one question in ten is an old one with its
  sides changed, which shows how steady the user's own answer is. "Better than the guess" is only said when chance would do it less than one time in twenty.
- **The scale** is a weighted sum of everything known about a song (Bradley-Terry, ridge). Tempo, energy and the built-in guess count three times as much from the start. Chosen with *simulated* ears
  on 450 songs: about 0.85 of new pairs right after 100 answers, 0.5 for an ear that answers by chance. What it reaches with a real ear is not known yet.
- **Nothing changes by itself.** "Use it for all my songs" adds the attribute "Your peak time"; labels stay. It is only offered when it is right at least 60 times in 100.

## D-109: The landscape as a page for others (2026-12-29)
Context: people should be able to share the picture itself, to turn it, not only an image of it.
- **One HTML file.** The app's own 3D drawing is built a second time as one script (`ui/vite.share.config.ts` -> `static/share/viewer.js`, about 230 KB with the font); `core/picture.py` puts it
  together with the data. It opens in any browser, on a computer without Cratewise and without the internet.
- **What is in it is a list written by hand** (`picture.collect`): songs per step for eight views, names of the directions, up to eight genre names, a title. Titles, artists, files and folders never
  get there; a test fails if the page gets a new kind of content. Genres, numbers and single views can be left out; without numbers only proportions remain.
- **Nothing is sent.** The user gets a file in the downloads and decides. The page itself forbids every connection and every script but its own (content policy with the script's hash).
- **Images are made in the app** from the same picture: 1920 x 1080, and 1080 x 1350 for phones, seen from higher up.
- Not done: a link. It needs a place on the internet and a decision.

## D-110: Attributes as columns, and to sort by (2026-12-29)
Context: attributes could be filtered and drawn, but not sorted ("the darkest first").
- **Every attribute can be a column** (Columns -> "Add an attribute"): a bar for its place in the own library and the number. A click on the name sorts, the most first.
- **A list sorted by an attribute always shows it**, also when its column is hidden; otherwise nobody could see why the songs stand in this order.
- The rows bring only the values that are shown (`show=dark,swing`): the list stays as light as before for everybody else.

## D-111: Your ear for any attribute, also ones of one's own (2026-12-29)
Context: only peak time could be taught.
- **Everything the sound models only guess can be taught** (the 12 "feel" attributes and peak time). Measured things (tempo, swing, the kick) are left out: there is nothing to have a taste about.
- **Own questions:** a name and the words at both ends, up to 30. They have no guess to compare with; the result says how often the learned version agrees with new answers, and so also when something can't be heard in the sound.
- **Each has its own answers** (30 for a first result, about 100 until steady). Answers to one say nothing about another.
- **What was learned stands beside the guess** ("Dark, by your ear" and "Dark"), so nothing disappears and both can be compared. It is an attribute like the others: filter, column, sort order, landscape, ring.
- Stored as rows (`track_ears`), not as columns: a new question needs no change of the database. Only made-up keys (`own1`) get into the SQL, never the user's words.
- Shared pictures (D-109) have a fixed list of attributes; own questions are never in them.

## D-112: What was learned by ear comes from the sound first (2026-12-29)
Context: the first real answers (180 for "Aggressive"). Learned from everything at once: 115 of 158 unseen answers right; the guess: 109.
- **The single attributes were in the way.** 57 of them hid what the sound models' own numbers say. On the same answers the sound alone gets 121 of 158 (77 %), for the first time clearly better than the guess (69 %).
- **Not for every ear:** in simulations, somebody who goes by tempo or energy is understood far worse from the sound alone (78 instead of 95 %). So there are two ways, *everything* (attributes count less than before) and *the sound alone*, and for each question the answers decide.
- **The choice is tested too:** it is made anew without the answers that are tested, so the result doesn't flatter itself.
- Still open: this rests on one attribute and one person, and the two ways were found on these same answers, so new answers may come out a little lower.
- With 150 clear answers and no clear lead, the page now says that more answers will hardly change it.

## D-113: Protect my files, and development apart from the real data (2026-12-29)
Context: before Cratewise is used on real libraries.
- **"Protect my files"** (Settings): on from the start in the installed app, off in a run from source. While it is on, nothing is moved, renamed or removed: clean-up, upgrades, tidy, undo, and repair after a crash (which can mean removing a second copy, so it waits).
- **The lock is in the core.** Moving a file needs a `Permit`, asked for anew for each file, so switching it on also stops a move under way. A test lists every place in the code that can remove or rename a file and fails when a new one appears.
- **A run from source refuses the installed app's data folder** unless `CRATEWISE_REAL_DATA=1`; it needs `CRATEWISE_HOME`. It has its own port (8766) and its own name in the password store (`cratewise-dev`).
- **Two Cratewise side by side** recognise each other by their data folder: the same one opens the running app, another one is just another program.

## D-114: Answers outlive their songs, and move to another library (2026-12-29)
Context: step G0. Genres, labels, own details and comparisons went away with a song's row when its folder was forgotten; and the real library starts empty.
- **Put aside before a folder is forgotten** (`core/answers.py`, tables `kept_*`), together with the file's hash and the sound's fingerprint. After a scan unchanged files get them back, after an analysis every song that sounds the same, under any name.
- **Strict matching:** same file or same sound. Names count only for a song whose sound was never read. A wrong match would put an answer on another song. All copies of a song get the answers about it; a newer answer given here always wins.
- **The file is the same thing as readable JSON,** plus tree, foreign names, labels and own questions. Artist, title and sound, never a path. It is checked completely before anything changes, the database is copied first, and it goes in all or nothing.
- **The tree in the file replaces one nobody has worked with yet**; otherwise only missing genres are added.
- Tried with a copy of real data: 345 songs and 181 comparisons, other file hashes, all found by sound in 1.3 s.
- **Found on the way:** songs that start with silence or one long tone (209 of 2162 in the test copy) were invisible to the duplicate finder. It now also looks at a stretch one minute in.
- Not included: cue points, playlists and settings. Answers of a song that only went missing (its folder is still there) stay with its old entry.

## D-115: The yardstick: genres said by ear, only to measure with (2026-12-29)
Context: step G1. Every way of recognising genres has to be compared on what the *user* hears; shop tags say something else.
- **200 songs, drawn once:** 140 blindly, so a result holds for the whole library, 60 so that rare genres come up. `why` keeps them apart when counting. 20 come back at least 60 songs later: how steady the user is, is the most any method can reach.
- **Nothing may learn from them.** `core/yardstick.hidden` names the songs, their copies and everything on the same releases; the genre suggestions leave them out as teachers, and every later method must too (a test guards it). The answers don't become genres of the songs.
- **The page shows no genre Cratewise believes in.** Artist and title are shown: knowing the scene is part of what a genre means to the user.
- **Any word is right,** also one that isn't in the tree. Borderline, a second genre and "can't tell" are answers.
- The songs are kept by their sound (D-114), so the answers survive a move and go along in the file. A yardstick begun in the other library stays; two draws are not mixed.

## D-116: Every change to the genres can be taken back (2026-12-29)
Context: step G3. The games will change the tree often; nobody plays with something that can break. Until now a merge or a deletion was final.
- **A step is what the user did,** stored as the rows before and after (`core/genre_steps.py`, table `genre_steps`): tree, other names, meanings of outside names and the user's own answers. A step made of several, such as a game's proposal, is one step.
- **Undoing is a step too,** so an undo can be undone. "Back to here" reverses everything since, one by one.
- **The tree is strict, answers are not.** A step that a later one builds on is refused, with the reason. An answer about a song given since then stays.
- Tested with random edits, merges and undos: every earlier state comes back exactly.
- A merge now takes the yardstick's answers along; before, they lost their genre and kept only the word.
- Not in the history: taking in a file of answers (the database is copied before that) and answers about single songs (Review has its own undo).

## D-117: How well a song fits, and notes between genres (2026-12-29)
Context: step G3. "Is it Deep House?" often has a better answer than yes or no.
- **One more word on the user's own answer** (`track_genres.fit`): a typical example, borderline, or close but not it. The typical ones are the anchors and the close ones the near misses that games and suggestions will learn from first.
- **It changes no genre by itself:** borderline still counts as yes, close as no. The newest answer counts.
- **"Is a kind of" alone builds the tree.** "Often confused with" and "comes from" are notes (`genre_links`): they never give a song a genre. The first is the same both ways.
- Both go along in a merge, in the file of answers and in Undo.

## D-118: Two sources, two branches: one question (2026-12-29)
Context: step G3. When the file said "Melodic House & Techno" and Discogs "Deep House", the second opinion was silently dropped.
- **It becomes one question on Review:** both, the new one instead, or only what is there. "Instead" is a yes to the one and a no to the other, so neither comes back.
- **Only for a real disagreement:** the file names a real genre, Discogs has at most three styles, and none of them is the same as, above or below it. If they agree on something, or the user has already said a genre, nobody asks.
- **One question per song:** while this one is open, weaker suggestions for the song wait.
- **Nothing changes until the answer.** Songs with the same pair of genres share one question.
- In a real library of 2,150 songs that is about 90 songs.

## D-119: "Did your view change?" (2026-12-29)
Context: step G3. A feeling for music moves on, and answers from different years end up contradicting each other.
- **Asked only about** two songs that sound alike (one among the other's 10 nearest) with a yes and a no to the same genre, given at least 14 days apart. Borderline and "close, but not it" are no contradiction. A song comes up once at most.
- **Three answers:** both are right; the newer one is how I hear it now; the newer one was a slip. The losing song follows, everything can be undone, and a pair is never asked about twice.
- Cratewise never changes an answer by itself because of this.
- 10 and 14 are first guesses: there are no answers yet that lie weeks apart.
- **The page** (`#/views`, `/api/views`): one pair at a time, the older answer left. The buttons say what they do ("Both are Deep House", "Neither is", "Both answers are right"), not "newer" or "older". Skipping stores nothing. The genre games' start page shows it only when there is something to ask.
- With 50,000 songs and 3,000 own answers the search takes 1.8 s, so the games' page doesn't wait for it.

## D-120: The first two genre games, in two looks (2026-12-29)
Context: the feel of the games should be judged before the others are built.
- **One core for both** (`core/games.py`, migration 0040): a few rounds, every answer kept, then a proposal with songs to hear, then the decision as one step of the genre history with Undo.
- **"Odd one out"** (7 rounds): three songs of one genre, usually one of them doubtful by its neighbours in sound. Every fourth round has no doubtful one, so "they all belong" is a real answer. The page is never told which one is meant.
- **"Where does it live?"** (up to 8 rounds): for songs that are only "Electronic" or have no genre. It asks about the songs that stand for the most others, and offers up to four genres, each with a song that stands for it. Both and "only just" are answers.
- **Songs not played** are only proposed, never ticked. For "Where does it live?" two signs have to agree: it sounds like the song in the game, and its neighbours have that genre.
- A genre once rejected for a song is never offered for it again. The yardstick's songs never appear, and nothing learns from them.
- **Two looks to choose from:** *Cards* (side by side) and *Field* (overlapping circles: inside means yes, near the rim borderline, in the overlap both). *Field* was chosen for both; *Cards* is gone (D-127).
- The sound comes from today's model. If G2 finds a better one, only `embeddings` changes.
- Not yet: the answers of games in the answers file, looking for hidden groups, "Something's off" buttons.
- The yardstick (D-115) now takes a third of the songs at most (but at least 30). In a small library it took every song, and nothing was left to learn from or to play with.
- Filtering by genre looks up the songs of the genre once instead of the genres of every song. With 50,000 songs, counting House takes 36 ms instead of 242; one page of the list takes 36 ms instead of 4, which nobody notices. The landscape test had been just over its limit (304-307 ms of 300).

## D-121: Knowledge about genres in the background (2026-12-30)
Context: step G3, "hidden reference layer". Cratewise knew only the user's own tree. A name like "Schranz" in a file looked like nothing in it.
- **Wikidata, as a file inside the app** (6,430 genres, 0.6 MB, public domain CC0; `resources/genre_reference.json`, made by `scripts/make_genre_reference.py`). The app itself never asks Wikidata anything, so nothing about the library leaves the computer.
- **Two uses for now.** An unknown name that resembles none of the user's genres gets the closest one it is a kind of ("Schranz" is a kind of Hard Techno). A genre's page says when, where and from what it grew.
- **It decides nothing:** no song gets a genre from it, the tree stays the user's. It knows 52 of the 68 starting genres well enough for a sentence; collective names from shops ("Peak Time / Driving Techno") it doesn't know.
- MusicBrainz has similar relations between genres, but whether they are CC0 isn't confirmed yet, so nothing of it is used. How often styles appear together on Discogs (CC0) would need one pass through the 11 GB monthly file: later, together with the pass the user runs anyway.

## D-122: No separate meaning of a word per label or scene (2026-12-30)
Context: step G3 planned "meaning by scene": the same word could mean something else on another label. Measured on the yardstick first (190 songs with an answer in the tree; answers guessed from the other songs with the same property).
- **Labels repeat too rarely:** only 23 of the 190 songs share their label with another one. A rule per label would almost never apply. Not built.
- **Names of a source aren't one genre either:** songs Discogs calls "House" are Tech House, Deep House and six others in one's own words. One fixed translation per source can't be right; the mapping per source stays as it is.
- **The word together with the tempo tells a little more** (88 instead of 74 of 164 songs), and the same artist often means the same genre (15 of 17, few songs). Both go into the comparison of G2 as hints beside the sound, not as rules.
- The yardstick only measured here. Nothing learns from it.

## D-123: Genre suggestions learn from the user's own answers (2026-12-30)
Context: suggestions followed fixed rules and learned from every genre a song shows, also the wrong ones from Discogs. The comparison of G2 showed that the user's own answers teach far more, and that what is known beside the sound helps more than another sound model.
- **`core/genre_learner.py`:** sound, tempo, artist and the words of the file and Discogs together, learned only from songs the user said yes or no to. The benchmark runs the same code as the app.
- **Measured** (157 yardstick answers, 7 genres, always on answers not learned from): the sound alone 69 %, with all three 78 % (72 to 84 %). With about 35 answers it reaches what the sound alone needed about 125 for.
- **It asks only when clearly ahead:** then half of the songs get a question, 92 % of them right. Songs of a genre it was never taught still get a wrong question in 16 % of cases; it can't know what it hasn't heard. Songs like nothing judged so far are left alone.
- From 30 confirmed songs on, with at least two genres of 3 songs. Before that, and for songs it is unsure about, the old rules go on. Another copy and the album stay first (96 % right).
- **Only questions on Review, "going by your answers".** A no stays final, and teaches too. The yardstick teaches nothing.
- Speed: about 40 s for 50,000 songs and 3,000 answers, in the background job.
- The limits were read off the same yardstick answers they are reported on, so the real figures may be a little lower.

## D-124: AI assistants may look and propose, never change (2026-12-30)
Context: step G7. An assistant such as Claude can search the library, read the genres and taste scales, and propose, over the open Model Context Protocol.
- **Off from the start, asked before every call.** Settings, AI assistants says in plain words what goes out, and that a cloud assistant sends all it reads to its company. Every screen works without one.
- **No port.** The assistant's program starts Cratewise's door itself (`Cratewise-server --assistant`, from source `cratewise assistant`) and talks over its input and output. So no web page and no other computer can reach it. Assistants that can only connect to web addresses don't work with it.
- **Eight tools** (`assistant_server.py`; what they may do is in `core/assistant.py`): six read, two propose. A genre becomes a question on Review, a playlist a draft there (migration 0041), both with undo. A no stays final. None deletes, moves, or answers a question; a test holds the list.
- **What a song consists of is named field by field.** No path, file name, comment or key; a song without a title goes out without one. Errors only say that something failed.
- **No playlists from Spotify or files:** Spotify forbids giving its content to such models. Only playlists made in Cratewise.
- New dependency: **mcp** (the official package, MIT). It speaks the protocol of 2026-07-28 and the ones before; writing that ourselves would have to be repeated with each version. It brings `cryptography` and, on Windows, `pywin32`.

## D-125: A friend's songs that suit my library come first, with reasons (2026-12-30)
Context: step G8. "Only they" listed a friend's songs by artist, thousands of them.
- **From facts only** (`core/fit.py`): a friend's file holds no sound. What counts is which artists (remixers too), labels, genres, tempo and years my library has more often than both together. What both are full of says nothing.
- **Measured before it was built:** one folder of the test library played "mine", with 30 % of it hidden among the songs of the other folders, five times each. A hidden song ranks above another one in 77, 86, 86 and 99.6 of 100 pairs (chance: 50); of the first 50 songs 5, 44, 33 and 50 were hidden ones (chance: 2, 7, 6 and 4). The smallest folder, 198 songs, is the weakest.
- **What that doesn't show:** all four folders are one person's. How well it does on a real friend's library, only trying it can say.
- **Reasons are counts:** "You have 6 by ..., 12 on ...". At most two, only what raises the rank, copies counted once. Tempo and year help to rank but aren't given as a reason. No reason: nothing is said.
- The label counts half: with full weight it did slight harm in three of four folders.
- Worked out with the comparison, kept in `friend_matches` (migration 0042), so it follows when a library changes.

## D-126: No second sound model for genres (2026-12-30)
Context: step G2, docs/BENCHMARK_GENRES.md. MAEST and both sizes of CLAP2 listened to the yardstick.
- With tempo, artist and words beside the sound, all are within 78 to 80 %. A second model would cost 8 s or more per song and hundreds of megabytes for a gain that can't be told from chance.
- More of the user's own answers help more than another model: about 58 % right with 14 answers, 79 % with 125.
- For scales by ear CLAP2 small is probably better (83 against 77 % on "Aggressive"). One scale isn't enough to add it; looked at again with a second one.
- MERT and MuQ are still to be measured.

## D-127: A song can lie anywhere between two genres (2026-12-30)
Context: *Field* should let one place a song anywhere between two genres. It didn't: a place in the overlap was kept as "both".
- **What is kept:** `track_genres.share` (migration 0043), above 0 and below 1, on the user's own yes. The two genres of a song add up to 1. It is a leaning, not a measurement: the page says it in words ("Mostly Tech House, some Indie Dance"), never in percent.
- **How the place is read:** by how deep the song lies in each of the two circles, so every spot in the overlap counts. Within 5 points of the middle it is "equally"; less than 10 percent of a second genre is none.
- **The genre it is more of is the main one:** first in the library's genre column and the one written to a USB stick.
- **Any two of the genres offered:** a second genre that lies further away moves next to the first. By mouse: drag, or click and use the slider. By keys: Shift and digits, then left and right.
- **When it ends:** a new word about one of the two genres clears the place, and so does a merge of the two (Undo brings it back). A third genre leaves it alone. It counts only while exactly two genres of the song have a share.
- Kept through a forgotten folder, in the answers file and in every undo.
- "Did your view change?" counts it as a yes only for the genre it is more of, or in the middle.
- "Only just" stays for one genre. "Odd one out" has nothing in between.
- **Not yet:** the map doesn't use it, and nothing learns from it. Whether it improves suggestions has to be measured first.

## D-128: Two layers of genres: my word, and the world's (2026-12-30)
Context: a tree of one's own that others still understand, while every song keeps its public genre beside it.
- **Public** is what the file tag and Discogs come to, as if the user had said nothing (`track_genres.public`, migration 0044). It always stays, also after a no.
- **Mine** is only what the user confirmed. It is shown first, sorted by and written to the stick. Where there is none, the public genre fills the gap and counts as borrowed.
- **Changed with it:** a borrowed genre no longer stands beside the user's own word ("Slow House, Electronica" becomes "Slow House"). A file tag finer than the user's genre still shows. On Review, "Both" makes the borrowed genre the user's own too.
- **The Discogs question is answered by it:** it keeps counting on its own, but visibly as borrowed, and teaches nothing.
- **Four pictures on the map:** All (as before, the default), My ears (only the user's word shines), The world, Compare (ribbons from my genres to the public ones; a ribbon plays its songs). Compare says that neither side is wrong.
- **A public address for own genres** (`genre_addresses`, migration 0045): the same as, a kind of, a mix of two, or only mine. A genre with a public name is its own address. For the others it is suggested from what the world calls their songs (at least 5 songs; 60 % in one genre, or 30 % in each of two), else from the tree above. Only a click makes it so. The limits are chosen, not measured.
- A public name is one from the tree Cratewise comes with or from Wikidata. A song's own genre is never turned into its address by itself.
- Addresses are in the answers file and in Undo. Sharing and shops will use them when those steps are built; so far nothing goes out with them.

## D-129: Disconnecting from Spotify also deletes what was imported (2026-12-30)
Context: what Spotify's terms require. Read on 2026-12-30: [terms](https://developer.spotify.com/terms) of 8 December 2026 with paragraph 5.3 of the appendix, and the [policy](https://developer.spotify.com/policy) valid from 7 January 2027.
- **It is required:** personal data goes within five days after disconnecting, and Spotify's content, which names playlists, may not be kept for good. There is no exception for data that stays on the user's own computer. The rest of the appendix (from paragraph 6) could only be read as a summary.
- **Said first, with a way to keep one's own:** the question names how many playlists go and offers, ticked, to make own playlists of the files the user has. Those hold only the library's own data, nothing of Spotify's. None is made where an own playlist already has all the files.
- Kept: answers about which file is which song (they are the user's), own playlists, files. Not while an import runs.
- **Daily copies** of the database still hold the playlists until five newer ones replace them.
- Not handled: access taken away on Spotify's website. Cratewise only notices at the next refresh; the button does the rest.

## D-130: Three new genre maps to try: Glow, Space, Islands (2026-12-30)
Context: A song can be Deep House and Tech House; a pure hierarchy can't show that. The user picks one of the three, or none. The bubble map (Universe) and the rings are unchanged, and Universe stays the default.
- **Genres are the tree, songs are not.** Every song is one light, once. In two genres that touch, it lies between them by its share; otherwise it stays with its main genre and a thread joins the two (from two songs on). A song with three genres lies between the first two.
- **Counting:** the size of a circle comes from shares that add up to one per song. The numbers beside the map count songs as before.
- **Neighbours:** genres with many songs in common reach into each other. A genre with two parents lies in the one it shares more with. Typical songs (by sound) lie in the middle.
- **Drag a song into another genre,** or onto a bridge: `PUT /api/genre-space`, one step, with Undo. The genres it leaves are a no from then on. Not in "The world". The keyboard does the same in the song's details.
- One layout in two or three directions (`ui/src/lib/genrespace/layout.ts`), one painter with three looks (`gl.ts`, WebGL 2, nothing new installed). A computer that can't draw it smoothly gets the bubble map.
- Measured on the development laptop with 50,000 songs (the test library repeated): 60 pictures a second in all three.
- The design critic finds Glow the strongest: Space hides some songs behind others, Islands blur the borders between genres.
- **Not yet:** splitting and merging on the map, a place between two genres that share no song so far.

## D-131: The health check of a genre is a blind game: "Can you tell them apart?" (2026-12-30)
Context: An own tree stays useful only while its borders can be heard.
- **Ten songs without names or covers,** five from the genre and five from the one it sounds closest to (outside its own branch), drawn at random. Answers: one of the two, both, neither, can't tell.
- **What it says:** 80 % right or more: you can tell them apart. 60 % or less: much the same to you (guessing gets about half). Between: a blurry border. Under six answers: nothing. The limits are chosen, not measured, and the page calls ten songs a hint.
- **What can follow, only by a click:** the answers count for the songs (right ones ticked, the others not, because a blind answer may be a slip), one genre out of two, or a note that the two are easily confused. All can be undone.
- A song recognised as House that lies in Deep House stays Deep House, now by the user's word.
- Migration 0046 takes the list of game kinds out of the database; the code checks it.
- **Not yet:** a suggestion to split a genre. That needs the search for hidden groups (G6).
- **Beside it:** a change is now saved even when the page closes right after it (`keepalive`). A test on GitHub had lost a moved column that way.

## D-132: The user packs their music into a few "record bags"; that is the top of their tree (2026-12-30)
Context: who decides what the top-level genres are? This step uses what is already known about the songs, and general knowledge.
- **A first guess, never a rule.** `core/record_bags.py` reads the genre names of the songs (tags, Discogs, own answers) and places them with `core/genre_facts.py`: a list of 217 genres written for Cratewise (House is electronic, Organic House is House), then Wikidata (CC0). Where the user decides otherwise, one line says what is usual, once.
- **A bag is a mark on a genre** (`genres.bag`, migration 0047), not a second tree. A genre belongs to the closest bag above it; it may lie in two. Bags give the maps their colours; one that others were taken out of is shown as "Other House", in grey.
- **From few to many bags:** the fullest bag gives its biggest genre a bag of its own, again and again, up to 16. The usual start is about eight.
- **Names with fewer than 5 songs** count for the wider genre. Words that name no genre ("Instrumental") are left out. Unknown ones stay under "Unknown names".
- **Words with two meanings** (Minimal, Downtempo, Electro ...) and genres between two bags are asked with songs to hear. No answer changes nothing.
- **One step, one undo.** Nothing is stored before "Make this my genre tree".
- Left out: starting from the user's playlists. Few of them are named after genres.

## D-133: One page for everything that finds out facts about songs, and a guide for the start (2026-12-30)
Context: Discogs, the song lookup and the sound models were started in Settings, where nobody looks for them. A guide through the first steps, which can be left out.
- **"Song info"** (`#/info`): Discogs, MusicBrainz/AcoustID, AI search, tempo and key, groove and structure, sound models, each with how far it is and one button, and "What got filled". Settings keeps keys and switches. Old links still work.
- **The guide** (`#/setup`): music, listening, gaps, playlists, genres. What is done is read from the library, not remembered. Every step can be skipped, the whole guide too ("Start without the guide"). Only someone who began it is reminded of it on the Overview.
- **Missing is not zero.** Groove, bass and structure are measured on request, and that was said nowhere: in the test library 1,647 of 2,162 songs, nearly all electronic ones, had no values, and the maps showed groove for hip-hop only. Now the maps, Anatomy, the Overview and "Song info" say for how many songs a value is known and offer to measure the others.

## D-134: Slow songs aren't doubled, and "Groovy" and "Happy" aren't offered (2026-12-30)
Context: house songs had no groove at all. How good are the attributes? Looked at on the test library.
- **Tempo:** for 1,063 of 1,086 songs with a BPM tag (98 %) both agree. The errors sit above 150: all 4 tagged songs that were doubled there say half. Slow songs were doubled because fast tempos were preferred.
- **Now** 150 or more stays only if the kick comes on every beat, the tag says so, or the genre in the file is a fast one (drum and bass, jungle, hardcore ...). The kick rule was set on 54 real songs: at most 0.41 for the 30 shown at 150 and more, 0.48 or more for 23 of 24 house and techno songs; the limit is 0.45. It was not tried on real drum and bass: there is none in the test library.
- Migration 0048: only songs at 150 and more are read again, with the next analysis.
- **"Groovy" and "Happy"** come from an outside model and follow "has vocals" (0.76 and 0.84). They stay as questions under "Teach", where the user's answers replace them. Old links and filters still work.
- **Not taken:** a groove value from counted hits. It put a clearly groovy song near the bottom. The next try is judged by comparisons made by ear.

## D-135: "Your ear" is the one place where Cratewise asks (2026-12-30)
Context: comparing songs and the yardstick lay under Review, the genre games under Genres.
- **Pages show things, one place asks.** `#/judge`, sorted by why one answers: Answer (questions about songs, "Did your view change?"), Shape (genre games, bags), Teach (compare two songs), Test (yardstick). On top the one thing that helps most now: bags, then the songs in only a wide genre, then waiting questions, then "Groovy".
- Only Answer has a number in the menu: the rest is never owed.
- Clean up stays apart: those decisions move files. Genres keeps its buttons, they open the same games.

## D-136: Every attribute says how good it is (2026-12-30)
Context: the attributes should capture what a listener expects from them.
- `#/trust` shows for each: origin (measured, guessed by a model, tags, learned), coverage, songs from both ends, agreement with the user's comparisons, and whether another attribute puts the songs in nearly the same order (from 0.75 on).
- **No grade without answers.** Agreement appears from 30 clear answers on, with the reminder that chance gets half. What was learned from the answers is not checked with the same answers.
- Seen on the test library: "Aggressive" agrees in 109 of 158 pairs (69 %). "Dreamy" and "Emotional" are nearly the same (0.81), so are "Loudness" and "Punch" reversed. Nothing was removed for that.

## D-137: No further online source for genres for now (2026-12-30)
Context: more sources like Discogs and AcoustID, but only where they really help.
- **The gap is small.** In the test library 810 songs have no genre or only "Electronic". 747 of them already have a suggestion waiting (Discogs, the same artist, label or album, the sound). 63 have none, and that is the most a new source could add.
- **Terms, read on 2026-12-30:** Deezer forbids a local copy of its data. Apple's search is meant to promote its store and says nothing clear about genres. Last.fm's terms could not be read. MusicBrainz allows its genres for non-commercial use with credit.
- **Not measured:** how many of the 63 MusicBrainz knows. It refused the requests (503) that day.
- So the answers under "Your ear" help more than another service. To look at again with the real library: if clearly more songs have no suggestion there, MusicBrainz genres come first, because Cratewise asks it already.

## D-138: "Something's off" (2026-12-30)
Context: step G6. The brief wants one button that leads from a feeling to the right game.
- **On a song** (its panel): straight to one question, "Where does it live?", only about this song. With several genres it first asks which one isn't right. The answer moves the song at once (with undo); the wrong genre goes for good (undo brings it back), except when the new one is a finer kind of it. "None of these" takes only the wrong one away.
- **On a genre** (its page): "Some songs don't belong here" (Odd one out), "It sounds the same as another genre" (Can you tell them apart), "Its songs belong somewhere finer" (Where does it live), "Its name or its place is wrong" (edit). Only games that can start are offered.
- Usually only genres found around the song are offered. For 17 % of the songs there were fewer than two (around hip-hop there is only hip-hop), so the next closest genres follow: now four for each of 200 songs tried.
- A song that isn't analyzed, or belongs to the yardstick, can't be asked about by ear; the message says to choose by hand.
- "Two things in here" came with D-139, "no word for it" with D-140, "no idea what" with D-141. The button is also beside every genre map, for the genre or song selected there (not in the world's view: that isn't the user's to correct).

## D-139: Split lab, "Two things in here?" (2026-12-30)
Context: step G6. The first idea was that Cratewise finds hidden groups in a genre and shows them.
- **Measured first, on the test library.** Two known genres thrown together: with hip-hop the sound finds the border for 98-100 % of the songs, Deep House and Tech House only for 53 % (a coin gives 50). So Cratewise must not claim "I found two groups".
- **The ear leads.** Four pairs of songs that sound far apart; the user chooses the one that differs in the way they mean, then sorts ten songs. Names come last; without a name nothing new is made.
- **Cratewise tests itself before it suggests.** Would it have sorted each of the user's songs the same way, knowing only the others? From 80 % on it suggests the third of the other songs it is surest about, at most 40 per side, none ticked. Otherwise it says that it doesn't hear the border.
- Tried with made-up answers: random ones pass in 0-5 % of the games. After a passed test the surest third was right for 91-100 % where the border is easy to hear, 60-85 % where it is fine (there the test is rarely passed). Real ears haven't tried it yet.
- Needs 30 songs that are only in this genre, nothing finer.

## D-140: "Collect the vibe" (2026-12-30)
Context: step G6, for a feeling without a word.
- **How it goes.** Start from one song that has the feeling (Shape, or "Something's off" on a song). Five rounds of six songs; tap those that have it too. What was taken and what was passed over steer the next six. At the end the songs become a genre (new, or an existing one of that name), a playlist, or nothing.
- **Measured before building**, with songs of a known genre standing for the feeling: 12 questions from one song hit a rare genre 2 to 15 times as often as chance, but only about every fourth song was right (hip-hop: all). One song at a time would have meant mostly "no", hence six at once. A real feeling isn't a shop genre, so the true rate is open.
- **No promise:** the end shows how many of the offered songs were taken, and that the share among the further suggestions will be about the same. None of those is ticked.

## D-141: "Wander" (2026-12-30)
Context: step G6, for "something is off, but no idea what".
- **How it goes.** Ten songs Cratewise doubts, one after another, each with its genre as a question: it fits, something's off, can't tell. In the whole library (Shape, at most three per genre) or in one genre ("Something's off" → "I can't say what it is"). At the end every song that felt off leads to the other games, and two or more from one genre point at the genre itself. Coming back continues where it was.
- **Doubt** = how much more of what is around a song speaks for a genre elsewhere than for its own; genres above and below don't count against it. Left out: songs the user confirmed, songs in two genres, songs in a genre that says next to nothing.
- **Measured** (test library, 40 songs put into random wrong genres, 8 times): 93 % of the first ten offered were planted ones, 55 % of the first 30; chance 4 %. Mix-ups between neighbours are harder and were not measured; what a real ear says is open.
- **"It fits" counts for good only when kept** at the end, as one step that can be undone. "Something's off" changes nothing by itself.

## D-142: What of the games goes into the file with the answers (2026-12-30)
Context: the games' answers were missing in the export. The real library starts with an empty database and gets the answers from that file.
- **Everything a game decided is in it already**, because games write ordinary answers: yes, no, place between two genres, new genres with their place in the tree (`tests/test_games_travel.py`).
- **Left out: the single clicks** (rounds, "can't tell", undecided games). Nothing in Cratewise reads them after a game is decided, and they hang on songs of one library. They stay in that library's database. If learning from them is ever wanted, they can be added as a new optional part of the file.

## D-143: "Space" lies side by side (2026-12-30)
Context: the design critic found that Space hides songs behind others (D-130).
- Genres are packed next to each other as in the flat maps; depth only moves some forward and some back. The picture sways gently instead of turning all the way, because every full turn puts genres behind each other. Turning by hand still goes all the way.
- Beside the maps, what is inside a genre comes before its charts; it used to start below the picture.
- "Teach" links to the page that saves the answers as a file: people look for it there.

## D-144: "Teach" can point at a single measured attribute (2026-12-30)
Context: a first set of 45 comparisons for "Groovy" (34 clear). Learned the old way (D-112), about 62 % of unseen answers came out right; the outside model's guess 15 of 32.
- **One attribute stands out: "Chopped tones"** (short stabs in sixteenths). Chosen each time without the answer that is tested, it agrees with 82 % of 34; with shuffled answers that happens in about 1 of 100 tries. Without the hip-hop songs it is 22 to 3, so it doesn't just tell the two kinds of music apart. Melodic songs with many chord changes are the less groovy ones to this user. Syncopation and sixteenth hats, which looked promising on 52 songs, don't hold (19 to 13 each).
- **A third way to learn:** the one attribute that agrees with most answers. Few answers can't settle a hundred weights, but they can point at one thing. As before the answers decide which way is used, and that choice is tested too: 69 % for "Groovy" over 12 shuffles (59 to 75 %), "Aggressive" stays at 77 %.
- **Songs without that attribute get no place** instead of one in the middle. "Teach" says how many of the compared songs were never measured and measures just those.
- Not built: a fixed groove value for everybody. This is one person and 34 answers; more of them can still change the picture.

## D-145: Beat grids by hand (M39), then the import from Rekordbox (M40) (2026-12-30)
- **Grids get stored,** as sections with their own tempo: set by hand before Rekordbox's before found. Until now every grid was found anew and had one tempo.
- **The import reads the XML file Rekordbox exports itself,** not the encrypted `master.db`. In the data it was tried with, the analysis files hold grids but no cues (0 of 929 songs).
- **Order (proposed):** after "Over time", before G13; M39 first, because M40 needs a place for grids.

## D-146: The genres over time (2026-12-30)
Context: the last part of G6 : watch it become yours.
- **No snapshots are stored.** Every change is kept exactly (D-116), so an earlier moment is worked out by going back from today. That happens in memory, with the database attached read-only; tests compare every moment with what was really there, and that the file stays the same.
- **Moments** are the changes that still count, at most 40. An answer about a single song is no step; it appears by its date. "As your songs came" is without any answer.
- **Songs are today's.** One added last week is in the picture of last month too: when a song came isn't told apart, or the genres would seem to grow by new files alone.
- **The maps that can flow show it** (Glow, Space, Islands): from moment to moment every song travels to its next place. Universe and Rings can't, so "Over time" opens in Glow. Beside the map: what changed at this moment.
- **Genres keep their place** from one moment to the next as far as there is room, and what the change was about is ringed and named, however small (design review).
- **"Restore these genres"** makes a moment today's (as in "Changes"), with undo. Single answers stay.
- **Speed:** below half a second per moment with 2,162 songs. With 52,000 it takes seconds; the page says "Going back…" and stays usable, and the next moment is fetched ahead.
- **Too slow is noticed while the songs only float too**, not just while the map flies: close up, with all the covers, that is the slowest part. It then holds still.

## D-147: Beat grids by hand (2026-12-30, M39)
Context: move the grid, set the first beat, change, double or halve the BPM, changing tempo, and all of it on the stick.
- **A grid is a list of sections**: a beat, the tempo from there, its place in the bar. Table `track_grids` (migration 0049) holds only grids set by hand; Rekordbox's and found ones are worked out as before. The order: by hand, Rekordbox's, found.
- **Two moments are enough.** "Set the 1 here" near the start, "Fit the tempo to this beat" near the end, and the tempo follows. That is more exact than typing a tempo, and needs no numbers.
- **The song's BPM follows** the tempo that most of the song has. What the analysis found is kept beside it and comes back with "Back to the automatic grid". A new analysis never replaces a grid or a BPM set by hand.
- **On the stick** the grid is part of the song's mark, so only the analysis files are written again, not the music.
- **Cues stay** where they are; if they stood on the old beats, Cratewise offers to move them. Parts, kick and groove of the song are measured again when one is done.
- **When a duplicate goes,** its grid follows to the kept file like cues do, moved by how much later the sound starts there.
- **Not built: "follow the beats"** for live drummers (a suggestion with a tempo for every few bars). Such songs work by hand with several tempos; to be built if the user has enough of them.
- **The click** goes through another way to the speakers than the song, so it can be some milliseconds off. For exact work the picture counts. Not measured.

## D-148: Import from Rekordbox (2026-12-30, M40)
Context: playlists, cue points, loops and beat grids, read-only.
- **One file, chosen by the user:** the XML that Rekordbox exports itself. The browser hands Cratewise a copy of it; nothing else of Rekordbox is opened. The copy is deleted after the import, or when another file is chosen. A file with a document type (and so entities) is refused, and it may have 300 MB at most.
- **First look, then decide.** What the file would bring is shown before anything changes. The database is copied before the import, and one click takes the import back; what the user changed since then stays.
- **Songs** are found by path, else by file name and length (1.5 s), with the size to tell copies apart. The XML has no waveform, so that part of the plan fell away. Fits more than one file, the song is left out and listed.
- **Folders** become part of the name ("Sommer / Nacht am See"): own playlists have no folders in Cratewise.
- **Grids** come in for every song without one set by hand, marked as Rekordbox's (`track_grids.source`, migration 0050). The song's BPM follows. A song in 3/4 keeps its automatic grid, because players count to four.
- **Song parts, kick and groove** belong to the beats they were measured with. After the import one click measures them again for the songs that got a grid; it doesn't start by itself, because with thousands of songs it takes hours. The undo makes the old values valid again.
- **Times of MP3 files** are moved by what the encoder puts before the music, as for the stick (`mp3_offset_s`). A song whose file can't be opened gets no cues or grid.
- **Built after the published description of the format, not yet compared with a real export.** The colour of cues isn't described there: Red, Green and Blue are read where they are given, and the nearest of our eight colours is taken.

## D-149: Backups for a year, and "Restore" in the app (2026-12-30, G13)
Context: the brief asks for more than five copies in a sensible rotation and a tested "Restore". Until now there were five daily copies and no way back but by hand.
- **Kept:** the last 7 days, the first copy of each of the last 5 weeks and 12 months (at most about 24), and 5 copies made before updates. At 60 MB for 2,000 songs with everything measured, that is about 1.5 GB; a copy is skipped when less than 1 GB would stay free.
- **Every daily copy is checked** (`quick_check`). If it is damaged, so is the database: no older copy is cleared away, and the Backups page says so.
- **Restore** prepares everything in a file beside the database, including the update to today's version, then copies today's state aside ("Before you went back"), then replaces. So going back can be undone.
- **Moves of music files are not turned back.** The list of moves, where those songs are now, and "Protect my files" always come from today's database, so files in quarantine can still be put back. If today's database can't be read, that list is lost with it, and the protection is switched on.
- **What was under way when the copy was made is cancelled,** never continued: an old job could otherwise move files again.
- **A damaged database no longer stops the start.** Cratewise opens with one page, the copies. The damaged file is kept in the folder with the copies.
- **Restoring doesn't go through the jobs,** because the jobs themselves have to rest meanwhile. The page waits for it (2 seconds for 2,000 songs).
- Not covered: a deleted database file. Cratewise then starts empty; the copies are still listed under Settings → Backups.

## D-150: Updates are tested from every database version (2026-12-30, G13)
- `tests/test_updates.py` fills every table of each earlier version with rows, updates, and compares all values. No version is left out, because there was no release yet and test installs exist from many states. What a migration changes on purpose is listed there with its reason; a new one that loses something fails.
- **The lock comes before the update.** Until now a second Cratewise, for example a newer one, brought the database up to date before it noticed that another one was working on it. Now it stops first.
- `docs/DAILY_USE.md` is the short guide for the real library.

## D-151: One game is suggested, the one that helps most (2026-12-30)
Context: "Refine" in the A-to-Z way. Until now "Your ear" went down a fixed list and never chose between the games.
- **One measure for all: songs whose place is open.** A song with only a wide genre or none, or one that sounds more like another genre than like its own (the doubt of "Wander", D-141). What the user confirmed never counts.
- "Where does it live?" for the first kind. For the second "Odd one out" in the genre with the most such songs, in the finer one if it holds two thirds of them; "Wander" if they are spread out (at least twice as many in the whole library).
- **Each time a game was played in the last 14 days halves its weight,** so the games change. A game without an answer doesn't count.
- **Never suggested: "Two things in here?" and "Can you tell them apart?"** No number says whether a genre holds two things; only the user can. They stay on the page of the games.
- Shown on top of "Your ear" and at the end of every game. From 30 open songs on it comes before the waiting questions, otherwise after them. Bags still come first.
- The doubt is a guess by the sound: "sound like something else" is a reason to listen, not a mistake found. Whether the order feels right only the user can say.

## D-152: Packing starts with the mother genres (2026-12-31)
Context: the first draft split the fullest bag by song counts until there were about eight, so there were "Other House", "Deep House" and "Tech House" where one expects House, Techno, Hip-Hop, Rock. It should start with the top-level genres, for all kinds of music, with an easy way to leave one out or lift a finer one up.
- **34 mother genres** (`genre_facts.MOTHERS`), the shelves of a record shop, each with a line on where it comes from. Checked against the families in Wikipedia's lists and the years and countries in the Wikidata file. The worlds above them ("Electronic", "Rock & Indie") say too little to start with; Indie Dance, Eurodance and a few others belong to no single one and stay in their world.
- **About 330 genres** are placed below them by hand, for rock, metal, punk, jazz, blues, country, folk, classical, latin, african and more as for electronic music. Wikidata places the rest. A mother genre comes along even if no song is called that ("Grunge" and "Shoegaze" bring "Rock").
- **The start:** every mother genre with at least 5 songs and 0.5 % of all. What is left of a world is one grey bag at the end ("Other Electronic"). The slider goes from there: left to the worlds, right to finer bags.
- **Leaving one out** is one click on the bag, with undo. "New bag" lists the mother genres first, also those that are bags already. The user's own tree still wins over what is known.

## D-153: A clear way back after "Restore" (2026-12-31)
Context: after going back to a backup it was hard to find the way back to the newer state. It was in the list, but there was only one such copy: a second restore would have replaced it.
- The last five states from before going back stay, instead of one.
- "Return to where I was…" stands above the list as soon as there is one. It is a restore like any other, so it can be turned round too.

## D-154: "Teach" asks about small kinds of songs too, and starts from own examples (2026-12-31)
Context: slow house, for some the grooviest music there is, never came up in 45 comparisons for "Groovy" and isn't in the list. Reasons: pairs were drawn by chance (16 of 2,151 songs are tagged slow house, about 126 are slow electronic ones), and the attribute the answers pointed to ("Chopped tones", D-144) was measured in only 3 of those 126, so the others had no place.
- **Pairs over all kinds of songs:** first a kind (genre and tempo, steps of 12 BPM), then a song in it; a kind with four times the songs comes twice as often. On the test copy slow electronic songs are 16 % of those asked instead of 7, slow house 1.7 % instead of 0.7 (examples come on top).
- **Own examples:** up to 20 songs that are "it" for sure (table `ear_examples`, migration 0051). Every second question has one of them. They answer nothing by themselves. The result shows where they lie on the learned scale: the quickest test of whether it was understood.
- **The lists say what is missing:** how many songs can't have a place yet, with the way to measure all.
- The share of right answers is now one over these questions, not over the library by chance; it can't be compared with older numbers exactly. Examples aren't in the export of answers yet; the comparisons with them are.
- Open: whether "Chopped tones" holds with slow songs. Only new answers can tell.

## D-155: Songs that may sound wrong are marked in every playlist (2026-12-31)
Context: the list of such songs was only on the USB page, and they couldn't be removed from there. Short playlists had no search.
- **Marked without a click,** from what the club check already knows; "May sound wrong" shows only those, with the reason and "Listen at".
- **Your own playlist:** take out the ones with a problem (cut off, unreadable) or all of them, in one step with Undo.
- **A playlist from Spotify or a CSV can't be changed,** the next import would bring them back. So the USB page can leave them off the stick (`leave_out`: none, problems, all). It starts with "all go along" after every start of the app, so no song is missing from a stick because of an old choice.
- **Search in every playlist,** also on the USB page and in "Add to playlist": any word order, accents don't matter (`ui/src/lib/find.ts`).

## D-156: Version 0.2.0 is the first release (2026-12-31)
Context: the first published version.
- Working notes (progress, questions, test lists) aren't part of the repository; what comes next is in `docs/ROADMAP.md`.
- The README is for people who use Cratewise. How to use it is in `docs/GUIDE.md`, everything for developers in `docs/DEVELOPMENT.md`. Pictures come from the demo library (`npm run shots`), never from real songs.
- From now on migrations up to 0051 are released and must not be edited.

## D-158: Own tags beside the genres (2026-12-31)
Context: a genre name mixes groove, mood and instruments. What connects songs across genres ("organic", "ethnic") had no place.
- **A fourth list, "My tags",** beside mood, time of day and set role: any word, any number per song. It starts empty; Cratewise sets none by itself.
- **The genre tree stays as it is.** Not chosen: a tree of grooves only; names known from shops and other DJs would go, and answers given so far would have to be moved.
- **Filter:** chosen tags mean "any of these", like in the other lists, or with one tick "all of these". Mood, time and set role stay "any".
- **Not on the USB stick:** the four columns a player has are taken by genre, mood, time of day and set role.

## D-159: With fewer bags the biggest genres stay (2026-12-31)
Context: below the mother genres the slider went to the worlds above them. With four bags that gave "Electronic", "Hip-Hop & R&B", "Funk, Soul & Disco" and "Pop": one bag with nearly everything and three small ones.
- **One bag fewer takes away the smallest,** down to three. Its songs go to what is left of its world ("Other Electronic"), or to "In no bag". Replaces "left to the worlds" in D-152.
- **A world can still be a bag:** "New bag" → "Electronic".
- **Bags and tree are two things,** and the page says so now: House, Techno and Downtempo as bags stay below "Electronic" in the tree.

## D-160: No "Slow House"; Downtempo is one genre (2026-12-31)
Context: the first tree had "Slow House" for slow music to dance to, and files tagged "Downtempo" went there while Discogs' "Downtempo" went to Downtempo. That asked people about a word they don't use. A web search found no source for it as an established genre; Downtempo has an article on Wikipedia and since 2025 a category of its own on Beatport. Changes D-033 and D-037.
- **Removed** from the first tree, from the words with two meanings and from the tempo hints. "Slow House", "Schneckno" and the like are other names for Downtempo.
- **Trees that have it:** it becomes part of Downtempo once, as one step that can be taken back in "Changes". Downtempo stays below Electronic. "Not Slow House" doesn't become "not Downtempo".
- **Left alone:** one the user made, renamed or gave a bag.
- A genre in the first tree needs a use outside Cratewise. Everybody can add their own.

## D-161: The questions after packing say what follows from an answer (2026-12-31)
Context: "What do you mean by it?" didn't say what "In both" leads to, nor how to get rid of a genre. That took a merge afterwards, and merging one that lies in two bags put the whole other genre below the second bag.
- **Two parts:** genres between two bags, and words with two meanings. Under each answer: where the songs are found, or the bag they go into.
- **"I don't use this genre"** asks what its songs are then, and makes it part of that genre in the same step. Its name still means that genre in new files.
- **Organic House** starts below House only. In the test library two thirds of the Downtempo bag were Organic House.
