-- 0034_any_ear (D-111): the user's ear can teach any attribute, also ones with a name of their own.
CREATE TABLE ear_scales (              -- only the user's own; the others are in core/ear.py
    key        TEXT PRIMARY KEY,       -- 'own1', 'own2' ...
    name       TEXT NOT NULL,
    low        TEXT NOT NULL,          -- the words at both ends
    high       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- The place of every song (0-1) on the scales in use.
CREATE TABLE track_ears (
    scale    TEXT NOT NULL,
    track_id INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    place    REAL NOT NULL,
    PRIMARY KEY (scale, track_id)
) WITHOUT ROWID;
CREATE INDEX ix_track_ears_track ON track_ears (track_id);
INSERT INTO track_ears (scale, track_id, place)
    SELECT 'peak', track_id, peak_time FROM track_traits WHERE peak_time IS NOT NULL;
ALTER TABLE track_traits DROP COLUMN peak_time;
