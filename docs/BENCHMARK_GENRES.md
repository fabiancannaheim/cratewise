# Which ears hear genres best? (step G2, 2026-12-30)

**Short answer:** no new sound model is clearly better for genres. What helps is the user's own answers together with
tempo, artist and the words in the files: from 68 % to 78 % right. The app does that already (D-123). For comparisons by ear
("which is more aggressive?") CLAP2 is better, 84 instead of 78 %, but only one scale has been measured.

## How it was measured

- **Yardstick:** 200 songs of the test copy whose genre the user said by ear, 20 of them twice. 14 of those 20 got the same
  answer the second time, so about 70 % is as steady as the ear itself; anything near that has to be read with care.
- **Never learned from what is measured:** each figure comes from songs held back from the learning. The yardstick teaches the app nothing.
- Every model hears the same four excerpts of 30 seconds. "Sure" is how often a model is ahead of today's when the songs are drawn again.
- Compared on the songs every model had heard: 189 answers, 157 of them in the 7 genres with at least 10 songs.
- `scripts/bench/listen.py`, `compare.py` and `subgenres.py`; the learning is the app's own code.

## Results

**Learned from the user's own answers** (157 songs, 7 genres; the range covers 95 %):

| What is used | Right | Range |
|---|---|---|
| Today's model, sound only | 67.8 % | 61 to 74 % |
| MAEST, layer 8, sound only | 67.3 % | 61 to 74 % |
| CLAP2 small / medium, sound only | 62.9 / 60.8 % | 54 to 70 % |
| Tempo, artist and words, no sound | 60.6 % | 54 to 68 % |
| **Today's model with tempo, artist and words (in the app)** | **78.1 %** | 72 to 84 % |
| Today's and CLAP2 small, with the same | 78.9 % | 73 to 85 % |
| Today's and MAEST layer 8, with the same | 79.7 % | 74 to 85 % |

The last two are inside the uncertainty. MAEST's layer 8 is also the best of 13 that were tried, which flatters it.

**Learned from shops' and Discogs' genres instead** (all 189 answers): 41 to 44 % for every model. The teacher is the limit, not the ear.

**LAION's ready-made classifier for 497 subgenres**, nothing learned: its first choice among the user's genres is right for
38 % of the songs, one of its first three for 60 %. It knows 42 of the 68 genres by name.

**"Aggressive"** (102 comparisons): CLAP2 medium 84.7 %, small 83.7 %, MAEST's last layer 78.4 %, today 78.0 % (CLAP2 ahead: about 92 % sure).
On 158 comparisons CLAP2 small has 83.0 against 76.8 % (98 % sure).

## What they cost on this laptop

| Model | Licence | Download | Time a song |
|---|---|---|---|
| Today's (Discogs-EffNet) | CC BY-NC-SA, already in use | 29 MB with all its parts | part of the normal analysis |
| CLAP2 small | Apache 2.0 | 0.42 GB | about 8 to 10 s |
| CLAP2 medium | Apache 2.0 | 0.61 GB | about 12 to 14 s |
| MAEST | CC BY-NC-SA 4.0 | 0.35 GB | not measured cleanly (other tests ran beside it) |
| Subgenre classifier | CC BY 4.0 | 3 MB on top of CLAP2 medium | next to nothing |

## What isn't known

- **MERT and MuQ were not measured:** the computer ran short of memory and stopped them before the first result. To be done when it has room.
- **Single genres** can't be judged: most have fewer than 10 songs in the yardstick.
- One scale by ear says little about others ("Peak time", "Dark").
- Everything is from one person's test copy. Another library may differ.

## Decision (D-126)

Today's model stays, with tempo, artist and words. No second model is added for genres. CLAP2 small is worth a second look for the
scales by ear once a second scale with 100 or more answers exists.
