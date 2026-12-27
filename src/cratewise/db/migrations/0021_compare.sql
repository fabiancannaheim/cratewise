-- 0021_compare (M35 F6): my library against a friend's, and the shopping list.
-- A comparison is written in small steps under a new `run_id`; `friend_compares` then points to it.
CREATE TABLE friend_compares (
    friend_id INTEGER PRIMARY KEY,
    run_id    INTEGER NOT NULL UNIQUE,
    load_id   INTEGER NOT NULL,         -- the version of their library that was compared
    signature TEXT NOT NULL,            -- of my library then
    done_at   TEXT NOT NULL,
    counts    TEXT NOT NULL             -- JSON: owned, owned_edit, uncertain, missing, mine
);
CREATE TABLE friend_matches (
    run_id          INTEGER NOT NULL,
    friend_track_id INTEGER NOT NULL,
    status          TEXT NOT NULL,      -- as for playlists: owned, owned_edit, uncertain, missing
    note            TEXT,               -- what I have instead
    PRIMARY KEY (run_id, friend_track_id)
) WITHOUT ROWID;
CREATE TABLE friend_only_mine (
    run_id   INTEGER NOT NULL,
    track_id INTEGER NOT NULL,          -- the best copy of a song they don't have
    PRIMARY KEY (run_id, track_id)
) WITHOUT ROWID;

-- Songs to get. A copy of the facts: the friend's library may change or go.
CREATE TABLE wishlist (
    id         INTEGER PRIMARY KEY,
    item_key   TEXT NOT NULL UNIQUE,    -- the song, as for playlist decisions
    artist     TEXT NOT NULL,
    title      TEXT NOT NULL,
    mix        TEXT,
    album      TEXT,
    label      TEXT,
    isrc       TEXT,
    duration_s REAL,
    bpm        REAL,
    key_camelot TEXT,
    from_name  TEXT,                    -- the friend it was seen at
    added_at   TEXT NOT NULL,
    removed_at TEXT                     -- taken off; kept a day for Undo
);
