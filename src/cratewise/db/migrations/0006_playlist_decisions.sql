-- The user's answers to "is this file that playlist track?" (docs/PLAN_V2.md, M9).
-- Keyed by the song, not by playlist position, so an answer counts in every playlist
-- and survives re-imports. item_key: 'sp:<spotify track id>', 'isrc:<ISRC>' or
-- 'meta:<artist|title|mix>' (see core/playlist_match.item_keys).
CREATE TABLE playlist_decisions (
    item_key   TEXT NOT NULL,
    track_id   INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    verdict    TEXT NOT NULL CHECK (verdict IN ('same', 'not')),
    decided_at TEXT NOT NULL,
    PRIMARY KEY (item_key, track_id)
);
CREATE INDEX idx_playlist_decisions_track ON playlist_decisions(track_id);
