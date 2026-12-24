-- 0005_playlists: imported playlists (Spotify, Liked Songs, CSV) and their tracks.
-- docs/PLAN_V2.md, docs/DATA_MODEL.md. Nothing here refers to files on disk.
CREATE TABLE playlists (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,           -- 'spotify', 'spotify_liked', 'csv'
    source_id   TEXT,                    -- Spotify playlist id ('liked' for Liked Songs)
    name        TEXT NOT NULL,
    owner       TEXT,
    description TEXT,
    url         TEXT,
    image_url   TEXT,
    snapshot_id TEXT,                    -- Spotify's version of the playlist
    track_count INTEGER NOT NULL DEFAULT 0,
    imported_at TEXT NOT NULL,
    UNIQUE (source, source_id)
);

CREATE TABLE playlist_items (
    playlist_id INTEGER NOT NULL REFERENCES playlists (id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,        -- 0-based order in the playlist
    external_id TEXT,                    -- Spotify track id (NULL: local file / CSV)
    artist      TEXT,                    -- all artists, joined with ", "
    artists     TEXT,                    -- JSON list of artist names
    title       TEXT,                    -- without the mix
    mix         TEXT,                    -- "Extended Mix", "Tim Engelhardt Remix" ...
    album       TEXT,
    isrc        TEXT,
    duration_s  REAL,
    url         TEXT,
    added_at    TEXT,
    PRIMARY KEY (playlist_id, position)
);
CREATE INDEX idx_playlist_items_isrc ON playlist_items (isrc);
