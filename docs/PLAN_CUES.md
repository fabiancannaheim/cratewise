# Plan: hot cues, memory points and loops, set in Cratewise (M34)

Status: **planned** (2026-12-27, D-065). Asked for by the user on 2026-12-27.

## 1. What the user wants

> "Setting hot cue points etc. visually in a sound wave. And these hot cue points are then
> available on the CDJ/XDJ."

This changes an earlier statement ("I don't use cue points", CLAUDE.md, D-006): until now no
tool made it comfortable. The player is an **XDJ-1000MK2**.

**C1 Set them by ear and eye.** On a large waveform: click where you want a cue, or play and
press a key at the right moment. Cues lie exactly on a beat when wanted.
**C2 See them everywhere.** The same marks in the song panel, the player, the playlist view.
**C3 Use them on the player.** After an export the hot cue buttons A to H work, with their
colours and names, as with a stick from Rekordbox.
**C4 Nothing is lost.** Undo for every change; cues survive a new analysis, a moved file and a
new export. Audio files are never changed.

## 2. What can be set

| Kind | On the XDJ-1000MK2 | In Cratewise |
|---|---|---|
| Hot cue | the buttons A to H jump there | up to 8 per song, each with a colour and a short name |
| Memory point | reached with the CUE/LOOP CALL buttons, one after the other | up to 10 per song in the first version |
| Loop | a hot cue or memory point with an end | length in beats (1/2 to 32), or both ends set by hand |

## 3. How it works on screen

A page of its own, opened from the song panel ("Set cues", key **C**), one song at a time like
Review:

- **Two waveforms.** The whole song on top; below it a large zoomed one with beat and bar lines
  that runs past a fixed middle line, as on the player. Mouse wheel or +/- zooms, dragging scrolls.
- **A to H as big coloured buttons** under it. An empty one sets a cue at the middle line, a
  filled one jumps there and plays. Keys **1 to 8** do the same; Shift + key removes.
- **Snap to the beat**, on by default. Off: exact to the millisecond. Arrow keys move the
  chosen cue by one beat, with Shift by 1 ms.
- **M** sets a memory point, **L** a loop from here with the chosen length.
- Names from a short list (Intro, Break, Drop, Vocal, Outro) or typed.
- **Next song** in the list with N, so a playlist is prepared in one go, with progress.
- Works without a mouse and without a keyboard, with undo, in both themes.

Later, not in the first version: suggested cues (intro end, break, drop, outro), always as
suggestions; importing cues from Rekordbox (now M40, docs/PLAN_REKORDBOX.md).

## 4. How it is stored

New table `cues` (its own migration): track, kind (hot / memory), slot (0 to 7), time in ms, end
in ms, beats, colour, name, dates. The cues belong to the user, so they join the daily backup.

- **Duplicates.** When a copy with cues goes to quarantine, its cues can be taken over by the
  copy that stays, if both are the same recording. The position is checked by comparing the
  sound, because an MP3 and a FLAC of one song often start a few milliseconds apart.
- **Another master or version** never takes cues over by itself.

## 5. How it gets onto the stick

Cratewise already writes the analysis files with **empty** cue lists (`anlz.cue_tags`). They get
filled. Layout from the published format description (Deep Symmetry, "Analysis Files"):

| Tag | Holds | Notes |
|---|---|---|
| `PCOB` with `PCPT` entries (56 bytes) | hot cues and memory points in two lists, the time in ms, the loop end | the older form |
| `PCO2` with `PCP2` entries (variable length) | the same, plus name, colour and loop length in beats | added for the nxs2 players: more than three hot cues, colours |

Open, to be settled before anything is written to a stick:

- Which file holds which hot cues: A to C or all eight in the older form. The description doesn't
  say; our notes in `anlz.py` only cover empty lists.
- The colour codes of Rekordbox's palette.
- MP3 files: whether the player counts time from the same first sample as we do. Our beat grid
  has the same question, so cues and grid must agree.
- Whether the player loads the hot cues by itself or needs its "Hot Cue Auto Load" setting.

The way to settle them, as for the tags on the stick (D-062): the user sets known cues in Rekordbox
on one test song and exports it to a stick. We read that stick, never write to it, and compare byte for
byte with what we would write.

**Read from the user's Rekordbox stick (2026-12-27, one song with hot cues A and B):**

- A and B stand in `PCOB` of the `.DAT` file and in `PCO2` of the `.EXT` file. The `PCOB` lists of the `.EXT` file are there but empty.
- `PCPT`: status 0, then 0x00010000, both order fields 0xffff, type 1, 0x03e8, time, 0xffffffff for "no loop".
- `PCP2` without a name is 0x58 bytes: colour code 0 with the colour itself as red, green, blue (A ff0017, B 00c4ff).
- Both lie on the grid Rekordbox wrote for the song to the millisecond.
- Later the same day with D to H, names, a 4-beat loop and a memory point: see D-075. Our bytes are the same as Rekordbox's.

## 6. Steps

| Step | What | Done when |
|---|---|---|
| C1 | Storage, API, undo, tests | cues survive a rescan, a new analysis, a move and a restored backup |
| C2 | The page: waveforms, setting, moving, colours, names, loops, keys | 10 songs prepared without reading instructions; a cue on a beat is within 1 ms of our grid |
| C3 | Marks in the song panel, player and playlists; column "Cues" and a filter "without cues" | shown everywhere without slowing the list |
| C4 ☑ | Reference stick from Rekordbox, writing the cue lists, check before the export | same bytes as Rekordbox for the same cues |
| C5 | Test on the XDJ-1000MK2 (USER_TESTS) | A to H jump to the right beat, colours and names right, loops run |

The stick without cues works on the player (2026-12-27), so nothing waits any more. C4 needs a stick from the user
with cues set in Rekordbox (section 5).

## 7. Risks

- A wrong entry could make the player refuse a song or freeze. So: cues go on a stick only with
  a switch that is off until C5 has passed, and the check before the export covers them.
- A beat grid that is off makes "snap to the beat" wrong. The page therefore shows how sure the grid is,
  and snapping starts switched off for songs with an uncertain one.
