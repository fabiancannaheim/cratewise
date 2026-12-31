-- 0023_studio_notes (S4): notes at a moment of an own track. `song` is the name that its versions
-- share (core/versions.py), so a note is still there with the next bounce.
CREATE TABLE studio_notes (
  id          INTEGER PRIMARY KEY,
  song        TEXT NOT NULL,
  version     TEXT NOT NULL,              -- the file name it was written on
  at_ms       INTEGER NOT NULL,           -- in that version
  text        TEXT NOT NULL,
  done        INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL
);
CREATE INDEX idx_studio_notes_song ON studio_notes (song);
