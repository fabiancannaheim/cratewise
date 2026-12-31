# Data model

SQLite, one file. Pragmas on every connection:

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
```

## Migrations

- Files in `src/cratewise/db/migrations/NNNN_description.sql`, applied in order.
- Table `schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT)`.
- The runner applies each pending file in a transaction and refuses to start if the DB
  is newer than the code.
- Before applying migrations to an existing DB, copy it to `cratewise.sqlite3.bak-<version>`.
- Never edit a migration that has been released; add a new one.

## Conventions

- Timestamps: ISO 8601 UTC text (`2026-12-19T15:04:00Z`).
- Booleans: INTEGER 0/1.
- Nullable means "unknown / not analyzed yet". Distinguish "not analyzed" from
  "analyzed, value absent" via `analysis_runs`.
- JSON columns are TEXT with valid JSON.

## Tables (version 1)

### library_roots
The only place library roots are stored (D-013); not duplicated in config.toml.

| column | type | notes |
|---|---|---|
| id | INTEGER PK | |
| path | TEXT NOT NULL | exact OS path |
| path_key | TEXT NOT NULL UNIQUE | comparison key (see ARCHITECTURE.md) |
| added_at | TEXT | |
| enabled | INTEGER DEFAULT 1 | 0 = left out of scans; also the old folder after a switch (D-057) |

### tracks
One row per **audio file** (not per song). Duplicates are separate rows, linked via
`duplicate_members`.

| column | type | notes |
|---|---|---|
| id | INTEGER PK | |
| root_id | INTEGER FK → library_roots | |
| path | TEXT NOT NULL | exact OS path |
| path_key | TEXT NOT NULL UNIQUE | |
| rel_path | TEXT | path relative to root, for display |
| filename | TEXT | |
| ext | TEXT | lowercase, no dot |
| size_bytes | INTEGER | |
| mtime_ns | INTEGER | from `os.stat` |
| content_hash | TEXT | quick hash `b2q1:<hex>`: BLAKE2b of size + 256 KB at start, middle and end (D-016); NULL for online-only/unreadable files; full hash only on demand |
| status | TEXT | `present`, `missing`, `quarantined`, `cloud_only`, `unreadable` |
| first_seen_at | TEXT | |
| last_seen_at | TEXT | |
| — file info — | | |
| codec | TEXT | mp3, pcm_s16le, alac, flac, aac … |
| container | TEXT | |
| is_lossless | INTEGER | by format |
| bitrate_kbps | INTEGER | |
| bitrate_mode | TEXT | CBR/VBR/unknown |
| sample_rate | INTEGER | |
| bit_depth | INTEGER | null for lossy |
| channels | INTEGER | |
| duration_s | REAL | |
| — tags (as read from file) — | | |
| artist | TEXT | |
| title | TEXT | title without mix part if separable |
| mix | TEXT | "Original Mix", "Extended Mix", "XYZ Remix" … |
| album | TEXT | |
| album_artist | TEXT | |
| label | TEXT | publisher / TPUB / label |
| catalog_no | TEXT | |
| year | INTEGER | |
| genre_tag | TEXT | genre as found in file (user genres come later in `labels`) |
| comment | TEXT | |
| isrc | TEXT | |
| tag_bpm | REAL | BPM stored in tags, if any |
| tag_key | TEXT | key stored in tags, if any |
| has_artwork | INTEGER | |
| — audio analysis — | | |
| bpm | REAL | detected |
| bpm_confidence | REAL | 0–1 |
| key | TEXT | e.g. "A minor" |
| key_camelot | TEXT | e.g. "8A" |
| key_confidence | REAL | |
| lufs | REAL | integrated loudness |
| peak_db | REAL | sample peak in dBFS (migration 0003; was `true_peak_db`) |
| energy | REAL | 0–1, see ANALYSIS.md |
| intro_bars, bass_in_bars, breaks, outro_bars | INTEGER | how the song is built (0022), see ANALYSIS.md, parts |
| kick_hz, kick_ms | REAL | tone and length of the kick (0028), NULL = not read or not sure |
| — quality — | | |
| cutoff_hz | INTEGER | estimated effective bandwidth |
| quality_verdict | TEXT | `ok`, `fake_lossless`, `low_bitrate`, `suspicious`, `unknown` |
| clipping_ratio | REAL | |
| — fingerprint — | | |
| fingerprint | BLOB | Chromaprint raw fingerprint (int32 array) |
| fingerprint_duration_s | REAL | |
| — normalized keys for matching — | | |
| match_key | TEXT | normalized "artist|title|mix" (see CLEANUP.md) |

Indexes: `path_key` (unique), `status`, `bpm`, `key_camelot`, `ext`, `is_lossless`,
`quality_verdict`, `match_key`, `content_hash`, `duration_s`, `artist`, `title`,
`year`, `genre_tag`. Add a FTS5 virtual table `tracks_fts(artist, title, mix, album,
label, filename)` kept in sync by triggers, for fast search.

### analysis_runs
Tracks which analyzer ran on which file at which version.

| column | type | notes |
|---|---|---|
| track_id | INTEGER FK → tracks ON DELETE CASCADE | |
| analyzer | TEXT | analyzer name |
| version | INTEGER | analyzer version at run time |
| status | TEXT | `ok`, `failed`, `skipped` |
| error | TEXT | message if failed |
| file_mtime_ns | INTEGER | mtime the analysis was based on |
| ran_at | TEXT | |
| duration_ms | INTEGER | |
| extra | TEXT JSON | analyzer outputs that don't have a column (keeps plugins flexible) |
| PK | (track_id, analyzer) | |

Rule: a new analyzer plugin may store all its output in `extra` without a migration.
Values that need filtering/sorting in the UI get a proper column via a migration.

### jobs
| column | type | notes |
|---|---|---|
| id | INTEGER PK | |
| kind | TEXT | `scan`, `analyze`, `find_duplicates`, … |
| params | TEXT JSON | |
| status | TEXT | `queued`, `running`, `paused`, `completed`, `failed`, `cancelled`, `interrupted` |
| total | INTEGER | |
| done | INTEGER | |
| errors | INTEGER | |
| message | TEXT | human readable (why it failed / was cancelled) |
| result | TEXT JSON | summary counts when finished (migration 0002) |
| created_at / started_at / finished_at | TEXT | |

### job_errors
`id, job_id FK, track_id FK NULL, path TEXT, analyzer TEXT NULL, error TEXT, at TEXT`

### duplicate_groups
| column | type | notes |
|---|---|---|
| id | INTEGER PK | |
| kind | TEXT | `exact`, `same_audio`, `same_metadata` (see CLEANUP.md) |
| confidence | REAL | 0–1 |
| keeper_track_id | INTEGER FK → tracks | current choice |
| keeper_source | TEXT | `auto` or `user` |
| status | TEXT | `open`, `resolved`, `ignored` ("not duplicates") |
| created_at / updated_at | TEXT | |

### duplicate_members
`group_id FK, track_id FK, score REAL, reasons TEXT JSON, PK(group_id, track_id)`

### issues
| column | type | notes |
|---|---|---|
| id | INTEGER PK | |
| track_id | INTEGER FK | |
| kind | TEXT | `fake_lossless`, `low_bitrate`, `missing_tags`, `unreadable`, `missing_file`, `clipping`, `bpm_mismatch`, … |
| severity | TEXT | `info`, `warning`, `problem` |
| details | TEXT JSON | |
| status | TEXT | `open`, `ignored`, `resolved` |
| created_at | TEXT | |

Unique on (track_id, kind). Issue finder recomputes `open` issues; `ignored` stays ignored.

### action_log
| column | type | notes |
|---|---|---|
| id | INTEGER PK | |
| batch_id | TEXT | groups actions done with one click |
| action | TEXT | `quarantine`, `restore`, … |
| track_id | INTEGER FK NULL | |
| src_path | TEXT | |
| dst_path | TEXT | |
| status | TEXT | `planned`, `moving`, `applied`, `failed`, `restoring`, `undone` (D-020) |
| error | TEXT | |
| created_at / applied_at / undone_at | TEXT | |
| size_bytes | INTEGER | size when moved (migration 0004) |
| restored_path | TEXT | where an undo put the file, if not its old place (0004) |

### action_batches
One row per user action (migration 0004): `batch_id TEXT PK, action TEXT, label TEXT`
(e.g. "Resolved 12 duplicate groups"), `folder TEXT` (quarantine folder used),
`groups TEXT JSON` (duplicate groups to mark resolved), `created_at TEXT`.

### settings
`key TEXT PK, value TEXT JSON` — for UI state that shouldn't live in config.toml
(column choices, saved filters).

## Tables (version 2: playlists)

### playlists
Imported playlists (migration 0005, docs/PLAN_V2.md) describe songs only; they never point at
files. Own playlists (migration 0015, D-052) name one file per entry. Neither changes files.

| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | kept when the same playlist is imported again |
| source | TEXT | `own`, `spotify`, `spotify_liked` (Liked Songs) or `csv` |
| source_id | TEXT NULL | Spotify playlist id; `liked` for Liked Songs; NULL for CSV |
| name, owner, description, url, image_url | TEXT | as Spotify reports them |
| snapshot_id | TEXT NULL | Spotify's version marker; differs → "changed since import" |
| track_count | INTEGER | number of imported items (podcasts and empty slots skipped) |
| imported_at | TEXT | UTC ISO time of the last import |

`UNIQUE(source, source_id)`; re-importing replaces the items.

### playlist_items
`playlist_id → playlists(id) ON DELETE CASCADE, position INTEGER` (PK together),
`external_id` (Spotify track id; NULL for local files and CSV rows without URI),
`artist` (display, ", "-joined), `artists TEXT JSON`, `title`, `mix` (split off the
title: "Strobe - Radio Edit" → "Strobe" + "Radio Edit"), `album`, `isrc` (upper case;
indexed), `duration_s REAL`, `url`, `added_at`.
Own playlists only: `track_id → tracks(id) ON DELETE SET NULL`, the file; `swapped_from`, the
removed duplicate it named before the kept copy took over (undo goes back to it). Artist, title …
are the ones from when it was added, used once the file is gone.

### playlist_decisions
The user's answers "this file is / isn't that song" (migration 0006): `item_key TEXT`
(`sp:<spotify id>`, `isrc:<ISRC>` or `meta:<artist|title|mix>`), `track_id → tracks(id)
ON DELETE CASCADE`, `verdict` (`same` / `not`), `decided_at`; PK `(item_key, track_id)`.
Keyed by the song, so an answer applies in every playlist and survives re-imports.
Match results themselves are not stored; they're computed on request (D-024).

### track_blobs
Larger per-track data that list queries never need (migration 0007): `track_id →
tracks(id) ON DELETE CASCADE`, `name` (`waveform`), `data BLOB`; PK `(track_id, name)`,
`WITHOUT ROWID`. Written by the analysis pipeline for analyzers that declare `blobs`
(and by the waveform endpoint on demand). Waveform layout: see
`analyzers/waveform.py` (b"CWF1", seconds, points, flags, then 4 × points bytes).

The Spotify login itself is **not** in the database: it lives in `spotify-token.json`
next to it (data folder), so a database backup or copy never carries account access.

## Value layers (migration 0008, M11, D-035)

- `tracks.tag_artist`, `tag_title`, `tag_mix`, `tag_album`, `tag_label`,
  `tag_catalog_no`, `tag_year`, `tag_isrc`: what the file's tags say (owned by the tags
  analyzer).
- `tracks.artist`, `title`, … and `match_key`: the **shown** values, written only by
  `core/values.refresh_shown` (own > accepted > tag > automatic found value).
- `tracks.value_sources`: JSON `{field: source}` for shown values not from the tag.
- `track_values(id, track_id → tracks ON DELETE CASCADE, field, value, source, source_ref,
  confidence, status auto|review|accepted|rejected, url, quote, fetched_at, decided_at,
  inherited_from)`.
  - At most one `source = 'user'` row per (track, field).
  - `value = ''` means "explicitly empty".
  - `inherited_from` marks rows copied to a keeper on a resolve; undo deletes them.
- `tracks_fts` also indexes `tag_artist`, `tag_title`, `tag_mix`.

## Reserved for version 2+ (don't create yet; keep names free)

- `labels(track_id, namespace, value, source, confidence, locked, created_at)`
  — namespaces like `genre`, `mood`, `time_of_day`; `source` in `user|rule|model|import`.
- `label_vocab(namespace, value, sort_order, color, description)` — the user's own lists.
- `embeddings(track_id, model, vector BLOB)` — for similarity and mood models.
- `external_ids(track_id, service, external_id)`.

Because a *file* is the unit in `tracks`, labels in v2 should attach to the duplicate
group's keeper and be copied/propagated on resolution. Decide details in v2.

## Genres (migration 0009, M15, D-037)

- `genres` (id, name, `name_norm` unique, description, `bpm_hint_min/max`, `created_by`
  seed|user) · `genre_parents` (child, parent; never the same; no loops, checked in code)
  · `genre_aliases` (genre, alias, `alias_norm` unique) · `genre_closure` (ancestor,
  descendant, depth; rebuilt after every tree edit).
- `genre_map` (source, `raw_norm`, `raw_example`, `target_kind` genre|label|ignore,
  target id; deleting a genre deletes its mappings, so the names show as unmapped again).
- `track_genres` (track, genre, source; `raw_name`, confidence, status
  auto|review|accepted|rejected, `shown` = one of the track's most specific genres).
  Rows with source `user` are only changed by the user.
- `tracks.genre_names`: the shown names, joined with ", " (column, sorting, search).

## Identify online (migration 0010, M12, D-038)

- `identifications`: one row per file, the latest result: `state` (auto / review /
  accepted / rejected / none / failed), `recording_mbid`, `release_mbid`, `cover` (file
  name in `<data>/online-covers`), `score`, `length_diff_s`, `via` (acoustid / isrc),
  `reason`, `candidates` (JSON), `looked_up_at`, `decided_at` (set = the user decided).
- `ext_cache(source, key)`: raw answers (zlib JSON) of AcoustID, MusicBrainz recordings,
  releases and ISRCs, and "no cover" answers, shared by all files.
- `rate_limits(service, next_at)`: the shared speed limits.
- `request_log`: what was sent where (service, what, track, HTTP status, ms); never keys.
- Found values themselves are `track_values` rows with source `musicbrainz`.

## Planned (version 3, not migrated yet)

`track_display` isn't needed (D-035).

Labels (migration 0013, M17, D-049): `label_sets` (mood, time, role), `labels` (`rule`: which
built-in rule guesses it), `track_labels` (source `user` or `rule`; status `auto`, `accepted`,
`rejected`; `shown`; `inherited_from` like in `track_values`). `track_genres.inherited_from` too.

## Sound models (migration 0011, M13, D-047)

- `tracks.arousal`, `valence` (1-9), `mood_happy`, `mood_sad`, `mood_relaxed`,
  `mood_aggressive`, `mood_party`, `sound_electronic`, `sound_acoustic`, `danceability`,
  `voice` (0-1): written by the `sound` analyzer, NULL until the optional models have run.
- `tracks.sound_x`, `sound_y` (0-1): place on the sound map (`core/sound_map.py`).
- `track_blobs` name `sound`: `CWS1`, then float16 values: embedding (1280), styles (400),
  themes (56). `analysis_runs.extra` keeps the top 5 styles and themes with their names.
- `track_genres.source = 'model'`: a style as a suggestion, always status `review`.
- `settings.sound_models_accepted`: when the user accepted the models' licence.

## Attributes (migration 0027, D-096)

- `track_traits`: one row per song, one column per attribute, 0 (least in this library) to 1 (most), NULL = not known. Derived, can be made again.
- `idx_tracks_axes` on `tracks` (bpm, energy, status, genre_names): the first picture of the Overview.
- Filter `dims=dark:0.8:,length:5:7.25`: from, and up to but not including (`core/dimensions.py`).

## Discogs (migration 0012, M14, D-048)

- `discogs_matches`: per track the chosen release (`release_id`), the month of the data (`dump`)
  and what it says (`data`, JSON: title, artist, label, catalog_no, year, styles, country, format,
  track).
- `track_values.source = 'discogs'`: label, catalog_no, year, album, status `auto`.
- `track_genres.source = 'discogs'`: from the styles, status `auto`.
- `settings.discogs_dump`: the month read last.

## AI fact search (migration 0014, M16, D-050)

- `ai_answers`: per track and field `found`, `uncertain` or `not_found`, so a question isn't paid
  for twice. The values are in `track_values` (source `llm`, status `review`; `confidence` 0.6 =
  quote found on the page, 0.3 = not confirmed).
- `ai_spending`: one row per question with searches, tokens and dollars. `assumed = 1`: no answer
  came back, so the most it can have cost is booked. Never deleted; the monthly limit adds it up.

## Answers on Review (migration 0016, U9, D-063)

- `review_answers`: one row per answer: `kind` (genre, detail, recording), `changes` (JSON: per track the
  rows before and after), `undone_at`. The last 1,000 are kept.

**0021_compare (M35 F6):** `friend_compares` (last result per friend), `friend_matches` (each of their songs: owned, owned_edit,
uncertain, missing), `friend_only_mine`, `wishlist` (songs to get; `removed_at` keeps a removed one a day for Undo).

**0023_studio_notes (S4, D-086):** `studio_notes`: notes at a moment of an own track. `song` is the name its versions share, `version` the file it was
written on, `at_ms` the moment in that file, `done`.

**0024_library_version (D-087):** `library_version`: one number that triggers raise with every change to a track, an ISRC found online or a library
folder that matters for matching songs.

**0025_friend_match_track (D-092):** `friend_matches.track_id`: the file of mine a comparison means.

**0042_friend_fit (D-125):** `friend_matches.fit` (how well their song suits my library, higher is better) and `why` (JSON: artist, label or genre and
how many of my songs share it).

**0026_upgrades (M21, D-094):** `wanted_upgrades` (songs to get a better copy of), `upgrades` (which file replaced which, with the measured
numbers of both; whether it still holds is in `action_log`), `playlist_decisions.inherited_from` (the removed copy an answer came from; undo
deletes it).

**0030_samples (D-099):** `sample_folders` (chosen by the user) and `samples`: one row per audio file in them, apart from `tracks`. `kind_from` says who named the kind
(`user`, `name`, `sound`), `digest` finds equal sounds, `features` holds the 32 numbers "more like this" compares, `x`/`y` the place on the map, `kick_shape` a kick's low end, `version` the reading.

**0031_sample_tone (D-101):** `samples.tone`: the note a bass or melodic sample was heard to play, apart from `note`, which comes from its name.

**0033_ear (D-108):** `comparisons`: the user's answers to "which of these two is more …" (`again`: a pair that came back), and `track_traits.peak_time` (moved by 0034).

**0034_any_ear (D-111):** `ear_scales`: the user's own questions (key `own1` ..., name, the words at both ends); the built-in ones are in `core/ear.py`. `track_ears`: the place (0-1) of every song on each scale in use; replaces `track_traits.peak_time`, whose values move over.

**0032_more_character (D-103):** `tracks.tuning` (cents from 440 Hz, empty if unclear) and nine columns in `track_traits`.

## Answers without their song (0035, D-114)
`kept_songs` (what identifies a song: names, ISRC, length, file hash, fingerprint; `track_id` is empty until it is found), `kept_answers` (one row per genre, label or field) and `kept_comparisons`. Filled before a folder is forgotten and by a file of answers; emptied as songs come back.

## The yardstick (0036, D-115)
`yardstick`: one row per question (song in `kept_songs`, place in the order, `why`: random, rare or again) with the answer in the user's words. Read only by `core/yardstick.py` and the answers file; never by anything that learns.

## Changes to the genres (0037, D-116)
`genre_steps`: one row per change of the tree or of what names mean, with the rows before and after (`changes`) and the steps it marked as undone (`flags`). Written by `core/genre_steps.step`, read by `core/genre_history.py`.

## How well a song fits, and links between genres (0038, D-117)
`track_genres.fit` and `kept_answers.fit`: `core`, `borderline` (accepted) or `near` (rejected), only on the user's own answers. `genre_links`: notes between two genres, `influenced` (from comes from to) or `confused` (both ways, smaller id first).

`share` on both tables (0043, D-127): the song lies between two genres; how much of it is this one. The two add up to 1. Counts only while exactly two genres of the song have one.

## Two layers of genres (0044, 0045, D-128)
`track_genres.public`: 1 on the rows (source `tag` or `discogs`) that make up what the world calls the song. `shown` stays what the song is called. `tracks.genre_own`: 1 = the genres in `genre_names` are the user's own word, 0 = borrowed or none, empty = not worked out yet (done once at the next start). `tracks.genre_public`: the public ones as text. All of it is worked out by `genres.recompute`.

`genre_addresses`: what the user confirmed about where others find a genre (`same`, `kind_of`, `mix`, `mine`) with one or two public names. Part of the history of the tree.

## Did your view change? (0039, D-119)
`view_checks`: pairs of songs with a yes and a no to the same genre that the user was asked about, with the answer (`both`, `newer`, `older`) and what it changed.

## Genre games (0040, D-120)
`games` (kind `odd` or `home`, genre, when settled, what was decided) and `game_rounds` (what was asked, what was said, as JSON).

## Playlist drafts (0041, D-124)

`playlist_drafts`: playlists an AI assistant proposes (name, note, track ids in order). `settled_at` empty: waits
on Review. `playlist_id`: the playlist made from it. Genre suggestions of assistants are rows of `track_genres`
with source `assistant` and status `review`.

## Record bags (0047, D-132)

`genres.bag`: 1 for a genre the user packed their music into. Part of the genre history (undo) and of the answers file.

## Games without a fixed list of kinds (0046, D-131)
`games.kind` is `odd`, `home` or `check`, checked in `core/games.py`. A round of `check` keeps `songs` (one), `from` (where it lies) and `pair` (the two genres) in `asked`.

## Beat grids set by hand (0049, D-147)
`track_grids`: one row per song whose grid the user set. `sections` is a JSON list of [a beat in ms, BPM from there, its place in the bar]; the first one also counts back to the start. `found_bpm`: what the analysis says, for when the grid goes. `inherited_from`: as for cues.

## Import from Rekordbox (0050, D-148)
`rekordbox_imports`: one row per import. `result`: what is shown about it. `before`: JSON with the playlists it made, and the cues and grids of each song as they were and as they became; the undo takes back only what is still as it came. `track_grids.source` is 'user' or 'rekordbox'.

## Examples for the ear (0051, D-154)
`ear_examples`: songs the user is sure about, per question (`scale`, `track_id`). They steer which pairs are asked and are shown with their place in the result.
