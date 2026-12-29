# Analysis

All analyzers follow the plugin interface in ARCHITECTURE.md. This file describes what
each one does in version 1, and how to verify it.

## Pipeline order

```
fileinfo ─┐
tags ─────┼─► (no audio needed, cheap: run for all tracks first)
hashing ──┘
            ─► decode once ─► loudness, tempo_key, quality, fingerprint (expensive)
```

Run all cheap analyzers over the whole library first so the UI is useful within minutes,
then the expensive ones. The UI shows which tracks still lack audio analysis.

## Decoding (`core/audio.py`)

- One ffmpeg run per track (bundled binary, argument list, 180 s timeout), decoding at
  most the first 600 s (`MAX_DECODE_SECONDS`; DJ mixes are capped, `capped=True`).
  `asplit` sends the audio three ways:
  - `ebur128=peak=sample` on the original channels → integrated LUFS and sample peak,
    parsed from ffmpeg's log (stereo-correct; no pyloudnorm needed). True peak would cost
    ~1.2 s per track, more than everything else together;
  - 4 of every 20 s below 150 Hz, once per channel and once added up → `astats` levels in the log (`club`);
  - mono float32 at 44.1 kHz to stdout → numpy (quality needs the full band). **Not
    clipped**: loud masters go above 1.0, and clipping adds distortion that hides cutoffs.
- Decoded once per track per job (`AnalysisContext.audio()`), shared by all audio
  analyzers in the same worker process. Tempo/key (90 s excerpt) and fingerprint (first
  120 s) resample only the part they use to 11,025 Hz (`scipy.signal.resample_poly`).
- Decode errors become readable reasons ("damaged or not really audio data", "no
  playable audio stream found", …) instead of raw ffmpeg output.
- Long files (`duration_s > 900`) can be tagged "mix/long" by the UI.

## fileinfo (cheap)

mutagen `File(path)` → codec, bitrate, mode, sample rate, bit depth, channels, duration.
Fallback to `ffprobe -show_streams -of json` if mutagen fails. `is_lossless` from codec
(pcm*, flac, alac, wavpack → 1). If both fail → status `unreadable`, issue `unreadable`.

## tags (cheap)

mutagen, normalized across formats (ID3 for MP3/AIFF/WAV, Vorbis comments for FLAC/OGG,
MP4 atoms for M4A). Extract fields listed in DATA_MODEL.md.

**Mix parsing.** Beatport-style titles: `Title (Extended Mix)`, `Title (Artist Remix)`.
If no separate mix tag, split the last parenthesized/bracketed part of the title if it
contains mix/remix/edit/dub/version/rework/bootleg/VIP/instrumental. Keep the raw title too
(in `analysis_runs.extra`).

**Filename fallback.** If artist/title tags are empty, parse `Artist - Title (Mix).ext`
from the filename, mark it as filename-derived in `extra`, and create a `missing_tags`
issue anyway.

**Real-world cases handled (seen in the user's test copy, see `analyzers/titles.py`):**
WAVs without ID3 but with RIFF INFO (`IART`, `INAM` …, own small reader); Beatport WAV
names `<beatport id>_<Title>_(<Mix>).wav` (no artist; id kept in `extra.beatport_id`);
` *Beatport*` / ` _Beatport_` markers; leading track numbers (`01 `, `1-02 `,
`01 - Artist - Title`) without eating artist names like `808 State`; nested brackets
`(E.T.H (Italy) Remix)`; doubled mixes `(Original) (Original)`; download-site leftovers
(`my-free-mp3s.com`); mix words incl. Edition/Blend/Treatment/Original.

## hashing (done by the scanner, D-016/D-017)

There is no separate `hashing` analyzer: the scanner already computes the quick hash
(`tracks.content_hash`, size + 3 × 256 KB) because it needs it to detect moved files.
Candidate exact duplicates are confirmed with a full-file hash on demand (M6) before
they are grouped.

## loudness

Integrated loudness (LUFS) and sample peak (`peak_db`, dBFS) from ffmpeg's EBU R128 filter on the
decoded part. `clipping_ratio`: fraction of samples with |x| ≥ 0.999 in runs of ≥ 3
samples (single full-scale samples are normal in mastered music).

## tempo_key

Works on a centred excerpt of `analyze_seconds` (default 90 s) at 11,025 Hz. numpy/scipy
only (D-018; no librosa).

**BPM.** Spectral-flux onset envelope (FFT 1024, hop 128, log magnitude, slow drift
removed) → autocorrelation → comb score over 50–250 BPM (lags at 1–4 beats). Then:
- Candidates: the raw estimate ×½, ×2, ×¼, ×4 and the 3:2 relatives (×⅔, ×1.5, ×¾, ×4/3,
  ×⅓, ×3; weighted 0.9, so they must be clearly stronger). Prior: 1.0 for 100–150 BPM,
  0.9 above, 0.8 below. Result limited to 70–180 BPM.
- Refined ±1.5 BPM in 0.01 steps with a 32-beat comb; snapped to an integer within 0.1.
- Confidence 0–1 from how far the best score stands above the median.
- `extra`: `bpm_raw`, `tag_bpm_agrees` (within 2 % after half/double folding). Neither
  value is overwritten.

**Key.** Tonal pitch-class profile: STFT (FFT 8192, hop 2048), 50–2500 Hz; drums removed
with harmonic/percussive median filtering (21 frames vs 21 bins); only spectral peaks
count; sqrt magnitude; averaged over the excerpt. Correlated with the Krumhansl–Kessler
major/minor profiles for all 24 keys. Output: key name, Camelot, Open Key (`extra`), and
confidence (margin best vs second best). `core/keys.py` maps key ↔ Camelot ↔ Open Key and
parses tag values ("Amin", "F#m", "8A", "1m" …). `extra.tag_key_agrees` compares with
the tag.

Accuracy against Beatport key tags on the user's test copy is limited (see D-018); the
analyzer can be replaced by a better model later by bumping its version.

**Energy (0–1).** Raw features per track in `extra.energy_raw`: RMS level (dB), onset
density, spectral centroid (brightness). After every analyze job, `core/energy.py` turns
each feature into a library percentile and stores
`energy = 0.5·rms + 0.3·onsets + 0.2·brightness`, so it's relative to the user's own music.

## club (M20, D-055)

Dropouts (30 ms to 3 s below -90 dBFS, louder than -40 dB right before and after), silences (3 s
inside, 5 s at the start) and bass lost in mono, all in `extra`. `on_request`: runs along when a
track is decoded anyway; finished tracks are read again only when the user asks (`club: true`).

## parts (S1, D-082)

Intro, groove, break, build-up, drop and outro (`core/parts.py`), on Cratewise's own beat grid. Columns `intro_bars`, `bass_in_bars`,
`breaks`, `outro_bars`; the parts with their times in `extra.parts`, or `extra.no_beat` without a sure grid. `on_request` like `club` (`parts: true`),
and again whenever the tempo is measured again.

## Attributes (not an analyzer, D-096)

`core/traits.py` turns stored results into places in the user's library (table `track_traits`, 0 to 1, equal songs share a place): the sound models' values
and four of their themes, loudness (LUFS), notes per second and brightness from `tempo_key`, and from the small waveform the share of the song with full bass
("Bass") and the distance between its quiet and loud parts ("Dynamics"). Made again after every analysis; once at the start for older libraries.

## kick (S5, D-097)

Tone and length of the kick (`core/kick.py`): all beats laid on top of each other, then a tone that glides down to its resting pitch fitted to what is left.
Columns `kick_hz`, `kick_ms`, NULL when not sure. Runs with `parts: true`, on the same beat grid.

## character (D-098, D-103)

Groove, bass, tones and course in 38 numbers (`core/character.py`), kept in `extra`, and the column `tuning` (cents from 440 Hz, NULL when not sure). Runs with `parts: true` on the same beat grid; without a sure grid only the numbers
that need no beats. Stereo width needs a second, short ffmpeg run. `core/traits.py` turns them into places in the library.

## moments (S5, D-095)

What every 8.2 seconds sound like: the EffNet embedding of two of its four patches, averaged and made smaller by a fixed random projection
(1280 to 128 numbers, one byte each). Blob `moments`, about 5 KB per song. Only with the optional sound models; `on_request` (`moments: true`).

## quality

Goal: estimate the effective bandwidth, i.e. the frequency above which there's
essentially no energy. MP3 encoders low-pass predictably:

| source | typical cutoff |
|---|---|
| 128 kbps MP3 | ~16 kHz |
| 192 kbps MP3 | ~18–19 kHz |
| 256/320 kbps MP3 | ~19.5–20 kHz |
| real lossless (CD) | ~21–22 kHz (sometimes lower for old masters) |

Method: average power spectrum (100 Hz bands) over 5 × 10 s excerpts of the 44.1 kHz
decode. Real encoders roll off over ~1 kHz and leave a flat floor (not silence). Scanning
down from 21.3 kHz to 8 kHz, a cutoff is found where everything above is flat (within
4 dB of its median, at least 500 Hz of it; anything 60 dB below the 2–8 kHz level counts
as silence) and the music 0.5–1.5 kHz below is ≥ 20 dB above that floor. `cutoff_hz` is
where the level crosses halfway. Without a cutoff, `cutoff_hz` is the highest audible band
(within 60 dB of the 2–10 kHz level) and nothing is flagged.

Verdicts (thresholds in `analyzers/quality.py`, D-018):
- lossless with cliff ≤ 19.5 kHz → `fake_lossless` ("looks like a ~128 kbps MP3")
- lossless with cliff 19.5–20.5 kHz → `suspicious`
- lossy below 256 kbps, or with a cliff below 17 kHz → `low_bitrate`; VBR ≥ 200 kbps with a
  cutoff ≥ 18.5 kHz counts as `ok` (LAME V0)
- otherwise `ok`
- silence, sample rate below 44.1 kHz, or a lossless cliff below 13 kHz → `unknown`
  (old masters and dark tracks shouldn't raise false alarms)

Also: if the decoded audio is much shorter than the file claims (< 90 % − 1 s), `extra.
truncated = true` plus a warning (a cut-off download).

## fingerprint

Chromaprint via the bundled `fpcalc`, fed with the already decoded audio (s16le 11,025 Hz
mono on stdin, `-raw -json -length 120`), so the file isn't read twice. The result is
almost the same as letting fpcalc decode the file: same length, 1–3 % of bits differ
(different decoder and resampler; checked 2026-12-25 on 8 test tracks), which doesn't
matter for duplicate matching. For AcoustID lookups see PLAN_ENRICH.md section 4. Stored as a little-endian uint32 BLOB plus the
duration. Matching happens in the duplicate finder (M6), not here.

## waveform

Overview waveform for the player and track detail (D-026): 1000 slices of the decoded
audio; per slice the sample peak and three band levels (lows < 200 Hz, mids < 2 kHz,
highs) from one Hann-windowed FFT. Bands scaled to their own 99th percentile with at most
20 dB boost; 8-bit, ~4 KB per track in `track_blobs`. ~0.3 s per track. Very long files
cover only the decoded first 600 s (flag `capped`, the UI draws the rest as a dotted
line). Computed on demand by `/api/tracks/{id}/waveform` if the analysis hasn't run yet.

## Performance

- cheap analyzers: ~400 files/s on the test copy (I/O bound)
- audio analysis: ~2.3 s per track on one core; workers default to half the CPU cores,
  ~70–250 MB each. Test copy (2028 tracks, i5-10210U laptop, 4 workers): 41 tracks/min,
  i.e. ~12 h for 30,000 tracks
- resumable and non-blocking (job system), so a long first run is acceptable

## Testing

`scripts/make_fixtures.py` generates audio with ffmpeg + numpy into `tests/fixtures/gen/`
(git-ignored), e.g.:
- click/kick tracks at 120, 124, 128, 174 BPM (4/4 kick + hi-hat), 2 min
- tonal pads in known keys (A minor, C major, F# minor …)
- the same source exported as WAV, AIFF, FLAC, MP3 320, MP3 128, and a fake-lossless
  WAV made by decoding the MP3 128
- a copy with different tags, a renamed copy, a truncated/corrupt file, a 0-byte file
- Unicode filenames (`Björk – Jóga (Ø Remix).mp3`, Japanese, emoji) and a deep path > 260
  chars (Windows CI)

Tests assert: BPM within ±0.5, key correct for clear synthetic cases, fake lossless
detected, real lossless not flagged, duplicates grouped correctly.

## Sound models (`sound`, optional, M13, D-047)

Only when the user downloaded them (Settings → Sound models). Three excerpts of 30 s, 16 kHz,
log-mel (96 bands) → EffNet-Discogs (embedding, 400 styles) → small heads (moods, voice), and
MusiCNN → arousal, valence. About 1.2 s per track plus decoding. After the job, new tracks get
their place on the sound map. "Sounds like this" is the cosine similarity of the embeddings.
