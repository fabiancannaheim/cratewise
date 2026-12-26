# Plan: better files: proof, club check, upgrades, version families (M19–M22)

Status: **proposed** (2026-12-26, D-041). Docs only: no code yet.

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
4. **Version families.** The original, extended mix, radio edit and remixes grouped under
   one song, so questions like "where do I only own the radio edit?" have an answer.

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
| Identification (MusicBrainz recording + release) | M12 | gives the work and remix relations for families |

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

Every check becomes an **issue type** (Issues page, filters, ignore) and feeds one summary
per track: **club-ready** / **have a look** / **problem**, with the reasons. A playlist
gets a **"Check this playlist"** button (and the USB export, M18, shows the same check
before writing a stick).

| Issue kind | Severity | Rule (thresholds calibrated on the test copy) | Needs |
|---|---|---|---|
| `truncated` | problem | decoded audio < 90 % of the length the file claims, minus 1 s (already measured) | nothing new: **quick win** |
| `mono_bass_loss` | warning | below 150 Hz, the mono sum (L+R)/2 loses ≥ 3 dB against the stereo energy, or the low-band L/R correlation is < 0.2 | stereo analysis |
| `dropouts` | problem | stretches of digital silence (exact zeros, or below −90 dBFS) of ≥ 30 ms inside the music, not at the start or end | full decode |
| `clicks` | warning | isolated sample jumps: high-passed first difference > 12 × the local level, too short to be a drum hit; ≥ 3 in a track (each listed with its time) | full decode |
| `long_silence` | info | a gap ≥ 3 s inside the track (hidden track, broken edit); leading or trailing silence ≥ 5 s | full decode |
| `quiet` | info | integrated loudness ≥ 6 LU below the library median (Rekordbox's auto gain helps, but an old or bad master is often the reason) | nothing new |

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
- Stored as `upgrades` rows (section 7) with what was wrong and the "before" numbers.

### 5.2 Spotting the new file
- After every scan, new files are checked against the open wanted upgrades (also when
  the user didn't mark anything: any new file that is a better copy of an existing bad
  one counts, the user's plan to re-download Beatport purchases is exactly this case).
- **Same recording?** The same rules as duplicates, never looser:
  - fingerprint similarity ≥ 0.90 and duration within ±3 s (or ±2 %), **and** the same
    mix (`match_key` mix part): a radio edit never "upgrades" an extended mix, it
    joins its version family instead (section 6);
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
4. **The old file goes to quarantine** through the normal quarantine plan (count, size,
   confirm; undo restores the file **and** the playlist pointers).
- Rekordbox's own playlists aren't touched (Cratewise never writes to Rekordbox); the
  re-exported M3U / USB stick carries the new file.

### 5.4 Before and after
- A small report on the Overview and after each batch: "38 tracks upgraded · fakes:
  41 → 0 · low bitrate: 120 → 82 · club problems: 17 → 3", from a daily snapshot of the
  issue counts (`quality_snapshots`).
- History keeps every upgrade with its before/after numbers.

## 6. Version families (M22)

### 6.1 What a family is
One song (the "work") and all its versions: original mix, extended, radio edit, dub,
instrumental, VIP, re-edit, live, acapella, and **remixes by others**. A family is not a
duplicate group: duplicates are the *same* version twice; families hold *different*
versions. A file can be in one family; a family can have one member.

### 6.2 How versions are recognised (strongest first)
1. **MusicBrainz** (when identified, M12): recordings of the same work, and "remix of" /
   "edit of" relationships between recordings.
2. **Names:** same original artist + same base title, with the version taken from the mix
   (`split_mix`, M11): "Extended Mix", "Radio Edit", "Dub", "X Remix" (remixer = X), …
   Remixes often carry the remixer as artist: the original artist found in the title or
   mix ("Song (X Remix)" by "Original Artist") or in the remixer field.
3. **Sound:** a partial fingerprint match with an offset (an extended mix contains the
   radio edit, shifted by its longer intro) supports a name match; on its own it's only
   a suggestion (samples and bootlegs share audio too).
- Same title by an unrelated artist (a cover, or just the same name) is **never** grouped
  without evidence from 1 or 3.
- The user can split, merge, move a file and rename a family; their word wins and
  survives recomputes (like genres, D-037).

### 6.3 Versions you don't own
- From MusicBrainz (other recordings of the work) and later Beatport / Spotify, a family
  also lists **known versions not in the library**, marked as such, with search links.
- That answers "where do I only own the radio edit?": families where the owned versions
  are all radio edits and an extended or original mix is known.

### 6.4 In the app
- **Library:** "Group by song" shows one row per family, expandable to its versions;
  filters "only radio edit owned", "3+ versions", "remixes of songs I own".
- **Drawer:** "Other versions" with owned ones (format, length, quality) and known
  missing ones (search links, "add to shopping list").
- **Playlist matching (M9):** a Spotify playlist often has the radio edit; when only the
  extended mix is owned, the match says so ("you have the Extended Mix") and the
  rebuilt playlist can use it (the user's choice per playlist).
- **USB export / sets later:** prefer the extended mix for DJ use (setting).

## 7. Data model sketch (migrations when the milestones start)

- `tracks`: `quality_confidence REAL`; new analyzer columns `mono_loss_db REAL`,
  `low_correlation REAL`, `dropouts INTEGER`, `clicks INTEGER`, `silence_s REAL`
  (details with times in the analysis `extra`).
- `upgrades(id, old_track_id, new_track_id NULL, reason, status, before_json,
  after_json, created_at, found_at, decided_at, batch_id NULL)`; status: `wanted`,
  `found`, `not_same`, `not_better`, `ready`, `applied`, `dismissed`.
- `quality_snapshots(day, counts_json)`.
- `version_families(id, name, artist, base_title, mb_work NULL, created_by)`,
  `version_members(family_id, track_id, kind, remixer, confidence, source,
  user_decision)`, `known_versions(family_id, title, mix, kind, length_s, mbid,
  source, links_json)`.

## 8. Order (proposal)

| Milestone | Content | Why here |
|---|---|---|
| **Quick win** (any time, ~1 hour) | `truncated` issue type + `quiet` issue type from existing data | no new analysis needed |
| **M19 Proof** | confidence, spectrogram, "listen above the cutoff", A/B | trust first: it's what makes users act on verdicts |
| **M20 Club check** | stereo analyzer, dropouts / clicks / silences, club-ready summary, "check this playlist", USB export check | the upgrade check (5.2) uses these |
| **M21 Upgrade loop** | wanted upgrades, spotting, verifying, swap + quarantine, before/after | needs M19 + M20 |
| **M22 Version families** | families, known versions, group-by-song, "only radio edit" | uses M12 data; independent of M19–M21 |

Proposed after M18 (USB export). The remaining Enrich milestones (M13 sound models, M14
Discogs, M16 LLM, M17 labels) come after, unless the user prefers otherwise (Q-B1).

## 9. Open questions for the user

- **Q-B1** Order: M19–M22 right after M18, before the rest of Enrich (M13, M14, M16,
  M17)? And should the quick win go in right away?
- **Q-B2** Where do bought files land: straight into a library folder, or a downloads
  folder first? (A watched "inbox" is version 4; until then a scan picks them up.)
- **Q-B3** After an upgrade, quarantine the old file in the same confirmation, or keep
  it for a while and quarantine it later?
- **Q-B4** Club check strictness: do the clubs you play run in mono, or stereo? (Sets the
  severity of `mono_bass_loss`.)
- **Q-B5** "Quiet": do you rely on Rekordbox's auto gain? If so, `quiet` stays *info*.
- **Q-B6** Version families: should versions you **don't** own be looked up online
  (MusicBrainz now, Beatport later) and listed, or only owned files grouped?
- **Q-B7** When a Spotify playlist has the radio edit and you own the extended mix, use
  the extended one in the rebuilt playlist by default?
