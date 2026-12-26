# Plan: Enrich (roadmap version 3, with the database part of version 5)

Status: **accepted**; M11 and M12 built (D-035, D-038). Q3 and Q11 answered
(2026-12-26, see section 14); the rest is open.
Decision record: D-029. Milestones M11–M16 (section 13, MILESTONES.md).
No code, migrations or dependencies exist for this yet.

## 1. What the user wants (requirements)

For every track, Cratewise fills in as much missing information as it can **reliably**
find, from three kinds of source:

1. **Music databases, for facts.**
   - AcoustID identifies the recording from its fingerprint.
   - MusicBrainz supplies title, artist, album, date, label, ISRC and credits.
   - Cover Art Archive supplies artwork.
   - Discogs supplies label, catalogue number, genres and styles.
2. **Local audio models, for the sound.**
   - Mood, arousal/valence, danceability, vocal or instrumental, genre/style and
     instruments.
   - Each track's embedding is kept, so classifiers can be added later without decoding
     again, and "tracks that sound like this" works.
3. **An LLM with web search, for the gaps only.**
   - Obscure releases, background, samples used, and conflicts between sources.
   - It never guesses audio values (BPM, key, energy, mood, style by sound).

The user reviews doubtful results in the UI. **The user's own values always win and are
never overwritten.**

Constraints:
- **Online features** are optional and off by default; Cratewise stays fully useful
  without internet or AI (D-002). Each service is switched on separately.
- **Models** run through `onnxruntime`, not the Essentia Python package (Windows first,
  D-007).
- **Results** are stored in the database only. Tag writing stays in version 4.
- **Already done** and not planned again: loudness, BPM, key and energy (M4). Arousal is
  new and kept separate from energy (section 8).

R1–R12, the acceptance rules every milestone below must keep:

| # | Rule |
|---|---|
| R1 | Nothing goes online unless that service is switched on; with all off, no network request is made (a test checks this). |
| R2 | A user value is never changed by any job, re-run, rescan or resolve. |
| R3 | Every value not read from the file has a source, a confidence, a date, and (web findings) a link plus the quoted text. |
| R4 | Doubtful results go to a review queue; nothing doubtful is shown as fact. |
| R5 | No audio values from the LLM; any such field in its answer is dropped. |
| R6 | Every online job can stop at any time and resumes where it stopped. |
| R7 | Rate limits are kept per service, even across restarts and parallel jobs. |
| R8 | Keys are never stored in the database, the repo, logs or error reports. |
| R9 | A cost estimate is shown and confirmed before every paid (LLM) run; a spending limit stops it. |
| R10 | Web page text is data, never instructions (section 10.5). |
| R11 | All found values can be removed per source ("forget everything from Discogs"). |
| R12 | The user can see exactly what was sent where (request log, section 11). |

## 2. Order and roadmap

**Finish first (before M11):**
1. **The user's open checks.** M4 Rekordbox spot-check, M6 resolve/undo on the test copy,
   **M7 first release and real-library run**, M8 Spotify login, M9 playlist check.
   The real-library run matters most: the scale numbers in section 12 and the
   identification rules in section 6 need a real fingerprinted library to be checked.
2. **U5–U7 (UI plan).** The review queue (M11) reuses the comparison-card pattern from
   U5 and the issue groups from U5/U6.
3. **M10 (export + missing list)** completes version 2, the user's top priority (D-014).
   Enrichment then makes playlist matching better (ISRCs from MusicBrainz).

**Then version 3 "Enrich", in this order:**

| Milestone | What | Online? | Why here |
|---|---|---|---|
| M11 | **Value layers + review queue**: the data model of section 3, editing own values, the review UI, "forget source" | no | Everything else writes into it. Also gives the user value editing and "label locking" from the old v3 scope. |
| M15 | **Own genre tree** (PLAN_GENRES.md): hierarchy with several parents and aliases, the genre map with the file-tag source, filters, genre map view and genre pages | no | Right after M11 (user, Q-G1): works with file tags alone; each later milestone adds its mapper. |
| M12 | **Identify**: AcoustID + MusicBrainz + Cover Art Archive | yes, opt-in | Biggest win: facts and ISRCs for the whole library, which helps duplicates and Spotify matching. |
| M13 | **Sound models**: onnxruntime, model download, embeddings, mood/style/instrument heads, arousal/valence, "sounds like" | no (one download) | Offline and needed for the old v3 mood/time-of-day labels. |
| M14 | **Discogs**: label, catalogue number, genres/styles | yes, opt-in | Fills what MusicBrainz lacks for electronic music. |
| M17 | **Mood, time-of-day and set-role labels** (PLAN_GENRES.md section 8), from rules over M13 outputs and the user's corrections | no | Needs M13's mood outputs. |
| M16 | **LLM gap filler** | yes, opt-in, paid | Last: costs money, least reliable, only useful once the databases have had their turn. |

**Roadmap changes** (PLAN.md):
- Version 3 becomes "Enrich" with M11–M16.
- Version 5 "Connect" keeps only the Beatport/Bandcamp shopping list (and later
  integrations). Its Discogs/MusicBrainz tag repair moves to version 3, except writing
  tags, which stays in version 4.

## 3. Where values live

### 3.1 The problem
- Analyzers rewrite the `tracks` columns they own on every re-run, and so does `tags`
  on rescan.
- A value found online, or typed by the user, can't live in those columns: the next
  rescan would erase it.

### 3.2 Three layers per field
1. **Tag**: what the file says. Stays in the existing `tracks` columns, owned by the
   `tags` analyzer, unchanged.
2. **Found**: values from sources, with provenance, in a new table `track_values`.
   Many rows per field are allowed (MusicBrainz says X, Discogs says Y).
3. **User**: in the same table with `source = 'user'`. Never written by a job.

`track_values`, proposed migration (written in M11):

| column | meaning |
|---|---|
| track_id | the file (FK, cascade) |
| field | `artist`, `title`, `mix`, `album`, `label`, `catalog_no`, `year`, `release_date`, `isrc`, `genre`, `style`, `remixer`, `composer`, `artwork`, `mood_*`, `arousal`, … (closed list in code) |
| value | text or JSON (lists such as styles) |
| source | `user`, `musicbrainz`, `discogs`, `acoustid`, `caa`, `model:<name>@<version>`, `llm:<provider>/<model>` |
| source_ref | e.g. recording MBID, Discogs release id, model file hash |
| confidence | 0–1 (section 6.4 for databases; model probability; LLM: our verification result, never the model's self-rating alone) |
| status | `auto` (accepted by rule), `review` (waiting for the user), `accepted`, `rejected` |
| url, quote | web findings: the page and the exact supporting text |
| fetched_at | when it was found |
| inherited_from | track id it came from on a duplicate resolve (section 7), so undo can remove it |

Raw service answers are cached separately in `ext_cache(source, key, fetched_at, status,
body_zlib)`, keyed by MBID, Discogs id, fingerprint hash or ISRC. They are shared by all
files that point to the same recording, and re-deriving values never needs the network.

### 3.3 Which value is shown
Per field, the first that exists wins:

1. **user** value;
2. **tag** value, if not empty and not junk (junk list: "Unknown Artist", "Track 01",
   "www.…", Beatport id numbers as title, …);
3. **found** value with `status` auto or accepted, ordered by source priority per field
   (identity fields: MusicBrainz > Discogs > LLM; label/catalogue: Discogs > MusicBrainz >
   LLM; genre/style: resolved through the own genre tree, PLAN_GENRES.md 3.1);
4. nothing.

**Conflicts** (a non-empty tag disagrees with an accepted found value) don't change the
display. They become a review item: "Tag says *Original Mix*, MusicBrainz says *Extended
Mix*". The user's pick becomes a user value.

**Built differently in M11 (D-035):** the tag layer moved to `tag_*` columns and the
shown values stay in the familiar `tracks` columns, so no `track_display` join is needed.
Accepted suggestions rank above the tag. The original idea, for reference:

**Speed:** the result is materialized in a table `track_display` (one row per track; the
shown value plus its source for every display field). It is recomputed for a track
whenever its tags, found values or user values change. The library table, filters and
sorting read it with one join, like today.

### 3.4 Who uses which layer
- **Library table, filters, sort, Overview:** the shown value. A small source marker per
  cell (tag / MusicBrainz / you / model) appears on hover and in the drawer.
- **Search (FTS):** indexes the shown value and the tag value, so searching for the old,
  wrong tag text still finds the track.
- **Duplicates:**
  - Fingerprints stay the main signal.
  - The metadata `match_key` uses the shown artist/title/mix.
  - The same recording MBID on two files is a new strong signal (confirms a group;
    never splits one).
  - A group's suggested keeper doesn't change because of enrichment alone.
- **Playlist matching (D-024):**
  - ISRCs from all layers count (a recording can have several ISRCs, so a file can have
    several).
  - Artist/title/mix are matched against both the shown and the tag value. Enrichment
    can add matches, never remove a match the user made.
- **Tag writing (v4):** will write the shown values, after the user confirms.

## 4. Fingerprint format (checked 2026-12-25)

What AcoustID's lookup wants ([web service docs](https://acoustid.org/webservice)):
- **Parameters:** `client` (application key), `duration` ("duration of the whole audio
  file in seconds"; examples are whole numbers) and `fingerprint`.
- **Compressed fingerprint:** what `fpcalc` prints without `-raw`.
- **`meta`:** asks for recordings, releases, release groups etc.
- **Gzip:** gzip-compressed POST bodies are supported and preferred.
- **One fingerprint per lookup;** batching is documented only for submissions.
- **Limit:** at most 3 requests per second, and the service may slow clients down at
  busy times.
- **User key from 1 January 2027:** "from 1 January 2027 they require one" (a user key,
  `user=` or the `Acoustid-User-Key` header). Without it, lookups are refused with error
  21.

What we have:
- The raw Chromaprint values of the first 120 s (`-length 120`, default algorithm).
- `duration_s` of the whole file, from `fileinfo`.
- 120 s is also fpcalc's default length, so the fingerprint covers exactly what AcoustID
  expects.

How to get there without decoding again:
- **Compression.** The compressed form is a lossless re-encoding of the raw values,
  checked in [fingerprint_compressor.cpp](https://github.com/acoustid/chromaprint/blob/master/src/fingerprint_compressor.cpp)
  and [chromaprint.h](https://github.com/acoustid/chromaprint/blob/master/src/chromaprint.h):
  - Header: 1 byte algorithm (default TEST2 = id 1), then 3 bytes count (big-endian).
  - XOR delta between neighbours; set-bit gaps packed as 3-bit "normal" values, with 5-bit
    "exceptional" values for gaps ≥ 7.
  - URL-safe base64 without padding.

  A 30-line Python encoder gave **exactly** fpcalc's output on 5 of 5 test-library files
  (scratch experiment, 2026-12-25). So the stored BLOBs can be turned into lookup strings
  with no audio work at all.
- **Small difference.** Our stored values are made from our own decoded and resampled
  audio, not by fpcalc reading the file. Compared with `fpcalc -raw <file>`, 8 of 8 test
  tracks had the same length but **1–3 % of bits differ**. That corrects ANALYSIS.md,
  which said "the same result". AcoustID matching is built for fingerprints of different
  encodes of a recording, so this should not matter. **Open question Q1** (check during
  M12): look up 50 tracks both ways and compare the results.
- **Fallback, if it does matter.** Running `fpcalc` directly on the file takes **~0.2 s
  per track** here: it decodes only the first 120 s. That is 7 min for 2,000 tracks, or
  about 25 min for 30,000 with 4 in parallel, so still no full decode.
- **Duration.** Send `round(duration_s)` of the whole file.

## 5. Identification flow (M12)

1. **Group.** Same compressed fingerprint (hash), or the same duplicate group with
   identical content hash, gives one lookup.
2. **AcoustID lookup:** `meta=recordings releases releasegroups compress`. The result is
   candidates (recording MBID, score, title, artists, length, releases).
3. **MusicBrainz lookups** for the best candidates only:
   - `recording/<mbid>?inc=releases+release-groups+artist-credits+isrcs+work-rels+artist-rels`
     with `fmt=json` ([MusicBrainz API](https://musicbrainz.org/doc/MusicBrainz_API)).
   - For the chosen release: `release/<mbid>?inc=labels+recordings+release-groups` (label
     and catalogue number live on releases).
   - Linked lists are capped at 25 per lookup; browse further only if needed.
4. **Decide** (section 6), then write found values (section 3).
5. **Artwork:** only when the file has no embedded picture and no folder picture.
   Fetched from Cover Art Archive `release/<mbid>/front-500`, falling back to the release
   group's front ([CAA API](https://musicbrainz.org/doc/Cover_Art_Archive/API)). Stored in
   the artwork cache, never in the file.
6. **Files with an ISRC tag** (Beatport files usually have one): try
   `isrc/<isrc>` first. It is cheaper and needs no AcoustID.

## 6. Wrong versions: accept, ask, reject

Built on the version rule of D-024:
- "Version" = mix name minus edit words; the same version = the same production.
- Remixer names, dub, instrumental, VIP, live, acapella and someone's (re-)edit are
  different productions.

### 6.1 Signals per candidate
- **s**, the AcoustID score (0–1).
- **d**, the length difference between the file and the MusicBrainz recording.
- **Names:**
  - artist and title agree with the file's tags (normalized like `match.ts` / D-024);
  - the version agrees (same production by D-024);
  - the version conflicts (the tag names a remixer the candidate doesn't have, or the
    reverse).
- **Several candidates:** how many different productions pass the score threshold.

### 6.2 Rules (thresholds to calibrate on the test library in M12)

| Outcome | When |
|---|---|
| **Accept automatically** | s ≥ 0.90 **and** d ≤ 3 s **and** no version conflict **and** (artist + title agree, **or** the file has no usable artist/title tag) **and** all passing candidates are the same production |
| **Ask the user** | s ≥ 0.70 but not accepted; **or** d between 3 and 30 s (another edit of the same production: owned under D-024, but which recording is unclear); **or** several productions pass; **or** artist/title disagree while the version doesn't conflict (often a wrong tag) |
| **Reject** | s < 0.70; **or** version conflict (original vs. remix, remix A vs. remix B); **or** d > 30 s and > 10 %; **or** the candidate is a DJ-mix or medley recording |

- **Rejected candidates** are kept in the cache. They are not shown, except in "why
  wasn't this identified?" in the drawer.
- **Accepted identities can be undone,** which removes all values derived from them.

### 6.3 Which release, among several of the same recording
1. A release that matches what the file already says: album, label or catalogue number
   from tags, or the Discogs/Beatport id in the comment.
2. Otherwise prefer, in order:
   - official status;
   - release-group primary type Single or EP over Album;
   - not secondary type Compilation, DJ-mix, Live or Remix;
   - not "Various Artists";
   - digital media when the file looks like a store download (`_Beatport_` in the name);
   - the earliest release date.
3. **Year** = the recording's `first-release-date` (the original release), never a
   compilation's date. `release_date` keeps the full date.
4. **Label and catalogue number** come from the chosen release. "Also released on N
   others" is shown in the drawer.

**Remasters** are usually separate recordings in MusicBrainz. They are treated like any
other version: a "Remastered" word is an edit word under D-024, so an original and its
remaster are the same production. The release choice above then prefers the earliest.

### 6.4 Confidence stored
- **Accepted automatically:** `min(s, 1 − d/30)`.
- **User-accepted:** 1.0.
- **Discogs (M14):** search hit quality. A Discogs release linked from the MusicBrainz
  release (url-rels) counts as 0.95.

## 7. Files and songs (one row is one file, D-004)

- **Identity and found values are per file,** but cheap to share:
  - the cache is per MBID/Discogs id;
  - copies with the same fingerprint share one lookup (section 5);
  - copies in a duplicate group usually resolve to the same recording.
- **User values are per file,** with "apply to all copies of this song" on by default in
  the UI. It writes one user row per file of the open duplicate group.
- **Model outputs are per file:** an MP3 and a FLAC of the same song can differ a
  little.
- **Display in a duplicate group:** the keeper's values.
- **When a group is resolved** (non-keepers go to quarantine):
  - User values, confirmed identities and accepted review decisions of the removed
    copies are copied to the keeper, wherever the keeper has none for that field.
  - Copied rows carry `inherited_from`, and **undo** of the resolve removes them again.
  - The keeper's own values are never replaced.
- **Quarantined files keep their rows** (status changes, rows stay), so undo restores
  everything.

## 8. Models (M13): checked 2026-12-25

All files are on the [Essentia model site](https://essentia.upf.edu/models.html). Sizes
are from the directory listings.

| Model | Purpose | ONNX file exists? | Size | Input / output |
|---|---|---|---|---|
| Discogs-EffNet `discogs-effnet-bsdynamic-1` | embedding (1280) **and** 400 Discogs styles | **yes** ([listing](https://essentia.upf.edu/models/music-style-classification/discogs-effnet/)) | 18.0 MB | in `melspectrogram` [n, 128, 96]; out `activations` [n, 400], `embeddings` [n, 1280]. Names as found in the ONNX file; the [JSON](https://essentia.upf.edu/models/music-style-classification/discogs-effnet/discogs-effnet-bsdynamic-1.json) says `serving_default_melspectrogram` / `PartitionedCall:0/1` |
| `mood_happy`, `danceability`, `voice_instrumental` (-discogs-effnet-1) | yes/no classifiers | **yes** ([mood_happy](https://essentia.upf.edu/models/classification-heads/mood_happy/), [danceability](https://essentia.upf.edu/models/classification-heads/danceability/), [voice_instrumental](https://essentia.upf.edu/models/classification-heads/voice_instrumental/)) | 0.5 MB each | in embedding [1280], out 2 classes |
| `approachability`, `engagement` (2c / 3c / regression) | how "easy" / engaging | **yes** ([approachability](https://essentia.upf.edu/models/classification-heads/approachability/), [engagement](https://essentia.upf.edu/models/classification-heads/engagement/)) | 0.5 MB each | embedding → classes or value |
| `mtg_jamendo_instrument` | 40 instruments | **yes** ([listing](https://essentia.upf.edu/models/classification-heads/mtg_jamendo_instrument/)) | 2.7 MB | embedding → 40 |
| `mtg_jamendo_moodtheme` | 56 moods/themes | **yes** ([listing](https://essentia.upf.edu/models/classification-heads/mtg_jamendo_moodtheme/)) | 2.7 MB | embedding → 56 |
| `genre_discogs400` head | 400 styles | **no ONNX** for EffNet (only .pb; ONNX only for MAEST) ([listing](https://essentia.upf.edu/models/classification-heads/genre_discogs400/)) | – | not needed: the EffNet ONNX model already outputs the same 400 styles |
| `mood_sad/relaxed/aggressive/party/electronic/acoustic` | yes/no moods | **not checked one by one**: the heads exist ([index](https://essentia.upf.edu/models/classification-heads/)); ONNX for the EffNet variant still to confirm (Q6) | ~0.5 MB | – |
| MusiCNN `msd-musicnn-1` | 200-d embedding (needed for arousal/valence) | **yes** ([listing](https://essentia.upf.edu/models/feature-extractors/musicnn/)) | 3.2 MB | in [187, 96]; out embeddings [1, 200] ([JSON](https://essentia.upf.edu/models/feature-extractors/musicnn/msd-musicnn-1.json)) |
| `deam-msd-musicnn-2` | arousal + valence, scale 1–9 | **yes** ([listing](https://essentia.upf.edu/models/classification-heads/deam/)) | 82 KB | in [200]; out (valence, arousal) ([JSON](https://essentia.upf.edu/models/classification-heads/deam/deam-msd-musicnn-2.json)). No EffNet-based arousal/valence head exists |

**Preprocessing** we must reproduce with numpy/scipy, from Essentia's
[tensorflowpredicteffnetdiscogs.h](https://github.com/MTG/essentia/blob/master/src/algorithms/machinelearning/tensorflowpredicteffnetdiscogs.h):
- 16 kHz mono; frames of 512 samples, hop 256; 96 mel bands ("MusiCNN style").
- EffNet patches of 128 frames, patch hop 62 (≈ 1 prediction per second); the last
  partial patch is dropped.
- MusiCNN patches of 187 frames.
- **Not confirmed (Q5):** the exact mel filter (Slaney or HTK, normalization, frequency
  range), the window and the log compression. Essentia's `TensorflowInputMusiCNN` source
  couldn't be read (404). Usually described as `log10(1 + 10000·mel)`.

  Plan: in M13, compare our numpy port against Essentia's reference outputs on ~20
  tracks. This is a one-off on Linux, where the `essentia-tensorflow` wheel exists. It is
  a developer check only and adds no runtime dependency.

**Speed on this laptop** (i5-10210U, 4 cores; onnxruntime 1.32, 4 threads; scratch
experiment on 4 test-library tracks of 6–9 min):

| Mode | Mel | EffNet | Heads |
|---|---|---|---|
| Whole track | 0.5–0.7 s | 1.7–3.6 s | < 5 ms |
| 3 × 30 s excerpts (25/50/75 %) | 0.15 s | 0.35–0.46 s | < 5 ms |

- Decoding is shared with the existing analyze pass; only a resample to 16 kHz is added.
- The "happy" score of excerpts vs. the whole track agreed to ±0.01 on all 4 tracks.
- **Recommendation:** excerpts by default (~0.6 s per track), whole track as a setting.
- MusiCNN speed is not measured yet (much smaller model; expected < 0.3 s).

**Runtime:** [onnxruntime](https://pypi.org/project/onnxruntime/) 1.32.0 (MIT) has wheels
for Windows x64/ARM64, macOS arm64 and Linux x86_64/aarch64, Python 3.11–3.14, about
17 MB on Windows.

**License, the deciding point:**
- The model pages say "CC BY-NC-SA 4.0 … also available under a proprietary license upon
  request" ([licensing](https://essentia.upf.edu/licensing_information.html)).
- The models' own [LICENSE file](https://essentia.upf.edu/models/LICENSE) says
  **CC BY-NC-ND 4.0**.
- Either way: non-commercial only, and with ND we may not convert or modify the files
  ourselves. So only the official ONNX files can be used.

**Recommendation: download on request, don't bundle.**
- Settings → "Sound models" shows the license and the size (~30 MB) and asks the user to
  accept.
- The files are downloaded from essentia.upf.edu, checked against SHA-256 values pinned
  in the code (like `fetch_binaries.py`), and stored in the app data folder.
- The Cratewise releases stay MIT-only, and nobody gets NC files they didn't choose.
- **Q4:** is a working DJ's use of these models "non-commercial"? The license doesn't say.
  Cratewise would only use them to describe the user's own library, but this is the
  user's call (or a question to MTG).

**Embeddings.**
- Per file: the mean EffNet embedding as float16 (2.5 KB) and the mean MusiCNN embedding
  (0.4 KB), in `track_blobs` (D-026).
- Model name and version are recorded, so a new model never mixes with old vectors.
- New heads run on stored embeddings in milliseconds, with no decoding.
- **"Sounds like this":** cosine similarity over all EffNet vectors in memory. 30,000 ×
  1280 × 2 bytes = 77 MB, one matrix product (tens of ms), optionally filtered by
  BPM/key.

**Where outputs go.**
- Found values with `source = model:<name>@<version>`, `status = auto`.
- The confidence is the class probability.
- The 400 styles: only the top 5 above a threshold are stored as `style`. They come
  from the backbone itself, not from the stored embedding, so getting the rest later
  means decoding again; keeping all 400 as float16 (0.8 KB per track) avoids that (Q7).

**Permissive alternatives** (not checked, for later): models with MIT/Apache weights
(e.g. AudioSet taggers for instruments and vocals; text-to-audio models for "dark rolling
bassline" search). They would need the same ONNX, preprocessing and license checks.

## 9. Energy vs. arousal

- **`energy`** (D-018) stays exactly what it is: a 0–1 value **relative to the user's own
  library** (RMS, onset density, brightness; recalculated after every analyze job).
- **Arousal** (DEAM, 1–9) is an absolute estimate from a model trained on general music
  (DEAM: 1,802 songs, mostly not club music). It is stored as its own field `arousal`,
  with `valence` next to it. It is never written into `energy` and never silently
  blended.
- **UI:** shown as "Arousal (model)", separate from Energy.
- **M13 acceptance:** report how arousal correlates with energy on the test library. If
  a combined "intensity" is wanted later, it gets a new name and its own decision entry.

**Measured in M13 (2026-12-26, 450 random tracks of the test copy):** arousal and our energy
rank tracks almost independently (rank correlation 0.12; "aggressive" 0.23, "relaxed" -0.26,
BPM 0.15). So arousal isn't a better energy, it says something else (how agitated the music feels,
not how loud and dense it is). Both stay, side by side, never mixed. Of the 450 tracks 327 are
only tagged "Electronic"; the models suggest a finer genre for 290.

## 10. LLM gap filler (M16)

### 10.1 Interface (provider-neutral)
```text
GapFiller
  name, model
  estimate(requests) -> CostEstimate(searches, input_tokens, output_tokens, usd)
  ask(request: GapRequest) -> GapAnswer        # one track per call
GapRequest: what we know (shown values, MBIDs, Discogs id, duration), the fields wanted,
            the conflicts to settle
GapAnswer:  per field {status: found | not_found | uncertain, value?, sources: [{url, quote}]}
            + usage (searches, tokens) as reported by the provider
```
- **Adapters:** Anthropic (web search tool + structured JSON output), OpenAI (web search
  tool), Google Gemini (grounding with Google Search). The user picks one and brings
  their own key.
- **Local LLMs** have no web search; they're out until there is a search source (Q8).

### 10.2 Allowed fields and triggers
- **Allowed:** label, catalogue number, release date/year, original artist, remixer,
  composer/producer credits, samples used, short background, and settling a named
  conflict between two sources.
- **Never:** BPM, key, energy, mood, style by sound, arousal. They are dropped from the
  answer even if present.
- **Triggers:** only the user starts it.
  - "Ask AI about missing facts" on a selection or a review item.
  - Optionally: "all tracks where field X is still empty after M12/M14".
  - Never automatic on the whole library.

### 10.3 Answer checking
- **"Not found" is a valid answer** and is cached, so the same question isn't paid for
  twice.
- **Cratewise checks every source itself:**
  - It fetches the cited URL (plain GET, size limit, no scripts).
  - It checks the quote is on the page and contains the value.
  - Verified values go to review pre-selected; unverified ones go to review unselected.
- **LLM values are never accepted automatically.**
- **Why the check is done in code:** the Anthropic docs say citations can't be combined
  with structured JSON output
  ([structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)).
  The schema therefore asks for URL + quote fields, and the check in code is the real
  safeguard.

### 10.4 Cost and limits
- Before every run: tracks × expected searches × price, plus tokens; the user confirms.
- A monthly spending limit (default $2) in settings. A run stops when it would cross the
  limit, using the provider's reported usage, not the estimate.
- Prices checked 2026-12-25:
  - **Anthropic:**
    - Web search costs $10 per 1,000 searches plus tokens; web fetch costs tokens only.
    - Claude Haiku 5.5 costs $0.10 / $0.50 per million input/output tokens.
    - Sources: [pricing](https://platform.claude.com/docs/en/about-claude/pricing),
      [web search tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool).
  - **OpenAI:** web search costs $10 per 1,000 calls plus tokens; the cheapest listed
    model costs $0.10 / $0.50 ([pricing](https://developers.openai.com/api/docs/pricing)).
  - **Google:**
    - Grounding with Google Search: 5,000 free requests per month, then $14 per 1,000
      ([pricing](https://aistudio.google.com/docs/pricing)).
    - Cheapest model price not confirmed (Q9).
- **Estimate per track:** 1–3 searches ($0.01–0.03) plus ~15k input / 1k output tokens
  on a Haiku-class model (~$0.002). So about **$0.02 per track asked**.

### 10.5 Web text is data (R10)
- The model gets only search/fetch tools. It has no Cratewise tools and can't change
  anything.
- Answers must match the JSON schema; unknown fields and over-long values are dropped.
- Allowed fields are enforced in code.
- Page text is shown to the user only as a quote, escaped.
- Cratewise fetches only the URLs cited for checking, never links found inside pages.
- The instructions name page text as untrusted. But the safety comes from the code-side
  limits above, not from the prompt.

## 11. Online services

| Service | Identification | Rate limit (ours) | Terms | Notes |
|---|---|---|---|---|
| **AcoustID** | application key (`client`), and from 1 Jan 2027 the user's own key | 3/s documented → we use 2/s, back off on error 14 / HTTP 429 | free for non-commercial use, register the application ([web service](https://acoustid.org/webservice), [home](https://acoustid.org/)) | gzip POST |
| **MusicBrainz** | User-Agent `Cratewise/<version> ( <project URL> )`; no key | 1/s documented ([rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting)) → we use 1 per 1.1 s; HTTP 503 = slow down | non-commercial use free; core data CC0, the rest CC BY-NC-SA ([data license](https://musicbrainz.org/doc/About/Data_License)) | `fmt=json` |
| **Cover Art Archive** | same User-Agent | "no rate limiting rules in place" ([API](https://musicbrainz.org/doc/Cover_Art_Archive/API)) → we still use 1/s; 503 = slow down | images belong to their rights holders; we keep thumbnails in the local cache only | sizes 250/500/1200 |
| **Discogs** | User-Agent required; personal access token (user's own) | 60/min authenticated, 25/min without (from search summaries of the [developer docs](https://www.discogs.com/developers), which block automated reading: **Q2**) → we use 50/min; headers `X-Discogs-Ratelimit-*`; 429 = wait | [API Terms of Use](https://support.discogs.com/hc/en-us/articles/360009334593): CC0 data vs. "restricted data" under a personal, revocable license; caching and attribution clauses not confirmed (**Q2**) | search needs a token |
| **LLM provider** | the user's API key | provider limits; one request at a time | provider terms; the user's own account | section 10 |

**Common rules:**
- **Rate limits:** one limiter per service, persisted in the database, so restarts and
  parallel jobs share it.
- **Retries:** exponential backoff with jitter, honouring `Retry-After`; at most 5
  attempts. After that the track is marked failed with the reason and offered again in
  the next run.
- **Resuming:** an enrich job works through a queue table (track, step, state,
  next_attempt), on top of the existing job system. Cancel or a crash loses at most the
  request in flight.
- **Caching** in `ext_cache`:
  - MBID/Discogs entities are refreshed after 180 days or on demand.
  - "Not found" answers are kept 30 days.
  - LLM answers are kept until the user clears them.
- **Keys** (never in the database, the repo, logs or error reports):
  - Stored in the operating system's credential store (Windows Credential Manager,
    macOS Keychain, Secret Service on Linux), likely through the `keyring` package.
    That is a new dependency to check for Windows wheels in M12 and to record in
    DECISIONS.
  - Fallback: environment variables.
- **The AcoustID application key** is meant to ship with an app, but the user's rule
  forbids keys in the repo. Proposal: release builds get it from a CI secret at build
  time; developers put their own in an environment variable (**Q3**). The user key is
  always the user's own.
- **Identification:** the User-Agent names the app and the project URL, never the user's
  email.

**What leaves the computer** (shown in Settings, and logged per request with time,
service and track id, without keys):

| Service | Sent |
|---|---|
| AcoustID | compressed fingerprint of the first 120 s, whole-file length in seconds, application key, user key |
| MusicBrainz / CAA | MBIDs or ISRCs; for text searches, artist/title/album |
| Discogs | search text (artist, title, label, catalogue number), release ids, the user's token |
| LLM | the shown artist/title/mix/album/label/year, length, MBIDs/Discogs id, the question; the provider's search engine sees the queries it makes |

- **Never sent:** audio, file paths and file names, the user's name or email, play or
  playlist data.
- **All services** also see the computer's IP address.

## 12. Scale: estimates for 2,000 and 30,000 tracks

Measured: fingerprint compression (no cost), fpcalc 0.2 s per file, model time per track
(section 8). Everything else is computed from the documented rate limits, with these
assumptions: 70 % of tracks identified, 2 MusicBrainz requests per identified track, 20 %
need artwork, 50 % go to Discogs (2 requests each), 15 % get an LLM question.

| Step | 2,000 tracks | 30,000 tracks | Disk |
|---|---|---|---|
| AcoustID lookups (2/s; copies share one) | ~17 min | ~4 h | – |
| MusicBrainz (1 per 1.1 s) | ~50 min | ~13 h | cache ~5 KB per track compressed: 10 MB / 150 MB |
| Cover Art Archive (500 px) | ~7 min | ~1.7 h | ~50 KB per image: 20 MB / 300 MB |
| Discogs (50/min) | ~40 min | ~10 h | in the cache |
| Sound models (excerpts, 4 cores) | ~20–25 min | ~5–6 h (whole tracks: ~30 h) | models ~32 MB once; embeddings ~3 KB per track: 6 MB / 90 MB |
| LLM (~$0.02 per track asked) | ~300 tracks → **~$6** | ~4,500 tracks → **~$90** | answers in the cache |

- The online steps run in the background and resume.
- For 30,000 tracks the first full run takes **about a day** (identification plus Discogs
  dominate). Later runs only touch new or changed files.
- The LLM cost is fully in the user's hands (selection, limit, estimate first).

## 13. Milestones and acceptance

Short form here; the full lists go to MILESTONES.md when each milestone starts.

- **M11 Value layers + review:**
  - `track_values`, `track_display`, `ext_cache` (migrations); shown-value resolution;
    FTS on shown + tag values.
  - Edit own values (single and "all copies"); review queue UI; "forget source"; R2,
    R3, R11 tested.
  - Duplicate resolve and undo carry user values (section 7).
  - Library speed unchanged (< 300 ms at 50k).
- **M12 Identify:**
  - Fingerprint compression (tests against fpcalc output).
  - AcoustID + MusicBrainz + CAA clients with limiter, cache, retries and resume.
  - Section 6 rules, calibrated on the test library: report how many tracks are
    accepted, asked and rejected, with spot checks by the user.
  - Q1 answered. Settings: toggles, keys, request log. R1, R6, R7, R8, R12 tested with a
    fake server (like M8).
- **M13 Sound models:**
  - Model download with license acceptance and checksums.
  - numpy preprocessing checked against Essentia (Q5); embeddings plus heads; arousal and
    valence; "sounds like" in the drawer and the library.
  - Arousal vs. energy report. Speed within 2× of section 8.
- **M14 Discogs:** (built from the monthly data instead, D-048) token setup, search plus release linking, label, catalogue number,
  genres and styles; Q2 answered first.
- **M15 Genre tree** (moved up, after M11): see PLAN_GENRES.md sections 3–7 and 11.
  M12, M13 and M14 each add their mapper (MusicBrainz genres, model styles, Discogs).
- **M17 Labels:** mood, time-of-day and set-role lists (PLAN_GENRES.md section 8), rules
  over M13 outputs, corrections feed back as user values.
- **M16 LLM:** interface plus one adapter first (the user's choice), estimate, limit,
  verification, review. R5, R9, R10 tested with recorded fake answers, including
  hostile page text.

## 14. Open questions

- **Q1** Do fingerprints from our own decode (1–3 % bits differ) get the same AcoustID
  results as `fpcalc <file>`? Test 50 tracks in M12; fall back to re-running fpcalc
  (~0.2 s per track).
- **Q2** ✔ (D-048) The user pasted both pages on 2026-12-26 (API terms
  last updated 2025-05-27, developer page):
  - **Licence:** release titles, dates, formats, track lists, "barcodes and other
    identifiers", credits, artist and label names are CC0. Images, user and marketplace
    data are restricted: Cratewise doesn't use them. Genres and styles aren't named in
    either list.
  - **Age:** content from the API may not be shown when it is more than 6 hours older than on
    Discogs, and not stored longer than needed. The rule names all API content, CC0 or not.
    So keeping API answers in the library for good is not clearly allowed.
  - **Monthly data dumps** are CC0 as a whole, according to the developer page, which names
    no age rule for them.
  - **Notices:** "This application uses Discogs' API but is not affiliated with, sponsored or
    endorsed by Discogs. 'Discogs' is a trademark of Zink Media, LLC." in the app, and "Data
    provided by Discogs." with a link to the release page next to the data (no `nofollow`).
  - **Speed:** 60 requests a minute, every request with authentication and its own User-Agent;
    headers `X-Discogs-Ratelimit`, `-Used`, `-Remaining`. Our 50 a minute stays.
  - **Money:** charging for the part of an app that uses Discogs data needs their permission.
    Cratewise is free.
  - **Decided (D-048): the monthly dump.** The choice was: (a) take the facts from the monthly dump and keep them, or (b) ask
    Discogs whether a personal library may keep API facts. Proposed: check the dump first (size,
    whether it has catalogue numbers and styles, how long filtering takes).
- **Q3** ✔ (user, 2026-12-26) The user enters both AcoustID keys (their registered
  application's key and their user key) in Settings; nothing is built into releases.
- **Q4** ✔ (user, 2026-12-26: yes, opt-in download, never bundled) Essentia models are non-commercial (and the LICENSE file says NoDerivatives
  while the website says ShareAlike). Is using them on a working DJ's library OK for the
  user? Ask MTG if unsure.
- **Q5** ✔ (2026-12-26, D-047) Exact MusiCNN mel preprocessing: read from Essentia's source and
  checked against the values in its own test.
- **Q6** ✔ (2026-12-26) All of them have an EffNet ONNX file.
- **Q7** ✔ (D-047) All 400 are kept.
- **Q8** Any local-LLM option, given that it has no web search?
- **Q9** Gemini's cheapest model price (not readable verbatim).
- **Q10** ✔ (user, 2026-12-26: Discogs first) Default per-field source priority (section 3.3): does the user trust Discogs
  over MusicBrainz for label/catalogue number (electronic music usually yes)?
- **Q11** ✔ (user, 2026-12-26) About 2,500 tracks.
- **Q12** ✔ (read on [acoustid.org/webservice](https://acoustid.org/webservice), 2026-12-26)
  From 1 January 2027 lookups without a user key are refused (error 21,
  `user_key_required`). Everyone who signs in (MusicBrainz, Google or an e-mailed link) has a
  key on [acoustid.org/api-key](https://acoustid.org/api-key); it works with any application.
  Free for non-commercial use, at most 3 requests per second. An app may also ask for a
  linked key (`/v2/user/request_link`: the user approves a code), which could later replace
  the copying.

## Sources used (all read 2026-12-25)

- **AcoustID:**
  - [web service](https://acoustid.org/webservice) · [home](https://acoustid.org/) · [Chromaprint](https://acoustid.org/chromaprint)
  - Chromaprint source: [fingerprint_compressor.cpp](https://github.com/acoustid/chromaprint/blob/master/src/fingerprint_compressor.cpp), [chromaprint.h](https://github.com/acoustid/chromaprint/blob/master/src/chromaprint.h), [fpcalc.cpp](https://github.com/acoustid/chromaprint/blob/master/src/cmd/fpcalc.cpp)
- **MusicBrainz:** [API](https://musicbrainz.org/doc/MusicBrainz_API) · [rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) · [data license](https://musicbrainz.org/doc/About/Data_License) · [Cover Art Archive API](https://musicbrainz.org/doc/Cover_Art_Archive/API)
- **Discogs** (only through search results; direct reading refused):
  [developers](https://www.discogs.com/developers) · [API Terms of Use](https://support.discogs.com/hc/en-us/articles/360009334593)
- **Essentia:**
  - [models](https://essentia.upf.edu/models.html) · [licensing](https://essentia.upf.edu/licensing_information.html) · [models LICENSE](https://essentia.upf.edu/models/LICENSE) · [classification heads](https://essentia.upf.edu/models/classification-heads/)
  - Directory listings linked in section 8.
  - Source: [tensorflowpredicteffnetdiscogs.h](https://github.com/MTG/essentia/blob/master/src/algorithms/machinelearning/tensorflowpredicteffnetdiscogs.h)
- **onnxruntime:** [PyPI](https://pypi.org/project/onnxruntime/)
- **Anthropic:** [pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [web search tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool) · [web fetch tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool) · [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- **OpenAI:** [pricing](https://developers.openai.com/api/docs/pricing)
- **Google:** [Gemini pricing](https://aistudio.google.com/docs/pricing)
