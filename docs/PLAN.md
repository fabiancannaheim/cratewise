# Plan

## Vision

One tool that knows everything about a DJ's music library and keeps it clean: what's in
it, how good each file is, what's duplicated, what's missing, and (later) how each track
fits into a set. It runs locally, is open source, and doesn't depend on any cloud service.

## The user

A DJ with a large (tens of thousands of tracks, likely), 10+ year old library on
Windows, played through Rekordbox on CDJs. Music is on local drives and in kDrive
(Infomaniak cloud sync); a home NAS exists and should be supported. Buys mainly on Beatport and Bandcamp, digs on
Spotify. Not necessarily a programmer.

## Problems to solve (in priority order)

1. **Duplicates.** Same track as MP3 and WAV, multiple downloads, different filenames.
2. **Unknown quality.** Low-bitrate files, YouTube rips, fake lossless (upscaled MP3s
   saved as WAV/AIFF).
3. **No overview.** Hard to see what's in the library: BPM ranges, keys, formats, gaps.
4. **Messy metadata.** Missing or inconsistent artist/title/mix/label tags.
5. (Later) No consistent genre or mood system; new downloads add to the mess.

## Version 1 scope

### In

- **Library roots:** configure one or more folders to manage.
- **Scan:** find all audio files (mp3, wav, aiff/aif, flac, m4a/aac, ogg, opus),
  incrementally: new, changed, moved and missing files are detected on rescans.
- **Analyze**, per track:
  - file info: format, codec, bitrate, sample rate, bit depth, channels, duration, size
  - tags: artist, title, mix/version, album, label, year, genre, comment, catalog no.,
    artwork present, ISRC
  - audio: BPM, key (standard + Camelot), integrated loudness (LUFS), true peak, energy
  - acoustic fingerprint (Chromaprint)
  - quality: fake-lossless detection, effective bandwidth, clipping
- **Explore UI:** fast, filterable, sortable table of the whole library; track detail page
  with preview player; overview dashboard.
- **Cleanup UI:**
  - duplicate groups with a suggested keeper (changeable)
  - issue lists (fake lossless, low bitrate, missing tags, unreadable files, missing files)
  - quarantine: move selected files to a quarantine folder; full history; undo
- **Background jobs** with progress, pause/resume/cancel.
- **CLI** for scan/analyze/status (useful for scripting and debugging).
- **Cross-platform builds** (Windows, macOS, Linux) via GitHub Actions.

### Out (for now)

- Writing tags into files
- Renaming/reorganizing folders
- Genre/mood enrichment
- Rekordbox import/export
- Any online service integration
- Multi-user, remote access, cloud sync

## Roadmap after version 1

| Version | Theme | Main features |
|---|---|---|
| 1 | Know & clean | Scan, analyze, explore, duplicates, issues, quarantine/undo |
| 2 | Spotify match (in progress, docs/PLAN_V2.md) | Import Spotify playlists; match each track to own files (ISRC, else artist/title/mix + duration); show owned / missing / uncertain; export the rebuilt playlist (M3U, later Rekordbox); missing tracks as a shopping list |
| 3 | Enrich (planned, docs/PLAN_ENRICH.md, D-029) | Value layers (tag / found / own, own always wins) + review queue; identify via AcoustID + MusicBrainz + Cover Art Archive; local sound models (mood, style, instruments, arousal/valence, "sounds like"); Discogs label/catalogue/styles; own genre tree with several parents, aliases, a genre map from tags / Discogs / MusicBrainz / model styles, genre filters and a drill-down genre map (docs/PLAN_GENRES.md); mood, time-of-day & set-role labels; LLM gap filler (opt-in, paid, verified). Milestones M11–M17 |
| 3b | Play from USB (proposed, docs/PLAN_USB.md, D-036) | M18: export playlists to a USB stick the XDJ-1000MK2 reads like a Rekordbox stick (export.pdb, beatgrids, waveforms), without going through Rekordbox. Proposed right after M15 |
| 3c | Better files (accepted, docs/PLAN_UPGRADE.md, D-041) | M19 proof you can see and hear (cutoff, confidence, spectrogram, "listen above the cutoff", A/B); M20 club check (cut-off downloads, bass lost in mono, clicks, dropouts, long silences, quiet tracks; "check this playlist"); M21 upgrade loop (spot the bought file, same recording?, really better?, swap into playlists, quarantine the old one, before/after), after the whole Enrich plan |
| 3d | Cues (planned, docs/PLAN_CUES.md, D-065) | M34: set hot cues, memory points and loops on a large waveform, by ear and snapped to the beat; the export writes them, so the player's buttons A to H work without Rekordbox |
| 3e | Friends (proposed, docs/PLAN_SHARE.md, D-070) | M35: share the facts about my songs, never audio, as a file or through a synced folder; browse and compare friends' libraries |
| 3f | Sets (planned, docs/PLAN_SETS.md, D-073) | M36 choose and order songs for a set; M37 hear the transitions; M38 a page for sets, with what the player's history says was played |
| 3g | Beat grids and Rekordbox import (planned, docs/PLAN_REKORDBOX.md, D-145) | M39: correct beat grids by hand (move, first beat, tempo, changing tempo), also on the USB stick; M40: import playlists, cues, loops and grids from Rekordbox, read-only |
| 4 | Flow | Inbox folder workflow (rename, tag, dedupe, file), tag writing, Rekordbox XML playlist export (smart playlists by genre/mood/BPM) |
| 5 | Connect | Beatport/Bandcamp shopping list, further integrations (Discogs/MusicBrainz moved to version 3; writing the repaired tags is version 4) |
| 6 | Play | Set builder (M32 suggests an order for a playlist, D-061; next-track suggestions open), backup/USB sync helper |

Each roadmap item must be addable as a plugin or new module **without changing the core
data model in breaking ways**. Design version 1 with that in mind (see ARCHITECTURE.md).

## Potential things to implement later (not scheduled)

Ideas worth keeping, with no version assigned. Pick from here when planning a version.

- **kDrive / cloud online-only files.** Today (M2) they are only detected and never
  opened, so a scan can't download the cloud library by accident; they get status
  `cloud_only` and no analysis. Later: test with real kDrive Lite Sync folders, show them
  in the UI, optionally "download, analyze, free up space again" on request.
  The user doesn't need this for now (2026-12-21).

## Success criteria for version 1

- A full scan + analysis of the user's library completes without crashing, and any
  per-file failure is recorded and visible instead of stopping the run.
- Rescanning an unchanged library takes seconds to a few minutes, not hours.
- The library table stays responsive (filter/sort < 300 ms) with 50,000 tracks.
- Duplicate detection finds exact copies, same-audio/different-format copies, and
  renamed copies, and its keeper suggestion is right in the large majority of groups.
- No file is ever lost: every cleanup action can be undone from the UI.
- Runs on Windows from a downloaded build without installing Python.
