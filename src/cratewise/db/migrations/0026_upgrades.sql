-- 0026_upgrades (M21, D-094): songs the user wants a better copy of, and what was replaced by
-- what. Whether a replacement still counts is read from action_log (an undo takes it back).
CREATE TABLE wanted_upgrades (
    track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL
);
CREATE TABLE upgrades (
    id           INTEGER PRIMARY KEY,
    batch_id     TEXT NOT NULL,
    old_track_id INTEGER NOT NULL,
    new_track_id INTEGER NOT NULL,
    before       TEXT NOT NULL,    -- JSON: format, cutoff, verdict and problems of the old file
    after        TEXT NOT NULL     -- the same for the new one
);
CREATE INDEX ix_upgrades_batch ON upgrades (batch_id);

-- "This file is that playlist song" follows to the kept copy; undo takes it back.
ALTER TABLE playlist_decisions ADD COLUMN inherited_from INTEGER;
