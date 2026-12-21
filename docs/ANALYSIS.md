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

- Use ffmpeg: `ffmpeg -nostdin -v error -i <path> -ac 1 -ar <sr> -f f32le -` and read
  stdout into numpy. Time-limit the process (e.g. 120 s) and kill on timeout.
- Different analyzers need different rates. Decode once at 44.1 kHz mono (quality needs
  the full band); downsample in-process (e.g. `scipy.signal.resample_poly`) for
  tempo/key (22.05 kHz) and fingerprinting (11.025 kHz, or let fpcalc decode itself).
- For long files (> 15 min, DJ mixes), cap analysis: tempo/key use an excerpt, quality
  uses a few excerpts. Mark long files (`duration_s > 900`) so the UI can tag them as
  "mix/long".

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

pyloudnorm integrated loudness (LUFS) on the full decode (or up to 10 min), and sample
true peak (4× oversampled) in dBTP. Clipping ratio: fraction of samples with
|x| ≥ 0.999 in runs of ≥ 3 samples.

## tempo_key

**BPM.** librosa onset strength + tempogram on a centered excerpt (`analyze_seconds`,
default 90 s, skipping intro/outro). Then:
- Fold into the DJ range 70–180 BPM by doubling/halving; prefer 100–150 for electronic
  music when ambiguous, but keep the raw estimate in `extra`.
- Round to 0.01, and snap to integer if within 0.05 (most electronic tracks are integer BPM).
- Confidence from tempogram peak sharpness.
- If a `tag_bpm` exists and disagrees by > 2 % (after octave folding), raise a
  `bpm_mismatch` info issue. Don't overwrite either value.

**Key.** Chroma (CQT) averaged over the excerpt, correlated with Krumhansl–Schmuckler
(or Temperley/EDM-tuned) major/minor profiles for all 24 keys. Output key name, Camelot
code, and confidence (margin between best and second best). Provide a mapping table
key ↔ Camelot ↔ Open Key in one module.

This is a baseline. The interface must allow replacing it with a better model later
(e.g. an ONNX key/tempo model) by bumping the analyzer version.

**Energy (0–1).** Simple v1 metric: combination of RMS loudness in the excerpt,
onset density and spectral flux, normalized against the library distribution
(percentile), so it is relative to the user's own music. Document the formula in code.

## quality

Goal: estimate the effective bandwidth, i.e. the frequency above which there's
essentially no energy. MP3 encoders low-pass predictably:

| source | typical cutoff |
|---|---|
| 128 kbps MP3 | ~16 kHz |
| 192 kbps MP3 | ~18–19 kHz |
| 256/320 kbps MP3 | ~19.5–20 kHz |
| real lossless (CD) | ~21–22 kHz (sometimes lower for old masters) |

Method: STFT over several excerpts (e.g. 5 × 10 s), average power spectrum in dB,
find the highest frequency where the spectrum is within X dB of the 2–10 kHz band level
before a steep drop (look for a "cliff": > 30 dB drop within ~500 Hz). Store `cutoff_hz`.

Verdicts:
- lossless file with a sharp cliff ≤ 19.5 kHz → `fake_lossless` (issue severity
  `problem`, include the cutoff in details: "looks like a ~128 kbps MP3")
- lossless with cliff 19.5–20.5 kHz → `suspicious` (could be 320 MP3, could be the master)
- lossy with bitrate < 256 kbps or cutoff < 17 kHz → `low_bitrate` (warning)
- otherwise `ok`

Quiet or very dark tracks can have no clear cliff: return `unknown`, not a false alarm.
Tune thresholds against fixtures and the user's test folder; record final values in
DECISIONS.md.

## fingerprint

Run `fpcalc -raw -json -length 120 <path>` (subprocess, arg list). Store the raw int32
array as BLOB and the duration. Matching is done in the duplicate finder, not here.

## Performance targets (rough, on a normal laptop)

- cheap analyzers: > 200 files/s (I/O bound)
- full audio analysis: ~1–3 s per track per worker
- a 30,000 track library on 7 workers: a few hours for the first full analysis; that's
  acceptable but must be resumable and must not block the UI.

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
