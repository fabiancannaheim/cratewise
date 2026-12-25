-- 0007_track_blobs: larger per-track data that analyzers produce but that list queries
-- never need (U2: the overview waveform, ~4 KB per track). Kept out of `tracks` so
-- `SELECT * FROM tracks` stays small. Written by the analysis pipeline for analyzers
-- that declare `blobs` (core/plugins.py); docs/DATA_MODEL.md.
CREATE TABLE track_blobs (
    track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    name     TEXT NOT NULL,          -- e.g. 'waveform'
    data     BLOB NOT NULL,
    PRIMARY KEY (track_id, name)
) WITHOUT ROWID;
