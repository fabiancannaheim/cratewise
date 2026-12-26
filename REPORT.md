# Report, 26 December 2026

Work without questions from 12:17 on, as you asked, with a limit of 5 hours. **M20 (club check) and
M21 (upgrade loop) are not started**; everything before them in the plan is built.
Nothing is released: `main` is untouched, no version was tagged, no paid question was sent to an AI,
and your real music library, Cratewise database and Rekordbox folder were never opened.

## What is new

| | What you get | State |
|---|---|---|
| Design | The "Deck" look you chose, with the key wheel. All charts are filters: song map, tempo, keys, genres, energy, years, moods | merged into `next` |
| Desktop app | Own window, normal installer, no browser | merged into `next` |
| M18 USB export | Playlists onto a stick for Pioneer players, without Rekordbox | merged, **not tried on a player** |
| M13 Sound models | "Sounds like this", and a song map arranged by sound | merged into `next` |
| M14 Discogs | Label, year, catalogue number and styles from the public monthly data | merged into `next` |
| M17 Moods | Mood, time of day and set role for every track, to correct by hand | merged into `next` |
| M16 AI fact search | Asks Claude for missing facts, with source and quote. Off until you add a key | merged, **no real answer seen yet** |
| Quick win | Issues shows cut-off files and tracks much quieter than the rest | merged into `next` |
| M19 Proof | A picture of the whole track, how sure the verdict is, "Only above 16 kHz", and A/B between copies | merged into `next` |

## What to try first

1. **The app** (about 10 minutes): `docs/USER_TESTS.md`, number 5. Close `cratewise serve` first.
   Installer: `dist\Cratewise_0.1.0_x64-setup.exe`. It still says 0.1.0, because 0.2.0 needs your yes.
2. **The look:** `dist\screenshots`, before and after, side by side by name.
3. **A USB stick on a real CDJ**, with a stick you can spare: number 2 in the same list.
4. **Proof with headphones:** number 9.
5. Then moods (7), sound models (6) and, if you want to spend about 20 cents, AI facts (8).

## Checked

- **Python tests:** the last full run had 839 passed, 2 skipped (they need administrator rights) and 1
  failed: a time limit missed because the PC was running two test suites at once. It now counts its
  own work instead of the clock and passes. All 13 speed tests pass.
- **Browser and accessibility tests:** all 98 pass, in both themes.
- **GitHub:** every check of the last merge (number 9) was green on Windows and Linux; one browser
  test failed afterwards on Windows, see below. The macOS checks got no
  machine and were not waited for, as you allowed.
- **Installer:** built from the current code. It checked itself, and the built app was started once
  with an empty data folder: window open and page loaded after about 8 seconds, nothing left
  running afterwards. The installer itself wasn't run on this PC.
- **Proof:** copies of 12 of your real lossless tracks, made from 128 kbps MP3s, were all called fake
  (11 clear, 1 unsure). None of the 12 originals was. Fakes made from 256 or 320 kbps MP3s are
  sometimes only "maybe", or missed when the track has little sound up high.
- **Money and safety of the AI search** were reviewed; the five problems found are fixed.

## Known problem, first thing to fix

**Quarantine can refuse a file right after "Hear the difference".** It showed up once, in the last
browser test on GitHub's Windows machine: "1 file couldn't be moved and stayed where they were". No
file is lost or damaged; trying again a few seconds later should work. Probable cause, not
proven: the new proof (M19) was still reading that file, and Windows doesn't move a file that is
being read. Likely fix: stop the reading when the comparison closes, or let quarantine wait briefly
and try again. This is in `next` and in the installer. Because of it, the pull request with this
report (number 10) is not merged.

## Not proven

- **USB export on a real player.** Built from public descriptions of the format and compared with your
  Rekordbox copy. The app's own beat grids match Rekordbox within 10 ms for 86 % of tracks, with
  the same first beat for 88 %, both for 78 %. The goal was 95 %. Where Rekordbox has a grid, the
  export uses that one.
- Exporting again to a stick **loses the play history** the player wrote on it.
- **How good the AI answers and the mood guesses are.** Only you can judge that.
- **macOS and Linux:** the tests run there on GitHub (macOS often got no machine today), but nobody has
  looked at the app or listened to it there. Sound models and USB export are untested with real files on
  macOS.
- In the installed app: the question before quitting, the Windows folder window, and logging in to
  Spotify. These need a person; they are in the checklist.
- The installer is unsigned, so Windows warns the first time. Options: `docs/SIGNING.md`.
- **The design reviewer saw the newest pages (moods, review, issues, proof) only at the end**, and I
  changed nothing after that. Still open, and worth doing: say in words when two copies sound the
  same; plainer words for broken files on Issues; a calmer Review page, where many rows look alike;
  stronger small grey text. Not followed: "the proof is cut off" (that part scrolls, and the proof
  now opens at its top) and "colours without meaning" on the song map (they are the keys).
- Guessing moods for 30,000 tracks wasn't timed.

## Good to know

- To test Discogs, 11.4 GB of its public data was read once (34 minutes); only what matched
  was kept. It found 256 of 427 test tracks.
- One new building block: `anthropic`, the official package for the AI search.
- Small updates exist for FastAPI, Typer, Svelte and Vite. Not installed: they belong in Phase 4.
- `docs/UI_PLAN.md` still describes the old look.

## Your decisions

1. **May 0.2.0 beta be published** after you have tried the app? Before that, once, you create the key
   for updates inside the app: `docs/SIGNING.md`, "Updates inside the app". Don't paste it into a chat.
2. The 19 choices I made for you are in `QUESTIONS.md`. Say the number and the letter to change one.
3. M20 needs the whole library decoded once more. When it's built, you decide when that runs.
