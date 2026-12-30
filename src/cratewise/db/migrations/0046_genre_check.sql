-- 0046_genre_check (D-131): a third genre game, "Can you tell them apart?". Which kinds there are is
-- checked in core/games.py from now on, so that the next one doesn't need new tables.
CREATE TABLE games_new (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    genre_id   INTEGER REFERENCES genres (id) ON DELETE CASCADE,  -- NULL: songs without a genre
    created_at TEXT NOT NULL,
    settled_at TEXT,
    decided    TEXT                      -- JSON: what the user decided about the proposal
);
INSERT INTO games_new SELECT id, kind, genre_id, created_at, settled_at, decided FROM games;
CREATE TABLE game_rounds_new (
    id      INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games_new (id) ON DELETE CASCADE,
    place   INTEGER NOT NULL,
    asked   TEXT NOT NULL,               -- JSON: the songs, and the genres to choose from
    said    TEXT,                        -- JSON
    said_at TEXT,
    UNIQUE (game_id, place)
);
INSERT INTO game_rounds_new SELECT id, game_id, place, asked, said, said_at FROM game_rounds;
DROP TABLE game_rounds;                  -- before games: dropping that would delete the rounds
DROP TABLE games;
ALTER TABLE games_new RENAME TO games;
ALTER TABLE game_rounds_new RENAME TO game_rounds;
