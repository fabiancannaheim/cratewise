-- 0009_genres (M15, D-033, D-037, docs/PLAN_GENRES.md section 3): the user's own genre
-- tree, the map from outside names to it, and the resolved genres per track.
-- The first tree is seeded by core/genres.ensure_seeded (Python), once.

CREATE TABLE genres (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    name_norm    TEXT NOT NULL UNIQUE,      -- core/genres.normalize
    description  TEXT,
    bpm_hint_min REAL,                      -- typical tempo: suggestions only (5.5)
    bpm_hint_max REAL,
    created_by   TEXT NOT NULL DEFAULT 'user' CHECK (created_by IN ('seed', 'user')),
    created_at   TEXT NOT NULL
);

-- Several parents allowed; no loops (checked in core/genres, inside the transaction).
CREATE TABLE genre_parents (
    child_id  INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    parent_id INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    PRIMARY KEY (child_id, parent_id),
    CHECK (child_id != parent_id)
) WITHOUT ROWID;
CREATE INDEX idx_genre_parents_parent ON genre_parents (parent_id);

CREATE TABLE genre_aliases (
    id         INTEGER PRIMARY KEY,
    genre_id   INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    alias      TEXT NOT NULL,
    alias_norm TEXT NOT NULL UNIQUE
);
CREATE INDEX idx_genre_aliases_genre ON genre_aliases (genre_id);

-- Derived from genre_parents (every genre is its own ancestor at depth 0); rebuilt in
-- the same transaction as any tree change.
CREATE TABLE genre_closure (
    ancestor_id   INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    descendant_id INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    depth         INTEGER NOT NULL,         -- shortest distance
    PRIMARY KEY (ancestor_id, descendant_id)
) WITHOUT ROWID;
CREATE INDEX idx_genre_closure_desc ON genre_closure (descendant_id, ancestor_id);

-- Outside name (per source) -> own genre / label / ignore. Several rows per name allowed
-- ("Tech House/Deep House" -> both). A deleted genre takes its mappings with it, so the
-- name shows up as unmapped again.
CREATE TABLE genre_map (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,              -- 'tag', later 'discogs_style', 'musicbrainz' …
    raw_norm    TEXT NOT NULL,
    raw_example TEXT NOT NULL,
    target_kind TEXT NOT NULL CHECK (target_kind IN ('genre', 'label', 'ignore')),
    target_id   INTEGER REFERENCES genres (id) ON DELETE CASCADE,
    created_by  TEXT NOT NULL DEFAULT 'user',
    created_at  TEXT NOT NULL,
    CHECK ((target_kind = 'genre') = (target_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_genre_map ON genre_map (source, raw_norm, target_kind, IFNULL(target_id, 0));

-- Resolved genres per track (PLAN_GENRES.md 3.1). Rows from sources are recomputed;
-- user rows (accepted / rejected) never are. `shown` = part of the most specific set.
CREATE TABLE track_genres (
    track_id   INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    genre_id   INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    source     TEXT NOT NULL,               -- 'user', 'tag', 'tempo', later 'discogs' …
    raw_name   TEXT,
    confidence REAL NOT NULL DEFAULT 1.0,
    status     TEXT NOT NULL CHECK (status IN ('auto', 'review', 'accepted', 'rejected')),
    shown      INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (track_id, genre_id, source)
) WITHOUT ROWID;
CREATE INDEX idx_track_genres_genre ON track_genres (genre_id, track_id) WHERE shown = 1;
CREATE INDEX idx_track_genres_status ON track_genres (status);

-- The shown genre names, strongest first ("Deep House, Organic House"): read by the
-- library column, sort and search without a join (like D-035).
ALTER TABLE tracks ADD COLUMN genre_names TEXT;
