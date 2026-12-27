# UI plan — making Cratewise beautiful and pleasant to use

Status: choices made (2026-12-25, section 9); **U1–U7 done** (D-025 … D-028, D-030 … D-032). The
functional page descriptions stay in `UI.md`; this file is about look, feel and
visualizations. Work happens in small steps (U1–U7), each one shippable on its own.

## 1. Where we are (review of every page, test library, 1440 × 900)

What already works: dark/light themes, a consistent teal accent, clear wording, fast
table, Camelot key wheel, keyboard shortcuts on Duplicates, the new playlist view.

What holds it back:

| Area | Problem |
|---|---|
| Identity | Generic grey surfaces + system font + one accent colour: looks like an admin tool, not like a music app. No icons anywhere. |
| Library | A wall of text. Yellow "Low bitrate" pills on every other row shout louder than the music. No artwork, though 86 % of the files have it. Keys are plain text. |
| Player | "Nothing playing" in the status bar; when playing, there's no waveform, no artwork, no position you can see at a glance. |
| Overview | Good content, but every chart is the same flat teal, no hover values, the key wheel shows only one highlighted slice, no story ("what should I do next?"). |
| Duplicates | Each group repeats full Windows paths and every property, so the eye can't find the *difference* between the copies, which is the only thing that matters. |
| Issues | 474 rows of "? – Title" and "No artist tag": repetitive, no grouping, no suggested fix. |
| Feedback | Messages appear as coloured text lines that push the layout; no toasts, no loading skeletons, no transitions. |
| Navigation | No icons, no counts in the sidebar, no global search / command palette. |

## 2. Design direction

**"Studio at night"** (proposal): deep blue-black surfaces with soft depth, cover art as
the main source of colour, one bright accent for actions, colour that *means* something
(keys, quality, match status) and nowhere else. Calm by default, vivid where the music is.

- **Typeface:** Inter (variable, SIL Open Font License), bundled with the app (it must
  work offline), tabular numbers for BPM / time / sizes. Fallback: system UI font.
- **Icons:** Lucide (ISC licence), inlined as SVG components, only the ~40 we use.
- **Colour tokens:** keep the token approach in `app.css`, extend it: surfaces in 4
  steps, text in 3, accent + hover, semantic (ok / warn / bad / missing / info), and
  **12 key colours** (see 4.2). Checked for contrast (WCAG AA for text) in both themes.
- **Shape and depth:** 10 px radius for cards, 6 px for controls, one subtle shadow
  level for floating things (menus, dialogs, player), 1 px borders at low contrast.
- **Motion:** 120–180 ms ease-out for hover / open / close; respects "reduce motion".
- **Density:** the library stays dense (DJs scan long lists), everything else gets more
  air.

## 3. Foundation (U1)

- Design tokens (colours, spacing scale 4/8/12/16/24/32, type scale, radii, shadows).
- Inter + Lucide bundled; licences added to the packaged app's licence list.
- Sidebar with icons, live counts (duplicates to review, issues, playlists to check),
  collapsible to icons only.
- Shared components: `PageHeader` (title, subtitle, actions), `Toast` (replaces inline
  messages), `Skeleton` (loading), `EmptyState` (friendly illustration + next step),
  `Pill`, `Stat`, `Menu`, `Dialog`, `Tooltip`.
- Command palette (Ctrl+K): jump to any page, search tracks, run "Scan", "Find
  duplicates" …; `?` shows all keyboard shortcuts.

## 4. Visualizations

All charts follow one style (thin axes, direct labels instead of legends where
possible, hover tooltips with exact values, click = filter the library). Implementation
follows the dataviz guidelines (form heuristic, colour formula, light/dark checks).
Charts are hand-made SVG in Svelte (no chart library needed, small and fast).

### 4.1 Waveforms (the biggest single improvement)
- New cheap analyzer step: an **overview waveform** (≈ 600 peak/RMS points, coloured by
  frequency band like Rekordbox: low = blue/red, mid, high) computed during analysis
  from the audio already decoded; stored as a small blob (≈ 2 KB per track).
- Shown in the player (click to seek), the track detail, duplicates (compare copies:
  a cut-off intro or a different edit is visible instantly) and playlist rows (small).

### 4.2 Key colours
- The 12 Camelot positions get 12 hues around the colour wheel (same idea as Mixed In
  Key / Rekordbox's key colours, so compatible keys sit next to each other in colour);
  minor (A) slightly darker than major (B). Used for the key column, the key wheel, the
  key filter and playlist flow charts. Text label always shown too (colour-blind safe).

### 4.3 Library
- Optional artwork column (28 px thumbnails, lazy-loaded, cached on disk).
- Key as a coloured chip, BPM with tabular numbers, energy as a 5-segment meter.
- Quality as a small icon (✓ quiet grey, ⚠ amber, ✕ red) with a tooltip, not a pill.
- Hover row: play, reveal in folder, add to … (later: crates / playlists).
- Track detail as a right-side drawer: big artwork, waveform, spectrum, facts grid,
  "other copies", "in playlists".

### 4.4 Player
- A real bottom player: artwork, artist / title / mix, waveform with position, BPM and
  key chips, previous / next in the current list, volume; Space = play/pause,
  ←/→ = seek. "Nothing playing" state becomes a slim, quiet bar.

### 4.5 Overview (dashboard)
- Top: a **library health** card: one score with the three things to do next ("473
  duplicate groups · 8.3 GB to free → Review", "3 fake lossless → Look", …).
- BPM histogram with tempo zones labelled (house 118–126, techno 128–140, DnB 170+),
  hover = count, drag = select a range → opens the library filtered.
- Key wheel coloured by 4.2 with the share per key as slice intensity, hover tooltip.
- Formats & quality as one stacked bar each, with direct labels.
- Years as a column chart with hover; genres (tag) as a ranked bar list.
- "Added over time" (first seen) as an area chart: how the library grew.

### 4.6 Duplicates
- One **comparison card** per group: copies side by side, the keeper highlighted, only
  the *differences* emphasised (format, bitrate, cut-off, length, folder), everything
  equal greyed out; folder shown relative to the music folder.
- Mini waveforms per copy, aligned; spectrum thumbnails for "fake lossless" suspects.
- A progress ring: "312 of 473 reviewed · 5.1 GB freed so far".

### 4.7 Issues
- Grouped by problem, each group with a plain explanation card, bulk actions, and a
  **suggested fix** where we can make one (e.g. artist/title parsed from the file name
  for "No artist tag"; tag writing itself stays a later milestone).

### 4.8 Playlists (v2)
- Already: cover, coverage bar, status tabs. Next:
- **Set flow chart**: BPM and energy along the playlist order, dots coloured by key, a
  marker between two tracks whose keys don't mix harmonically. Useful to turn a Spotify
  playlist into a DJ set.
- Playlist mosaic cover (2×2 artwork of owned tracks) for CSV playlists without image.

## 5. Interaction details (U7, polish)

- Toasts with undo ("12 files moved to quarantine · Undo").
- Optimistic updates (Yes / No in playlists, keeper choice) with rollback on error.
- Remember scroll position and filters per page; back button returns exactly.
- Drag-select ranges in charts; shift-click ranges in tables.
- Friendly empty and error states with one clear next step.
- Focus rings and full keyboard use on every page; screen-reader labels.

## 6. Performance budget

- Library stays smooth at 50 000 tracks (virtual list already; thumbnails lazy and
  cached, max 2 MB/s decoding).
- Waveform blobs read on demand; overview queries stay < 300 ms on 50 k tracks (perf
  tests extended).
- UI bundle: fonts + icons + charts add < 150 KB gzip.

## 7. Steps

| Step | Content | Needs backend |
|---|---|---|
| U1 ☑ | Foundation: tokens, Inter, Lucide icons, sidebar with counts, PageHeader, toasts, skeletons, empty states | – |
| U2 ☑ | Player + waveform | waveform analyzer step (+ migration), artwork endpoint with thumbnail cache |
| U3 ☑ | Library: artwork, key colours, quality icons, detail drawer | (U2's artwork endpoint) |
| U4 ☑ | Overview dashboard: health card, interactive charts | small stats additions |
| U5 ☑ | Duplicates comparison cards, Issues groups + suggested fixes | filename-parse suggestion API |
| U6 ☑ | Playlists: set flow chart, mosaics | – |
| U7 ☑ | Command palette, shortcut help, motion, accessibility pass | – |

Each step: screenshots before/after in both themes, `npm run check`, browser check,
the user looks at it before the next step. Spotify M10 (export + shopping list) can be
done between any two steps.

### Round 2 (from 2026-12-27, D-063)

The audit and its numbers: docs/UI_AUDIT.md. Direction chosen by the user: Review one question at a time (A)
with a step to take songs out of a group (B); Library and menu from "The desk" (C), selecting many stays.
Every other page follows the same way. Every page must pass the six tests in UI_AUDIT.md.

| Step | Content |
|---|---|
| U8 ☑ | Foundation: seven text sizes, three densities, click targets, the menu |
| U9 ☑ | Review as questions, with a real undo (migration 0016) |
| U10 ☑ | Library: artist and title lead, a listening panel beside the list, filters in plain words, "12 songs selected" with what can be done for all |
| U11 ☑ | Duplicates: the waiting songs on the left, one large beside them; only what differs, the copy to keep obvious; undo for "not duplicates" |
| U12 ☑ | Issues: one kind of problem at a time, the most serious first, undo. Folders: before and after as a picture |
| U13 ☑ | Playlists as covers with their energy; one playlist: set flow as a wave, only what differs in your file; importing on its own page; the USB stick drawn with what is on it |
| U14 ☑ | Genres: map, one genre as a page of songs, unknown names answered by ear |
| U15 ☑ | Overview (moved up by the user, first in the menu): tempo coloured by energy, latest songs to play, where each genre sits in tempo, years by genre |
| U15b ☑ | Found while reading the UI code: columns are dragged; a page whose data didn't load says so with "Try again" (six pages said "nothing here" or loaded forever); click targets of at least 28 px |
| U16 ☑ | Activity (Jobs, History), Settings one topic at a time, Welcome; `ui/prototypes/` is gone |

After each step: before / after pictures, own critique, and the user's look before the next one.

## 8. Not planned

Custom window chrome, animated backgrounds, 3D, sound effects, a separate mobile layout.

## 9. Choices for the user

1. **Direction:** "Studio at night" (above), or warmer ("vinyl": dark brown/cream,
   orange accent), or more colourful ("club": near-black with neon accents)?
2. **Key colours** as in 4.2 everywhere (recommended), or keys stay neutral text?
3. **Artwork in the library list** on by default, or only in the player / detail?
4. **Waveform colours:** Rekordbox-style (frequency colours) or a single colour?
5. Order: start with U1 + U2 (look + player/waveform), or another step first?

**Answers (2026-12-25):** 1. Studio at night. 2. Key colours, always with text.
3. Artwork in the list on by default. 4. "As beautiful as possible, as complex as
necessary" → three-band colours. 5. U1 + U2 first.
