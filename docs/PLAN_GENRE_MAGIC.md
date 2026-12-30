# Plan: genre magic, then the rest, then daily use

Status: **accepted 2026-12-29**, all six decisions of section 2 as proposed. G0 in work: protection and separate data built (D-113). Source: the user's brief of 2026-12-29.
Goal: a playful way to turn a vague, personal feeling about music into a structure that can be reshaped for life,
and then a stable Cratewise on the real library. CLAUDE.md applies, above all "The user's music library is sacred".

## 1. What the audit found (2026-12-29)

### 1.1 There already, to be extended

| Wanted | There today |
|---|---|
| Several parents, aliases, several genres per track, meaning per source | `genres`, `genre_parents`, `genre_aliases`, `genre_map` (one name can mean different things per source); 68 genres in the first tree |
| My yes or no is final | `track_genres` with source `user`; a "no" also blocks everything below that genre |
| The more specific genre is shown | the resolver in `core/genres.py` (`recompute`) |
| Learned things only suggest | model, tempo and library guesses are always `review` |
| Comparisons | `core/ear.py`: 13 attributes and own ones, measured on unseen answers |
| Mood and tempo apart from genre | label sets (D-049) and tempo hints |
| One place for questions, with undo | `core/review.py` |
| Friends, shopping list, playlist matching | M35, `core/compare.py`, `core/wishlist.py`, `core/playlist_match.py` |
| Copy of the database daily and before every database update | `core/backup.py` (keeps 5), `db/migrate.py` |
| Only one program per data folder | `core/instance.py` |

### 1.2 Missing or risky

1. **A run from source uses the same data folder as the installed app** unless `CRATEWISE_HOME` is set. Nothing but
   discipline protects the real database from an unfinished migration.
2. **The user's answers hang on the row of a track.** `comparisons` and `track_genres` are deleted with it, and
   they can't move to another database.
3. **No way to restore a copy in the app**, and no open export of tree, genres and answers.
4. **The stored keys are shared** by every Cratewise on the computer (one name in the password store).
5. **No protection mode.** Music files are only ever moved in `core/actions.py` (clean up, upgrades, tidy folders,
   undo, and finishing after a crash), so one lock there can hold for all of them.
6. Two sources that name different branches are both shown today. There is no question about it.
7. No core/borderline, no typed links, no anchors, no history of the tree, no undo of a merge.

### 1.3 How little is known about the genres

In the 450 songs of the test copy read so far, 327 are only "Electronic"; about 78 have something more precise. The shop tags can
therefore not be the yardstick. Measured earlier on 466 known songs, against shop tags: right for 96 % by album, 66 % by
sound, 64 % by label, 53 % by artist (D-054).

### 1.4 What the "Aggressive" test says (180 answers)

| | agrees | could by chance lie between |
|---|---|---|
| The user, asked twice | 13 of 16 (81 %) | 57 and 93 % |
| Learned | 115 of 158 (73 %) | 65 and 79 % |
| Guess today | 109 of 158 (69 %) | 61 and 76 % |
| Only tempo | 89 of 158 (56 %) | 49 and 64 % |
| Only energy | 79 of 158 (50 %) | 42 and 58 % |

- Both the guess and the learned version hear something real, far better than a coin.
- **More answers of the same kind won't settle it.** To prove a lead of 4 points takes roughly 800 to 1,500 answers.
- If the user slips as often as the 16 repeats suggest, about 90 % is the most anything can reach. There seems to be
  room, but 16 repeats are few.
- "Energy" says nothing about what this user calls aggressive. Tension, tempo and fast notes do.
- So the lever is **better ears (sound models) and better questions**, not more questions. Step G2.

### 1.5 Rules of others (read 2026-12-29)

- **Spotify's developer policy** ([Personal tier](https://developer.spotify.com/personal/documentation/policy.md)) forbids
  analysing Spotify content "for any purpose" (III.13) and feeding it into machine learning (III.14). Proposals to merge or split
  playlists from API data would be exactly that. See decision 5. Nothing from Spotify is used for learning genres.
- **Sound models**, licence and download size from their own pages:

| Model | Licence | Download | Role |
|---|---|---|---|
| Discogs-EffNet (today) | CC BY-NC-ND 4.0 | small | the one to beat |
| [MAEST 30s](https://huggingface.co/mtg-upf/discogs-maest-30s-pw-129e) | CC BY-NC-SA 4.0 | 350 MB | trained on Discogs styles |
| [MERT-v1-95M](https://huggingface.co/m-a-p/MERT-v1-95M) / [330M](https://huggingface.co/m-a-p/MERT-v1-330M) | CC BY-NC 4.0 | 380 MB / 1.3 GB | general music |
| [MuQ](https://huggingface.co/OpenMuQ/MuQ-large-msd-iter) | CC BY-NC 4.0 | 1.3 GB | general music |
| [CLAP2 S](https://huggingface.co/laion/clap2-small-audioxl-s1B) / [M](https://huggingface.co/laion/clap2-medium-audioxl-s1B) | Apache 2.0 | 420 / 610 MB | new, open; also understands text |
| [497 subgenres on CLAP2 M](https://huggingface.co/laion/clap2m-497-subgenre-classifier) | CC BY 4.0 | 3 to 9 MB more | 44 to 46 % exactly right in its makers' own test, all music |

Runtime on the user's laptop is not known for any of the new ones; it gets measured.

## 2. Decisions for the user

1. **Safety first or last?** The brief puts it last. Proposal: build its core first (G0), because the risks 1.2 (1) and (2)
   exist today and answers given now should survive. The release, the guide and the full proof stay last (G13).
2. **The 180 answers.** Proposal: the user allows one read-only copy of the installed app's database, used only on this computer to
   try better methods on real answers. Otherwise the export of G0 does it later.
3. **Models that forbid commercial use.** Proposal: test all, prefer an open one, and take a non-commercial one only if it is
   clearly better. If Cratewise is ever sold, those would have to go.
4. **The yardstick.** Proposal: 200 songs in short sittings, about 25 seconds each, so roughly 1.5 hours. One main genre from the
   tree or a word of one's own, a second one if needed, "borderline" and "can't tell". 140 songs by chance, 60 chosen so that
   rare genres occur; 20 come back to see how steady the user is.
5. **Spotify reorganisation.** Proposal: not from the Spotify API. Work from the file with one's own data that Spotify sends on
   request, and judge only by the user's own files and genres. Matching playlists stays as it is. Whether the
   existing matching is within the policy is checked before G9.
6. **The start on the real library.** Proposal: an empty new database there; tree, answers and yardstick are imported and
   recognise their songs by sound. The test data stays apart.

Smaller choices take the default written in the steps and go to `QUESTIONS.md`.

## 3. Rules for everything below

- **One resolver.** User's yes/no, then accepted sources within today's thresholds, then the rest as questions. Scores of
  different sources are never averaged. Two branches make one question: add, replace or reject.
- **Judgments are stored, structure is derived.** Every answer keeps date, what was asked, what was offered and what was said, "can't tell"
  included. Models and tree changes can be recomputed from them.
- **Learning** only from what the user confirmed; rejections are counter-examples; newer answers weigh more.
- **Measuring** only on unseen answers. Songs of the yardstick, their copies and songs of the same release are never
  trained on.
- Nothing learned changes a genre without a yes. Everything can be undone. Every screen works without any AI service.
- The current genre map stays exactly as it is, as one of the views.

## 4. Steps

Each step ends with tests, docs, a pull request into `next` and, where it says so, something for the user to try.

| Step | What | Done when |
|---|---|---|
| **G0 Solid ground** | A run from source refuses the default data folder unless told otherwise. Development has its own port and key names. `judgments`: answers with date and a lasting identity of the song (sound fingerprint, ISRC, artist/title/length), which survives deleting the row. "Protect my files", on by default in the installed app, locked in `core/actions.py`. Export and import of tree, genres and answers as open text. | A source run without a setting stops before it opens the database. With protection on, every way to move a file is refused in the core, undo and crash repair included; a test finds new ways that forget the lock. Answers exported from one database arrive at the same songs in another with other paths. |
| **G1 Yardstick** | The labelling page, apart from everything that learns | 200 songs can be labelled by ear and keyboard, stopped and continued. A test proves that no yardstick song reaches any training. **User: labels.** |
| **G2 Better ears** | Benchmark of the models in 1.5, alone and with label, artist, release, tempo and online facts. Methods for few examples and triplets. The same for the comparisons: replay of the real answers, questions chosen where they teach most, with some by chance kept for honest measuring; the result page says when more answers won't help. | `docs/BENCHMARK_GENRES.md`: what won, by how much, how uncertain, runtime per song and size on this laptop, what still fails. With 200 songs the uncertainty is about ± 7 points overall, and too large to judge single small genres. "No model is clearly better" is a valid result. |
| **G3 Engine** | Typed links, core/borderline, meaning by scene, anchors and near misses, versions of the tree with undo, the two-branches question, "did your view change?", hidden reference layer from Discogs (CC0 monthly data) and other sources whose licence allows it | Random edits, merges and undos always give back the exact tree and genres. A rejected genre never returns, whatever a source says. 50,000 songs stay within today's speed limits. |
| **G4 First two games** | "Odd one out" and "Where does it live?" on one messy genre (candidate: the songs that are only "Electronic"), as working prototypes in clearly different directions | A game takes 2 to 5 minutes and ends in a proposal with songs to hear, a decision and a visible change. Mouse only, keys only, screen reader. Design-critic without blockers. **User: chooses the direction.** |
| **G5 The new map** | Prototypes of a second, immersive view beside the current one; haze for doubt, halos for overlap; sort, split and merge on it; flat calm fallback | Smooth on this laptop with 50,000 songs, measured. Without WebGL and with reduced motion everything can still be done. **User: chooses.** |
| **G6 All games** | Split lab, Blind test, Collect the vibe, Wander, "which is more <genre>?" if few answers suffice, "Something's off" everywhere, explanations with own taste scales, small finishes, snapshots over time | Every row of the brief's table works from feeling to undo. "Which is more ...?" ships only if measured to need clearly fewer than 30 answers. |
| **G7 Assistants (MCP)** | Off by default. Search, genres, taste scales, draft playlists | Changes only land in Review with undo. A test proves that no path is sent and no tool deletes, moves or answers a game. The switch says that a cloud assistant receives what it reads. |
| **G8 Friends** | A friend's songs I don't own, ranked, with reasons | Hidden own songs are ranked clearly above chance; the reasons are true. The file has no sound data, so only facts such as genre, label, artist, tempo and key count. |
| **G9 Spotify** | By decision 5 | Read-only; policy checked again before building |
| **G10 What to buy next** | From labels, artists, remixers, gaps | First a test on the past: would it have predicted what was added later? If not better than "more of the same label", it isn't built, and that is said. |
| **G11 Where to get it** | Legitimate shops, artists' own free downloads | Terms of each service checked and noted. No scraping. |
| **G12 What I notice** | Optional; patterns from data, as questions, with songs | Tested against a fake server. No paid call without a yes. |
| **G13 Daily use** | Sensible rotation of copies, "Restore" in the app, update test from every released database version, two instances side by side, guide in plain language, release build | A damaged database is restored in the app, tested. Protection is proven on the installed build with a made-up library. **User: approves the release.** |

**Order while waiting for the user:** G0 first; then G1. While the user labels: the engine (G3) and the measuring code of G2. While the user
judges the first games: G5's groundwork and G7. G8 to G12 don't depend on the games.

## 5. What could go wrong

- **It is a lot.** The real library should not wait for all of it: after G0 and G13 it is safe to start, and every
  later step arrives as a normal update.
- **Better models may be too slow** for this laptop (4 cores, no graphics card). Then the best one that can read the library
  overnight wins, and the report shows what that costs in accuracy.
- **Some genres can't be heard.** Scene, era and label are not in the sound. The games must be able to say so.
- **Games can feel like work.** That is why two prototypes come before six games.

## 6. G10, first look at the past (2026-12-30)

Could Cratewise have named what was added later? Dates of the files in the test copy, copies counted once.

- **The dates are weak:** two of three files carry the same month (May 2025, probably one big copy), so the order before it is lost.
- **After that month, 181 songs came to 1,944.** 34 % are by an artist (or remixer) who was there already, 41 % on a label that was there (of 174 with a label), 54 % one or the other. So known artists and labels can reach about half at best; the rest can't be found this way.
- **With a small library it hardly works:** 507 songs before, 8 % of the later ones reachable.
- **Still open, and the real test:** whether the right songs come first among everything else those 842 labels released. That needs their catalogues: one pass through Discogs' monthly file (public domain, about 11 GB, read while it downloads, not stored). Not started; it needs the user's yes because of the size.

**The real test, with Discogs' file of 1 December 2026** (5.0 million electronic releases, 0.7 million of them by labels or artists of the test library, 7.5 million songs). Everything by a label or artist known *before* is ranked with what was known before; then: where are the songs that really came later?

| Before / after | Came later | In Discogs | Reachable | Among | Median better than | In the first 200 | In the first 1,000 | By chance in 1,000 |
|---|---|---|---|---|---|---|---|---|
| Released after 2018 | 246 | 115 | 70 | 146,111 | 87 % | 0 | 8 | 0.5 |
| Released after 2021 | 135 | 55 | 39 | 88,584 | 90 % | 3 | 8 | 0.4 |
| Released after 2023 | 77 | 27 | 20 | 53,133 | 98 % | 4 | 10 | 0.4 |
| Files from after May 2025, all years | 178 | 84 | 55 | 867,329 | 96 % | 0 | 2 | 0.1 |

Artist and label together (both weighed against how much they release). The style on Discogs adds nothing.

- **It works for new releases, not for the whole past.** For the last few years it is about 20 times better than chance. Among 867,000 songs of all years it can't pick a handful.
- **It names only songs of known artists and labels,** and Discogs holds about a third of the newest songs: digital releases are missing or late. Of 77 songs that came after 2023 at most 20 could have been named.
- What is not counted: songs in the list the user would have liked but never got. So the list may be better than these numbers. Only the user's ears can say.
- The limits of the weights were set once by judgement, not tuned. The library is the user's own test copy of about 2,000 songs.
- **What follows:** build it as "New from your artists and labels" for the last two years, with the reason ("4 by this artist, 7 on this label"), collected in the same pass that already looks for matches on Discogs, so nothing more is downloaded.

## 7. Two layers, and a map for songs with several genres (2026-12-30)

**The user said yes to two layers** ("yes that sounds amazing"). Built with D-128, the health check with D-131:

- **Public** (file tags, Discogs): always kept, marked as borrowed, fills the gap where the user said nothing. Never teaches the learner.
- **Own:** what the user confirms, in games or by hand. Shown first and written to the stick. Cratewise only suggests.
- **A public address for every own genre:** the same as, a kind of, a mix of two, or only mine. Suggested, confirmed with a click.
- **A switch for the pictures:** My ears (borrowed ones paler), The world, Compare (where the two disagree).
- **Afterwards:** a health check per genre as a game (recognised blind? typical songs? told apart from its neighbour?).

**The map (G5).** The user asks how a hierarchy can show a song that is Deep House and Tech House; it must be at least as beautiful as today's bubbles, which stay as they are. The idea to try in prototypes:

- **Genres form the tree, songs don't.** Circles in circles stay the picture of the tree. A song is one light, once, placed by its `share` between its genres.
- **Counting:** the shares of a song add up to one song. 70 % Deep House and 30 % Tech House count once in House.
- **Neighbours by shared songs:** genres with many songs between them lie side by side and grow a bridge. Genres in different families get a thread; the song stays with its main genre.
- A genre with two parents works the same way: it lies in the main one, with a thread to the other.

## 8. Priorities changed (2026-12-30)

- **G10 to G12 are on hold** at the user's wish ("this has not a high priority"). The half-built collecting and ranking of new
  releases is on the branch `feat/new-releases`: no page, no tests, not merged.
- **First: genre magic has to be a joy from A to Z.** The user asked who defines the hierarchy and its top level, and can't see
  the whole way. They are right: the first tree is a fixed list of 68 genres (`core/genre_seed.py`) and nobody is asked about it.
  In the test copy (2,162 songs) 34 of them are used, 478 songs are only "Electronic" and 332 have no genre.
- **Approved 2026-12-30, record bags and guide built (D-132, D-133):** collect names automatically, then a short start in which the user makes the top level from their
  own songs, then the games on the messiest places, then only new songs. Waits for the user's yes.
