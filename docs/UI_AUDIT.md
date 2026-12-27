# UI audit (2026-12-27), before the redesign

Every page of the demo library, 1280, 1440 and 1920 px wide, dark and light (132 pictures), plus the
first start and Review with thousands of rows. Judged by looking at the pictures; for Library and
Review also by reading the code. Numbers are measured at 1440 px, dark.

## The six tests

1 clear within 3 seconds · 2 one main action · 3 decide by ear · 4 instant, with undo ·
5 readable at arm's length · 6 mouse only and keyboard only. ● passes, ◐ partly, ○ fails, – doesn't apply.

| Page | 1 | 2 | 3 | 4 | 5 | 6 | Text under 13 px | What holds it back |
|---|---|---|---|---|---|---|---|---|
| Library | ◐ | ○ | ● | ● | ○ | ● | 14 % (Explore 66 %) | 16 columns of equal weight, 28 px rows |
| Track (deck) | ● | ● | ● | ● | ◐ | ● | 11 % | five tabs, technical facts next to musical ones |
| Review: details | ◐ | ○ | ◐ | ○ | ○ | ◐ | 64 % | play but no waveform; one button per field; no undo |
| Review: genres | ● | ● | ◐ | ○ | ○ | ◐ | 38 % | a table of 1,500 rows; no cover, no waveform; no undo |
| Review: recordings | ◐ | ○ | ○ | ○ | ◐ | ◐ | 25 % | can't be heard at all; differences aren't marked |
| Duplicates | ◐ | ◐ | ● | ● | ○ | ● | 79 % | three main buttons on screen; tiny type |
| Issues | ◐ | ○ | ◐ | ◐ | ○ | ◐ | 45 % | a wall of rows; ignoring has no undo message |
| Playlists | ● | ● | – | ● | ◐ | ● | 40 % | much empty space with few playlists |
| One playlist | ◐ | ◐ | ● | ● | ◐ | ● | 53 % | up to eight buttons; the chart comes before the songs |
| USB stick | ● | ● | – | ◐ | ◐ | ● | 27 % | good; warnings and fine print compete |
| Genres | ◐ | ○ | ● | ● | ○ | ◐ | 59 % | map, tree and list explain themselves only in text |
| Overview | ● | ◐ | – | – | ◐ | ● | 26 % | the good part is on top, then a long page of charts |
| Folders | ● | ● | – | ● | ○ | ● | 65 % | full paths, nearly six screens long |
| History | ● | – | – | ● | ○ | ● | 61 % | small type |
| Jobs | ◐ | ● | – | – | ○ | ● | 62 % | a log table; should be a drawer, not a page |
| Settings | ◐ | – | – | ◐ | ● | ● | 8 % | eleven sections on one long page |
| Welcome | ● | ● | – | – | ● | ● | – | the best page; keep the idea |

## The ten changes with the most impact

1. **Review as a flow:** one question at a time, large, with cover, waveform and sound.
2. **A real undo for every answer** (needs the backend, see below).
3. **One answer for many songs,** with a preview of what changes, instead of a table to tick.
4. **Text people can read:** body 16 px, nothing under 13 px, seven sizes instead of eight.
5. **Density as one setting:** Comfortable, Cozy, Compact, applied everywhere and remembered.
6. **Library rows with an anchor:** title and artist first, seven columns instead of sixteen.
7. **A listening place that is always there,** so every page can be judged by ear.
8. **One main action per page;** the rest goes into a menu or appears on hover and focus.
9. **A calmer way around:** 13 entries of equal weight become about seven. Duplicates, Issues and
   Folders move under "Clean up", Jobs and History into a drawer. Nothing is removed.
10. **Technical facts folded:** kbps, cut-off, paths and match scores one step away.

## The known problems, checked

| In the brief | Today |
|---|---|
| 40+ font sizes | Out of date: eight sizes as tokens, enforced by `npm run check`. |
| Most text under 12 px | Partly: 12 px is the most used size (76 places), 11 px is rare. Still far too small. |
| 14 px base | It is 13 px, so worse than the brief says. |
| `--row` token looks unused | The token is gone. The row height is still fixed in `TrackTable` (28) and `OwnPlaylist` (44). |
| No size or density setting | True. |
| Review in one long scroll | Fixed in M25 (tabs). The rest is true: no waveform, no keys, no undo, no progress. |
| Recordings and genres can't be played | Genres can since M24, without a cover. Recordings still can't. |
| "Accept all" without a preview | True for details. Genres ask first from 20 songs on, but show no preview. |

## Proposal: undo for Review

Today an answer overwrites what was there before, so the page can't take it back:
`values.decide` also rejects the other suggestions of a field, `genres.set_track_genre` deletes earlier
answers, and `identify.accept` replaces the file's online details.

- A migration adds `review_answers`: one row per answer, with the rows it changed as they were before.
- Every answer returns its number; `POST /api/review/undo` puts the rows back exactly, latest first.
- It works after a restart too. No music file is involved.
- `GET /api/review/questions` returns the grouped questions, so thousands of songs stay fast.

## Prototypes

`ui/prototypes/`: three working directions for Review and Library, with the demo library's sound.

    npm run demo
    node prototypes/export.mjs screenshots/prototypes
    node prototypes/build.mjs screenshots/prototypes      (then open index.html there)
    node prototypes/try.mjs screenshots/prototypes        (uses them by keyboard, takes pictures)

They are throwaway code and leave the repository once the direction is chosen.
