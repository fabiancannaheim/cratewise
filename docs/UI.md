# UI

Browser UI served by the app at `http://127.0.0.1:8765`. Dark theme by default (DJ
booths and late nights), light theme optional. Desktop-first; must be usable at 1280 px
width. Keyboard friendly.

## Navigation

A menu on the left (U8, D-063): Library, Playlists, USB stick, **Your ear** (Answer, Shape, Teach, Test), **Clean up** (Duplicates, Issues,
Folders), Overview, Genres · **Activity** (Jobs, History), Settings, Find (command palette), theme. Your ear,
Clean up and Activity unfold when one of their pages is open. Numbers show what waits; Your ear counts the
questions under Answer, not songs, and nothing else there is ever owed (D-135). A running job shows its progress at Activity.

Look, tokens and rules: `ui/src/app.css` and D-044. **Seven text sizes** (13 to 52 px) and **three densities**
(Settings → Text and spacing: Comfortable, Cozy, Compact; also in the palette). They set text, rows
(52 / 42 / 32 px) and click targets (36 / 32 / 28 px) everywhere; `ui.density` in `lib/ui.svelte.ts`.

The player bar at the bottom appears while something is loaded and steps aside when the
Library's song panel shows the same song. Keys: Space play / pause, ← / → 10 s (Shift: 30 s).

## First run

If no library root is configured: a welcome screen → "Add music folder" (path text field
with a server-side folder browser, since browsers can't pick folders by absolute path) →
"Start scan". Explain in two sentences that nothing in the folder will be changed.

The first screen is the setup guide (D-133): folder, then five steps that can all be skipped. "Start without the guide" goes straight to the library.

## Song info (`#/info`, D-133)

Every source of facts about the songs as a row: what it gives, how far it is, one button, details on demand. Internet first, then listening. Below: what got filled. Keys and switches stay in Settings.

## How good are the attributes? (`#/trust`, D-136)

From Song info. One line per attribute: where it comes from, for how many songs it is known, how often it puts two songs in the order the user heard (from 30 answers on), and whether it is nearly the same as another. "Hear both ends" opens five songs from each end. Held-back attributes stand at the bottom with the reason.

## Pack your music (`#/bags`, D-132)

Starts with the mother genres (D-152): cards with covers, songs, one line on the origin, and the finer genres inside as a small tree; × leaves one out, "Back to the mother genres"; "Fewer bags / More bags"; drag a genre or use its menu; "New bag" offers names from the own songs first, then known genres, then a free name. Then the words with two meanings, by ear. Then "Make this my genre tree", with "Undo it all".

## Library

(U10, D-064) A list, and beside it a panel for the song the list stands on.

- **Row:** cover (it is the play button), title with the artist below, BPM, key, energy, genre, length. More
  columns under "Columns"; who had chosen their own keeps them. Hover: add to a playlist, more.
- **Search and questions:** Warm-up, Peak time, New releases, Without a genre, Needs a better copy. Each one
  sets ordinary filters. **Filters** shows the exact ones ("Any tempo", "Any key" …); they stay visible
  while one is set that no question stands for.
- **Views:** List, Split (charts above), Explore (only charts, the 3D picture first). "Any character" filters by every attribute. Saved views and columns beside them; every attribute can be a column (D-110).
- **Several songs:** Ctrl+click, Shift+click, Shift+arrows, Ctrl+Space, Ctrl+A. The panel then says how many
  and offers what can be done for all: playlist, edit, genre, quarantine, analyze, identify, AI, copy paths.
- **Keys:** see `ShortcutHelp.svelte`. Double click plays. Right click, Shift+F10 or "…" open the menu.
- Filters live in the address, so a view can be linked, and the back button works.
- When the library changes, the list keeps its place and selection.

## The song panel (track detail)

(U10, D-064; replaces the deck.) First to hear and to understand: cover, name, waveform, play, tempo, key,
energy, genre, file and sound in one sentence. Folded below, each remembered: other copies, mixes well with,
sounds like this, playlists, mood and moment, details, sound quality (with the proof), file.

- It is the player while it shows the song that plays; otherwise the player bar at the bottom does. Moving
  through the list doesn't stop the music.
- I hides and shows it. Where there is little height, the cover moves beside the name.
- Code: `TrackDetail.svelte`. The row's data is shown at once, the rest 140 ms after the list rests.

## Overview (first plan, see U4 below)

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

## Folders (U12, D-068)

Two questions (where, and how it looks inside), then "Show what would move" draws the folders before and
after with their sizes. Only then comes "Move N files…". Every single move is one click further.

## History (U16, D-068)

What waits in the quarantine folder is summed up on top (files, size, "Open the folder"). Below, every
action by month with "Undo"; open one to see its files and put single ones back.

## Activity: Jobs (U16, D-068)

What runs is large: progress, time left, Pause, Cancel. What waits stands under "Next". Finished work is a
diary by day, files with an error unfold with their reason. "Look for new music" scans and then listens;
"…" has the single steps (scan only, analyze only, try failed songs again, find duplicates).

## Settings (U16, D-068)

One topic at a time, listed on the left in three groups: your music, connections, the program. Links go
to a topic (`#/settings?to=discogs`). Every change is saved right away.

## Long lists (M25, D-056)

Every page must work with thousands of rows. Check with `npm run demo:big`, then
`npm run shots -- --big --pages bigreview,biggenres,bigplaylists`.

- Different kinds of things: **tabs** with counts (History).
- Groups: **`Section.svelte`**, folds and remembers it (Playlists, USB, History per month, Set flow).
- Many groups with many rows: a **list beside the rows** (Issues, Settings).
- More than about 10 entries: a search box. More than about 50 rows: "Show more".
- Filters and bulk buttons don't scroll away.

## Implementation notes

- Svelte 5 + Vite + TypeScript, no heavy component framework. A small CSS design system
  (CSS variables for colors/spacing). Keep bundle small.
- API client generated or hand-written from FastAPI's OpenAPI schema; types shared.
- Job progress via SSE (`EventSource`).
- Audio preview via `<audio>` pointing at `/api/tracks/{id}/audio`.
- During development: Vite dev server proxies `/api` to the Python server.
- `npm run build` writes straight into `src/cratewise/static/` (git-ignored), which the
  Python server serves. Without a built UI, `/` shows a short "UI not built" page.

## Library list (U3, D-027; D-044)

Right-click a row for play / details / show in folder / copy paths / analyze again / quarantine.

## Overview (U4, D-028; D-044)

First page of the menu (D-066). On top the whole library in 3D (D-096, the same picture as in
Explore): as a landscape or every song as a light, by any two to four attributes. Drag cuts a piece out, the right
mouse button turns it; arrows, Shift+arrows, Enter and Escape do the same without a mouse. Then the share in good shape with what to do next, the latest songs to
play, genres and where each sits in tempo, keys, years in the colours of the genres, energy, sound,
formats, labels, growth. A click opens the Library with that filter. "Show numbers" turns all charts
into plain tables.

What got filled (M24, D-054): per detail the share in the files, the share now, who added it, what
is missing and how much of that waits on Review.

## Club check (M20, D-055)

On a playlist a button, on the USB page by itself: how many tracks are ready, which to look at and
why, "Listen at 1:05" three seconds before the fault, and "Check now" for tracks not checked yet.

## Duplicates and Issues (U11, U12, D-066)

Duplicates: the songs to settle on the left, the chosen one large beside them. Each copy shows its
format, cover, waveform and only what differs; the one to keep has a frame and says why. Keys: J/K
move, 1 to 9 keep another copy, Enter settles, N not duplicates (with undo), H hear the difference,
Space plays. "Settle many at once" does all exact or all sure ones after a preview.

Issues: the kinds of problem on the left, the most serious first and opened by itself. Beside it what
it means, what to do, one main action, and the songs with cover and play. Where the fault has a place
in the song, the waveform shows it and a click plays from there. Ignoring can be undone. Missing tags
get suggestions from another copy or a Beatport link.

## Loading and errors (D-066)

`components/Loading.svelte` stands wherever a list or page will be: grey rows while loading, and what
went wrong with "Try again" when it failed. "Nothing here" is only said when that is known.

## Playlists (U13, D-067)

Tiles: a click anywhere opens the playlist, the round button on the cover plays it. Below the cover how the
energy runs, the name, and how many of the songs are there. "…" has open, play, export, delete. A list view remains. Importing (Spotify, Rekordbox, CSV) is a page of
its own behind "Import…".

One playlist: cover, name and actions on top (play, export to USB, make my own / suggest an order, club
check; the rest under "…"). Set flow draws the playlist like one long song: energy as a wave, the keys
with a mark where two neighbours clash, the tempo as a line. One row per song; what your file is gets
said only where it differs, is uncertain or missing.

Every playlist has a search field. ⚠ marks songs the club check found something in; "May sound wrong" shows only those,
with the reason and "Listen at …", and the USB page can leave them off the stick (D-155).

## Own playlists and the USB page (M22, D-052)

- **Playlists:** your own on top (**New playlist**), imported ones below with what's missing.
- **Library:** select tracks → **Add to playlist…** (P), into an own playlist or a new one. Ctrl+A
  selects every track under the filters, also those not scrolled to.
- **Own playlist:** play, drag the grip to reorder (or arrow keys on it), take out with Undo, rename,
  delete, set flow, both exports.
- **Imported playlist → Make my own…:** a copy to edit, with the songs you own.
- **USB:** playlists to tick on the left; stick, room, export and report on the right. What the
  stick already holds starts ticked.

## Keyboard and accessibility (U7, D-032)

Ctrl+K command palette, `?` shortcut sheet, Undo in the message after quarantining,
skip link and screen-reader names throughout; axe-core reports no violations.

## Playlist export (M10, D-034)

Playlist page: **Export for Rekordbox (n)** (M3U8 download), **Copy shopping list**,
CSV download, refresh from Spotify, "include the ones to check"; each missing row has
Beatport / Bandcamp search links. Playlists page: **Refresh from Spotify** for all.

## Genres (M15, D-037)

- **Genres page** (sidebar): **Map**, two styles (D-040):
  - **Glow, Space, Islands** (to try out, D-130): every song is one light, between its genres where it has two; drag it to move it.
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
  - **Whose genres** (D-128), beside the style: **All** (default), **My ears** (only songs with my own word shine, borrowed
    ones are pale), **The world** (what files and Discogs call them, same colours) and **Compare**: ribbons from my genres to
    the public ones, as wide as they have songs, bright where the two differ. A click or Enter on a ribbon lists its songs.
  **Edit** (the tree; "…" on a row: rename, add inside, other names and places, merge, delete; drag to
  move, Ctrl-drag to be in both places) and **Unknown names** (names in your files the tree doesn't know:
  three songs to listen to, the best guess as one click, Undo). "Open a genre…" goes straight to one.
- **One genre** (`#/genres?g=id`, U14): covers, Play, the genres inside with their sizes, its songs, and beside
  them tempo, keys, artists and labels. Other names and where the genre comes from are folded. **In the world's words**: where
  others find it; first in the column while it is an open question, among the notes once answered.
- **Library:** Genre column (two names + "+n"; my own word is bold), "Public genre" column, "Genre tag" column, **Genre ▾** filter
  (show / only this / leave out / no genre / tag contains), **Genre…** for a selection (G).
- **Drawer → Details:** genre chips (× = not this genre; dashed = borrowed, ✓ makes it mine), under my own word "The world says: …" with +, + Genre, tempo suggestions
  with Yes / No, "Not:" list with take-back, the tag text.
- **Review:** one question per genre, for all its songs (see Review below).

## Identify online (M12, D-038)

- **Settings → Online services:** a switch per service with what it does and what it
  sends; the AcoustID keys (password fields; "saved in the system password store", never
  shown again; Remove); counts (identified, to check, not found, failed, not tried);
  **Identify new tracks** / **Look up all again**; "What was sent" (the request log).
- **Review → "Which recording is this?":** the candidates side by side (match %, length, link),
  what differs from the file in colour; files with the same best guess answer together.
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
- **Review:** see the next section.
- **Settings → Your edits and found details:** values per source, Forget / Remove all.
- **Settings → AI assistants (D-124):** the switch, what an assistant receives and can do, and the lines to
  connect one (only while it is on). Its playlist drafts stand on Review's start page: Listen, Make it a
  playlist, Drop it, each with Undo. Its genre suggestions are ordinary questions there.
- **Settings → Music folders → "Switch…":** other folders take the place of one; says what comes along
  before it starts, and how many tracks kept their answers afterwards (D-057).

## Review (U9, D-063)

One question at a time, by ear and by key. A question is often for many songs with the same answer.

- **Start page:** how many questions, about how long, by kind; **Start** (Enter); "See all as a list" to
  scan and answer without opening; "Suggest genres"; undo of the last answer, also after a restart.
- **A question:** large cover and waveform, now → suggested, the reason in plain words. Y yes, N no,
  S later, Space listen, ← → another song of the group, Z undo, Esc back. While music plays, the next
  song goes on playing from its middle.
- **Take some out** (T): all covers of the group; X takes out what doesn't belong, Enter answers for all:
  "Yes to 89, no to 3". **One by one** (O): the same group song by song; single details can be unticked.
- What the web search couldn't confirm is only asked song by song, with its page and quote.
- **Links:** `#/review?kind=genre|detail|recording`, `?field=label`, `?track=12`.
- Code: `lib/review.svelte.ts` (questions, answers in order, undo), `components/review/`, `core/review.py`.

## Dividers and the album page (D-071)

`Splitter.svelte` stands between two parts in a page's grid; widths are kept in `lib/panes.svelte.ts`.
`#/album?of=<track id>` shows the album of that song: cover, Play, Add to playlist, songs in album order. Opened
from the album name in the song panel or with a right click on a song.

## Set cues (D-072)

`pages/Cues.svelte` with `components/cues/BigWave.svelte` and `lib/cues.svelte.ts`. Opened from the song panel, the
right-click menu or C, and from a playlist's "…". Every change is saved at once and can be undone (Z). Cue colours
are tokens (`--cue-*`), the same in both themes, with dark letters on them.
Under the small waveform the parts of the song (D-082): a click plays from there. "Suggested" offers their starts as hot cues, one by one
or all at once (one undo step); nothing is set before a click. No parts: no strip and no suggestions.
Under the bar, "Similar moments" (F, D-095): `components/cues/Moments.svelte`. Songs played there replace the page's song in the player; closing the
dialog brings it back to where it was looked for.

"Beat grid" (G, D-147): `components/cues/GridEditor.svelte` takes the place of the pads, the waveform comes closer and its beats are pink lines in front of the
wave, with the number of the bar at every "1". The line in the middle is where things are set. `lib/grid.ts` counts the beats as `core/grids.py` does.
Everything is saved at once; "Done" leads back, with Undo in the message and an offer to move cues that stood on the old beats.

## Friends and sharing (M35, D-074)

- **Friends** (`#/friends`): one row per friend (name, songs, playlists, last update), rename, remove; "Open a
  friend's file…", "Share my library…". With no friends yet, opening a file is the main action.
- **A friend's library** (`#/friend?id=`): accent line on top and "A friend's library, only to look at" at all times. Search,
  genre, playlist, sort; all of it in the address. Nothing to play, select or edit.
- **Share** (`#/share`): left the name, genres, playlists (none ticked), "Save the file"; right "In the file" and "Left
  out", with every field and a search.
- **Shared folder:** on Share, "In a shared folder" instead of "As a file"; then the folder, its state and "Stop sharing…". On Friends:
  "New in the shared folder" with Add, a line under a friend whose file is damaged or gone, "Look now".
- **Comparing:** a friend's page has the groups All, Only they, We both, Only I, Not sure, each with its number, and the column "In my
  library". One button per song puts it on the shopping list or takes it off.
  In "Only they" that column is "Suits my library" and sorts the list: best first, with the reason (D-125).
- **Shopping list** (`#/shopping`, from Friends): Beatport and Bandcamp search per song, "Copy as text", take off with Undo, and "You have
  these now" at the end.
- **Build a set** (`#/set`, from Playlists and a playlist's menu): settings on the left, the draft on the right with its flow, start times and
  hard transitions. Per song: keep, another song here, more (first, last, earlier, later, never). "Left out" at the end.
- **Hear the transitions** (dialog; from Build a set, Suggest an order and an own playlist's menu): two songs on one time line with their volume,
  length of the blend, 8 bars earlier or later per song. Space plays, N and P change the pair, arrows move in it.
- **Start screen** (desktop app only): `desktop/page`, D-080. Every step in "Build a set" has "Hear it", not only the hard ones.
- **Samples** (`#/samples`, D-099): a map where alike sounds lie close together (point: hear, click: choose, wheel or two fingers: nearer, drag: move) and the same samples as a list (arrows: next one,
  heard at once; space: again or stop). Kinds as chips above both; the chosen sample with waveform, kind to correct, "More like this", in the desktop
  app dragging into Ableton (D-100). "A kick like in a song…" compares the kicks with a song's; "What fits a song…" lists loops near its tempo and sounds in its key, each with the reason (D-101). Kind, length and search are in the address.
- **One song as a landscape** (`#/sound?id=…`, D-104; from a song's panel, its menu and Ctrl K): click plays from there, arrows 5 seconds, with Shift 30, Page up/down a minute;
  right mouse button or buttons turn it, "From above"; whole song, 32 or 8 bars.
- **Your ear** (`#/ear`, D-108, D-111; from Review, a song's mood labels and Ctrl K): first a list of what can be taught (own questions with a name and two ends, then the guessed attributes), each with its number of answers. Then (`#/ear?for=dark`) two songs, one question. 1 and 2 listen, ← → answer, ↓ can't say, Z takes back; the next pair plays on by itself. No tempo or energy is shown: it would answer for the user. From 30 answers the result stands below.
- **Share your landscape** (`#/overview?share=1`, D-109; from the Overview and Ctrl K): a dialog with exactly what others get (`SharedLand.svelte`), what is in it, and three files: a page for any browser, a wide and a tall image. In the page every drag turns the land; the wheel and two fingers go closer.
- **Anatomy** (`#/anatomy`, with `?song=…` or any Library filter; D-106): every attribute in a ring, from the Overview, a song's menu and Ctrl K.
- **Flight** (`#/flight?playlist=…`, without it the draft of "Build a set"; D-105): a set as a way over the land of the library, with "Fly through"; from a playlist's menu and "Build a set".
- **Studio** (`#/studio`, D-083): own track and references on the left; on the right first listening (keys 1 to 6 switch while it plays), then
  what differs in words, the balance as a curve against the span of the references, loudness and width as tables.

## Yardstick (`#/yardstick`, D-115)
One song at a time: cover, waveform and "30 seconds on"; below, all genres as buttons by family, and a field that narrows them down as you type. The first choice is the main genre, the next one a second genre. Never shows what Cratewise believes. Reached from Review and the command palette.

## Did your view change? (D-119)
`#/views`, from the genre games' start page (only when there is a pair) and the command palette. Two songs that sound alike, a yes and, weeks apart, a no to the same genre; the older answer stands left. Keys: 1 and 2 listen, Y both are, N neither is, B both answers are right, S skips, Z takes back.

## Genre games (D-120)
`#/games`, reached from the Genres page and the command palette. Choose a genre, a few rounds by ear, a proposal, a decision, what it changed. A round is a field (D-127): the genres are circles that overlap, and the place of the song is the answer. Well inside is yes, near the rim only just, in the overlap anywhere between the two, said in words and also set by a slider. In "Odd one out" the odd song is pulled out of its circle. Keys: digits listen, Shift and digit chooses, 0 the song itself, Enter goes on, ↑ they all belong / none of these, ↓ can't tell, B only just, ← → between two genres, Z back.

"Can you tell them apart?" (D-131) hides name and cover: a song between two circles, ← → for one of the two, B both, ↑ neither, ↓ can't tell. The end says how many were right, which song was which, and what could follow.
