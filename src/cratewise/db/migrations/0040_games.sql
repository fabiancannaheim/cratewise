-- 0040_games (D-120): the genre games. Every answer is kept, also of a game that was left early.
CREATE TABLE games (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('odd', 'home')),
    genre_id   INTEGER REFERENCES genres (id) ON DELETE CASCADE,  -- NULL: songs without a genre
    created_at TEXT NOT NULL,
    settled_at TEXT,
    decided    TEXT                      -- JSON: what the user decided about the proposal
);
CREATE TABLE game_rounds (
    id      INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games (id) ON DELETE CASCADE,
    place   INTEGER NOT NULL,
    asked   TEXT NOT NULL,               -- JSON: the songs, and for 'home' the genres to choose from
    said    TEXT,                        -- JSON
    said_at TEXT,
    UNIQUE (game_id, place)
);
