# Milestones — version 1

Work through these in order. Each milestone ends with: tests green on the user's
Windows machine, `docs/PROGRESS.md` updated, a short demo/summary for the user, and the
user's OK to continue.

---

## M0 — Project skeleton

**Goal:** a repo that installs, lints, tests and runs on Windows, macOS, Linux.

Tasks:
- Initialize with `uv init --package cratewise` (src layout), pin Python 3.12 in
  `.python-version`, commit `uv.lock`. Add deps with `uv add` only (see CLAUDE.md).
- `pyproject.toml` (package `cratewise` under `src/`), ruff + mypy config,
  pytest config. Entry point `cratewise = "cratewise.cli:app"`.
- `cratewise serve` starts FastAPI on 127.0.0.1:8765 with `GET /api/health`.
- `ui/` scaffold (Svelte 5 + Vite + TS) with one page calling `/api/health`; Vite proxy.
- `scripts/fetch_binaries.py`: downloads ffmpeg and fpcalc for the current OS/arch into
  `src/cratewise/bin/` (git-ignored), verifies checksums. Document sources in DECISIONS.md.
- `scripts/make_fixtures.py` (see ANALYSIS.md → Testing). Generated files git-ignored.
- `.github/workflows/ci.yml`: matrix windows/macos/ubuntu → uv sync, fetch binaries,
  make fixtures, ruff, mypy, pytest; plus a UI build job.
- README "Development quick start" with **PowerShell** commands.
- LICENSE (ask the user: MIT suggested).

Done when: `uv run pytest` passes locally on Windows; CI green on all three; `uv run
cratewise serve` shows the placeholder UI.

---

## M1 — Config, database, migrations

Tasks:
- `config.py` with platformdirs locations, TOML load/save, defaults from ARCHITECTURE.md.
- `paths.py`: `path_key()`, long-path helper (incl. UNC/NAS paths), `is_cloud_placeholder()`
  (Windows), tests with Unicode, long and UNC paths.
- DB connection + pragmas, migration runner with backup, `0001_initial.sql` with all v1
  tables from DATA_MODEL.md, FTS5 table + triggers.
- CLI: `cratewise roots add <path>`, `cratewise roots list`, `cratewise roots remove`,
  `cratewise status` (counts).

Done when: tests cover migrations from empty DB, re-running migrations is a no-op,
roots can be added/listed, path keys behave correctly per OS.

---

## M2 — Scanner

Tasks:
- Walk roots with `os.scandir` (fast), respect `exclude_globs`, audio extensions list.
- Change detection per file: new / unchanged (size + mtime) / changed / missing.
- Moved/renamed detection: a "new" file whose (size, quick hash) matches a "missing" one
  → update the existing row's path instead of creating a new track (keeps analysis).
- Cloud-only placeholders → status `cloud_only`, not read.
- Batch DB writes; scan of 50k unchanged files should take well under a minute on SSD.
- CLI `cratewise scan` with a progress bar (rich).

Done when: tests cover new/changed/missing/moved/renamed/Unicode/long-path/excluded
files; rescan of fixtures is idempotent.

---

## M3 — Job system + cheap analyzers

Tasks:
- `jobs.py`: JobRunner, persisted job state, cooperative pause/cancel, interrupted-job
  recovery, error recording, SSE progress stream endpoint.
- Plugin registry + Analyzer base, pipeline deciding what to run (never ran / old
  version / file changed).
- Analyzers: `fileinfo`, `tags` (incl. mix parsing + filename fallback), `hashing`.
- API: `POST /api/jobs` (scan, analyze), `GET /api/jobs`, `GET /api/jobs/{id}`,
  `POST /api/jobs/{id}/pause|resume|cancel`, `GET /api/jobs/stream`.
- CLI `cratewise analyze --cheap-only`.

Done when: a scan + cheap analysis of the fixtures fills the DB correctly; a corrupt file
produces an `unreadable` status and a job error but the job completes; bumping an
analyzer version makes exactly those analyses re-run.

**Checkpoint with the user:** ask for the path of a test copy of a few hundred real
tracks (incl. known duplicates and old MP3s). Run scan + cheap analysis on it and show
results (counts, examples, any errors).

---

## M4 — Audio analyzers

Tasks:
- `core/audio.py` shared decoding with timeout and excerpting.
- Process pool execution for audio analyzers (spawn-safe on Windows).
- Analyzers: `loudness`, `tempo_key` (BPM, key, Camelot, confidence, energy),
  `quality` (cutoff + verdict), `fingerprint` (fpcalc).
- Energy normalization against the library distribution (post-pass).
- Measure throughput on the user's test folder; report tracks/minute.

Done when: fixture tests pass (BPM ±0.5, keys, fake lossless detected, real lossless not
flagged); test folder analyzed without crashes; the user spot-checks ~20 tracks' BPM and
key against Rekordbox and is satisfied (record results and tuned thresholds in
DECISIONS.md).

---

## M5 — Explore UI

Tasks:
- API: `GET /api/tracks` (filters, sort, paging, FTS search), `GET /api/tracks/{id}`,
  `GET /api/tracks/{id}/audio` (range requests, on-the-fly transcode where needed),
  `GET /api/stats` for the overview, settings endpoints, folder browser endpoint,
  "open containing folder" endpoint (Explorer `/select,`, macOS `open -R`, Linux
  `xdg-open` on the folder).
- UI: layout, sidebar, status bar with live job progress, First run, Library table with
  filters and column chooser, Track detail, Overview dashboard, Jobs page, Settings page.
- Performance test with a synthetic DB of 50k tracks: filter/sort < 300 ms.

Done when: the user can scan their test folder entirely from the UI, browse, filter,
search, play previews and see all analysis data.

---

## M6 — Cleanup

Tasks:
- `match_key` normalization, duplicate finder (exact, same_audio via fingerprint index,
  same_metadata), union-find grouping, keeper scoring with reasons, preservation of user
  decisions on recompute.
- Issue finder with all v1 rules.
- Action engine: plan/apply/undo, crash recovery of `planned` rows, quarantine and
  restore with same-volume and cross-volume moves, locked-file handling.
- API + UI: Duplicates (incl. keyboard flow, A/B play, bulk resolve), Issues, History
  with undo.

Done when: tests cover grouping (incl. "Original Mix vs Radio Edit are not duplicates"),
keeper choice, apply/undo, crash recovery (simulate a crash between planned and applied),
locked file on Windows, cross-volume move. On the user's **test copy**, the user resolves
some groups and undoes a batch successfully.

---

## M7 — Packaging & first release

Tasks:
- PyInstaller spec: one-folder build including UI dist and bundled binaries;
  `multiprocessing.freeze_support()`; app opens the browser on start; Windows build has
  an icon and no console window (logs go to file), plus a tray icon or a minimal window
  with "Open Cratewise" / "Quit" (decide with the user; record in DECISIONS.md).
- `release.yml`: on git tag `v*`, build on all three OSes, attach zips to a GitHub
  Release.
- macOS: unsigned build is fine for now; document the "right-click → Open" step.
- Windows: document SmartScreen "More info → Run anyway" for unsigned builds.
- User guide section in README: install, first scan, cleanup workflow, where the
  quarantine is, how to back up the DB.

Done when: the user downloads the Windows build from GitHub Releases, runs it without
Python installed, and does a first **read-only** scan + analysis of their real library.
Cleanup on the real library only after they've reviewed the results.

---

## M8 — Spotify connection + playlist import (version 2, docs/PLAN_V2.md)

Tasks:
- `[spotify] client_id` in config; Settings: Client ID field with the exact redirect URI
  to register, **Connect / Disconnect**, connected account name.
- OAuth PKCE login (`/api/spotify/login`, `/api/spotify/callback`), token refresh,
  token file in the data folder; clear errors (no Premium, user not added to the app,
  wrong redirect URI, port changed).
- Spotify client on the standard library: paging, 429 Retry-After, both the old and the
  2026 playlist-item shapes.
- Migration: `playlists`, `playlist_items`.
- Jobs (own "net" lane): `spotify_import` (one or more playlists, Liked Songs).
- CSV import (Exportify columns; generic artist/title CSV).
- Playlists page: connect state, Spotify playlists with Import, imported playlists with
  their tracks.
- Tests with a fake Spotify server (no real network in tests).

Done when: the user connects their account and imports a playlist and Liked Songs; a
CSV import works too.

## M9 — Matching + Playlists page

Tasks:
- Matcher per PLAN_V2.md (ISRC, artist/title/mix, edit families vs remixes, length),
  computed when a playlist is opened (always current after scans, clean-ups and
  imports; D-024); the user's decisions are stored.
- Playlist view: owned / other edit / uncertain / missing tabs, confirm / reject,
  play own file, "other versions you own" hint.
- Tests with tricky real-world names (feat., several artists, "Title - Radio Edit",
  accents, remix vs edit).

Done when: on a real playlist the user agrees with ≥ 90 % of the automatic decisions
and can fix the rest with one click each.

## M10 — Export + refresh

Status: **done** 2026-12-25 (D-034): the user imported the M3U8 into Rekordbox and refreshed playlists.

Tasks:
- M3U8 export of the owned tracks (in playlist order) that Rekordbox imports; file name
  from the playlist name; tested with Rekordbox by the user.
- Missing list: copy as text, CSV, Beatport / Bandcamp search links.
- Refresh a playlist (Spotify snapshot id: only changed playlists are fetched again).

Done when: the user rebuilds a Spotify playlist in Rekordbox from own files and has the
shopping list for the rest.

---

## After version 1

Plan version 2 (Enrich) together with the user: collect their genre list and
mood/time-of-day definitions, then design `labels`, rules, ONNX models and the
correction loop. Write `docs/PLAN_V2.md` before coding.

## M19–M21 — Better files (accepted, docs/PLAN_UPGRADE.md, D-041)

Asked for by the user on 2026-12-26. M19 proof you can see and hear, M20 club check,
M21 upgrade loop; plus a quick win (`truncated` and `quiet` issue types from data that
already exists). Scheduled after the whole Enrich plan and M18 (Q-B1). Acceptance
criteria are written here when each milestone starts.

## M21 — Upgrade loop (docs/PLAN_UPGRADE.md section 5, D-094)

- [x] A better copy that came in is found by itself, also if nothing was marked; never looser than the
      duplicate rules: the same recording is checked against the kept file itself, version names must agree.
- [x] A fake or cut-off purchase never replaces anything; whatever speaks against a swap is said and not ticked.
- [x] Swapping moves playlists, cues, own values, genres and labels; one undo takes all of it back (tested).
- [x] Poor files go on the shopping list from Issues; it says when a better copy is there.
- [x] What was replaced so far, and what was wrong with it; undone swaps don't count.
- [ ] The user has swapped a few re-downloads from Beatport (USER_TESTS 44).

## M22 — Own playlists and the USB page (D-052; asked for by the user on 2026-12-26)

- [x] Create, rename, delete, add (also everything a filter shows), reorder, take out with Undo.
- [x] An own copy of an imported playlist, with the songs owned. Imported ones can't be edited.
- [x] A duplicate cleanup switches entries to the kept copy, undo switches them back, also when the
      duplicate group itself is gone. A file that's gone stays listed, and never another edit plays
      in its place.
- [x] USB export has its own page. What the stick holds starts ticked.
- [ ] The user has made one and exported it.

Later: playlists that fill themselves from a filter, folders of playlists.

## M23 — Tidy folders (D-053; asked for by the user on 2026-12-26)

- [x] Every move is shown before anything happens; nothing is overwritten; other files stay.
- [x] Undo, crash recovery and other drives, tested on generated files.
- [ ] The user has tried it on the test copy, then on the library.

## M20 — Club check (D-055)

- [x] Dropouts, long silences and bass lost in mono, as issue types with a time to listen at.
- [x] "Check for the club" on a playlist; the USB page checks before an export.
- [x] Finished tracks are read again only when the user asks.
- [ ] Checked on real tracks with real faults (USER_TESTS 13).

## M24 — Better genres and "What got filled" (D-054; asked for by the user on 2026-12-26)

- [x] Genre questions from copies, album, artist, label and sound of the user's own tracks.
- [x] Overview shows per detail: before, now, added by whom, still missing.
- [ ] The user has answered a page of them: at least two of three right?

## M25 — Pages for big libraries (D-056; asked for by the user on 2026-12-26)

- [x] Review: a tab per kind; genre questions with a list of genres beside them, answered in bulk.
- [x] Playlists: folding groups, search, order, tiles or a compact list.
- [x] Every other page with long lists: fold, search or "Show more"; headers stay in view.
- [x] Browser tests on a made-up library of 8,000 tracks.
- [ ] The user has looked at it with the real library.

## M26 — Switch the music folder (D-057; asked for by the user on 2026-12-27)

- [x] Settings → Music folders → "Switch…": one or more folders take the place of an old one.
- [x] The same files keep answers, edits and analysis, also when renamed or in another subfolder.
- [x] All or nothing: a stopped or failed switch leaves the database as it was (tested).
- [x] Music files are only read (tested: contents and dates unchanged). Switching back works.
- [ ] The user has switched from the test copy to the real library.

## M32 — A suggested order for playlists (D-061; asked for by the user on 2026-12-27)

- [x] Own playlists: "Suggest an order…" with four shapes; first and last track can stay.
- [x] Before and after in numbers, the set flow and the list; nothing saved without a click; undo.
- [ ] The user tried it on a playlist they know and would play it like that (USER_TESTS 16).

## M33 — Tags on the USB stick (D-062; asked for by the user on 2026-12-27)

- [x] Genre, mood, time of day and set role as "My Tag"; a switch on the USB page, off by default.
- [x] Checked before writing; same bytes as real files where we have them.
- [x] The XDJ-1000MK2 loads the stick and filters by tag (USER_TESTS 17, 2026-12-27).

## M34 — Hot cues, memory points and loops (planned, docs/PLAN_CUES.md, D-065; asked for by the user on 2026-12-27)

- [ ] Set, move, name, colour and remove them on a large waveform, by mouse alone and by keyboard alone; undo.
- [ ] Snapped to the beat within 1 ms of our grid; exact to the millisecond without snapping.
- [ ] They survive a rescan, a new analysis, a moved file, a restored backup, and resolving duplicates.
- [ ] The cue lists on the stick are the same bytes Rekordbox writes for the same cues.
- [ ] XDJ-1000MK2: A to H jump to the right beat with colour and name, loops run. Only after USER_TESTS 2 passed.

## M35 — Share my library with friends (accepted, docs/PLAN_SHARE.md, D-070; asked for by the user on 2026-12-27)

- [ ] Two separate installs exchange libraries both ways, by file and by shared folder.
- [ ] A test proves that no private field is ever exported, also for columns added later.
- [ ] Off by default; a preview shows exactly what is shared; stopping removes the file from the folder.
- [ ] A broken, half-synced or newer file changes nothing and is explained; the last good version stays.
- [ ] Friends' songs are read-only and in no number, duplicate search, genre or export of my own library.
- [ ] A friend's library with 50,000 songs is as smooth as my own.

## M36 — Pick and order a set (planned, docs/PLAN_SETS.md, D-073; asked for by the user on 2026-12-27)

- [ ] A length, a tempo range and a course in; a list of songs out, with pins, bans and swapping.
- [ ] Says what it left out and why. The source playlist is unchanged.

## M37 — Hear the transitions (planned, docs/PLAN_SETS.md, D-073)

- [ ] The end of one song into the start of the next, from the cues or the grid.

## M38 — The Sets page and what was really played (planned, docs/PLAN_SETS.md, D-073)

- [ ] Sets with date, place, notes and recording, apart from the songs.
- [ ] The player's history on the stick becomes a set (needs a check with the user's XDJ).

## M39 — Correct beat grids by hand (built 2026-12-30, D-147; the player test is open; docs/PLAN_REKORDBOX.md section 3, D-145; asked for by the user on 2026-12-30)

Acceptance: section 3 of the plan.

## M40 — Import from Rekordbox (built 2026-12-30, D-148; the comparison with a real export is open; docs/PLAN_REKORDBOX.md section 4, D-145; asked for by the user on 2026-12-30)

Acceptance: section 4 of the plan.

## M13 — Sound models (docs/PLAN_ENRICH.md section 8, D-047)

- Nothing is downloaded before the user accepted the licence. Every file must match its checksum;
  a wrong, broken or cancelled download leaves nothing behind.
- Without the models, everything else works as before, and no page shows an empty promise except
  one invitation on the song map.
- Our spectrogram agrees with Essentia's reference values (allowed 0.02).
- At most 2x the time planned in section 8 (0.6 s per track without decoding).
- "Sounds like this" in the deck and as a filter in the Library, never another copy of the song.
- The song map can be arranged by sound; the area filter and playing work there too.
- Styles only suggest genres. The user's tags and answers always win.
- A report on arousal compared with our energy.

## M14 — Discogs (docs/PLAN_ENRICH.md sections 11 and 14, D-048)

- Starts only when the user presses the button. No account, no key; nothing about the library is
  sent.
- Artist, title and version must agree: a remix is never taken for the original.
- Fills missing label, catalogue number, year and album. A tag, the user's own value and the
  user's yes or no always win, also when it runs again.
- Styles give a genre to tracks without one, or a finer one below a broad file tag. A genre the
  user chose is never changed.
- A broken download goes on where it stopped; damaged or cut-off data changes nothing.
- The data is never stored on the disk. The whole pass takes under an hour on a normal line.
- "Remove what was found" takes everything back.

## M17 — Mood, time of day and set role (docs/PLAN_GENRES.md section 8, D-049)

- Three lists the user can add to, rename, sort and delete from. Deleting says what is lost.
- With the sound models, every track that stands out gets up to two moods, one time of day and one
  set role as a guess, compared with the rest of the library. Guesses look like guesses.
- One click confirms or corrects, on all copies of a song. The user's word is never recomputed.
- Each label is a filter, in the filter row and as a chart in Explore: any within a list, all
  across lists.
- Labels and genres the user set survive a duplicate cleanup, and undo takes the copies back.
- 30,000 tracks are guessed in under 30 seconds; the charts stay under half a second at 50,000.

### M19 — Proof (built 2026-12-26, D-051)

Acceptance:
- [x] Every track with a verdict shows how sure it is: clear, likely, or unsure. Tried on 12
      real lossless tracks: all 12 copies made from a 128 kbps MP3 were called fake (11 clear,
      1 unsure), and none of the 12 originals was.
- [x] A picture of the whole track with the cutoff line, and "Only above …": 20 seconds as WAV with
      everything below filtered out, made louder, never above a safe peak. Test: the highs of a
      real file are more than 20 times louder than those of a fake.
- [x] A/B with the full sound, and between the copies of a duplicate (same seconds, same filter).
- [x] Duplicates' keys do nothing while the comparison is open (browser test).
- [x] The music file is only read; the results are cached in the app's own folder.
- [ ] The user has listened and trusts it.

## M16 — AI fact search (docs/PLAN_ENRICH.md section 10, D-050)

- Off by default. Runs only for tracks the user picked, after showing the price.
- Asks for label, catalogue number and year, only where missing or disputed; never BPM, key,
  energy, mood or genre, even if the answer contains them.
- Every answer is a suggestion with page and quote. Cratewise checks the page itself and says so.
- "Not found" is kept, so nothing is paid for twice. Copies of a song are asked once.
- A monthly limit (default $2) stops a run, counted from the provider's own numbers.
- Never sent: audio, file names, folders, anything about the user. The key is in no log.
- A page can't make Cratewise contact the home network, freeze it or hold up the job.
- Tested with a fake server only; no paid call without the user's yes.

## M11–M16 — Enrich (version 3, proposed)

Planned in docs/PLAN_ENRICH.md (D-029): M11 value layers + review queue, M12 identify
(AcoustID, MusicBrainz, Cover Art Archive), M13 sound models, M14 Discogs, M15 own genre
tree (docs/PLAN_GENRES.md, D-033; comes right after M11), M16 LLM gap filler,
M17 mood / time-of-day / set-role labels, M18 USB export for the XDJ-1000MK2
(docs/PLAN_USB.md, D-036; after M12, user 2026-12-26). Full acceptance criteria are written
here when each milestone starts, after the user has answered the open questions.

### M12 — Identify online (built 2026-12-26, D-038)

Acceptance (PLAN_ENRICH.md section 13):
- [x] Fingerprint compression from the stored values, identical to fpcalc (test).
- [x] AcoustID + MusicBrainz + Cover Art Archive clients with shared speed limits,
      cache, retries and resume (cancel → the next run continues), tested with a fake
      server (`tests/fake_online.py`).
- [x] Section 6 rules: accept / ask / reject; another version is never accepted; copies
      share one lookup; the user's yes / no is final.
- [x] R1 (nothing online when off), R6, R7, R8 (no keys in the log), R12 (request log)
      tested. Keys in the system password store (`keyring`).
- [x] Settings → Online services, Review → "Is this the right recording?", drawer →
      "Found online", library → Identify online; axe clean in both themes.
- [ ] The user enters the keys and identifies the test copy; report how many tracks are
      accepted, asked and rejected; spot checks by the user; calibrate the thresholds.
- [ ] Q1: our fingerprints vs. `fpcalc <file>` on 50 tracks (same AcoustID answers?).

### M18 — USB export for Pioneer players (built 2026-12-26, D-046; experimental)

Acceptance (PLAN_USB.md):
- [x] Playlist page, Playlists page and Ctrl+K → "Export to USB…": several playlists at once,
      sticks appear when plugged in, preview (tracks, size, what is removed, what the player
      can't play), job with progress and Stop, report.
- [x] Grids: Rekordbox's own where it has one (40 of 40 tracks of the test copy, no wrong
      one accepted), else Cratewise's own. MP3 timing corrected.
- [ ] Own grid within ±10 ms and on the same "1" for ≥ 95 % of tracks. **Not reached**:
      86 % within 10 ms, 88 % the same "1", 78 % both (196 tracks). It only matters for
      files Rekordbox never analysed.
- [x] FLAC / ALAC: a playable copy from the duplicate search is used, else left out and named.
- [x] Re-export copies only what's new and removes what's gone; stopping at any point keeps
      the earlier export; the user's own files on the stick are never touched; a stick
      Rekordbox wrote to, exFAT / NTFS sticks and drives with the library are refused.
- [x] Reviewed by `safety-reviewer`; every confirmed problem has a test.
- [ ] The user: works on the XDJ-1000MK2 (docs/USER_TESTS.md, 2). **First try 2026-12-27: the player
      froze.** The second try froze too. Cause found and fixed (D-060); waiting for the third try.

### M15 — Own genre tree (built 2026-12-25, D-037)

Acceptance (PLAN_GENRES.md section 11):
- [x] Tree with several parents and no loops (property test; the refusal names the path).
- [x] Most specific genres per track; siblings stay; a rejection blocks the genre and
      everything below; recompute is idempotent and never touches the user's rows.
- [x] Mapping (own name / alias / per source / other source), rename keeps old tags
      mapped, merge moves everything, delete sends mappings back to Unmapped; Unicode.
- [x] Filters: with the ones below, only this, leave out, no genre; counts each track once.
- [x] Genres page: map (with table view), tree editor, Unmapped list, genre pages;
      genres in the drawer, bulk "Genre…" (G), Overview chart, tempo hints on Review.
- [x] axe-core clean in both themes; under 300 ms at 50,000 tracks.
- [x] Test copy: every genre tag maps from the seed alone (0 unmapped); about 270 of
      1,841 tracks with a genre sit deeper than "Electronic" (most are tagged only
      "Elektronische Musik").
- [ ] The user tried it and is happy with the tree and the map.
- [x] Later (user, 2026-12-26): polish the genre map. Done 2026-12-26: "Universe"
      view (D-040) and fitted, curved labels on the rings; waiting for the user's look.

### M11 — Value layers + review (built 2026-12-25, D-035)

Acceptance:
- [x] Tag layer in `tag_*` columns, own/found values in `track_values`, shown values
      recomputed; search finds the shown and the old tag text.
- [x] Own values survive rescans, re-analysis, resolve and undo (R2); every stored value
      has a source, confidence and date (R3); "forget source" (R11). Tests:
      `tests/test_values.py`.
- [x] Editing in the track drawer (with "back to the tag") and for many tracks (Library →
      Edit…, key E), "also for the other copies" on by default.
- [x] Review page with suggestions from other copies; accept / reject / accept all.
- [x] Settings: values per source with Forget.
- [x] Library speed unchanged (it reads the same columns).
- [x] The user tried it on the test copy (2026-12-25).
