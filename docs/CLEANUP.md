# Cleanup: duplicates, issues, quarantine

**Protection (D-113):** nothing on this page happens while "Protect my files" is on, which it is from the start in the installed app.

## Principles

1. **Suggest, never decide.** Cratewise proposes; the user confirms in the UI.
2. **Never delete.** The only file operation in version 1 is *move to quarantine*, and
   *restore* from it. Emptying the quarantine is done by the user in their file manager
   (the UI has an "Open quarantine folder" button and explains this).
3. **Everything is logged before it happens** and can be undone.
4. **Be conservative.** When unsure whether two files are the same recording, show them
   as a *possible* duplicate with lower confidence, don't auto-select.

## Duplicate detection

Three kinds, from most to least certain:

| kind | rule | confidence |
|---|---|---|
| `exact` | same full-file hash | 1.0 |
| `same_audio` | fingerprint similarity ≥ threshold **and** duration within ±3 s (or ±2 %) | 0.8–0.99 from similarity |
| `same_metadata` | same `match_key` and duration within ±3 s, but no fingerprint match (or fingerprint missing) | 0.5–0.7 |

### match_key normalization

`lower(nfkd(artist)) | lower(nfkd(title)) | normalized(mix)`:
- strip accents, punctuation, `feat./ft./featuring …`, extra spaces, leading "the"
- mix normalization: empty ≡ "original mix"; keep "extended", "radio edit", "dub",
  "remix by X" distinct.
- Different mixes are **different tracks**. Never group `Original Mix` with
  `Radio Edit`, even if the fingerprint partially matches. Use duration as a guard:
  a radio edit is much shorter.

### Fingerprint matching

Comparing every pair is O(n²). Use an index:
- Bucket candidates by duration (±3 s) and by a few hashed sub-fingerprint values
  (e.g. take the first 30 values of the raw fingerprint, shifted by 16 bits, as keys).
- For candidate pairs compute bit-error similarity over the aligned overlap (allow a
  small offset search, ±few frames, for different intros/padding).
- Threshold: **0.90** similarity, tuned on the user's test copy (D-020). Different mix
  names need ≥ 0.97.

### Grouping

Union-find over all pairs found, then one `duplicate_groups` row per connected
component. Group kind = weakest link kind; confidence = minimum pair confidence.
Recompute groups on demand (job `find_duplicates`); preserve user decisions
(`keeper_source='user'`, `status='ignored'`) for groups whose membership is unchanged.

### Keeper scoring

Score each member; highest score is the suggested keeper. Show the reasons in the UI.

| factor | points |
|---|---|
| real lossless (`is_lossless` and verdict ≠ fake_lossless) | +100 |
| fake lossless | −50 (worse than an honest MP3 of the same quality, wastes space) |
| lossy bitrate | + bitrate/10 (320 → +32) |
| cutoff_hz | + (cutoff_hz − 15000)/200, min 0 |
| preferred format (configurable, default AIFF > FLAC > WAV > MP3 > others) | +10/+8/+6/+2 |
| complete tags (artist, title, mix, label, year) | +2 each |
| has artwork | +3 |
| filename matches `Artist - Title (Mix)` pattern | +2 |
| inside a configured "preferred" folder (e.g. the Beatport download folder) | +5 |
| the sound stops early (`truncated`) | −200 |
| status not present (missing/unreadable) | −1000 |

Weights live in one place in code and are configurable later. Document changes in
DECISIONS.md.

## Issue detection

The issue finder runs after analysis and on demand. Version 1 issues:

| kind | severity | rule |
|---|---|---|
| `unreadable` | problem | fileinfo failed |
| `missing_file` | warning | in DB, not on disk on last scan |
| `fake_lossless` | problem | quality verdict |
| `suspicious_lossless` | info | quality verdict `suspicious` |
| `low_bitrate` | warning | quality verdict |
| `missing_tags` | warning | artist or title empty after the tags were read (details: which fields) |
| `truncated` | problem | decoded audio < 90 % of the claimed length, minus 1 s (from the quality analyzer) |
| `quiet` | warning | ≥ 6 LU below the library's middle loudness, from 20 measured tracks on; shows the gain needed |
| `clipping` | info | clipping_ratio ≥ 10 % (D-020) |
| `bpm_mismatch` | info | tag BPM vs detected BPM disagree |
| `tiny_file` | warning | duration < 30 s (probably preview clip or broken) |
| `dropouts` | warning | 30 ms to 3 s of digital silence in loud music (M20) |
| `mono_bass_loss` | warning | below 150 Hz, left + right lose 3 dB or more (M20) |
| `long_silence` | info | 3 s inside the track or 5 s at its start (M20) |

`core/club.py` sums these up for a playlist: ready, have a look, problem. An upgrade (M21) swaps a better copy in and quarantines the old file
through the same quarantine plan.

Users can *ignore* an issue (stays ignored on recompute) or act on the track.

## Quarantine

**Location:** `config.library.quarantine_dir`, default `<first root>/_cratewise_quarantine/`.
Excluded from scanning. Inside, files keep their path relative to their root, under a
batch folder: `_cratewise_quarantine/2026-12-19_1604_dupes/<rel_path>`. That makes manual
inspection easy and restore unambiguous.

**Apply flow:**
1. UI requests a plan: `POST /api/actions/quarantine/plan {track_ids}` → returns the list of
   moves (src → dst), total size, warnings (file in use, target exists, different drive).
2. User confirms in a dialog that shows count and size.
3. `POST /api/actions/apply {plan_id}`:
   - write all moves as `action_log` rows with status `planned` (one transaction)
   - for each: move file (see ARCHITECTURE.md cross-platform moves), set row `applied`
     or `failed` with error, set track status `quarantined`
   - per-file failures don't abort the batch
4. Result summary in UI, with "Undo this batch".

**Crash safety:** on startup, look for unfinished rows (`planned`, `moving`, `restoring`; D-020). For each, check where the file
actually is (src or dst) and set status accordingly. Never leave a file in an unknown
state.

**Undo:** restore moves files from dst back to src (re-create folders as needed). If src
is occupied by a new file, don't overwrite: restore next to it with a suffix and warn.

**Tidy folders (M23, D-053):** the same plan → confirm → apply → undo flow with `action = 'tidy'`:
music moves into one main folder, by the year the file was got (the older of "created" and
"changed") or all together. `POST /api/actions/tidy/plan {target, layout, root_ids?}` lists every
move. The track keeps its row, so its values and playlists stay. A name that is taken gets a
number; places that quarantined files would return to count as taken. Only music moves; folders
that end up empty are removed, the music folders themselves never. Undo moves a file back only
if it is still that track and its old music folder is still one. Refused as main folder: a whole
drive, the quarantine, a link into a music folder, and folders scans skip.

**A group is only resolved while its keeper is there** (known as present, and the file exists),
checked in the plan and again before each file. Otherwise its copies stay (D-059).

**Resolving a duplicate group** = quarantine all non-keepers in one batch, mark group
`resolved`.

**Bulk resolve:** "Resolve all `exact` groups" and "Resolve all groups with confidence ≥ X"
buttons, always via the same plan → confirm → apply flow, showing totals first.
