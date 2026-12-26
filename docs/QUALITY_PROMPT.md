# Cratewise: finish the milestones, raise the quality, ship it

You are taking Cratewise to version 1.0: every planned milestone built, a refined interface,
a real desktop app, and GitHub releases that a DJ with no technical knowledge can install in
under two minutes.

The order is deliberate. The new design and the desktop app come first, so new screens are
built once, in their final form. The milestones follow, each one shipping as its own version.

| Phase | Result | Version |
|---|---|---|
| 0 | Questions answered, safety net in place | none |
| 1 | New design on every existing page | none |
| 2 | Desktop app, installers, updates | 0.2.0 beta |
| 3 | M18, M13, M14, M17, M16, quick win, M19, M20, M21 | 0.3.0 and up |
| 4 | Final hardening and public documentation | 1.0.0 |

Read `CLAUDE.md`, `docs/PROGRESS.md`, `docs/MILESTONES.md` and `docs/DECISIONS.md` first. Read
the other docs when you reach the phase that needs them.

## Working rules

- `CLAUDE.md` still applies, above all "The user's music library is sacred" and "uv only".
  Set `CRATEWISE_HOME` to a scratch folder for every run. Never open my real library, my real
  Cratewise database or my live Rekordbox files. Use the test copy only if I allow it at
  Checkpoint 0.
- **What changes for this work:** you don't need my go-ahead between milestones. You may push
  branches, open pull requests, and merge them into the branch `next` once CI is green.
  `main`, tags and releases need my yes.
- The accepted plans in `docs/PLAN_*.md` define the features. Don't add others. Decisions
  already recorded there stand unless you find a real problem, which you then bring to me.
- The code is in good shape: strict mypy, ruff, 600+ tests. Improve what you can show is weak,
  and don't rewrite working code for style.
- Never weaken or skip a test to get green. If something can't be done or checked, say so.
- **Don't wait for me needlessly.** When something needs my hardware, keys or ears, build and
  test everything else, add the check to `docs/USER_TESTS.md`, mark the feature
  "experimental" in the app if it is unproven, and move on.
- **Sessions will end.** Work in small commits. After each finished step, update
  `docs/PROGRESS.md` so a new session can continue from it alone. Finish one phase or one
  milestone per session where possible, then tell me it is a good moment to start fresh.

## Spend tokens carefully

- Test music comes from a local script using ffmpeg. The 50,000-track test uses database rows
  only, with no audio files. `tests/test_tracks_perf.py` already does this; extend it.
- While working, run only the tests for what you changed. Run the full suite before each
  merge, and performance tests at the end of a phase or when you touch queries.
- Take screenshots with a script and look only at pages that changed. Use live browser control
  for things a script can't judge, such as dragging, motion and playback.
- Use subagents for fresh eyes or for large searches, not for ordinary steps. At most two run
  at once. Ask them for short findings, not long reports.

## Phase 0: Questions and safety net

**Ask me everything at once.** Collect every open decision from the plans that will block a
later milestone. Explain each in plain language with your recommended default. Include at least:

- Q4: may Cratewise offer the Essentia sound models, which are licensed for non-commercial use?
- Q10: Discogs or MusicBrainz first for label and catalogue number?
- M16: which AI provider first?
- May you use the test copy, and where is it?
- Which of these I can test now: AcoustID keys (M12), USB stick on the XDJ-1000MK2 (M18),
  Rekordbox spot-check (M4), a real playlist (M9)

Check Q2 (Discogs terms) and Q12 (AcoustID needs a user key from 1 January 2027) yourself in
the official sources first. If a page can't be read, give me the link and the exact question.

> **CHECKPOINT 0.** Send me the questions, then build the safety net while you wait. If I
> don't answer one, use your default where it is easy to change later. Leave out anything
> that involves licences, money or my files until I do answer.

**Safety net:**

- Create `next` from `main`. Record a baseline: checks, bundle size, startup time and
  50,000-track speed. Make `test_stats_speed_50k` reliable; it is borderline today.
- Add `scripts/make_demo_library.py`: about 100 short generated tracks with invented artists
  and covers. Vary BPM, key, genre and year, and include long and Unicode names, missing tags,
  low bitrates and duplicates. Cache the result.
- Add Playwright tests for the main flows: first run, scan, filter, play, edit, resolve a
  duplicate, undo, change a setting. Add axe checks in both themes. The UI has none today.
- Add a screenshot script that takes page names, themes and window sizes as options.
- Create two project subagents in `.claude/agents/`, both read-only and on a cheaper model
  than the main session:
  - `design-critic`: a demanding product designer. It gets image files only, never code or
    your reasoning. It returns at most 8 concrete flaws, ranked blocker, major or minor.
  - `safety-reviewer`: looks for ways a change could lose music, user data or secrets. Each
    finding needs a concrete failure scenario.
  If the running session doesn't see them yet, give a general subagent the same brief.

## Phase 1: Design

I like the current ideas: dark studio mood, cover art, coloured keys, waveforms, the genre
universe and the calm wording. Keep that identity and raise the execution, so it sits
comfortably next to the best native music and pro-audio software.

**Known weaknesses.** Verify, then fix:

- `ui/src` uses roughly 40 font sizes and over 200 distinct spacing declarations.
- Library is cramped: at 1440 px the filters wrap to two rows and columns run off screen.
  Opening the drawer pushes the filters to three rows. The screen has two search boxes.
- Teal marks navigation, buttons, FLAC badges, charts and the background glow, so nothing
  stands out.
- Similar bordered cards and small grey text give everything equal weight. It reads as an
  admin dashboard rather than a music product.
- Settings feel technical: one long form, "0 = automatic", comma-separated formats, a port.
- Small flaws: the "180" label on the tempo chart is clipped, the idle player is a strip of
  shortcut hints, and the Genres intro mentions features that don't exist yet.

**Direction first.** Build three clearly different directions for Library with the drawer
open, as real rendered pages with demo data. They must differ in layout, density, typography
and use of colour, not just palette. Leave room for what is coming: labels, "sounds like",
quality proof, club check and upgrades.

> **CHECKPOINT 1.** Show me the three screenshots, your recommendation and the reason in plain
> words. Wait for my choice.

**Then build it everywhere:**

- One type scale with at most 8 sizes, one spacing scale, and tokens for colour, elevation,
  radius and motion. A lint check keeps other values out.
- One shared component set, with no native-looking controls left over.
- The accent means "primary action or current selection" and nothing else. Covers, keys and
  waveforms bring the colour.
- Library is the hero: filters on one row, active filters as removable chips, all default
  columns visible at 1440 px, and a drawer that never reflows the toolbar.
- A player worth looking at while it plays and quiet when idle.
- Settings in plain language, with technical options under "Advanced".
- Designed loading, empty, error, long-text and first-run states.
- Short, purposeful motion that respects reduced motion. A light theme designed in its own
  right.
- Every existing feature, shortcut and setting still works.

**Critique loop:** group related pages. Look at the screenshots yourself and fix what is
visibly wrong. Then send the group to `design-critic`, fix all blockers and majors, and ask
once more. Two rounds per group is the normal maximum. Finish with one review of all pages
together. Reuse this loop for every new screen in Phase 3.

## Phase 2: Desktop app and first release

Preferred design: **Tauri 2** as a thin shell around the existing Svelte UI and Python backend,
with the PyInstaller one-folder build inside. Keep the Python core. Start with a small spike on
Windows: window opens, backend starts, a track plays, the app quits cleanly, the installer
works. If Tauri fails for a reason you can demonstrate, use pywebview plus a proper installer
and record why.

**The app:**

- Opens in its own window, with no browser tab, terminal or Tk window. It has a designed
  startup state and a helpful error if the backend fails.
- Leaves no orphan processes after quit, crash or update, including analysis workers. Warns
  before quitting during a job. Allows one instance and remembers its window size.
- Uses native folder pickers, and opens Spotify login and outside links in the system browser.
- Keeps my existing database, settings, stored keys and Spotify login from today's locations.
- Keeps the backend on 127.0.0.1 with today's host and header checks. Gives the web view a
  strict content policy and only the native permissions it needs.
- Plays audio and shows waveforms and the genre map correctly in WebView2, WKWebView and
  WebKitGTK.
- Leaves `cratewise serve` working.

**Versions and releases:**

- The repo has no tags today, so the README points to downloads that don't exist.
- Semantic Versioning with one source of truth for Python, UI and desktop, checked in CI. Add
  `CHANGELOG.md` and automated version bumps. A tag created with the default `GITHUB_TOKEN`
  doesn't trigger other workflows, so design for that.
- Downloads, each smoke-tested after installation in CI: a per-user Windows installer without
  admin rights, a `.dmg` for Apple chips, and an AppImage plus `.deb` for Linux.
- In-app updates with readable notes and one button. They are signature-checked, never
  interrupt a job, back up the database first, and work for beta versions. Test a real update.
- Uninstalling never touches music or quarantined files, and keeps user data by default.
- Signing happens when secrets exist, and builds still work without them. Write
  `docs/SIGNING.md` with the steps I must do, current costs, and what is open to an individual
  in Switzerland. Never ask me to paste a key or password into the chat.
- Checksums, build provenance, actions pinned to commit hashes, minimal permissions, Dependabot
  and complete third-party licence notices.
- Update dependencies to current stable versions, reading the notes for major jumps.

> **CHECKPOINT 2.** Give me the test build, a 10-minute checklist for my Windows PC, before and
> after screenshots, and what you couldn't verify. Publish 0.2.0 beta only after my yes. You
> can start Phase 3 while you wait.

## Phase 3: The milestones

Build them in this order:

| Step | Milestone | Plan | Watch out for |
|---|---|---|---|
| 1 | **M18** USB export for the XDJ-1000MK2 | `PLAN_USB.md` | The spike exists. Add Rekordbox 7 grids, the export job and the UI. Experimental until I confirm it on the player. |
| 2 | **M13** Sound models | `PLAN_ENRICH.md` 8, 9 | Needs my Q4 answer. Download on request, never bundled. |
| 3 | **M14** Discogs | `PLAN_ENRICH.md` 11, 13 | Settle Q2 before writing code. |
| 4 | **M17** Mood, time-of-day and set-role labels | `PLAN_GENRES.md` 8 | Needs M13. Propose the first lists and rules to me. |
| 5 | **M16** LLM gap filler | `PLAN_ENRICH.md` 10 | Test with recorded answers only. No paid calls without my yes. |
| 6 | **Quick win** `truncated` and `quiet` issues | `PLAN_UPGRADE.md` 4 | Uses existing data. |
| 7 | **M19** Proof you can see and hear | `PLAN_UPGRADE.md` 3 | Proof audio is WAV, never MP3. |
| 8 | **M20** Club check | `PLAN_UPGRADE.md` 4 | One decode, not two. I decide when re-analysis runs. |
| 9 | **M21** Upgrade loop | `PLAN_UPGRADE.md` 5 | One undoable batch. Never looser than the duplicate rules. |

If a step is blocked by an answer or a test from me, do the unblocked parts, note it, and take
the next step that doesn't depend on it.

**For each milestone:**

1. Read its plan and write the acceptance criteria into `docs/MILESTONES.md`.
2. Build it in small commits, tests first for anything that touches files, playlists, undo or
   migrations. Online services are tested against fake servers.
3. Build its screens from the Phase 1 components and run the critique loop on them.
4. For M18 and M21, and for any migration, have `safety-reviewer` check it. Turn each confirmed
   problem into a failing test before fixing it.
5. Run the full checks, update the docs, merge into `next`, and prepare the next minor version
   with release notes written for DJs.
6. Send me a short summary: what I can do now, what I should test, and what is unproven. Then
   continue. Collect finished versions so I can approve releases whenever I have time.

**M12 stays open** until I have tested it with my keys. When I have, calibrate the thresholds
and answer Q1.

## Phase 4: Ready for 1.0

- Generate the TypeScript API types from the OpenAPI schema and fail CI if they drift.
- Split hard-to-work-with files where there is a real seam, with tests first. Start by looking
  at `core/genres.py`, `PlaylistView.svelte` and `TrackDetail.svelte`.
- One complete `safety-reviewer` pass over quarantine, undo, upgrades, migrations, USB writing,
  stored keys and the web view. One `design-critic` pass over the whole app.
- Rewrite the README for users: what it does, a strong screenshot, downloads, three steps to
  start, and honest instructions for any security warning. Developer content moves to
  `CONTRIBUTING.md`. Use demo library screenshots only.
- Add `SECURITY.md`, issue forms and a pull request template. Suggest a repository description
  and topics. Bring `CLAUDE.md` and all docs up to date.

**Done means:**

- [ ] Every milestone meets its acceptance criteria, or is listed with the one thing it needs
      from me
- [ ] All Python, UI, end-to-end and accessibility checks pass on Windows, macOS and Linux
- [ ] No open design blockers or majors in either theme, and no values outside the tokens
- [ ] A clean Windows machine goes from installer to first scan with no terminal or browser
- [ ] Install, update, uninstall and upgrade from today's data have been tested
- [ ] No orphan processes after quitting or a forced crash
- [ ] Speed is at or better than the baseline with 50,000 tracks
- [ ] With all online services off, the app makes no online requests except the update check,
      which can be turned off too

> **CHECKPOINT 3.** Open the pull request to `main` and give me the 1.0 test build, the
> remaining items from `docs/USER_TESTS.md`, and anything you could not verify. Publish 1.0.0
> only after my yes.

Find the current phase in `docs/PROGRESS.md` and continue there. If this work hasn't started
yet, begin with Phase 0.