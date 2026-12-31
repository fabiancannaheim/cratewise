# Plan: ready for others, with proof (M27–M31)

Status: **order accepted** by the user (2026-12-27), from two sets of notes the user brought. No code yet.
Section 8 has the choices. **M27 is postponed** by the user (2026-12-27); a song order for playlists (M32)
and tags on the USB stick (M33) come before the rest.

## 1. Why

Cratewise says a lot about a track: tempo, key, quality, genre. How often it is right was measured only
now and then, on the user's own test copy, against tags that are partly wrong. Nobody else can repeat
that. This plan measures it on public data, improves the weakest part, and shows both.

It also serves the DJ: a key that is right more often, and an honest "how sure".

The second goal: other DJs with Rekordbox, CDJs or XDJs and messy libraries can find Cratewise, install it
in a minute and trust it. For them the first scan has to work. One crash there costs more than any
missing feature, so M27 comes first.

## 2. Where we stand

| What | Measured so far | Problem |
|---|---|---|
| Tempo | 99.2 % agree with tags, half/double counted (D-018) | private files |
| Key | **39.3 % exact**, 54.1 % same or neighbour (D-018) | private files; the tags are weak: they agreed with Rekordbox on 5 of 16 tracks |
| Key, best tries | 42.4 % fixed profile, 44.7 % learned from tags | tuned against those same tags, so not adopted |
| Genre questions | same album 96 %, sound 66 % exactly right (D-054) | private files |
| Spotify matching | all 1,954 tagged tracks find themselves | nobody checked real playlists for wrong matches |

The notes say key is at 25 %. That was the first version; the benchmark starts from today's.

## 3. M27 — Works on a computer that isn't ours

- **W1** The whole path on a **clean Windows**: install, first scan, analysis, one clean-up with undo,
  one USB export to a folder, uninstall. Windows Sandbox gives a fresh Windows each time. As far as
  possible as a script, run before every release.
- **W2** A **nasty library** made by us, bigger than the test fixtures: broken and empty files, wrong file
  endings, no tags, odd letters, very long paths, files in use, a drive pulled out during the scan,
  a nearly full disk. The scan always finishes and lists what it couldn't read.
- **W3** **Report a problem** in Settings: saves one file with the version, system, settings without keys,
  and recent errors. Names of tracks and folders are replaced. The user sees it before sending it
  themselves; Cratewise sends nothing.
- **W4** A form for reports on GitHub that asks for that file and, for USB, the player and its firmware.
- **W5** A crash is explained at the next start, with W3 one click away.
- **W6** **USB export stays marked as experimental** until it worked on the XDJ-1000MK2. After that, a list
  in the README says which players it was tried on, by whom and with which firmware. Players not on
  it get a warning: a faulty stick can freeze a player.
- **W7** At least two other people try it on their own library, one of them without help from us.

Accepted when W1 and W2 pass, and the testers of W7 finished a scan and a clean-up without a crash.

## 4. M28 — Benchmark

**Data** (public, electronic music, two-minute previews from Beatport):

| Set | Tracks | Used for |
|---|---|---|
| GiantSteps key | 604 | key, **final test only** |
| GiantSteps MTG key | 1,486 | key, tuning and training |
| GiantSteps tempo | 664 | tempo, with the corrected 2018 labels |

Requirements:
- **B1** `uv run scripts/benchmark.py fetch`, `run` and `report`. One command each, works on Windows,
  macOS and Linux. The sets' own download scripts need bash, so ours replaces them.
- **B2** Each file is checked against the set's checksum. Missing files are counted in the report.
- **B3** It runs the app's real analyzers, not copies of them, without a database and without the
  user's library or settings.
- **B4** Tempo: within 4 %, within 4 % counting half/double/third, within ±0.5 BPM, and how many errors
  are half, double, 2:3 or other. Files labelled as having no tempo are left out.
- **B5** Key: exact, fifth, relative, parallel, other, the usual weighted score
  (1 / 0.5 / 0.3 / 0.2 / 0), a 24 × 24 confusion table, and "mixes well" (same or neighbour in Camelot).
- **B6** Every number has a 95 % range (bootstrap), so luck isn't sold as progress.
- **B7** "How sure" is checked too: of the tracks with 80 % confidence, are 80 % right?
- **B8** Results go to `docs/BENCHMARK.md` with analyzer versions, date and commands. A small JSON file
  per run is kept, so two versions can be compared.
- **B9** CI runs the benchmark's own tests on generated sounds. The real sets are never downloaded in CI.
- **B10** Audio is never committed or passed on. Neither page names a licence for the audio or the labels,
  so labels are downloaded, not copied into the repo, until that is clear.

First step: check that the previews can still be downloaded. If too few can, stop and ask.

Accepted when a second run gives the same numbers, and the report states what isn't covered (previews
instead of whole tracks, mostly Beatport, mostly 4/4).

## 5. M29 — Better key detection

Judge: M28. For comparison, a research model reached 67.9 % exact and 74.6 weighted on the same 604
tracks (Korzeniowski & Widmer 2018).

- **K1** Try in this order, simplest first: (a) key profiles made for electronic music on today's chroma;
  (b) better chroma (tuning correction, bass and treble apart); (c) a small network of our own, trained
  on the MTG set and run with `onnxruntime`, which the app already has.
- **K2** Choose and tune on the MTG set only. The 604 test tracks are used once per finished candidate,
  and every such run is listed in the report, including the ones that got worse.
- **K3** Adopt a method only if its gain over today's stays above zero over the whole 95 % range, and the
  analysis of a track takes at most 1.5 × as long.
- **K4** Confidence becomes a real probability (B7). The Library gets a filter "key: only sure ones", and
  "mixes well" suggestions stop using unsure keys.
- **K5** Only tempo and key are analysed again, not the rest. Keys the user set stay.
- **K6** The report shows before and after, by error type, and why it helped.

Not possible: shipping the research model from `madmom`. Its model files don't allow commercial use, and
Cratewise is MIT. It may be run beside the benchmark for comparison.

No target number is promised. If nothing passes K3, the result is "tried, here is why not", and that is
published too.

## 6. M30 — Spotify matching, measured

Chosen over a mood or genre classifier: it is the user's top priority (D-014), it is already built, and
only the proof is missing. A classifier would need hundreds of labels first.

- **S1** A checking page or list: for each playlist song, the user says right, wrong or "I do own it".
  At least 200 songs from at least 3 real playlists, including songs that aren't in the library.
- **S2** Report precision (of the matches, how many are right), recall (of the owned songs, how many were
  found), and the reasons for each miss (version, spelling, no tag, remix).
- **S3** The answers stay on the user's computer. Only totals are published, after the user has seen them.
- **S4** A public counterpart: a generated library and playlist with typical traps (remix, radio edit,
  "feat.", umlauts, wrong tags). It runs in CI, so matching can't get worse unnoticed.
- **S5** Fix the most common mistake and show before and after. Precision comes first: a wrong track in a
  set is worse than a missing one.

This also closes M9's open check (≥ 90 % agreement on a real playlist).

## 7. M31 — Easy to find, install and understand

Show it:
- **P1** README starts with one sentence, a GIF of about 30 seconds, the download button and the main
  numbers, each linked to the benchmark. Details come after.
- **P2** The GIF shows a messy library becoming clean, then a playlist going onto a stick. Made by a script
  from the **demo library**, whose names are invented, so it can be made again after every redesign.
  Not from the test copy: that is the user's real music.
- **P3** `docs/HOW_IT_WORKS.md`: two diagrams (from file to result; how a clean-up can always be undone)
  and what each analyzer does, in plain words.
- **P4** A write-up: problem, method, results, what failed. The USB freeze belongs in it: a wrong first
  explanation, then the proof. Draft by Claude, published by the user.
- **P5** Clean the public docs of details from the user's files. DECISIONS.md D-018 names a track, and
  several entries describe the test copy. Totals can stay, names go.

Install it:
- **I1** First public release on GitHub with installers, changelog and a short install guide with pictures
  of the Windows and macOS warnings. The release workflow exists. Publishing needs the user's yes.
- **I2** Free signing for Windows: apply at SignPath Foundation once a release is public (docs/SIGNING.md).
  Until then the guide explains the warning. It fades only slowly, even with a signature.

**Professional appearance (user, 2026-12-31; for later, best right before the first release).** "A true
state of the art README and everything else that is necessary to give Cratewise a really professional
appearance." It builds on P1. To cover:
- **README:** one sentence, a short film of the real app, download button, what it does in pictures (record
  bags, genre map, cues, USB stick), privacy ("your music never leaves your computer"), honest limits,
  tested players; developer details move to their own page.
- **Pictures and film** only from the demo library, never from real songs or covers; made by a script, so
  they stay up to date.
- **Name and mark:** logo in all sizes, app icon, social preview picture, one set of colours and words.
- **The repository:** description, topics, contributing guide, code of conduct, security policy, templates
  for issues and pull requests, badges that say something, a tidy changelog; working notes for Claude
  (QUALITY_PROMPT, PROGRESS, QUESTIONS, REPORT ...) out of a visitor's way.
- **Release page:** what's new in plain words, checksums, signed installers (docs/SIGNING.md).
- **A small website** with the same pictures, if wanted.
- Looked at first: how the best comparable projects do it. The design critic judges the result.

Accepted when somebody who has never seen Cratewise gets from the README to a running scan alone.

## 8. Choices for the user

1. **Order:** M27 → M28 → M29 → M30 → M31, accepted. The release (I1) can come right after M27, so
   people can use it while the benchmark is built. M21 (upgrade loop) comes after.
2. **Downloads:** about 2 GB of previews for two of the sets; the third set's size isn't stated.
3. **P5:** remove names from today's docs only (suggested), or from the old versions on GitHub too. The
   second rewrites the project's history.
4. **Windows Sandbox** (W1) has to be switched on once in Windows, with a restart.
5. **Testers** (W7): who? The user knows DJs, Claude doesn't.

## 9. Not in this plan

Package managers (winget, Scoop, Homebrew: the user doesn't want them), a mood or genre classifier of our
own, more small features, asking for stars or advertising, and any
accuracy number that wasn't measured on labelled data.

Sources: github.com/GiantSteps (`giantsteps-key-dataset`, `giantsteps-tempo-dataset`,
`giantsteps-mtg-key-dataset`), arXiv 1808.05340, github.com/CPJKU/madmom.
