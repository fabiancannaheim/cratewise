# Plan: correct beat grids by hand (M39) and import from Rekordbox (M40)

Status: **M39 built** (2026-12-30, D-147), without "follow the beats"; M40 planned (D-145). Asked for by the user on 2026-12-30.

> (1) import from Rekordbox: playlists, cue points, loops and beatgrids, read-only, tested on the copy of my Rekordbox data, never the live
> folder. (2) Correcting beatgrids by hand in the waveform: move the grid, set the first beat, change or double/halve the BPM, and handle
> songs with changing tempo. The corrected grid must also end up on the USB stick.

## 1. What already exists (checked 2026-12-30)

| | There | Missing |
|---|---|---|
| Rekordbox's grids | Read from its analysis files, read-only, matched by file name and waveform (D-046); used on the stick and in "Set cues" | Not stored: read again each time. "Parts", kick and groove don't use them |
| Cues and loops | Own ones: hot cues, memory points, loops, written to the stick as Rekordbox does (M34, D-065, D-075) | No import |
| Playlists | Own ones and Spotify's; M3U8 export *to* Rekordbox | No import |
| Beat grid | Found by Cratewise: **one tempo for the whole song**. Against Rekordbox: 86 % within 10 ms, 88 % on the same "1" (196 songs) | No storing, no correcting |
| On the stick | The grid's format has a tempo for every beat, so changing tempo fits | A changed grid must be noticed, so the song's analysis is written again |

In the copy of the user's Rekordbox data (929 songs): 907 grids, **none with changing tempo**, and **no cues in the analysis files**. Cues and
playlists are only in `master.db`, which is encrypted.

## 2. Where the import reads from

- **First choice: the XML file** that Rekordbox writes itself (File → Export Collection in xml format). It has playlists with folders, hot cues,
  memory points, loops with colours, and grids as a list of tempo changes. Nothing is decrypted, and Rekordbox's own files stay closed.
- **Otherwise `master.db`**, from a copy only. That needs a decryption library and a key that isn't documented by Rekordbox. Only if the XML lacks something.
- To be checked on a real file, not assumed: the numbers for the kinds of marks, whether times in MP3s start where ours do (`mp3_offset_s`), and what smart playlists look like.

## 3. M39: beat grids by hand

**Stored for the first time.** Table `track_grids`: per song a list of sections (start, tempo, place in the bar) and where it comes from. The order:
**set by hand, then Rekordbox's, then found by Cratewise.** A new analysis never replaces a grid set by hand. One place answers "what is this
song's grid?" for the cue page, the stick, parts, kick, groove and transitions.

**On the big waveform of "Set cues",** a mode "Beat grid":

- Move the whole grid: drag, or arrow keys (1 ms, Shift 10 ms).
- "The one is here": the first beat of a bar at the middle line.
- Tempo: type it, a little faster or slower, double, halve, or tap along.
- "From here on": a new section with its own tempo and its own "one", as many as the song needs. For live drummers "follow the beats", as a suggestion only.
- A click on every beat while playing, to hear whether it fits. Undo for everything, and "Back to the found grid".

**What follows from it:** the song's BPM becomes the corrected one (its main tempo when it changes). Cues stay where they are; Cratewise offers to move
them along. Parts and groove of that song are measured again. The next export writes its analysis again without copying the song.

Done when:
- [x] A corrected grid is on the stick to the millisecond, read back from the files; a song with three tempos too.
- [x] Nothing but the user changes a grid set by hand: tested with a new analysis, a moved file, a duplicate that goes, a new export.
- [x] Everything works by mouse alone and by keyboard alone.
- [ ] The user: a song with a moved grid and one with changing tempo run right on the XDJ-1000MK2 (quantize, beat sync, loops).

## 4. M40: import from Rekordbox

Choose the file, see what it would bring, decide, done, one undo:

- **Songs** are found by their path, otherwise by file name and length (the file has no waveform). What isn't found is listed, never guessed.
- **Playlists** become own playlists in their order, with the folders in the name.
- **Cues and loops** come in where a song has none. Has it some already, both are shown and the user picks.
- **Grids** come in unless one was set by hand.
- Importing the same file again adds nothing twice. Nothing is ever written to Rekordbox.

Done when:
- [ ] Playlists, cues, loops and grids of a real export arrive complete: counts and times compared with the file.
- [x] A made-up file with every kind of mark, folders, changing tempo and Unicode paths passes in the tests; damaged and huge files are refused in plain words.
- [x] A test proves that the import opens nothing but the chosen file, and only to read.

## 5. Order

1. Finish G6 ("Over time") and hand over the installer.
2. **M39.** First, because the import needs a place to store grids, and because a wrong grid is what one hears in the club.
3. **M40.**
4. G13 (backup and restore, upgrades, the guide), so both are in before the real library starts. G9 fits in whenever Spotify's data file is there.

## 6. Needed from the user

- An XML export from Rekordbox 7, put into the *copy* folder.
- In Rekordbox: one song with changing tempo, exported to a stick, to compare our bytes with. The copy has none.

## Checked with the user's real export (2026-12-31)

Rekordbox 7.3.0, 929 songs, imported into a scratch copy of the test library:
- 894 songs found, none unsure; the 35 others are Rekordbox's own demo songs and samples, and files that are no longer in the test library.
- All four playlists with songs in the same order (three songs of 961 aren't in the library).
- 11 cues and one loop: at Rekordbox's times, less the 25 ms an MP3 starts late. The loop is 4 beats.
- 893 beat grids taken, 204 of them with more than one tempo, the most with 56 markers. All markers agree within 1.5 ms. In seven songs the first marker lies one beat later, because it would be before the first sound. One song kept the user's own grid.
- Undo left everything as before.
- Found and fixed: two of Rekordbox 7's hot cue colours became the wrong one of ours (lime green: yellow; light blue: blue). They are now matched by hue.
- Not checked: how the imported grids feel on the XDJ.

## Finding songs whose beat grid is off (planned as M42; user, 2026-12-31)

"It would also be great when cratewise detects tracks where the grid is off."

- Compare the grid with the kicks at the start, middle and end: shifted, drifting (wrong tempo by a little), half or double tempo, changing tempo.
- Only say so when the kicks are clear, otherwise "can't tell". Songs without a kick are never called wrong.
- Shown like D-155: a mark in the playlist and the Library, a list of its own, one click to the grid editor with the correction already suggested. Before an export to the stick.
- Checked with the user's 893 grids from Rekordbox (204 with several tempos), which count as right, and with the same grids moved on purpose.
