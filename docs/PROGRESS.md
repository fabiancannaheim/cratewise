# Progress

Update at the end of every work session.

## Now (2026-12-31)

**Release 0.2.0-beta.1** (user, 2026-12-31 13:00: a prerelease from `next`, `main` brought up to date, feature freeze at 15:00; what was left out is in `docs/NEXT_RELEASE.md`) (user: "until 16:30 I want cratewise to have a first release published on github"), branch `release/0.2.0`, contains #82. New in it: search in every playlist and marks for songs that may sound wrong (D-155), packing and the next game made fast for 60,000 songs, new README, `docs/GUIDE.md`, `docs/DEVELOPMENT.md` (D-156).

**After the release, in this order:** all attributes measured against independent truth and today's best methods (user, 2026-12-31: "I want all music attributes to be proven as good as they can be"); songs whose grid is off (M42, `docs/PLAN_REKORDBOX.md`); the newer stick format (M41, `docs/PLAN_USB.md` 7b); the rest of the professional appearance (`docs/PLAN_READY.md`). Paused: MERT and MuQ (`~/cratewise-dev/data`, `bash all.sh bench-r mert 200` goes on where it stopped).
For the attributes: MuQ was the best of seven models at predicting groove ratings of 148 songs (R² 0.54, arXiv 2603.27237); MERT-v2 leads MARBLE (weights CC BY-NC); DEAM (1,802 songs, audio 1.3 GB) for mood; S-KEY (code MIT) and GiantSteps for keys.

Pull request #73 is merged into `next`; #74 (attributes page, design fixes) too. #75 is merged too ("Something's off" D-138, Split lab "Two things in here?" D-139). #76 "Collect the vibe" (D-140) too. #77 "Wander" (D-141) too. Open: `feat/map-polish` (the button beside the maps, "Space" side by side D-143, "Teach" learns from a single attribute D-144); PR #78 (merged 2026-12-30). With it G6 is complete: the button is beside the maps too. In #73: record bags (D-132), "Song info" and setup guide (D-133), tempo of slow songs and hidden "Groovy"/"Happy" (D-134), "Your ear" (D-135). Fixed on the way: games were offered that couldn't start, because the yardstick keeps its songs for itself. Next, in this order:

1. **Can the attributes be trusted?** The page for it is built (D-136, `#/trust`). Groove: "Teach" now learns it from the user's answers (D-144); more answers would make it steadier, and the installed app has to measure the compared songs first ("Measure them" on the page).
2. More online sources: looked at and left out (D-137); at most 63 of 810 songs could gain. Look again with the real library.
3. The design critic has seen Bags, Song info, Setup guide and Your ear (eight points, all fixed), and now the attributes page and the Split lab too and "Collect the vibe" (14 points fixed).
4. New in the plan (user, 2026-12-30): **M39** beat grids by hand and **M40** import from Rekordbox (`docs/PLAN_REKORDBOX.md`), proposed after "Over time" and before G13.
5. "Over time" (D-146) is built and merged (pull request 78): with it G6 has all its parts.
6. **M39, beat grids by hand (D-147), is built and merged**: table `track_grids`, `core/grids.py`, `ui/src/lib/grid.ts`, `components/cues/GridEditor.svelte`. Open: the test on the XDJ (USER_TESTS 83), "follow the beats" for live drummers.
7. **M40, import from Rekordbox (D-148), is built and merged**: `core/rekordbox_import.py`, `api/routes/rekordbox.py`, `RekordboxImport.svelte`, migration 0050. Open: comparing it with the user's real XML export (USER_TESTS 84).
8. **G13, all but the release:** rotation of copies and "Restore" (D-149; `core/backup.py`, `api/work.py`, `Backups.svelte`). Merged into `next` with pull request 80 (which contains 79), as is D-150: update test from every database version, two side by side, lock before update, guide `docs/DAILY_USE.md`. The proof of the protection on the installed build runs in the desktop workflow (`scripts/smoke_installed.py`). Left in G13: the release, which needs the user's yes. Installer for the user's tests: `dist/Cratewise_0.1.0_daily_x64-setup.exe` (without the last map fix: a too slow map jumps to its end).
9. **"Refine" (D-151), merged with pull request 81:** one game is suggested, the one that helps most (`games.helps_most`, `/api/games/next`), on top of "Your ear" and after each game. With it all five steps of the A-to-Z way are built. The user's impression is open (USER_TESTS 86).
10. **Waiting for the user:** the next game (86) after packing, 75 to 80, 82. Done on 2026-12-31: the moved grid works on the XDJ (83), the XML export is there (84), the laptop was restarted.
11. **From the user's tests of 2026-12-31** (`feat/mother-genres`): mother genres first (D-152), the way back after a restore (D-153), "Teach" asks about small kinds of songs and takes own examples (D-154), the Rekordbox import checked with the real export (docs/PLAN_REKORDBOX.md, end). The user's impression is open (USER_TESTS 87, 88). MERT and MuQ in the genre benchmark run since the restart.
12. **For later (user, 2026-12-31):** a state of the art README and everything else for a professional appearance (`docs/PLAN_READY.md`, after P1).

## Current phase (docs/QUALITY_PROMPT.md)

**Phase 1 is merged:** the "Deck" design (D-044) on every page. Two
rounds with the design critic; no blockers open. Choices made while the user was away are in
`QUESTIONS.md`. Phase 2 is merged too; its
checkpoint waits for the user (docs/USER_TESTS.md, 5). Phase 3 is in work.
Pull requests into `next` may be merged when only macOS jobs are missing for lack of GitHub
machines (user, 2026-12-26); a real macOS failure is still fixed.

| Phase | Status |
|---|---|
| 0 Questions and safety net | ☑ merged into `next` (2026-12-26) |
| 1 Design | ◐ merged into `next` (2026-12-26); waiting for the user's look |
| 2 Desktop app, 0.2.0 beta | ◐ merged into `next` (2026-12-26, D-045); waiting for Checkpoint 2 |
| 3 Milestones M18, M13, M14, M17, M16, quick win, M19, M20, M21 | ◐ M18 built (D-046), M13 merged (D-047), M14 merged (D-048), M17 built (D-049), M16 merged (D-050), quick win and M19 built (D-051) |
| 4 Hardening, 1.0.0 | ☐ |

**Checkpoint 0 answers** (user, 2026-12-26):

1. Essentia sound models (Q4; M13, M17): **yes**, as an opt-in download with the licence shown.
2. Discogs terms (Q2; M14): **read** (the user pasted them; PLAN_ENRICH.md section 14). API
   answers may not be shown when older than 6 hours, so M14 uses the CC0 monthly data (D-048).
3. AI provider (M16): **Anthropic** first. Recorded answers only, no paid calls without a yes.
4. Test copy: **yes, read-only**. Its path is in Claude's memory, not in the repo.
5. Rekordbox data (M18): **copied by the user**, complete. Work only on that copy (path in
   Claude's memory), never on the live folder.
6. Label / catalogue number (Q10): **Discogs before MusicBrainz**.
7. Upgrades quarantine the old file in the same click (Q-B3): **yes**.
8. GitHub CLI: **installed and logged in**. Older shells need its folder on PATH.
9. Rust and the Microsoft C++ build tools (Phase 2): **may be installed**.
10. docs/USER_TESTS.md: **none now**, the user does them later. Don't wait for them.

**Testing an update of the desktop app:** `ui/desktop-test/update.mjs` says at its top what to
build first; it needs a throwaway key, never the real one (docs/SIGNING.md).

**Working with the safety net:** `cd ui`, then `npm run e2e` (fresh demo library, then browser
and axe tests), `npm run shots -- --pages library,drawer --themes dark --sizes 1440x900`. After
an analyzer change: `uv run scripts/make_demo_library.py --rescan`. Run the UI build first; both
use the built UI. Run `tests/test_tracks_perf.py` on its own. Numbers to beat: docs/BASELINE.md.

## Current milestone

**UI round 2, second look (2026-12-27, D-066).** The user likes the Library ("Let's keep it"). Built on their
notes: columns are dragged, Overview first in the menu and redrawn, Duplicates and Issues in the new
design, loading and error states everywhere. Branch `feat/ui-polish`.
U13: Playlists, one playlist and the USB page (D-067): the user finds it "amazing"; since then a click opens a playlist.
U14 Genres, Folders and U16 (Activity, History, Settings, Welcome), D-068, branch `feat/ui-rest`: built, seen by
the user ("gorgeous"). With that every page has the new design. Open: smoothness at 50,000 songs isn't measured. New in the plan: hot cues (M34, docs/PLAN_CUES.md, D-065).

**UI round 2 (2026-12-27):** the audit is in docs/UI_AUDIT.md, three working prototypes of Review and
Library (gone again, see UI_AUDIT). **The user chose** (D-063): steps U8 to U16 in docs/UI_PLAN.md. U8 (text sizes,
densities, menu) and U9 (Review with undo): seen by the user, "good" (2026-12-27), PR #21. U10 (Library with
the song panel, D-064) is built on `feat/ui-library`; **waiting for the user's look**, then U11, Duplicates.
The other pages only got the new sizes so far, not their redesign.

M18 — USB export for the XDJ-1000MK2 (docs/PLAN_USB.md, D-046): built, with dialog and job.
**The first real stick froze the player (2026-12-27); changed after a comparison with real exports
(D-058)**, the second try froze too; with the fix of D-060 **the stick works on the user's XDJ-1000MK2, without
tags** (told by the user on 2026-12-27). Next on the player: a stick with tags (USER_TESTS 17). M34 may write cues to the stick now.
M13 — sound models (D-047): built; tried on 450 tracks of the test copy. Merged.
M14 — Discogs (D-048): merged. Full pass: 34 minutes, 256 of 427 test tracks found.
M17 — moods, time of day, set role (D-049): merged.
M16 — AI fact search (D-050): merged, tested with recorded answers only.
Quick win — issues `truncated` and `quiet`: built. Of 200 test tracks none is cut off and none is
6 LU below the middle (the quietest: 5.4). 
M19 — Proof: built (D-051).
Order agreed with the user on 2026-12-26: quarantine waits for busy files (done), M22 own playlists
and USB page (built, D-052), M23 "Tidy folders" (merged, D-053),
M24 better genres and "What got filled" (merged, D-054). M20 club check
(merged, D-055). M25 pages for big libraries (merged, D-056). M26 switch the music folder (built 2026-12-27,
D-057, merged), put before M21 by the user. **Review of the whole repo (2026-12-27):** ten faults and
gaps found, all fixed (D-059), tests in `tests/test_robust.py`. After that M21.
Ideas from the review, not decided: FLAC to AIFF for the stick, "What did I play?" from the stick's
history (an export overwrites it today), an inbox for new downloads, self-filling playlists,
filtering genre suggestions by reason, a faster start.
M12 is built and waits for the user's test. The genre map got its polish (D-040,
2026-12-26), waiting for the user's look. Still
open from earlier: M9's check on a real playlist (≥ 90 % agreement).

## Status

| Milestone | Status |
|---|---|
| M0 Project skeleton | ☑ done (CI green on Windows/macOS/Linux) |
| M1 Config, DB, migrations | ☑ done (CI green on Windows/macOS/Linux) |
| M2 Scanner | ☑ done (CI green on Windows/macOS/Linux) |
| M3 Jobs + cheap analyzers | ☑ done (CI green on Windows/macOS/Linux) |
| M4 Audio analyzers | ◐ CI green; waiting for the user's Rekordbox spot-check |
| M5 Explore UI | ◐ CI green; waiting for the user's try-out |
| M6 Cleanup | ◐ CI green (macOS runner capacity aside); waiting for the user resolving/undoing on the test copy |
| M7 Packaging & release | ◐ built; Windows build + self-test pass locally; waiting for the first release run + the user's real-library test |
| M8 Spotify connect + import | ☑ user: real login, import and refresh work |
| M9 Playlist matching | ◐ built; waiting for the user's check on a real playlist |
| M10 Export + missing list | ☑ user: Rekordbox import and refresh work (2026-12-25) |
| U1 Look (tokens, Inter, icons, sidebar, toasts) | ◐ built; waiting for the user's look |
| U2 Player + waveform + cover art | ◐ built; waiting for the user's look |
| U3 Library list + track drawer | ◐ built; waiting for the user's look |
| U4 Overview dashboard | ◐ built; waiting for the user's look |
| U5 Duplicates cards + Issues groups | ☑ user liked it; Beatport link confirmed |
| U6 Playlist set flow + mosaics | ☑ user liked it |
| U7 Palette, shortcuts, undo message, accessibility | ☑ user: Undo in the message works |
| M11 Value layers + review | ☑ user: everything works (2026-12-25) |
| M12 Identify online | ◐ built (2026-12-26); waiting for the user's keys and a test-copy run |
| M15 Own genre tree | ◐ built, CI green; works for the user; new genre map "Universe" (2026-12-26) waiting for the user's look |
| M18 USB export (XDJ-1000MK2) | ☑ user: works on the XDJ (2026-12-27) |
| M13 Sound models, M14 Discogs, M17 Moods | ◐ built; waiting for the user's look (USER_TESTS 6, 7) |
| M16 AI fact search | ◐ built; no real answer seen yet (USER_TESTS 8) |
| Quick win, M19 Proof | ◐ built; waiting for the user's ears (USER_TESTS 9) |
| M22 Own playlists + USB page | ◐ built; waiting for the user's look (USER_TESTS 10) |
| M23 Tidy folders | ◐ built; waiting for the user's try on the test copy (USER_TESTS 11) |
| M24 Better genres, What got filled | ◐ built; waiting for the user's answers on Review (USER_TESTS 12) |
| M20 Club check | ◐ built (D-055), without clicks; USER_TESTS 13 |
| M25 Pages for big libraries | ◐ merged; waiting for the user's look (USER_TESTS 14) |
| M26 Switch the music folder | ◐ built (D-057); USER_TESTS 15 |
| M32 Suggested order | ◐ built (D-061); USER_TESTS 16 |
| M33 Tags on the USB stick | ☑ user: the tags appear and filter on the XDJ (2026-12-27) |
| M34 Hot cues | ◐ built, also on the stick (C4, same bytes as Rekordbox); waits for the test on the XDJ (USER_TESTS 28) |
| Dividers, album page (D-071) | ◐ built 2026-12-27; USER_TESTS 25 |
| M35 Share with friends | ◐ F1 to F6 built (file, pages, shared folder, compare, shopping list; D-076); waits for USER_TESTS 27 and 29 (docs/PLAN_SHARE.md) |
| M36 Build a set | ◐ built (D-077); waits for USER_TESTS 30 |
| M37 Hear the transitions | ◐ built (D-078); waits for USER_TESTS 31 |
| M38 Sets page | ☐ planned (docs/PLAN_SETS.md); needs a stick after a longer DJ session |
| S1 Parts of a song | ◐ on the cue page, in the song panel, the transitions and as Library filters (D-082); waits for USER_TESTS 32 |
| S2–S7 Deeper into the sound wave | ◐ S2, S3, S4, S6 and similar moments (S5) built; bass tone, vocals and stems (S7) open (docs/PLAN_SOUND.md) |
| M21 Upgrade loop | ◐ built (D-094), to be tried by the user |
| M28–M31 Benchmark, keys, matching measured, showing it | ☐ planned (docs/PLAN_READY.md); M27 postponed by the user |

## Reminders: the user still has to test

- **M12 Identify online** (user, 2026-12-26: "I will test the online stuff later"). Ask
  at the start of each session until done: enter both AcoustID keys in Settings → Online
  services, switch the three services on, run "Identify new tracks" on the test copy,
  then report accepted / asked / not found and spot-check. After that: calibrate the
  thresholds and run Q1 (50 tracks, our fingerprints vs. `fpcalc <file>`; needs the
  user's OK for the real lookups).

- **M18 USB spike on the XDJ-1000MK2.** With an empty USB stick (FAT32), in PowerShell
  in the repo folder: `uv run scripts/usb_spike.py --out E:\ "<track1>" "<track2>" "<track3>"`
  (E: = the stick; 3–5 tracks from the test copy, MP3 and WAV, ideally some that
  Rekordbox already analysed). Then on the XDJ: is the stick recognised, does the
  "Cratewise test" playlist show, do the tracks play, are BPM / waveform shown, and does
  quantize / the beat counter land on the right beat? Best also a reference: the same
  tracks exported with Rekordbox to a second stick, and a copy of its `PIONEER` folder
  for comparison.

## Open questions for the user

- Enrich plan (docs/PLAN_ENRICH.md section 14): Q2, Q4, Q10, Q12 need the user; Q1 needs
  a test-copy run with the user's keys.
- Genre plan (docs/PLAN_GENRES.md section 13): Q-G6/Q-G7 settled in M15 (D-037; user to confirm); Q-G4/Q-G5 in M13/M12.

## Known issues

- Run `uv run mypy --platform linux|darwin|win32 src tests scripts` before committing
  platform-specific code; CI only type-checks each OS on its own runner.
- Fixed 2026-12-26: Windows refused to move a file that was being read for a moment.
- Startup takes 3.6 s until the server answers; look at it in Phase 2.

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
- 2026-12-21 — CI green → M3 done. M4 started: core/audio.py (one ffmpeg run per track:
  mono 44.1 kHz + EBU R128 loudness/true peak), analyzers loudness, tempo_key, quality,
  fingerprint (fpcalc fed with the decoded PCM), core/keys.py, core/energy.py
  (library-relative post-pass), pipeline phases (cheap: threads, audio: spawn process
  pool). numpy + scipy added (no librosa/pyloudnorm). Fixture tests pass (BPM exact,
  3/3 keys, fake lossless found, real lossless ok, truncated FLAC found). 291 tests.
  Test-copy run: stopped by Claude Code at 550/2028 tracks because the PC ran low on
  memory (7 workers + a parallel test run). 0 failures so far, files unchanged.
  Fixed: per-worker memory for tempo/key 220 → 70 MB (chunked STFT), decode no longer
  holds the audio twice. Audio workers now default to half the CPU cores.
  Accuracy on the 550 finished tracks vs. tags: BPM 98.7 % (misses were 2:3 errors →
  fixed with 3:2 candidates, tempo_key v2). Key only ~25 % exact vs Beatport tags →
  new tonal chroma (harmonic/percussive + peaks): 39.9 % exact / 56.6 % neighbour on
  700 tracks. D-018 written; ANALYSIS/ARCHITECTURE/README updated.
  Next: user OK → re-run full analysis on the test copy (measure tracks/minute),
  then the user spot-checks ~20 tracks' BPM/key against Rekordbox.
  Known issue: key agreement with Beatport tags is modest; decide after the spot-check.
- 2026-12-21 (cont.) — Full test-copy run: 22 tracks/min at first (laptop CPU slows down
  under full load). Made it ~2× faster (sample peak, excerpt-only resampling, faster key
  chroma) → 41 tracks/min, 2028 tracks in 50 min, 0 failures, files verified unchanged.
  Found and fixed: decoder clipping hid MP3 cutoffs; cutoff rule retuned on 410 real
  files (quality v2). Results: BPM 99.2 %, key 39 % exact / 54 % neighbour vs tags;
  3 fake-lossless WAVs, 10 suspicious, ~150 "320 kbps" MP3s made from 128 kbps sources.
  295 tests. D-018 updated. Waiting for: CI (macOS runner capacity issue, re-run),
  user's Rekordbox spot-check of 20 tracks → then M4 done.
- 2026-12-22 — M4 CI green. User OK'd starting M5 before their spot-check (key detection
  is separate code). M5 built: API (track list with FTS search/filters/sort/paging,
  detail, audio preview with range requests + FLAC conversion for AIFF/ALAC, spectrum,
  show-in-folder, stats, settings, music folders, UI preferences, folder picker, forced
  re-analysis of selected tracks) and the Svelte UI (sidebar, status bar with live job
  progress + player, welcome screen, virtualized Library table with filter bar, Camelot
  wheel, column chooser, saved views, track detail, Overview, Jobs, Settings). 50k-track
  synthetic DB: all filters/sorts < 80 ms, Overview ~260 ms. Browser walkthrough on the
  test-copy database (Edge via Playwright, read-only) found and fixed a thread bug in the
  API's DB connections under parallel requests. 364 tests. D-019.
  Next: user pushes → CI; user tries the UI on the test copy; Rekordbox spot-check (M4).
- 2026-12-22 (cont.) — M5 CI green (user). User OK'd continuing before their try-out.
  M6 built: duplicate finder (exact / fingerprint / metadata, union-find groups, keeper
  scoring with reasons, user decisions kept on recompute), issue finder (9 kinds, each
  with a plain sentence), quarantine engine (plan → confirm → job; logged before each
  move; cross-drive copy + verify; never overwrites; undo per batch or file; crash
  recovery), separate job lane for file actions (never during a scan), cleanup API, and
  the Duplicates (keyboard flow J/K/1–9/Enter/N/Space, A/B play, bulk resolve), Issues
  and History pages, "Quarantine…" in Library and track detail, keeper preferences in
  Settings. Fingerprint threshold tuned read-only on the test-copy database: 0.90
  (real duplicates ≥ 0.92, different songs ≤ 0.84); test copy → 473 groups, 8.3 GB
  reclaimable, 474 issues. Browser walkthrough: test-copy DB look-only (dialog opened and
  cancelled, nothing moved); resolve/undo/restore done for real on generated fixtures in
  a scratch folder. Found and fixed: "missing tags" flagged before tags were read; quick
  jobs not reported as finished to the UI; analysis could overwrite a "quarantined"
  status. 438 tests. D-020.
  Next: user pushes → CI; user tries resolving some groups on the test copy and undoes a
  batch (M6 done criterion); Rekordbox spot-check (M4); M5 try-out.
- 2026-12-22 (cont.) — M6 CI green except macOS (runner capacity). User away until
  later; asked to continue with M7. M7 built: desktop launcher (server thread, small Tk
  window "Open Cratewise / Quit", logs to file, single instance, port fallback,
  `cratewise app`), app icon (also replaces Vite's placeholder favicon), PyInstaller
  one-folder spec + `scripts/build_app.py` (self-test of the built app: server, UI, scan
  and full analysis of a generated tone with 2 worker processes; licenses incl. every
  bundled Python package; "Read me first.txt"; archive), `release.yml` (tag v* → builds on
  3 OSes → GitHub pre-release; manual runs = test builds), README user guide (install,
  first scan, cleanup, quarantine, data folders, backup). Tray icon vs window decided as
  window (D-021; user can still change it). Found and fixed during the build: a module
  missing from the package (caught by the self-test). Windows zip 114 MB; built,
  unzipped to a path with spaces and "ü", self-test passes; window shown and closed
  cleanly. Note for the user: mutagen is GPL, so the packaged app is GPL as a whole.
  448 tests. D-021.
  Next: user pushes → CI; then either "Run workflow" (test build) or push tag v0.1.0 →
  download the Windows zip, run it, first read-only scan + analysis of the real library
  (M7 done criterion). Still open: M4 Rekordbox spot-check, M5 try-out, M6 resolve/undo
  on the test copy.
- 2026-12-24 — Key-notation setting (Camelot / musical like Rekordbox / Open Key).
  Rekordbox spot-check (11 tracks): BPM 11/11, key 4 exact + 4 related; our key picks
  lean towards 5A/10A vs tags → experiment with chroma variants running (not in the app
  yet). Version 2 planned (PLAN_V2.md, D-022): Spotify match, M8–M10.
  M8 built (D-023): `[spotify] client_id`, PKCE login on the loopback redirect, token in
  `spotify-token.json`, stdlib client (paging, 429/5xx retries, 401 refresh, both item
  shapes), migration 0005 (playlists, playlist_items), `spotify_import` job in a new
  "net" lane, CSV import (Exportify), Playlists page + Settings → Spotify, README guide.
  28 new tests against a local fake Spotify; browser flow checked against the fake.
  Perf tests failed only while the CPU was saturated by the key experiment; idle: pass.
  Key experiment (all 2028 test tracks, read-only): 96 chroma variants (signal, segment
  choice, bass cut, Krumhansl/Temperley/Shaath/diatonic) + profiles learned from tags.
  Current v4 = 39.3 % exact vs tags; best fixed variant 42.4 %, learned 44.7 %; none
  removes the 5A/7A/10A pull on 8A-tagged tracks (their average chroma has C and D as
  strong as A). Tags agree with Rekordbox on only 5/16 spot-check tracks, so tags are a
  weak target. Decision: no change to the analyzer now; tune against a Rekordbox XML
  export (Tonality per track) if the user provides one.
  Next: user creates the Spotify app and connects (README → Spotify playlists); then M9
  matching with the version rule ("radio edit ↔ extended counts, remix doesn't").
- 2026-12-24 — CI fix: mypy without the build group (Pillow optional). Key experiment
  finished (see above; no analyzer change). M9 built (D-024): matcher with the user's
  version rule, decisions table (migration 0006), playlist view (cover, coverage bar,
  status tabs, Yes/No, "Use it", pick a file, play own file), coverage on the playlist
  cards. Checked on the scratch DB copy: all 1954 tagged tracks find themselves, no
  made-up remix counted as owned; a 22-track test CSV came out as expected. 523 tests.
  UI review of every page → docs/UI_PLAN.md (U1–U7) with 5 open choices for the user.
  Next: user tries M9 on a real playlist; answers the UI choices; then M10 or U1.
- 2026-12-25 — U1 + U2 built (user's choices: studio at night, key colours, artwork on,
  three-band waveform). Backend: `waveform` analyzer + `track_blobs` (migration 0007),
  on-demand `/api/tracks/{id}/waveform`, cover thumbnails `/api/tracks/{id}/artwork`
  (Pillow now a runtime dependency), D-025/D-026. UI: new design tokens, Inter + Lucide
  bundled, sidebar with icons / counts / job progress / collapse, toasts, PageHeader,
  skeletons, empty state, real player (cover with colour glow, BPM + key chips,
  previous / next in the list, waveform seek with hover time, volume, Space / ← / →),
  track detail with big cover + waveform. Checked in Edge (dark, light, collapsed) on
  the scratch DB copy of the test library; no browser errors. 533 tests.
  Next: the user looks at it (`uv run cratewise serve`, then Jobs → "Analyze new &
  outdated" to compute the waveforms of all tracks); then U3.
- 2026-12-25 — U3 built (D-027): cover column (added once to saved layouts), key chips,
  energy meter, format badges, quality icons, 32 px rows, right-click menu; track drawer
  with blurred-cover hero, waveform, six tiles, other copies, "in playlists" (new
  `playlists` field in the track detail API), folded details; coloured key wheel.
  Checked in Edge (dark, light) on the scratch DB copy; no browser errors. 534 tests.
  Next: the user looks at it; then U4 (Overview dashboard).
- 2026-12-25 — U4 built (D-028): health card with score and next steps, interactive
  charts (tempo zones + drag to filter, key wheel readout, formats/quality segmented
  bars, growth line, years, genres, labels), table view per chart; new
  `/api/stats/insights`. Checked in Edge (dark, light), no browser errors. 536 tests.
  Perf tests are borderline when the machine is busy (also without these changes).
- 2026-12-25 — Planning only: docs/PLAN_ENRICH.md (version 3 Enrich, D-029 proposed,
  milestones M11–M16), roadmap updated. Facts checked in the official docs (linked).
  Scratch experiments (no app code): Python fingerprint compression = fpcalc output 5/5;
  stored fingerprints differ 1–3 % bits from `fpcalc <file>` (ANALYSIS.md corrected);
  Essentia EffNet ONNX runs at ~0.6 s per track (3 × 30 s) on this laptop.
- 2026-12-25 — U5 built (D-030): duplicate comparison cards with mini waveforms and a
  progress ring (`freed_bytes`), issues grouped by problem with explanations, suggested
  fixes (other copy's tags, Beatport link) and bulk actions (shopping list, quarantine,
  ignore with confirmation). Edge check dark/light, no errors. 537 tests.
- 2026-12-25 — U6 built (D-031): set flow chart on playlists (BPM with key colours,
  energy, key clashes between neighbours, table view) and 2×2 cover mosaics for
  playlists without an image. Edge check dark/light, no errors.
- 2026-12-25 — U7 built (D-032): Ctrl+K command palette, `?` shortcut sheet, Undo in
  the quarantine message, optimistic playlist answers, page fade, accessibility pass
  (axe-core: 0 violations on every page, both themes). The user confirmed the Beatport
  link format.
- 2026-12-25 — Planned the own genre tree (docs/PLAN_GENRES.md, D-033 proposed): several
  parents and aliases, no loops, most specific genres per track with source and
  confidence, genre map with an Unmapped list, filters with descendants / only / exclude,
  separate mood / time-of-day / set-role labels (M17), sunburst genre map with drill-down,
  and a first tree of about 65 genres from the test copy's tags. Open questions Q-G1–Q-G7.
- 2026-12-25 — Genre plan accepted (D-033): the tree comes right after M11, the first tree
  stays with **Slow House** added (Berlin / Garbicz slow house, 90–110 BPM, aliases
  Schneckno / Keta Pop), "downtempo" handled per source plus tempo-hint suggestions; one
  match excludes in genre filters.
- 2026-12-25 — M10 built (D-034): M3U8 export for Rekordbox, shopping list (copy, CSV,
  Beatport / Bandcamp search links), refresh of changed Spotify playlists only (Liked
  Songs by count + newest date), added/removed report. Fixed two old accessibility issues
  on the playlist page (tabs, coverage bar). Waiting for the user's Rekordbox test.
- 2026-12-25 — User confirmed: the M3U8 imports into Rekordbox, Spotify refresh works
  (so the M8 login works too), and Undo in the quarantine message puts files back.
  Version 2 (Spotify match) is complete. Next: M11 value layers.
- 2026-12-25 — M11 built (D-035):
  - Tags go to `tag_*` columns; the familiar columns hold the shown value (yours >
    accepted > tag > found).
  - Editing in the drawer and for many tracks (E).
  - Review page with suggestions from tagged copies; Settings: values per source with
    Forget.
  - Own values move to the keeper on resolve and back on undo.
  - Also: key chips readable on selected rows; darker light-theme blue (contrast).
  - 570 tests pass.
  - Next: the user tries M11, then M15 (genre tree).
- 2026-12-25 — User confirmed M11 works. Planned M18 USB export for the XDJ-1000MK2
  (PLAN_USB.md, D-036; proposed right after M15; open questions Q-U1–Q-U5). Started M15.

- 2026-12-25 — M15 built (D-037): migration 0009 (genres, parents, aliases, closure,
  genre map, track genres), seed tree + tag map, mapping, most-specific recompute, tempo
  hints, filters, API; UI: Genres page (map, tree editor, Unmapped, genre pages), drawer
  genres, bulk Genre… (G), Genre filter and columns, Overview chart, Review suggestions,
  palette entries. 598 tests pass; ruff, mypy (3 platforms), svelte-check clean; axe
  clean in both themes. Test copy: all tags map from the seed. Next: user try-out, then
  M18 or M12 (Q-U4).
- 2026-12-26 — User answered the USB questions (PLAN_USB.md section 8, D-036): WAV + MP3,
  dedicated empty sticks, Rekordbox 7 with grids for some files; `exportExt.pdb` not
  needed for the XDJ-1000MK2 (researched; confirm in the spike). Order: M12 first, then
  M18.
- 2026-12-26 — User: M15 works (CI green), genre map to polish later; AcoustID keys go
  in Settings (Q3); library ~2,500 tracks (Q11). M12 built (D-038): migration 0010
  (identifications, ext_cache, rate_limits, request_log), fingerprint compression,
  online client, identify job, keys via `keyring`, review / drawer / settings UI,
  found ISRCs in playlist matching. 617 tests pass; axe clean. Next: the user enters the
  keys and identifies the test copy; calibrate; Q1.
- 2026-12-26 — M18 spike (D-039): own `export.pdb` writer (byte-identical to an empty
  Rekordbox export; rows match a real one), ANLZ `.DAT`/`.EXT` writer (fixed tags match
  Rekordbox's; waveforms from three bands), own beat grid (bass-aligned, round tempo,
  downbeat), export to a stick folder (sources read-only, Rekordbox sticks refused, temp
  names, database last), `scripts/usb_spike.py`. Tried on 3 test-copy tracks into a
  scratch folder: grids 122 / 123 / 124 BPM, confidence 0.76–0.94. Next: the user's XDJ
  test; then Rekordbox 7's own grids (read-only), the export job and UI.
- 2026-12-26 — Genre map polish (user: "much more sophisticated and beautiful", D-040):
  "Universe" view on a canvas with circle packing (`d3-hierarchy`): genres as glassy
  bubbles, every song a star (energy = brightness and size), fly-in zoom, wheel / pinch /
  drag, covers up close, click to play, the way back follows the path taken (genres with
  two parents). Colour families with an umbrella rule (Electronic → its children get the
  colours). Side panel: picked song + genre profile (tempo, key wheel, decades, artists,
  Surprise me). Rings view: curved, fitted labels. New `GET /api/genre-universe`.
  Checked in Edge on a copy of the real DB, both themes: no console errors, axe clean.
- 2026-12-26 — Planned (user request): better files (docs/PLAN_UPGRADE.md, D-041):
  M19 proof (confidence, spectrogram, listen above the cutoff), M20 club check (cut-off
  downloads, bass lost in mono via a stereo analyzer, clicks, dropouts, silences, quiet
  tracks), M21 upgrade loop, M22 version families; quick win: `truncated` / `quiet`
  issue types. Proposed after M18; questions Q-B1–Q-B7.
- 2026-12-26 — Better files plan settled with the user: version families dropped;
  M19–M21 and the quick win come after the whole Enrich plan; answers Q-B1–Q-B7 in
  PLAN_UPGRADE.md section 8.
- 2026-12-26 — M12 fix after the user's test ("Missing keys", keys gone after leaving
  Settings): the keys were never saved (a separate Save click per key was needed; typed
  text was lost when leaving the page). Now: saved when the field is left, on Enter, and
  when the page is left; the store is read back after saving; a "Check key" button (and an
  automatic check after saving) asks AcoustID whether it accepts the key; Identify is
  refused right away when the key is missing; AcoustID's error codes tell "missing" from
  "not accepted" (also AcoustID's "user key required" from 1 January 2027). Browser-checked
  on a separate password-store entry. Next: the user tests M12 again.
- 2026-12-26 — Quality work, Phase 0 (D-043): demo library (100 invented tracks), Playwright
  flows and axe in both themes, screenshot script, `design-critic` and `safety-reviewer`
  agents, CI job for the browser tests on three systems, baseline. Overview numbers read the
  table once instead of eight times (388 → about 250 ms at 50,000 tracks). Found by axe and
  fixed: "owned" labels too pale in the light theme. Q12 answered from AcoustID's own page.
- 2026-12-26 — Phase 2 merged (PR #3): desktop app, installers for three systems, signed updates
  (tested with a throwaway key: 0.1.0 → 0.1.1, a tampered file is refused). Then M18: export job,
  dialog, Rekordbox grids (40 of 40 found on the test copy), own grid much closer to
  Rekordbox's (within 10 ms: 86 %, before about 40 %), covers, safe re-export. The safety review
  found that files the user adds to a stick later could be overwritten or deleted; fixed with
  tests. Also fixed: a broken settings file left jobs "waiting" for ever; Escape did nothing
  in a dialog after its button was gone. 710 tests pass, 69 browser tests.
- 2026-12-26 — M25, asked for by the user: every page for thousands of rows (D-056). Tabs on Review,
  folding groups, search, "Show more"; tested on 8,100 made-up tracks. Playlist matching runs once and
  is kept (3 s → 0.06 s at 80 playlists). M20 merged (PR #15).
- 2026-12-27 — D-081, agreed with the user: tests with slow, mixed-up answers found a friend's page that stayed on "Loading";
  reading the code found seven more places where a late answer could act on the wrong thing (Issues, Tidy folders, playlists,
  genres, duplicates, set). Transitions get ready in the background. With 50,100 made-up songs the Library is ready in 2.7 s
  (before 14 s). Next: S1 or S3 of docs/PLAN_SOUND.md (the user chooses), M38 needs a stick after a DJ session.
- 2026-12-28: S1, first half (D-082): `core/parts.py` finds intro, groove, break, build-up, drop and outro. Shown under the waveform
  in "Set cues" with suggested hot cues, and used by "Hear the transitions".
- 2026-12-28: S1, second half: analyzer `parts`, migration 0022, filter "Intro and breaks", four columns, the strip in the song panel. Finding beats twice as fast.
- 2026-12-28: "Hear the transitions" could hang for up to a minute on a busy computer: the listener waited for the helper that works
  ahead at the lowest priority. It now waits 3 s at most (55 s down to 10 s with every processor busy). Also the cause of the Windows browser test that sometimes ran out of time.
- 2026-12-28: S3, page "Studio" (D-083): an own track against one to five references, heard at the same loudness, with what differs in words, as a curve and in tables. Waits for USER_TESTS 34.
- 2026-12-28: S2, arrangement map in "Studio" (D-084): own track and references bar by bar, a click on a part plays it, copy as text.
- 2026-12-28: S6, "Save loop as WAV" in "Set cues" (D-085). Waits for USER_TESTS 35.
- 2026-12-28: fixed: a shared file that another program had open for a moment (kDrive, a virus scanner) made Cratewise say that the
  folder can't be reached, and it tried again only ten minutes later. It waits up to 3 seconds now.
- 2026-12-28: S4, "Its versions" in the Studio (D-086), migration 0023. Waits for USER_TESTS 36. Next: S5 (find by sound).
- 2026-12-28: the program starts faster: 2.6 s instead of 3.6 to 4.1 s until it answers (run from source on the user's PC; the installed app not measured).
  scipy was loaded at the start only for the USB export; `tests/test_start.py` keeps slow libraries out. First look at Playlists with 50,000 songs: 3.8 s
  instead of 5.2 s.
- 2026-12-28: fixed: of several equally good files for a playlist song, another one could be chosen after a restart. Now always the same.
- 2026-12-28: code review of everything since D-059 (hot cues, sharing, sets, song parts, Studio): 13 faults reported, all confirmed and fixed. Two
  more found on the way: long songs on the stick (D-088) and changes of the same length (D-087). Each has a test that fails with the old code.
  Faster at 50,000 songs: a song's details 0.52 to 0.04 s, a playlist 0.22 to 0.03 s, building a set 2.7 to about 2 s.
  Still slow there: the overview's figures (1.4 s and 0.9 s). Waiting for the user: a long song on the XDJ (test 38).
- 2026-12-28: on the stick, songs also have the wider genres as tags (D-089). Not yet tried on the player (test 39).
- 2026-12-28: the user confirmed on the XDJ: genres as tags, a 15-minute song, hot cues (tests 28, 38, 39). From the same feedback (D-090): drops end,
  a song opens beside its playlist with its cues one click away, clearer words in the Studio. Waits for USER_TESTS 40 and 41.
- 2026-12-28: new key wheel (D-091), wherever keys are shown: Overview, Library charts and filter, Genres.
- 2026-12-28: a friend's songs under "Not sure" can be settled by ear; the Overview's lower part is about six times faster (D-092).
- 2026-12-28: fixed: a search typed just before leaving a page was written to the next page's address, or brought the old page back.
- 2026-12-28: the Overview comes alive (D-093): the library as a landscape, linked charts, charts that build themselves up. The user likes the new key
  wheel and finds the Overview faster. Still to be tested by the user: see "Still open" in USER_TESTS.md.
- 2026-12-28: M21 built (D-094): Clean up → Upgrades, better copies on the shopping list. Friends: songs no longer move away while they are being
  answered when a comparison ends (found by a browser test that failed now and then).
  Known, small: if Cratewise closes while cues are being moved after a swap, they stay with the old file until undo. If a song is replaced
  twice (X by A, A by K) and both are undone, a playlist names A, not X.
- 2026-12-28: "Similar moments" on the cue page (S5, D-095). Of S5, the bass and kick tone and the vocals (five songs marked by the user, USER_TESTS 37) are open.
- 2026-12-28: the library in 3D (D-096): one picture on the Overview and in Explore, any axes, pieces to cut out; 19 new attributes per song as axes,
  filters ("Any character") and in the song panel. Waits for USER_TESTS 46. Possible later: sort and show columns by attribute.
- 2026-12-28: tone and length of the kick (S5, D-097), read together with the parts. Of S5 only the vocals are open (USER_TESTS 37). The 3D picture falls back
  to a flat map on computers that are too slow for it.
- 2026-12-29: 29 measured attributes of groove, bass, tones and course (D-098). Merged (PR #51).
- 2026-12-29: samples by sound (D-099, merged in PR #52): folders read only, kinds by name and sound, a map to hear with the pointer, more like this, equal sounds, a kick like in
  a song, dragging into Ableton (D-100). What fits a song and measured notes (D-101), and the structure of a song as a new Ableton Live set (D-102), are merged (PR #53); not yet opened in a running Live. Ten more attributes (D-103) are on `feat/attributes-2`. One song as a landscape (D-104) and a set as a flight (D-105) are on `feat/song-landscape`; the anatomy of the library (D-106) is on `feat/anatomy`. All promised pictures are built.
- 2026-12-29: two threads that loaded SciPy at the same moment broke it until the next restart (songs without tempo, waveforms missing). Fixed (D-107).
- 2026-12-29: landscape, flight and anatomy (D-103 to D-106) merged (PR #54).
- 2026-12-29: "Your ear" (D-108): comparing two songs for peak time, how good the guess is, and a scale learned from the answers. Waits for the user's 100 answers (USER_TESTS 58).
  Then: what happens to the guessed set role, and which question comes next.
- 2026-12-29: sharing the landscape (D-109, branch `feat/share-picture`): one page for any browser and images, from the Overview. Waits for USER_TESTS 59 and QUESTIONS 26 (a link instead of a file).
- 2026-12-29: the comparison page merged (PR #55). Attributes as columns and to sort by (D-110, branch `feat/sort-attributes`). USER_TESTS 60.
- 2026-12-29: "Your ear" for every guessed attribute and for questions of the user's own (D-111, branch `feat/ear-any`). USER_TESTS 61.
- 2026-12-29: "Your ear" for any attribute merged (PR #57). First real result: "Aggressive", 180 answers, learned 73 %, guess 69 %, not clearly better. **Next: `docs/PLAN_GENRE_MAGIC.md`** (steps G0 to G13), waiting for the user's answers to its section 2; G0 comes first.
- 2026-12-29: the user said yes to all six decisions of `PLAN_GENRE_MAGIC.md`. Learning by ear from the sound first (D-112); protection of files and separate development data (D-113). Next in G0: lasting answers, export and import. The working copy is in `cratewise-dev` in the user's home folder, no longer in Temp (Windows clears that).
- 2026-12-29: lasting answers with export and import (D-114, migration 0035). G0 is complete; next G1, the yardstick page.
- 2026-12-29: G1, the yardstick page (D-115, migration 0036). Waiting for the user to label (USER_TESTS 63). Meanwhile: G2, measuring code and the open sound models.
- 2026-12-29: G2, first look: CLAP2-S gets 83 % of the user's 158 "Aggressive" answers, today's model 77 %. Others are listening (`scripts/bench/`). G3 begun: every change to the genres can be undone (D-116, migration 0037). How well a song fits, and notes between genres (D-117, 0038). The question when the file and Discogs name different branches (D-118). Core of "did your view change?" (D-119, 0039), its page still to come. Next: the hidden reference layer. The yardstick is labelled (2026-12-29; file taken into a working copy). First numbers, today's sound model: 47 % of 190 songs when shops teach; on the 158 songs of the 7 frequent genres 51 % with shops as teacher, 69 % with the user's own answers (tested on unseen ones). The user repeats the same main genre in 14 of 20. CLAP2-S on 157 of these songs: 64 % with own answers as teacher, against 69 % for today's model (not clearly different); both together 69 %, with tempo 70 %. With shops as teacher 48 % against 42 % (189 songs). For "Aggressive" it is better (82 % against 76 %). So far own answers help much more than a new model. Interim: only 529 songs heard; it goes on listening to the whole library, then score again and write docs/BENCHMARK_GENRES.md.
G4: core and page of the first two games built in two looks (D-120, branch `feat/genre-games`); to be shown to the user.
- 2026-12-29, later: PR #61 (first two games) also has: the genre filter is several times faster to count, the yardstick takes a third of a small library at most, and in Review an answer right after Undo is no longer overtaken by it (found by a browser test on GitHub). Branch `feat/view-changes`: the page for "Did your view change?" (D-119). Next in G3: hidden reference layer (Discogs CC0), meaning by scene.
- 2026-12-29, late: PR #61 is merged into `next`. PR #62 (`feat/view-changes`) also fixes Back on the cue page: a song still loading there took over the playlist it led back to. Next: hidden reference layer (branch `feat/reference-layer`, nothing in it yet).
- 2026-12-30: PR #62 merged. Branch `feat/reference-layer` (D-121): Wikidata's genres as a file, suggestions for unknown names, a sentence on the genre page. Open in G3: which styles go together on Discogs, meaning by scene.
- 2026-12-30: PR #63 merged (D-121). Meaning by scene measured and not built (D-122). QUESTIONS 27: genres from Discogs on their own or only as suggestions; nothing changed until the user decides. Next: finish G2 (sound model, plus word, tempo and artist as hints), G7.
- 2026-12-30: suggestions learn from the user's answers (D-123), branch `feat/genre-scenes`. The larger sound models listen to the yardstick songs; then `docs/BENCHMARK_GENRES.md`.
- 2026-12-30: PR #64 merged (D-122, D-123). Branch `feat/assistants` (G7, D-124): the door for AI assistants, with playlist drafts on Review. To check in the installer: `Cratewise-server.exe --assistant` talks although it has no console.
- 2026-12-30: PR #65 (G7): the build itself proves that the packaged app talks to an assistant (all three systems). Found on the way and fixed: a late answer undid changed columns and could replace saved views. Branch `feat/friend-ranking` (G8, D-125): a friend's songs that suit my library first. Next: G2 report when MAEST is through, then G9 (read Spotify's rules again first) or G10.
- 2026-12-30: G2 report written (docs/BENCHMARK_GENRES.md, D-126): today's model stays. Open: MERT and MuQ (`listen.py`), stopped for lack of memory. G10 waits for the user's yes to one pass through Discogs' monthly file (PLAN_GENRE_MAGIC, section 6).
- 2026-12-30: PR #65 and #66 merged. Spotify's rules read again before G9: QUESTIONS 28 (what happens to imported playlists on disconnect), waits for the user. G9 stays with the data file.
- 2026-12-30: the user chose *Field* for both games and wants places between two genres: built (D-127, migration 0043), branch `feat/genre-field`. Next for the games: G6 in the Field look; the map could show songs between genres.
- 2026-12-30: the user said yes to **two layers of genres** (D-128): built with the map switch (My ears, The world, Compare) and public addresses, migrations 0044 and 0045, branch `feat/two-layers`. Next: map prototypes for songs with several genres (PLAN_GENRE_MAGIC 7), then the health check per genre; Spotify appendix, then Disconnect; G10 with the Discogs file.
- 2026-12-30: #67 merged. #68 (two layers) and #69 (Disconnect, D-129; result of the G10 test in PLAN_GENRE_MAGIC 6) are open. **Three map prototypes** (D-130), branch `feat/genre-looks`: the user chooses (USER_TESTS 69). The **health check** per genre is built as a game (D-131, migration 0046), branch `feat/genre-check`. Next: G10 "New from your artists and labels".
- 2026-12-30, user's answers: **the 11 GB Discogs file may be downloaded once** (G10, next). **Spotify: Disconnect also deletes imported playlists**, "at least if that is what spotify requires": read the data protection appendix first, then build with the offer to keep them as own ones. **Yes to building** (PLAN_GENRE_MAGIC section 7): two layers per song, public (file tags, Discogs: kept and marked as borrowed) and own; a public address for every own genre; a switch My ears / The world / Compare; later a health check per genre.
