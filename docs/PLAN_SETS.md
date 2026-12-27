# Plan: DJ sets

Status: **planned** (2026-12-27, D-073), after the hot cues (M34) and sharing with friends (M35). No code yet.
Each milestone gets its own short plan with open questions before it starts.

What exists: "Suggest an order…" (M32, D-061) sorts all songs of an own playlist by tempo, key, energy and sound, in
one of four shapes. It never leaves a song out and knows no length.

## M36 Pick and order

"90 minutes, warm-up to peak, 120 to 126 BPM": Cratewise chooses songs and orders them.

- From a playlist, a genre or the whole library. Wanted length, tempo range, course of the energy.
- Pin songs (must be played, or first / last), ban songs, swap one for the next best fit.
- Says what it left out and why, and marks hard transitions; offers a bridge song from the library for them.
- The result is an ordinary own playlist, saved only after "Use this". The source playlist stays as it is.
- Honest: it knows tempo, key, energy and sound, not the crowd or clashing vocals. A first draft, not a finished set.
- Built on `core/set_order.py`; choosing is new (length as a limit, one copy per song).
- Later: drawing the energy as a curve, blocks with their own genre and mood, two or three alternatives per song.

## M37 Hear the transitions

- For two neighbours: the end of the first, straight into the start of the second, without hearing both in full.
- Uses the cues where they are set (an "Outro" and an "Intro"), else the last and first beats of the grid.
- In the suggested order, in own playlists, and with a key to go to the next transition.
- Tempo matched for listening only; files are never changed.

## M38 The Sets page

- A set: date, place, length, notes, planned order, recording. Recordings no longer sit among the songs and no
  longer count in the statistics (Cratewise suggests which files are recordings; the user decides).
- **What was really played:** players keep a history on the stick. Read it (never write it) and make a set of it.
  Not checked yet: needs a stick after a few songs on the user's XDJ-1000MK2. If it isn't usable, sets are
  filled by hand or from a playlist.
- Then: songs played often and never, pairs played before count as good neighbours in M36, "nothing I
  played at this club last time".
- Later, only after a trial on real recordings: a tracklist from a recording by comparing it with the own songs.
  Pitched and overlapping songs make this hard; no promise.

## Not planned

Mixing by itself, stems, writing to recordings or music files.

## Found on the user's sticks (2026-12-27, read only)

- Rekordbox stick: table 11 of `export.pdb` holds one row per history ("HISTORY 001" ...), table 12 the songs (song, history,
  place). Five lists, 51 songs, still there after Rekordbox opened the stick.
- Cratewise stick after a few songs that were only skipped through: both tables untouched since the export, and the songs were
  not marked green. So the player had not counted them as played. A longer session has to show whether it does.
