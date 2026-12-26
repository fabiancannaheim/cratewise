# Plan: own genre tree, labels and the genre map

Status: **built** in M15 (2026-12-25, D-037; accepted as D-033). Q-G1–Q-G3 answered by
the user, Q-G6 and Q-G7 settled while building (see section 13 and D-037, including two
small deviations: the lookup order of 5.2 and the tempo-hint rule of 5.5). Q-G4 and
Q-G5 wait for M13 / M12.
Part of version 3 "Enrich" (PLAN_ENRICH.md). Docs only: no code, migrations or
dependencies yet.

## 1. What the user wants (requirements)

- **G1 Editable hierarchy.** Genres form a hierarchy the user edits: create, rename,
  move, merge, delete. A genre can have **several parents** (Melodic House & Techno sits
  under both House and Techno) and **several aliases** ("Chill Out", "Chillout",
  "Downbeat").
- **G2 No loops.** Cratewise refuses any change that would make a genre its own
  ancestor, and says why ("House is already below Deep House: Deep House → … → House").
- **G3 Tracks keep only their most specific known genres.** If a track is known as
  Deep House, it isn't also stored as House; House follows from the tree. A track can
  have **several** genres (Deep House *and* Organic House). Each one has a **source** and
  a **confidence**.
- **G4 Filter by genre.** Picking a genre includes all its descendants ("House" finds
  Deep House tracks). Options: **only this genre** (tracks stored with exactly this
  genre, not its descendants), **exclusions** ("House but not Tech House"), and "no
  genre yet".
- **G5 Map outside names to own genres.** File tags, Discogs genres and styles,
  MusicBrainz genres and the sound model's styles are translated into the user's genres.
  Names nobody has mapped yet appear in an **Unmapped** list, to assign in a few clicks.
- **G6 A first tree** is proposed (section 9), the user edits it from there.
- **G7 Mood, time of day and set role are not genres.** They are separate label lists
  (section 8). A track can be "Deep House", "sunset" and "warm-up" at the same time.
- **G8 See the tree.** A visual map of the genre tree that the user can drill into,
  down to the tracks of one genre (section 7).
- **G9 The user always wins** (as R2 in PLAN_ENRICH.md): genres the user set or removed
  by hand are never changed by a job.

## 2. Where it fits

| When | What | Why |
|---|---|---|
| **M15 Genre tree** (**right after M11**, before M12; decided 2026-12-25) | Tree, aliases, loop checks, the genre map with the **file tag** source, manual genres, filters, the genre map view and genre pages, the Unmapped list | Needs no online source: the Beatport genres already in the file tags give a useful start, and every later source just plugs in a new mapper. The user gets it months earlier. |
| M12 Identify | adds the **MusicBrainz** mapper | genres come with the recording/release |
| M13 Sound models | adds the **model style** mapper (the 400 Discogs styles of the EffNet model) | covers files with no or useless tags |
| M14 Discogs | adds the **Discogs** mapper (genres + styles of the linked release) | the best source for electronic styles |
| **M17 Labels** (new number; was part of M15) | mood, time of day, set role (section 8), rules over model outputs, corrections | needs M13's mood outputs to be more than manual |

The file tags of the test copy show why later sources matter: of 2,028 files, **1,569
are tagged only "Elektronische Musik"**, 187 have no genre, and about 270 carry real
genres, almost all Beatport's ("Melodic House & Techno" 64, "Deep House" 56, "Indie
Dance" 32, "Organic House / Downtempo" 24, …). With file tags alone most tracks will land
in "Electronic" and no deeper; Discogs and the model fill in the rest.

## 3. Data model (proposed migrations, written in M15)

| table | columns | notes |
|---|---|---|
| `genres` | id, name, name_norm (unique), description, color_hint, bpm_hint_min, bpm_hint_max, created_by (`seed`/`user`), created_at | `name_norm`: NFC, casefold, `&`→`and`, spaces and punctuation collapsed. `bpm_hint_*`: optional typical tempo, used **only for suggestions** (5.5), never as a filter. |
| `genre_parents` | child_id, parent_id, PK (child, parent) | Several parents allowed; roots have none. Loop check in section 4. |
| `genre_aliases` | genre_id, alias, alias_norm (unique) | An alias can't equal another genre's name or alias. |
| `genre_closure` | ancestor_id, descendant_id, depth | Every genre is its own ancestor (depth 0). **Derived**: rebuilt in the same transaction as any tree change (a few thousand rows at most). Makes "this genre and everything below" one indexed join. |
| `genre_map` | source, raw_norm, raw_example, target_kind (`genre`/`label`/`ignore`), target_id, created_by, created_at | Several rows per raw name allowed ("Deep House / Tech House" → both). |
| `track_genres` | track_id, genre_id, source, source_ref, raw_name, confidence, status, created_at | **The resolved result**, see 3.1. Index (genre_id, track_id). |
| `label_sets`, `labels`, `track_labels` | section 8 | Flat lists, no hierarchy. |

### 3.1 How track genres are computed
1. **Evidence**: raw names per source with confidence:
   - the file's genre tag (column `genre_tag`, owned by the tags analyzer);
   - found values in `track_values` (fields `genre`/`style`, PLAN_ENRICH.md 3.2):
     MusicBrainz, Discogs, model.
2. **Mapping**: each raw name goes through `genre_map` (section 5) and becomes zero, one
   or more own genres. Unmapped names are counted for the Unmapped list.
3. **Acceptance**: per source a rule decides `auto` (counts right away) or `review`
   (shown as a suggestion) or nothing (section 5.3).
4. **Most specific only**: from the accepted genres, drop any genre that is an ancestor
   of another one in the set. Deep House + House → Deep House. Deep House + Organic House
   → both. When several sources support the same genre, the row keeps the strongest
   source and its confidence, and the drawer lists the others.
5. **User rows** (`source = 'user'`) come first and are never recomputed:
   - `accepted`: the user added this genre;
   - `rejected`: the user removed it. No source can bring it back, nor any of its
     descendants (if the user says "not Techno", a model guess of "Peak Time Techno" is
     dropped too).
6. Recomputation is cheap and runs after a scan, after a source delivers, after a
   mapping change and after a tree change (a job when it touches more than a few
   thousand tracks). The same input always gives the same rows (idempotent; tested).

The display value for the library column "Genre" is the names of the track's genres,
strongest first (`track_display`, PLAN_ENRICH.md 3.3). The raw tag stays visible in the
drawer ("Tag: Elektronische Musik").

## 4. Editing the tree, and no loops

- **Add a parent** (child C, new parent P): refused if P = C or P is a descendant of C
  (`genre_closure` lookup). The error names the path. Checked inside a write transaction,
  so two edits can't race into a loop. SQLite triggers can't run recursive queries, so the
  check is in the application, plus a startup self-check and a property test (random
  edits never produce a cycle; the closure always equals a fresh computation).
- **Remove a parent:** allowed; if it was the last one, the genre becomes a root.
- **Move** = remove one parent + add another, as one step (drag and drop in the outline).
- **Rename:** the old name becomes an alias automatically (old tags keep mapping).
- **Merge A into B:** A's tracks, aliases, mappings and children move to B, A's name
  becomes an alias of B. Undoable for as long as the History keeps it.
- **Delete:** asks what happens to its tracks (move up to its parents, or drop) and to
  its children (attach to its parents). Mappings pointing to it become unmapped again.
- **Redundant edges are allowed but flagged** ("Deep House → House" while Deep House is
  already below House through Tech House?). This is harmless, and the outline shows a
  hint.
- Everything is local and in the database. Tag writing (v4) will later write the
  shown genre names into files, after confirmation.

## 5. Mapping outside names to own genres

### 5.1 Sources and their raw names

| source (`genre_map.source`) | raw names | where from | notes |
|---|---|---|---|
| `tag` | the genre tag text | file tags, incl. Beatport downloads ("Organic House / Downtempo") | today's only source |
| `discogs_genre`, `discogs_style` | e.g. "Electronic", "Deep House" | M14, release level | Discogs has ~15 broad genres and a long style list |
| `musicbrainz` | e.g. "deep house" | M12, `inc=genres` on recording / release / release-group ([API](https://musicbrainz.org/doc/MusicBrainz_API)); full list via `/ws/2/genre/all` | genres are tags with votes; votes give the confidence |
| `model:discogs400` | e.g. "Electronic---Deep House" | M13, the EffNet output (PLAN_ENRICH.md 8) | the 400 labels are Discogs styles, so they **reuse the `discogs_style` mappings** by default |

### 5.2 Lookup order for one raw name
1. An explicit mapping for this source and name.
2. An explicit mapping for the same name from another source (with a hint in the
   Unmapped list, so one decision covers "Deep House" from tags, Discogs and the model).
3. A genre whose name or alias matches (normalized).
4. Compound names ("Tech House/Deep House", "Minimal / Deep Tech"): if the whole name
   is unknown and the parts are known, suggest the split; never split silently (some
   compound names are one genre, e.g. Beatport's "Melodic House & Techno").
5. Otherwise **unmapped**.

`target_kind = label` sends a name to a label list instead (a tag "Sunset" → time of
day), and `ignore` drops junk ("Other", "Unknown", "www…").

### 5.3 Confidence and acceptance per source (starting values, to calibrate in M15)

| source | confidence | counts automatically when |
|---|---|---|
| user | 1.0 | always |
| tag | 0.9 | always (it's the user's or the shop's own label) |
| Discogs | 0.8 × the release-match confidence (PLAN_ENRICH.md 6.4) | release accepted by the identify rules |
| MusicBrainz | votes for the genre ÷ votes of the top genre, × match confidence | ≥ 0.5 and the recording was accepted |
| model | the style activation | ≥ 0.5 and among the top 3; 0.2–0.5 only as a suggestion (Q-G4) |

A catch-all like "Elektronische Musik" mapped to **Electronic** is harmless: as soon as
anything more specific is known, rule 3.1.4 hides it.

### 5.4 The Unmapped list
- One row per raw name: source(s), how many tracks, 3 example tracks (playable), and
  suggestions (similar genre names, the compound split, what the same name maps to from
  another source).
- Actions: **map to…** (type-ahead over genres and aliases; several targets allowed),
  **create genre here** (with a parent picked), **add as alias** of a genre, **send to a
  label list**, **ignore**.
- Keyboard flow like Duplicates: J/K to move, Enter to accept the first suggestion.
- Sorted by track count, so the first 10 decisions cover most of the library.
- A mapping change shows its effect before saving: "412 tracks change genre".

### 5.5 Scene words and tempo hints
Some genre words mean different things to different people. The clearest case is
**"downtempo"** (section 9.1): in the Berlin / Garbicz house scene it means slow, groovy
house around 90–112 BPM; in shop and database jargon it means chill-out in the style of
Thievery Corporation. Two tools handle this:

- **Mappings per source.** The same raw name can map differently by source: the user's
  own file tag "Downtempo" → **Slow House**, while Discogs' and the model's "Downtempo"
  → **Downtempo**. The Unmapped list shows the source next to each name, so this is one
  decision per source.
- **Tempo hints (suggestions only).** A genre can carry a typical BPM range. When a
  track's measured BPM falls inside the range of a *more specific sibling or child*
  of a genre it already has, Cratewise suggests that genre (status `review`, never
  automatic):
  - Deep House / Afro House / Organic House / Tribal House / Downtempo at 88–112 BPM →
    "Slow House?";
  - from M13 on, also a house-family model style with high danceability at 88–112 BPM.
  The user answers Yes / No in the review list (or in bulk on a library selection), and
  the answer is a user value (3.1.5). Half / double tempo errors (a 104 BPM track read as
  208) are caught by the existing BPM checks; a hint never fires on BPM values outside
  60–200.

## 6. Filtering

- URL parameters, so views can be saved and bookmarked:
  - `genre=12,15`: tracks with a genre **in or below** any of these;
  - `genre_only=12`: tracks stored with exactly this genre;
  - `genre_not=30`: drop tracks with a genre in or below these (one match is enough to
    exclude: "House but not Tech House" also drops a track that is both);
  - `genre_none=1`: no genre yet.
- SQL: `EXISTS (SELECT 1 FROM track_genres tg JOIN genre_closure c ON c.descendant_id =
  tg.genre_id WHERE tg.track_id = t.id AND tg.status IN ('auto','accepted') AND
  c.ancestor_id IN (…))`. Perf budget as today: < 300 ms at 50,000 tracks (perf test).
- Counts per genre "with everything below" count each track **once**, even if it sits
  in two child genres (`count(DISTINCT track_id)`).
- The library filter bar gets a **Genre** picker: a searchable tree with checkboxes,
  click = include, Alt-click (or a second click) = exclude, a toggle "only this genre".
- Suggestions (`status = review`) don't filter; they show as dotted chips in the drawer
  with Yes / No.
- Overview's "Genres" chart switches from raw tags to the top-level own genres.
- Playlists and later the Rekordbox export can use the same filter.

## 7. Seeing the tree (genre map and genre pages)

Built with the dataviz rules (one style with U4's charts, a table view for every chart,
validated colours, hover on everything).

### 7.1 Genre map (new page "Genres")
- **Update 2026-12-26 (D-040):** the default is now the "Universe" (zoomable bubbles with
  every song as a dot); the sunburst below stays as the "Rings" style.
- **Form: a zoomable sunburst.** The centre is the whole library; the rings are the levels
  of the tree; the arc size is the number of tracks in or below the genre.
  - **Click** an arc to zoom into that genre (it becomes the centre, its children fill
    the ring). Breadcrumbs go back up, and so do the Back button and Esc.
  - **Hover** shows the name, tracks in and below, tracks directly in it, and a source
    mix ("212 from tags · 80 Discogs · 31 model · 12 you").
  - **Keyboard:** arrows move between arcs, Enter zooms, Backspace goes up.
- **Several parents:** a genre with two parents appears under each of them, in the same
  colour, with a small link mark; hover says "also under Techno". Its tracks count once
  per place, so the rings show *share within the parent*. Exact numbers are always in the
  tooltip and the table view.
- **Remainders:** tracks stored directly on a parent (no more specific genre known)
  form an unlabelled, slightly hatched part of the parent's ring: "312 Electronic tracks
  with no more specific genre". This makes gaps visible: where Discogs or the model
  would help.
- **"No genre"** is a grey slice at the top level, so coverage is visible at a glance.
- **Colour:** each top-level genre gets one categorical colour (fixed order by entity,
  so a filter never repaints them; more than 8 roots fold into "Other"). Descendants are
  lighter / darker steps of their root's hue. Text stays in text colours. Validated with
  the palette validator in both themes.
- **Table view** (the U4 toggle): an indented outline with tracks in and below, tracks
  directly in it, and a share bar per genre. It is also the screen-reader view.

### 7.2 Outline editor (same page, second tab)
- An indented tree: drag a genre onto another to make it a child (Ctrl-drag adds a
  parent instead of moving), inline rename, aliases as chips, "add child", merge, delete.
- Loop attempts snap back with the path explained (section 4).

### 7.3 Genre page (drill-down)
- Reached by clicking a genre anywhere (map, outline, track drawer, filter chip).
- Header: name, aliases, parent breadcrumbs (all of them), "tracks in and below / directly
  here", source mix bar, buttons **Open in library**, **Play all**, **Edit**.
- Small charts in the U4 style, for this genre only: BPM histogram, key wheel, years,
  top artists and labels, energy spread.
- Child genres as chips (click = drill deeper), with a toggle **only this genre**.
- The track list is the library table with this genre's filter (play, drawer, multi-
  select, "set genre…" for the selection).

## 8. Mood, time of day and set role (separate from genre; M17)

- Three **label sets**, each a flat, editable list (no hierarchy), several labels per
  track, each with source and confidence like genres:
  - **Mood:** e.g. warm, dark, euphoric, melancholic, dreamy, hypnotic, groovy,
    uplifting, tense.
  - **Time of day:** morning, day, sunset, evening, night, late night / after-hours.
  - **Set role:** opener, warm-up, build, peak, cool-down, closing, tool.
- Tables: `label_sets(id, key, name)`, `labels(id, set_id, name, name_norm, sort)`,
  `track_labels(track_id, label_id, source, confidence, status)`.
- Sources: the user; M13 model outputs through rules (e.g. "sunset" from arousal ×
  valence × BPM, to be designed in M17); tag names mapped with `target_kind = label`.
- Filters work like genres without the descendant part (`label=…`, `label_not=…`).
- The genre tree never contains these; the Unmapped list can send a name there.

## 9. The first tree (accepted 2026-12-25; built from the test copy's tags and the user's scene)

Aliases in [brackets]; *also under* marks a second parent. "→" notes how today's tags
map. The tree is a starting point; everything is editable.

- **Electronic** [Elektronische Musik, Electronic Music, Dance, Elektronisch] → 1,569
  files today
  - **House**
    - **Deep House** → "Deep House" (56)
      - **Deep Tech** *also under Tech House*
      - **Lo-Fi House**
    - **Tech House** → "Tech House" (18); "Tech House/Deep House" and "Deep House /
      Tech House" → Tech House + Deep House
      - Deep Tech (see above)
    - **Melodic House & Techno** *also under Techno* → "Melodic House & Techno" (64)
      - **Melodic House**
      - **Melodic Techno** *also under Techno*
    - **Progressive House** → "Progressive House" (7)
    - **Afro House** → "Afro House" (19)
      - **Afro Tech**
    - **Organic House** *also under Downtempo* [Organic] → "Organic House" (8);
      "Organic House / Downtempo" (24) → Organic House (Downtempo follows from the tree)
    - **Minimal / Microhouse** *also under Techno*; "Minimal / Deep Tech" → Minimal +
      Deep Tech
    - **Soulful House**, **Disco House** [Funky House], **Jackin House**, **Acid House**,
      **Electro House**, **Bass House** *also under Bass*
    - **Amapiano**
    - **Tribal House**
    - **Slow House** [Schneckno, Keta Pop, Slow-mo House, Downtempo House] (tempo hint
      88–112 BPM, section 9.1)
  - **Techno** → "Techno" (1)
    - **Peak Time / Driving Techno** [Techno (Peak Time / Driving)] → (3)
    - **Raw / Deep / Hypnotic Techno**
    - **Hard Techno**, **Acid Techno**, **Detroit Techno**, **Industrial Techno**
    - Melodic Techno, Minimal (see above)
  - **Indie Dance** → "Indie Dance" (32)
    - **Dark Disco**
  - **Disco & Nu Disco** → "Nu Disco / Disco" (1)
    - **Nu Disco**
    - **Disco** *also under Funk, Soul & Disco*
  - **Downtempo** [Chill Out, Chillout, Downbeat] → "Downtempo", "Chill Out"
    - Organic House (see above)
    - **Balearic** [Café del Mar], **Lounge**, **Trip-Hop**
  - **Electronica** [Electronica / IDM] → "Electronica" (21)
    - **IDM**, **Leftfield**
  - **Electro** [Electro (Classic / Detroit / Modern)] → "Electro" (1)
  - **Breaks & Bass** [Bass]
    - **Breakbeat**, **UK Garage**, **Drum & Bass**, **Dubstep**, Bass House
  - **Trance**: **Progressive Trance**, **Psytrance**
  - **Ambient**
- **Pop**
  - **Dance Pop** [Dance / Pop, Dance / Electro Pop, Electro Pop] *also under Electronic*
    → (3 + 2)
  - **Indie Pop**
- **Hip-Hop & R&B**: **Hip-Hop** [Rap], **R&B**
- **Funk, Soul & Disco**: **Funk**, **Soul**, Disco (see above)
- **Rock & Indie**
- **Jazz**
- **World & Latin**: **Latin**, **Afrobeat**, **Brazilian**
- **Classical & Soundtrack**

About 67 genres, 8 of them with two parents. With today's tags, roughly 270 tracks land deeper
than "Electronic". Beatport's current genre list will be offered as aliases when the
first Beatport-tagged files arrive (the user re-downloads purchases there).

### 9.1 Slow House (added by the user, 2026-12-25)
The user collects music from the Berlin / Garbicz-adjacent house scene: slow (about
90–110 BPM) yet energetic, punchy and very groovy house with many ethnic and percussion
elements. In the scene it's called "downtempo", "slow house", "Schneckno" or "Keta Pop";
in professional genre language "downtempo" means something else (chill-out, Thievery
Corporation).

- It becomes **Slow House**, a child of **House**: it's four-on-the-floor dance music,
  just slower. The scene names are aliases, so a tag "Schneckno" or "Keta Pop" maps
  by itself. If the user later hears a real difference (e.g. Keta Pop as the more vocal,
  poppy side), an alias turns into a child genre in one step.
- It is **not** under Downtempo, which stays the chill-out branch. The user's own
  "Downtempo" tags map to Slow House through a per-source mapping (5.5).
- Neighbours in the tree: Afro House, Organic House and Tribal House share the
  percussion and ethnic elements but run faster; a track can be Slow House *and* Afro
  House when both fit.
- **Where the tracks will come from:** the test copy has 76 tracks between 88 and 112
  BPM. Their tags say nothing like this: 40 have no genre, 14 "Elektronische Musik",
  14 "Electronica", 5 "Deep House", 1 "Downtempo", 1 "Organic House / Downtempo". Discogs
  and MusicBrainz probably have no such style either (to check in M12/M14). So Slow House
  will mostly come from the user's own clicks, helped by:
  - the tempo-hint suggestions (5.5);
  - the library filter BPM 88–112 plus "set genre…" on a selection;
  - from M13, "sounds like" on a few confirmed Slow House tracks, to find more.

## 10. API sketch (M15)

- `GET /api/genres`: nodes (with counts in/below and directly), edges, aliases; ETag so
  the map loads once.
- `POST /api/genres`, `PATCH /api/genres/{id}`, `DELETE /api/genres/{id}?tracks=up|drop`,
  `POST /api/genres/{id}/merge {into}`.
- `POST|DELETE /api/genres/{id}/parents/{parent_id}`: 409 with the path on a loop.
- `POST|DELETE /api/genres/{id}/aliases`.
- `GET /api/genres/unmapped?source=`, `POST /api/genre-map`, `DELETE /api/genre-map/{id}`,
  `POST /api/genre-map/preview` (how many tracks would change).
- `GET /api/genres/{id}/stats` (the genre page charts).
- `PUT /api/tracks/{id}/genres` (user add/remove, also for a selection).
- Library: `genre`, `genre_only`, `genre_not`, `genre_none` parameters on `/api/tracks`
  and the stats endpoints.
- Job `recompute_genres` (also triggered by tree and mapping edits on large libraries).

## 11. Tests and acceptance (M15)

- Loops: property test with random add/remove/move/merge sequences: never a cycle; the
  closure equals a fresh computation after every step; the 409 names a real path.
- Most specific: an ancestor + descendant pair is stored as the descendant only;
  siblings stay; a user rejection blocks the genre and its descendants from all sources.
- Recompute is idempotent and never touches user rows.
- Mapping: lookup order of 5.2; renaming keeps old tags mapped; merge moves everything;
  delete sends mappings back to Unmapped.
- Filters: include with descendants, only-this, exclusions, none; a track in two
  children counts once in the parent.
- Unicode names and aliases (ü, é, Japanese) match after NFC + casefold.
- Perf: filters and genre counts < 300 ms at 50,000 tracks; genre map data < 100 ms.
- UI: the map, outline and genre page in both themes; axe-core with no violations (like
  U7); a table view for the map.
- On the test copy: the seed tree plus the 23 distinct tags mapped in under 2 minutes of
  clicking; report how many tracks end up deeper than "Electronic".

## 12. Scale

Genres: 50–300. Closure: a few thousand rows. `track_genres`: 1–3 rows per track, about
150,000 rows at 50,000 tracks. Recomputing the whole library is a few seconds of SQL;
no new dependency is needed.

## 13. Open questions

- **Q-G1** ~~Move the genre tree up to right after M11?~~ **Yes** (user, 2026-12-25).
- **Q-G2** ~~Is the first tree close?~~ **Yes**, plus Slow House for the slow Berlin /
  Garbicz house scene (section 9.1).
- **Q-G3** ~~Does one match exclude?~~ **Yes**: "House but not Tech House" drops a track
  that is both Deep House and Tech House.
- **Q-G4** Model styles: are uncertain model genres (activation 0.2–0.5) worth showing
  as suggestions, or only the confident ones? To calibrate on the test copy in M13.
- **Q-G5** MusicBrainz: its genres have "subgenre of" links on the website, but the web
  service documentation contradicts itself on whether those relationships can be fetched
  (`genre-rels` is listed, yet "relationships are available for all entity types except
  genres"), and genre aliases aren't documented in the API. Check by hand in M12. If they
  can be fetched, they could suggest where an unmapped genre belongs.
- **Q-G6** ~~How many genres in the library column?~~ **Two**, then "+n"; all in the
  drawer (built, D-037; the user can still change it).
- **Q-G7** ~~Most specific per source or across all?~~ **Across all**, ordered by the
  user first, then confidence (built, D-037).

## Sources

- MusicBrainz: [Genre](https://musicbrainz.org/doc/Genre) ·
  [API](https://musicbrainz.org/doc/MusicBrainz_API) (genre list `/ws/2/genre/all`,
  `inc=genres`, rate limit 1 request/s) · [genre list](https://musicbrainz.org/genres).
  Read 2026-12-25.
- Discogs styles and the EffNet 400-style model: see PLAN_ENRICH.md sections 8 and 11
  and its sources.
- Test copy tag counts: read-only query on a copy of the database, 2026-12-25.
