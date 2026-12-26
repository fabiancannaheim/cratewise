-- 0015_own_playlists (M22, D-052): playlists the user makes. playlists.source = 'own'.
-- Unlike an imported song, an entry names one file: track_id. Artist, title ... are kept too,
-- so the entry survives when the file leaves the library.
ALTER TABLE playlist_items ADD COLUMN track_id INTEGER REFERENCES tracks (id) ON DELETE SET NULL;
-- The removed duplicate this entry named before its kept copy took over; undo goes back to it.
ALTER TABLE playlist_items ADD COLUMN swapped_from INTEGER;
CREATE INDEX idx_playlist_items_track ON playlist_items (track_id);
