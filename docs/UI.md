# UI

Browser UI served by the app at `http://127.0.0.1:8765`. Dark theme by default (DJ
booths and late nights), light theme optional. Desktop-first; must be usable at 1280 px
width. Keyboard friendly.

## Navigation

Left sidebar:
1. **Library** (default)
2. **Overview**
3. **Cleanup** → Duplicates · Issues
4. **History** (quarantine & undo)
5. **Jobs**
6. **Settings**

The sidebar shows icons and live counts (duplicates to review, open issues, playlist songs
to check), the running job with progress and ETA, the theme switch, and can collapse to
icons only. The bottom bar is the player: cover, track, BPM and key, previous / play /
next (in the list the track was started from), a waveform to see and seek the position,
volume. Keys: Space play / pause, ← / → 10 s (Shift: 30 s). Look and visualizations:
docs/UI_PLAN.md.

## First run

If no library root is configured: a welcome screen → "Add music folder" (path text field
with a server-side folder browser, since browsers can't pick folders by absolute path) →
"Start scan". Explain in two sentences that nothing in the folder will be changed.

## Library

- Virtualized table, server-side filtering, sorting, paging. 50k rows must feel instant.
- Default columns: ▶ (preview) · Artist · Title · Mix · BPM · Key (Camelot) · Duration ·
  Format · Bitrate/Bit depth · Quality badge · Year · Label · Genre (tag) · Added.
- Column chooser; column order and widths persisted in `settings`.
- Filter bar:
  - text search (FTS over artist/title/mix/album/label/filename)
  - BPM range (two inputs + quick chips: 118–122, 122–126, 126–130 …)
  - key: Camelot wheel picker; "compatible with…" toggle (same, ±1, relative major/minor)
  - format multi-select; lossless only; quality verdict
  - has issues; in a duplicate group; not yet analyzed
  - year range; label; genre tag
- Filters are reflected in the URL so views can be bookmarked; "Save filter" stores named
  filters in `settings`.
- Multi-select rows → actions: "Quarantine…", "Re-analyze", "Open folder", "Copy paths".
- Row double-click → track detail.

## Track detail

Panel or page:
- header: artist – title (mix), artwork if present, play/pause, waveform-less simple
  scrubber (waveform is a later nice-to-have)
- sections: File · Tags · Analysis (BPM/key with confidence, LUFS, peak, energy) ·
  Quality (cutoff, verdict, a small spectrum plot) · Duplicates (other members of its
  group with a comparison) · Issues · Analysis runs (per analyzer: version, status, error)
- buttons: Open containing folder (OS-specific), Re-analyze, Quarantine

## Overview

Small dashboard, all clickable through to filtered Library views:
- totals: tracks, total size, total duration, lossless %
- formats (bar), BPM distribution (histogram, 1-BPM bins, 70–180), Camelot key wheel
  heatmap, year added / year released histogram
- problem counters: fake lossless, low bitrate, missing tags, duplicate groups, space
  reclaimable by resolving duplicates

## Duplicates

- List of groups, sorted by confidence then size. Filter by kind, status.
- Group card: members side by side as a compact comparison table (format, bitrate,
  cutoff/verdict, duration, tags, path), keeper highlighted with a ★ and reasons
  ("lossless · full tags · in Beatport folder"). Click another member to make it the
  keeper. Play buttons on each member for A/B listening.
- Per group: "Resolve (quarantine others)", "Not duplicates" (→ ignored), "Skip".
- Keyboard flow for fast review: J/K next/previous group, 1–9 select keeper, Enter
  resolve, N not duplicates, Space play.
- Bulk: "Resolve all exact duplicates", "Resolve all ≥ 95 % confidence", always with a
  confirm dialog showing number of files and size.

## Issues

Tabs per issue kind with counts. Table of affected tracks with the issue detail
(e.g. "cutoff 16.1 kHz → probably 128 kbps MP3"). Actions: ignore, quarantine, open in
Library.

## History

All action batches, newest first: when, what, how many files, size, status. Expand to
see files. "Undo batch" and per-file "Restore". Button to open the quarantine folder,
with a note: "To free disk space, delete folders in here yourself once you're sure."

## Jobs

Current and past jobs with progress, ETA, errors (expandable list with paths and error
messages, "Retry failed"). Buttons: Scan now, Analyze missing, Re-analyze all with
outdated analyzers, Find duplicates, Pause/Resume/Cancel.

## Settings

Library roots (add/remove/disable), quarantine folder, preferred formats order,
preferred folders for keeper scoring, analysis workers, analyzed excerpt length,
binary locations (ffmpeg/fpcalc, detected versions), DB/log locations, port.

## Implementation notes

- Svelte 5 + Vite + TypeScript, no heavy component framework. A small CSS design system
  (CSS variables for colors/spacing). Keep bundle small.
- API client generated or hand-written from FastAPI's OpenAPI schema; types shared.
- Job progress via SSE (`EventSource`).
- Audio preview via `<audio>` pointing at `/api/tracks/{id}/audio`.
- During development: Vite dev server proxies `/api` to the Python server.
- `npm run build` writes straight into `src/cratewise/static/` (git-ignored), which the
  Python server serves. Without a built UI, `/` shows a short "UI not built" page.

## Library list and track drawer (U3, D-027)

Columns: cover, artist, title, mix, BPM, key (coloured chip), energy (meter), time,
format (badge), bitrate, quality (icon, word on hover), year, label, genre, added; more in
"Columns". Right-click a row for play / details / show in folder / copy paths / analyze
again / quarantine. Double-click or Enter opens the drawer on the right: cover, waveform,
BPM / key / energy / loudness / quality / file tiles, other copies of the song, playlists
the file is in, issues, and folded details.

## Overview (U4, D-028)

Health card (score, three next steps with buttons, facts), then charts: tempo (drag to
open a BPM range), keys (click a key), formats and quality (click a part), how the
library grew, year released (drag to open years), top genres and labels. Hover any
chart for exact values; the table button on each card shows the numbers as rows.

## Duplicates and Issues (U5, D-030)

Duplicates: comparison cards (copies side by side, differences highlighted, mini
waveforms, keep / resolve / not duplicates) and a progress ring. Issues: problem groups
with an explanation, a suggested fix and fitting bulk actions (shopping list, quarantine,
ignore); missing tags get suggestions from another copy or a Beatport link.

## Playlists (U6, D-031)

Set flow chart (BPM with key-coloured dots, energy, key clashes between neighbours) on
each playlist; cover mosaics for playlists without an image.

## Keyboard and accessibility (U7, D-032)

Ctrl+K command palette, `?` shortcut sheet, Undo in the message after quarantining,
skip link and screen-reader names throughout; axe-core reports no violations.

## Playlist export (M10, D-034)

Playlist page: **Export for Rekordbox (n)** (M3U8 download), **Copy shopping list**,
CSV download, refresh from Spotify, "include the ones to check"; each missing row has
Beatport / Bandcamp search links. Playlists page: **Refresh from Spotify** for all.

## Genres (M15, D-037)

- **Genres page** (sidebar): **Map**, two styles (D-040):
  - **Universe** (default): the tree as nested bubbles on a canvas (night sky / paper),
    every song a dot in its most specific genre. Bubble area = songs; colour = genre
    family (top-level genres; an umbrella genre with most of the library, like
    "Electronic", is neutral "starlight" and its children get the colours); dot
    brightness and size = energy. Click a bubble to fly in, a dot to play it; wheel or
    pinch to zoom, drag to pan; up close dots become covers (records when there's no
    cover) with title and artist. Esc / Backspace / the back arrow go up the way you
    came. Under the map: the genres inside as buttons (keyboard path, colour legend).
    Beside it: the picked song (cover, play, BPM, key, energy) and the genre's profile
    (tempo histogram, key wheel, decades, top artists, "Surprise me" plays a random
    song from it). Names are fitted (two lines, "…"), never overflow.
  - **Rings**: the zoomable sunburst; names follow the rings and are shortened to fit;
    hatched = no more specific genre, grey = no genre.
  - Both have the table view.
  **Edit tree** (rename, add below, other names, parents, merge, delete; drag to move,
  Ctrl-drag to add a parent), **Unmapped** (tag names to map, with suggestions and a
  count of tracks that change). Each genre has a page (`#/genres?g=id`) with its paths,
  other names, sources, the genres below, tempo, keys, top artists and labels, tracks.
- **Library:** Genre column (two names + "+n"), "Genre tag" column, **Genre ▾** filter
  (show / only this / leave out / no genre / tag contains), **Genre…** for a selection (G).
- **Drawer → Details:** genre chips (× = not this genre), + Genre, tempo suggestions
  with Yes / No, "Not:" list with take-back, the tag text.
- **Review:** genre suggestions grouped by genre, Yes / No (to all).

## Identify online (M12, D-038)

- **Settings → Online services:** a switch per service with what it does and what it
  sends; the AcoustID keys (password fields; "saved in the system password store", never
  shown again; Remove); counts (identified, to check, not found, failed, not tried);
  **Identify new tracks** / **Look up all again**; "What was sent" (the request log).
- **Review → "Is this the right recording?":** the file(s), why it's not certain, the
  candidate recordings (MusicBrainz links, length, match %), **This one** / **None of
  these**; files with the same best guess answer together.
- **Drawer → Found online:** the recording and release (links), how it was found,
  **Not this recording**, **Look up again**, or why nothing was found.
- **Library:** right-click → **Identify online** for the selection. Palette: "Identify new
  tracks online", "Online services".

## Value editing and review (M11, D-035)

- **Track drawer → Details:** each field shows its source ("You", "Other copy",
  "File name"). Hover for the pencil (edit; Enter saves, Esc cancels) and the undo arrow
  (back to the tag). "Also for the N other copies" is on by default.
- **Library:** select tracks → **Edit…** (or E): set one detail, leave it empty, or use
  the tag again.
- **Review page** (sidebar, blue count): one card per track with the suggestions (now →
  suggested, from where), Accept / reject, Accept all.
- **Settings → Your edits and found details:** values per source, Forget / Remove all.
