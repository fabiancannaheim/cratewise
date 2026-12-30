-- 0049_track_grids (M39, D-147): beat grids set by hand. Without a row, the grid is Rekordbox's or
-- found by Cratewise, as before. `sections`: a JSON list of [first beat in ms, BPM, its place in the
-- bar], one for each tempo of the song. Times from the start of the audio, as for cues.
CREATE TABLE track_grids (
    track_id       INTEGER PRIMARY KEY REFERENCES tracks (id) ON DELETE CASCADE,
    sections       TEXT NOT NULL,
    found_bpm      REAL,     -- what the analysis says; comes back when the grid goes
    updated_at     TEXT NOT NULL,
    inherited_from INTEGER   -- copied from a removed duplicate; undo removes it
);
