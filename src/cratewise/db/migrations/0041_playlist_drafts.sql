-- 0041_playlist_drafts (D-124): playlists an AI assistant proposes. Nothing becomes a playlist
-- before the user says yes.
CREATE TABLE playlist_drafts (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    note        TEXT,                    -- why these songs, in the assistant's words
    songs       TEXT NOT NULL,           -- JSON: track ids in order
    created_at  TEXT NOT NULL,
    settled_at  TEXT,                    -- empty: waits on Review
    playlist_id INTEGER REFERENCES playlists (id) ON DELETE SET NULL  -- made from it
);
