-- 0035_answers (D-114): what the user said about a song outlives its row in `tracks`.
-- Before a folder is forgotten, the answers wait here with what identifies the song. The same
-- tables take in a file of answers from another library. core/answers.py brings them back.
CREATE TABLE kept_songs (
    id           INTEGER PRIMARY KEY,
    track_id     INTEGER REFERENCES tracks (id) ON DELETE SET NULL, -- empty: not found (yet)
    artist       TEXT,
    title        TEXT,
    mix          TEXT,
    match_key    TEXT,
    isrc         TEXT,
    duration_s   REAL,
    content_hash TEXT,
    fingerprint  BLOB
);
CREATE INDEX ix_kept_songs_track ON kept_songs (track_id);
CREATE TABLE kept_answers (            -- exactly one of genre, label and field
    id         INTEGER PRIMARY KEY,
    song_id    INTEGER NOT NULL REFERENCES kept_songs (id) ON DELETE CASCADE,
    genre_id   INTEGER REFERENCES genres (id) ON DELETE CASCADE,
    label_id   INTEGER REFERENCES labels (id) ON DELETE CASCADE,
    field      TEXT,
    value      TEXT NOT NULL,          -- accepted | rejected, or the field's value
    created_at TEXT NOT NULL,
    CHECK ((genre_id IS NOT NULL) + (label_id IS NOT NULL) + (field IS NOT NULL) = 1)
);
CREATE UNIQUE INDEX ux_kept_genre ON kept_answers (song_id, genre_id) WHERE genre_id IS NOT NULL;
CREATE UNIQUE INDEX ux_kept_label ON kept_answers (song_id, label_id) WHERE label_id IS NOT NULL;
CREATE UNIQUE INDEX ux_kept_field ON kept_answers (song_id, field) WHERE field IS NOT NULL;
CREATE INDEX ix_kept_answers_genre ON kept_answers (genre_id);
CREATE INDEX ix_kept_answers_label ON kept_answers (label_id);
CREATE TABLE kept_comparisons (
    id         INTEGER PRIMARY KEY,
    scale      TEXT NOT NULL,
    left_song  INTEGER NOT NULL REFERENCES kept_songs (id) ON DELETE CASCADE,
    right_song INTEGER NOT NULL REFERENCES kept_songs (id) ON DELETE CASCADE,
    answer     TEXT NOT NULL CHECK (answer IN ('left', 'right', 'same')),
    again      INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (scale, left_song, right_song, created_at)
);
CREATE INDEX ix_kept_comparisons_right ON kept_comparisons (right_song);
CREATE INDEX ix_kept_comparisons_left ON kept_comparisons (left_song);
