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
  `asplit` sends the audio two ways:
  - `ebur128=peak=true` on the original channels → integrated LUFS and true peak, parsed
    from ffmpeg's log (stereo-correct; no pyloudnorm needed);
  - mono float32 at 44.1 kHz to stdout → numpy (quality needs the full band).
- Decoded once per track per job (`AnalysisContext.audio()`), shared by all audio
  analyzers in the same worker process. Tempo/key/fingerprint use an 11,025 Hz copy
  made with `scipy.signal.resample_poly` (also shared).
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

Integrated loudness (LUFS) and true peak (dBTP) from ffmpeg's EBU R128 filter on the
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

**Key.** Tonal pitch-class profile: STFT (FFT 8192, hop 1024), 50–2500 Hz; drums removed
with harmonic/percussive median filtering (31 frames vs 31 bins); only spectral peaks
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
decode; search from 21.8 kHz down to 11 kHz for a "cliff": a drop of ≥ 25 dB versus the
band just below, staying ≥ 8 dB down above it. `cutoff_hz` = the cliff, or 22,050 if none.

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
mono on stdin, `-raw -json -length 120`), so the file isn't read twice. The result is the
same as letting fpcalc decode the file. Stored as a little-endian uint32 BLOB plus the
duration. Matching happens in the duplicate finder (M6), not here.

## Performance

- cheap analyzers: ~400 files/s on the test copy (I/O bound)
- audio analysis: roughly 1–3 s per track per worker; workers default to half the CPU
  cores, ~70–250 MB each (more for 10-minute files)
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
