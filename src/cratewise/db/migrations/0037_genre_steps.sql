-- 0037_genre_steps (D-116): every change to the genre tree, so that it can be taken back exactly.
-- `changes` holds the rows before and after (core/genre_history.py). Taking back is a step too:
-- `flags` says which steps it marked as undone (step, before, after); undoing it reverses that.
CREATE TABLE genre_steps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    what       TEXT NOT NULL,           -- in plain words, with the names of that moment
    changes    TEXT NOT NULL,           -- JSON: table -> [[before, after], ...]
    flags      TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    undone_at  TEXT
);
