-- 0050_rekordbox_imports (M40, D-148): what came from Rekordbox's own export file, for the undo.
CREATE TABLE rekordbox_imports (
    id        INTEGER PRIMARY KEY,
    at        TEXT NOT NULL,
    result    TEXT NOT NULL,   -- JSON: what is shown about it
    before    TEXT NOT NULL,   -- JSON: playlists made; cues and grids as they were and as they became
    undone_at TEXT
);
-- Where a kept grid comes from: 'user' or 'rekordbox'. One the user set stays when a file comes in.
ALTER TABLE track_grids ADD COLUMN source TEXT NOT NULL DEFAULT 'user';
