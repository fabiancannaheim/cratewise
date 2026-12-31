# Plan: USB export for CDJs / XDJs (M18)

Status: **built, experimental** (2026-12-26, D-036, D-039, D-046). Waiting for the hardware
test. Where this plan and D-046 differ (3.1: no `master.db`), D-046 is right.

## 1. What the user wants

> "The option to export playlists to a USB stick in a way that the XDJ-1000 MK2 can read
> it exactly the same like if it would have been exported with rekordbox."

The user plays on an **XDJ-1000MK2**. On the player they use the **beatgrid** (quantize)
and the **BPM**. Hot cues, memory points and loops follow with M34 (docs/PLAN_CUES.md).

Today (M10) the route is: Cratewise → M3U8 → import into Rekordbox → Rekordbox analyses →
export to USB. M18 removes the Rekordbox step for playlists built in Cratewise. Rekordbox
stays a supported path; it is not replaced.

**U1 Same experience on the player.** These must work as with a Rekordbox-made stick:

- the stick is recognised;
- browsing by Playlist, Artist, Album, Genre, BPM, Key and Folder;
- track info: title, artist, album, label, genre, BPM, key, duration, artwork;
- the waveform overview and the detailed scrolling waveform;
- **the beatgrid**: quantize, beat counter and beat sync behave as with Rekordbox.

**U2 Re-export.** Exporting the same or more playlists again updates the stick: only
new files are copied, and removed playlists disappear.

**U3 Safe.**
- The music library is only read.
- Only the chosen USB stick is written.
- A stick that Rekordbox made is never damaged. Either Cratewise refuses it with a clear
  message, or it adds to it only once that is proven safe (Q-U3).

## 2. What a Rekordbox stick contains (checked 2026-12-25)

| Path on the stick | What | Needed for |
|---|---|---|
| `PIONEER/rekordbox/export.pdb` | The device library: a "DeviceSQL" database file (fixed-size pages, one table per kind: tracks, artists, albums, labels, genres, keys, colours, artwork, playlist tree, playlist entries, …) | everything the player browses |
| `PIONEER/rekordbox/exportExt.pdb` | extra tables written by newer Rekordbox versions | to check what the XDJ-1000MK2 reads; probably ignored by it (Q-U2) |
| `PIONEER/USBANLZ/Pxxx/xxxxxxxx/ANLZ0000.DAT` | Per track: `PQTZ` beatgrid (every beat: bar position, time, tempo), `PWAV` (mono preview waveform), `PWV2`, `PVBR`, `PPTH` (the track's path) | beatgrid, waveform preview |
| `.../ANLZ0000.EXT` | `PWV3` (detailed mono waveform), `PWV4` / `PWV5` (colour waveforms), `PQT2`, `PSSI` (song structure, Rekordbox 6+) | the scrolling waveform |
| `.../ANLZ0000.2EX` | Newer 3-band waveforms (CDJ-3000) | not needed for the XDJ-1000MK2 |
| `PIONEER/Artwork/...` | Cover thumbnails referenced from `export.pdb` | artwork on the screen |
| `Contents/<artist>/<album>/<file>` | Copies of the audio files | playing |

**Not used:** the newer "Device Library Plus" (`exportLibrary.db`, an encrypted SQLite
for CDJ-3000 / OneLibrary). The XDJ-1000MK2 reads `export.pdb`, so that is the target.

**File system:**
- The XDJ-1000MK2 reads FAT32 and HFS+. Pioneer support says exFAT and NTFS aren't
  readable by the hardware.
- Cratewise checks the stick's file system and explains how to format it.
- Cratewise never formats a stick itself.
- FAT32 limits: files up to 4 GB, and some characters aren't allowed in names. Cratewise
  makes file names safe and keeps the real title in the database.

**Format knowledge:** reverse-engineered by Deep Symmetry (crate-digger, "Rekordbox
Export Structure Analysis") and implemented by several open-source projects:

| Project | Language | Writes | Licence | Note |
|---|---|---|---|---|
| rekordbox-pdb (fragmede) | Python, no dependencies | `export.pdb`, `exportExt.pdb` | MIT | the most direct fit; quality on hardware to verify |
| cdj-export | Rust | `export.pdb` + ANLZ (beatgrids, waveforms) | MIT | the most complete writer; a reference for ANLZ |
| rekordcrate | Rust | parse + serialize pdb, parse ANLZ | MPL-2.0 | well-tested parser |
| pyrekordbox | Python | reads/writes ANLZ; reads desktop `master.db` | MIT | for the "use Rekordbox's own analysis" path (3.2) |

The choice is made at the start of M18 after a spike (section 6). Our own writer, based
on the crate-digger spec, is the fallback. Any new dependency must install on Windows,
macOS and Linux and is recorded in DECISIONS.md.

## 3. The beatgrid: the hard part

Cratewise measures BPM (M4), but a Rekordbox beatgrid needs more: the time of the first
beat, which beat is "1" of the bar, and the tempo. If the grid is off by a few
milliseconds, quantize feels wrong. Three sources, in order of preference:

### 3.1 Rekordbox's own grid (when the user's Rekordbox already analysed the file)
- The desktop Rekordbox library (`master.db` plus its ANLZ files) already holds the
  beatgrid the user trusts, possibly corrected by hand.
- Cratewise reads it **read-only**. The file is matched by path; files moved since are
  matched by size and fingerprint. Then Cratewise copies that grid onto the stick.
- Result: exactly what Rekordbox would export.
- Notes:
  - `master.db` is an encrypted SQLite file. pyrekordbox can read it.
  - Cratewise only ever opens a **copy** of it, never the live file, while Rekordbox
    runs or not.

### 3.2 Cratewise's own beatgrid (files Rekordbox never saw)
- A new analyzer "beatgrid":
  - a constant tempo (house and techno almost always have one) from the existing BPM;
  - the phase of the first downbeat from onset strength;
  - a check of how steady the beats are.
- Tracks with a drifting tempo (live drums, old disco) get a "grid uncertain" flag, and
  the export report lists them.
- Calibrated against the Rekordbox grids of the test copy (3.1 gives the reference):
  - target: the first beat within ±10 ms, and the same bar phase, on ≥ 95 % of
    four-on-the-floor tracks;
  - tracks that miss are reported, not hidden.

### 3.3 No grid
- If neither source gives a reliable grid, the track is exported without one, like an
  unanalysed track in Rekordbox. It still plays.
- The export summary names these tracks.

Other ANLZ content:
- Waveforms come from Cratewise's own decode, as the existing overview waveform does but
  at Rekordbox's resolutions (mono preview and detail; colour from the 3-band energy).
- Cues aren't written yet (planned: docs/PLAN_CUES.md); song structure (`PSSI`) is skipped.
- Optional: copy Rekordbox's own waveforms too, if 3.1 is available.

## 4. What gets exported

- One or more playlists: Cratewise playlists (imported Spotify / CSV playlists with
  their owned files, M9–M10), later also saved filters and genre-based lists (M15).
- Tracks:
  - the file Cratewise considers best;
  - the duplicate keeper when there are copies;
  - the user's playlist decisions count.
- Metadata comes from the **shown values** (D-035: the user's own edits win), with the
  genre from the own genre tree (M15).
- Key notation is written as Rekordbox stores it. The player shows its own notation
  setting.
- The audio files are copied unchanged (no transcoding in M18).
  - The XDJ-1000MK2 plays MP3, AAC/M4A, WAV and AIFF, **not FLAC or ALAC** (to confirm,
    Q-U1).
  - Unsupported files are listed, with the option to use a playable copy from the
    duplicate group instead.
  - Transcoding to AIFF or WAV may come later.

## 5. Flow in the app

1. **Playlist page** → **Export to USB…** (or select several playlists).
2. **Pick the stick.** Removable drives are listed with name, free space and file system.
   - Wrong file system: explained, with the formatting steps.
   - A Rekordbox-made stick: refused, or "add to it" once Q-U3 is settled.
3. **Preview:**
   - N tracks and the size to copy;
   - tracks without a grid;
   - files the player can't play;
   - files over 4 GB.
4. **Export** runs as a job with progress (copying is the slow part) and can be
   cancelled. Writing goes to temporary names first, so a pulled stick never leaves a
   half-written database: `export.pdb` is written last, then renamed.
5. **Report:** "Exported 3 playlists, 128 tracks (4 without beatgrid)". A summary file is
   left on the stick (`PIONEER/cratewise-export.json`) so a re-export knows what's
   already there (U2).

## 6. Proving it works

- **Spike first** (half a day): write a stick with 3 tracks and 1 playlist using the
  candidate library, and have the user put it in the XDJ-1000MK2.
- **Reference stick:** the user exports the same small playlist with Rekordbox to a
  second stick and gives Cratewise a copy of its `PIONEER` folder (or the stick itself,
  read-only). Tests compare both with a parser: same tables, same fields, same beatgrid
  within tolerance.
- **Automated tests:**
  - round-trip: Cratewise writes, an independent parser (e.g. rekordcrate's test files or
    the crate-digger Kaitai spec) reads back, and the values match;
  - Unicode titles, 4 GB edge, FAT32 names, cancelled export, re-export.
- **Rekordbox reads it:** Rekordbox on the computer shows the stick as a device with the
  playlists (a cheap second check).
- **Acceptance on hardware (the user):** stick recognised, every browse menu works,
  waveforms, BPM and key shown, **quantize and beat sync with the grid on the expected
  beat** on a set of 20 tracks, including some only Cratewise analysed (3.2).

## 7. Where it fits

- **M18 USB export**, its own milestone; it needs no online service.
- Prerequisites: M10 (playlists to export), M11 (shown values). M15 (genres) is nice to
  have for the Genre menu.
- Order (user, 2026-12-26, Q-U4): **after M12** (Identify).
- Version: it belongs to "Play" (version 6, "backup/USB sync helper") but is pulled
  forward as M18.

## 7b. The newer stick format (planned as M41; user, 2026-12-31)

"Exporting not only to usb sticks for XDJs etc. but also to the other format that is needed for CDJ-3000 etc."

- **Which players:** Rekordbox's page names CDJ-3000X, CDJ-1500X, OPUS-QUAD, OMNIS-DUO, XDJ-AZ and XDJ-AN as needing **OneLibrary** (once "Device Library Plus"). It doesn't name the CDJ-3000 without X; as far as we know that one reads today's format. To check before building. ([FAQ](https://rekordbox.com/en/support/faq/onelibrary-7))
- **What it is:** one more file on the stick, `exportLibrary.db`, an SQLite database encrypted with SQLCipher ([description](https://pyrekordbox.readthedocs.io/en/latest/formats/devicelib_plus.html)). It lies beside `export.pdb`, so one stick can serve old and new players.
- **To settle first:** whether using the format's built-in key is allowed; a SQLCipher package with wheels for all three systems; a stick written by Rekordbox with OneLibrary to compare with; somebody with such a player for the test.

## 8. Open questions

- **Q-U1** ✔ (user, 2026-12-26) The user plays **WAV and MP3**; both play on the
  XDJ-1000MK2. Other formats (FLAC, ALAC) are listed with the "use a playable copy"
  option; no transcoding in M18.
- **Q-U2** ✔ (researched 2026-12-26; the user left it to us) The XDJ-1000MK2 (2017) is
  older than `exportExt.pdb` (Rekordbox 6) and the OneLibrary `exportLibrary.db`
  (Rekordbox 7.3). Rekordbox keeps writing `export.pdb` precisely so that older players
  keep working ([OneLibrary FAQ](https://rekordbox.com/en/support/faq/onelibrary-7)).
  So M18 writes `export.pdb` + ANLZ files only. Still to confirm in the spike: the stick
  works on the player without `exportExt.pdb`, and Rekordbox on the computer accepts it
  (if it insists on the file, write a minimal empty one).
- **Q-U3** ✔ (user) Dedicated sticks only: a regular, empty USB stick. A stick that
  Rekordbox already wrote to is refused with an explanation.
- **Q-U4** ✔ (user) **Not next.** The online milestone M12 (Identify) comes first; M18
  after it.
- **Q-U5** ✔ (user) Some files have a Rekordbox grid, others not; **Rekordbox 7** is
  installed. So both 3.1 (read Rekordbox 7's grids read-only, `master.db` via
  pyrekordbox, which supports version 7) and 3.2 (own grid analyzer) are needed.

## Sources (read 2026-12-25)

- Deep Symmetry: [crate-digger](https://github.com/Deep-Symmetry/crate-digger),
  [Rekordbox Export Structure Analysis](https://deepsymmetry.org/cratedigger/Analysis.pdf),
  [export.pdb Kaitai spec](https://github.com/Deep-Symmetry/crate-digger/blob/main/src/main/kaitai/rekordbox_pdb.ksy).
- Writers: [rekordbox-pdb (Python)](https://github.com/fragmede/rekordbox-pdb),
  [cdj-export (Rust)](https://github.com/faboweb/cdj-export),
  [rekordcrate](https://github.com/Holzhaus/rekordcrate),
  [rekordlib](https://github.com/acrilique/rekordlib).
- ANLZ tags: [pyrekordbox analysis file format](https://pyrekordbox.readthedocs.io/en/stable/formats/anlz.html).
- XDJ-1000MK2 file systems: [Pioneer DJ product news](https://www.pioneerdj.com/en-us/news/2016/xdj1000mk2-digital-dj-player-for-rekordbox/),
  [rekordbox USB export](https://rekordbox.com/en/support/usb-export),
  [AlphaTheta USB notice](https://alphatheta.com/en/information/important-notice-for-customers-using-usb-devices-with-our-dj-equipment/).
