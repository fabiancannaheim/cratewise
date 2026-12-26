# Plan: better files: proof, club check, upgrades (M19–M21)

Status: **accepted, scheduled after Enrich** (2026-12-26, D-041; the user's answers in
section 8). Docs only: no code yet.

## 1. What the user wants

From the user (2026-12-26), in their words, shortened:

1. **Close the upgrade loop.** Bad files can already become a shopping list. What's
   missing is the step after buying: Cratewise spots the new file, confirms it's the same
   recording, checks that it's really better, swaps it into the playlists and quarantines
   the old one. Before and after: "38 tracks upgraded, 0 fakes left".
2. **Proof you can see and hear.** DJs won't delete files because of a label. Next to
   each verdict: the frequency cutoff, a confidence, and a button that plays **only the
   sound above the cutoff**. A real lossless file has hi-hats and air up there; a fake has
   almost nothing.
3. **"Will this sound bad in a club?"**, beyond bitrate:
   - cut-off downloads (already detected, not yet an issue type: a quick win);
   - bass that disappears in mono (many clubs play mono; needs stereo analysis, today
     quality is analysed in mono);
   - clicks, dropouts and long silences;
   - tracks much quieter than the rest of the library.

Version families (original, extended, radio edit, remixes grouped under one song) were
planned too and **dropped by the user** on the same day.

## 2. What exists today (checked 2026-12-26)

| Piece | Where | State |
|---|---|---|
| Cutoff + verdict (`ok` / `low_bitrate` / `fake_lossless` / `suspicious` / `unknown`) | `quality` analyzer, ANALYSIS.md | no confidence value; mono 44.1 kHz decode |
| Cut-off download (`extra.truncated`) | `quality` analyzer | a warning only, **not an issue** |
| Loudness (LUFS, peak, clipping ratio) | `loudness` analyzer | `clipping` issue exists; no "quiet" issue |
| Average spectrum with the cutoff line | drawer (`Spectrum.svelte`) | computed on request |
| Duplicates (same audio, same mix) + keeper scoring | CLEANUP.md | different mixes are kept apart on purpose |
| Shopping list from quality issues and missing playlist songs | M10, D-034 | no link back when the purchase arrives |
| Playlists rebuilt from Spotify, M3U export and refresh | M9–M10 | point at track ids |
| Quarantine with undo | M6 | the only way files are touched |

## 3. Proof you can see and hear (M19)

### 3.1 On every quality verdict
- **Cutoff** in kHz, and what it usually means ("16 kHz: typical of a 128 kbps MP3").
- **Confidence** (new, 0–100 %, three words: *clear*, *likely*, *unsure*). It comes from
  what the analyzer already measures:
  - how sharp the cliff is (dB drop per kHz at the cutoff);
  - how far the music below sits above the floor above (≥ 20 dB today);
  - whether the cliff is the same in every part of the track (new: the decode is split
    into 6 parts and each is checked; a real cliff is in all of them, a quiet outro
    isn't a cliff);
  - what the file claims (a FLAC cut at 16 kHz is clearer than an MP3 at 19 kHz).
  A low confidence never raises a "problem": it's shown as "unsure, have a listen".
- **Picture:** the spectrum the drawer already has, plus a **spectrogram** (time ×
  frequency, as an image): a fake shows a hard flat ceiling through the whole track,
  a real file has hi-hats reaching to the top. Rendered on the server from the decode
  (PNG, cached in the artwork cache folder).

### 3.2 "Listen above the cutoff"
- A button next to the verdict plays a 20-second excerpt (the loudest part of the track)
  **high-passed just below the frequency in question**:
  - for a fake-lossless check: above 16 kHz (or 1 kHz below the measured cutoff);
  - boosted (+20 dB, with a limiter so it never blasts) because air is quiet;
  - **sent as WAV, never MP3**: an MP3 encoder would itself cut the highs and destroy
    the evidence.
- **A/B switch:** the same excerpt unfiltered, to hear what is being filtered.
- On a duplicate card or an upgrade (section 5): **A/B between the two copies**, same
  excerpt, same filter, so the difference is heard rather than read.
- Server: `GET /api/tracks/{id}/proof.wav?above=16000&start=…` built with ffmpeg
  (`highpass` several poles, `volume`, `alimiter`), streamed, nothing written to the
  library.
- Player: plays through the existing player with a "proof" badge, so it can't be mixed
  up with the real track.

## 4. Club check (M20)

> Built differently in places, see D-055: no `clicks`, dropouts are a warning, no new columns.

Every check becomes an **issue type** (Issues page, filters, ignore) and feeds one summary
per track: **club-ready** / **have a look** / **problem**, with the reasons. A playlist
gets a **"Check this playlist"** button (and the USB export, M18, shows the same check
before writing a stick).

| Issue kind | Severity | Rule (thresholds calibrated on the test copy) | Needs |
|---|---|---|---|
| `truncated` | problem | decoded audio < 90 % of the length the file claims, minus 1 s (already measured) | nothing new: **quick win** |
| `mono_bass_loss` | warning (Q-B4: not sure whether clubs run mono, so never "problem") | below 150 Hz, the mono sum (L+R)/2 loses ≥ 3 dB against the stereo energy, or the low-band L/R correlation is < 0.2 | stereo analysis |
| `dropouts` | problem | stretches of digital silence (exact zeros, or below −90 dBFS) of ≥ 30 ms inside the music, not at the start or end | full decode |
| `clicks` | warning | isolated sample jumps: high-passed first difference > 12 × the local level, too short to be a drum hit; ≥ 3 in a track (each listed with its time) | full decode |
| `long_silence` | info | a gap ≥ 3 s inside the track (hidden track, broken edit); leading or trailing silence ≥ 5 s | full decode |
| `quiet` | warning (Q-B5: no auto gain in use) | integrated loudness ≥ 6 LU below the library median; shows the gain needed ("+7 dB") so it can be set on the mixer | nothing new |

- **Times are clickable**: "click at 3:41" starts the player there.
- **Stereo analysis:** one extra output from the same ffmpeg run that decodes the track
  today: the two channels low-passed and resampled to 2 kHz (tiny), so the cost is a
  few percent more decode time, not a second decode. A new analyzer `stereo` (version 1)
  stores `mono_loss_db`, `low_correlation`, and `width` (whole band, for later).
- **Full-length checks:** dropouts and clicks must see the whole track; the decode limit
  (600 s, DJ mixes) stays, and longer files are marked "checked the first 10 minutes".
- **Re-analysis:** adding the stereo output and the new checks means decoding the
  library once more as a background job. Estimate for 2,500 tracks: about the time of
  the first audio analysis (to be measured; the user decides when it runs).

## 5. Upgrade loop (M21)

### 5.1 Wanted upgrades
- Every quality or club problem can be turned into a **wanted upgrade** ("I'll buy a
  better copy"): from the issue, the duplicate card, the shopping list, or in bulk.
  The shopping list (M10) gains a section "Upgrades", with Beatport / Bandcamp search
  links as today.
- Stored as `upgrades` rows (section 6) with what was wrong and the "before" numbers.

### 5.2 Spotting the new file
- **Where bought files land (Q-B2: both):** straight into a library folder, or a
  downloads folder first. Spotting works for any folder Cratewise scans, so a downloads
  folder is simply added as a library folder in Settings. A new file is never moved by
  the upgrade; the upgrade screen shows where it is.
- After every scan, new files are checked against the open wanted upgrades (also when
  the user didn't mark anything: any new file that is a better copy of an existing bad
  one counts, the user's plan to re-download Beatport purchases is exactly this case).
- **Same recording?** The same rules as duplicates, never looser:
  - fingerprint similarity ≥ 0.90 and duration within ±3 s (or ±2 %), **and** the same
    mix (`match_key` mix part): a radio edit never "upgrades" an extended mix; both
    stay, as different versions;
  - or the same ISRC plus a duration within ±3 s;
  - anything weaker is asked, not assumed.
- **Really better?** All of these:
  - its own verdict is `ok` with *clear* or *likely* confidence (a "lossless" purchase
    that turns out fake is flagged: "the new file is a fake too", and the wanted
    upgrade stays open);
  - higher real bandwidth (cutoff) or lossless where the old one was lossy;
  - not truncated, no dropouts or clicks the old one didn't have;
  - similar loudness (a much quieter "upgrade" is shown, not silently accepted).
- Proof (section 3) is right there: A/B of both copies, above the cutoff.

### 5.3 Swapping it in (after the user confirms)
One screen: **"Upgrades ready: 38"**, each row before → after ("MP3 128, cutoff 16 kHz →
WAV, full range"), with A/B buttons. **Apply** does, as one undoable batch:
1. **Playlists:** every Cratewise playlist item (Spotify-matched, M9) pointing at the old
   file points at the new one; exported M3U files are refreshed as today (M10); the
   next USB export (M18) takes the new file.
2. **What the user set moves along:** own values (value layers, D-035), genres and
   labels set by the user, playlist decisions, identification (M12). Nothing is written
   into the audio files (v1 rule).
3. **Duplicates:** the new file becomes the keeper of the group.
4. **The old file goes to quarantine in the same confirmation** (Q-B3 default) through
   the normal quarantine plan (count, size, confirm). Quarantine is the safety net: the
   file is moved into the quarantine folder, not deleted, and undo restores the file
   **and** the playlist pointers. A per-row switch "keep the old file for now" leaves it
   in place (marked as replaced) for a later quarantine.
- Rekordbox's own playlists aren't touched (Cratewise never writes to Rekordbox); the
  re-exported M3U / USB stick carries the new file.

### 5.4 Before and after
- A small report on the Overview and after each batch: "38 tracks upgraded · fakes:
  41 → 0 · low bitrate: 120 → 82 · club problems: 17 → 3", from a daily snapshot of the
  issue counts (`quality_snapshots`).
- History keeps every upgrade with its before/after numbers.

## 6. Data model sketch (migrations when the milestones start)

- `tracks`: `quality_confidence REAL`; new analyzer columns `mono_loss_db REAL`,
  `low_correlation REAL`, `dropouts INTEGER`, `clicks INTEGER`, `silence_s REAL`
  (details with times in the analysis `extra`).
- `upgrades(id, old_track_id, new_track_id NULL, reason, status, before_json,
  after_json, created_at, found_at, decided_at, batch_id NULL)`; status: `wanted`,
  `found`, `not_same`, `not_better`, `ready`, `applied`, `dismissed`.
- `quality_snapshots(day, counts_json)`.

## 7. Order (decided, Q-B1)

| Milestone | Content | Why here |
|---|---|---|
| **Quick win** (any time, ~1 hour) | `truncated` issue type + `quiet` issue type from existing data | no new analysis needed |
| **M19 Proof** | confidence, spectrogram, "listen above the cutoff", A/B | trust first: it's what makes users act on verdicts |
| **M20 Club check** | stereo analyzer, dropouts / clicks / silences, club-ready summary, "check this playlist", USB export check | the upgrade check (5.2) uses these |
| **M21 Upgrade loop** | wanted upgrades, spotting, verifying, swap + quarantine, before/after | needs M19 + M20 |

All of it, the quick win included, comes **after the whole Enrich plan** (M13 sound
models, M14 Discogs, M16 LLM, M17 labels) and M18 USB export.

## 8. The user's answers (2026-12-26)

- **Q-B1** Order: after the whole Enrich plan, quick win included.
- **Q-B2** Bought files land in both places (library folder or downloads folder): spot
  them in any scanned folder (5.2).
- **Q-B3** The user wasn't sure what this changes. Explained: quarantining in the same
  step is one click and still undoable (quarantine moves, it doesn't delete); keeping it
  for later means two copies until the user cleans up. Default: same confirmation, with
  a per-row "keep for now" (5.3). Can be changed when M21 starts.
- **Q-B4** Mono or stereo clubs: unknown, so `mono_bass_loss` stays a warning.
- **Q-B5** Auto gain isn't used, so `quiet` is a warning with the gain needed.
- **Q-B6** No online lookup of versions not owned (moot: version families dropped).
- **Q-B7** Yes, a Spotify radio edit may be replaced by the owned extended mix. This is
  already how playlist matching works (PLAN_V2.md, "owned (other edit)"); kept as is.
