-- 0013_labels (M17, D-049): mood, time of day and set role as flat, editable lists.
CREATE TABLE label_sets (
    id   INTEGER PRIMARY KEY,
    key  TEXT NOT NULL UNIQUE,          -- mood | time | role
    name TEXT NOT NULL,
    single INTEGER NOT NULL             -- 1: the app guesses at most one per track
);
CREATE TABLE labels (
    id        INTEGER PRIMARY KEY,
    set_id    INTEGER NOT NULL REFERENCES label_sets (id) ON DELETE CASCADE,
    name      TEXT NOT NULL,
    name_norm TEXT NOT NULL,
    sort      INTEGER NOT NULL,
    rule      TEXT,                     -- which built-in rule guesses it (kept on rename)
    UNIQUE (set_id, name_norm)
);
CREATE TABLE track_labels (
    track_id   INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    label_id   INTEGER NOT NULL REFERENCES labels (id) ON DELETE CASCADE,
    source     TEXT NOT NULL CHECK (source IN ('user', 'rule')),
    confidence REAL NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('auto', 'accepted', 'rejected')),
    shown      INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    inherited_from INTEGER,             -- copied from a removed duplicate; undo removes it
    PRIMARY KEY (track_id, label_id, source)
);
CREATE INDEX ix_track_labels_label ON track_labels (label_id, shown, track_id);
-- Genres the user set on a removed duplicate go to the kept file, like other own values.
ALTER TABLE track_genres ADD COLUMN inherited_from INTEGER;
