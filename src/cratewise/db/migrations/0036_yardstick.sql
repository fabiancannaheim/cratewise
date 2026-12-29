-- 0036_yardstick (D-115): songs whose genre the user says by ear, only to measure with. Nothing
-- that learns may read this table or the songs in it (core/yardstick.hidden). The songs are kept
-- by their sound (kept_songs), so the answers stay when files move or go.
CREATE TABLE yardstick (
    id        INTEGER PRIMARY KEY,
    song_id   INTEGER NOT NULL REFERENCES kept_songs (id) ON DELETE CASCADE,
    place     INTEGER NOT NULL,        -- the order in which they are asked
    why       TEXT NOT NULL CHECK (why IN ('random', 'rare', 'again')),
    said_at   TEXT,                    -- empty: not asked yet
    sure      TEXT CHECK (sure IN ('clear', 'borderline', 'unknown')),
    genre_id  INTEGER REFERENCES genres (id) ON DELETE SET NULL,
    genre     TEXT,                    -- the word as it was said, also one that is no genre here
    second_id INTEGER REFERENCES genres (id) ON DELETE SET NULL,
    second    TEXT
);
CREATE INDEX ix_yardstick_song ON yardstick (song_id);
