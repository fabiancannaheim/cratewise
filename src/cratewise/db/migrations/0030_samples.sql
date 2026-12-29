-- 0030_samples (D-099): the user's sounds for producing. The files are only ever read.
CREATE TABLE sample_folders (
    id       INTEGER PRIMARY KEY,
    path     TEXT NOT NULL,
    path_key TEXT NOT NULL UNIQUE,
    added_at TEXT NOT NULL
);
CREATE TABLE samples (
    id        INTEGER PRIMARY KEY,
    folder_id INTEGER NOT NULL REFERENCES sample_folders(id) ON DELETE CASCADE,
    path      TEXT NOT NULL,
    path_key  TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    pack      TEXT NOT NULL,
    size      INTEGER NOT NULL,
    mtime_ns  INTEGER NOT NULL,
    version   INTEGER NOT NULL,           -- of the reading; an older one is read again
    seconds   REAL,
    loop      INTEGER NOT NULL DEFAULT 0,
    bpm       REAL,                       -- from the name
    note      TEXT,                       -- from the name, as "F#" or "F# minor"
    kick_hz   REAL,                       -- the tone a kick comes to rest on
    kick_shape BLOB,                      -- float16, its low end, to find a song's kick
    kind      TEXT,                       -- NULL = not sure
    kind_from TEXT,                       -- "user", "name" or "sound"
    x         REAL,                       -- place on the map, 0-1; alike sounds are close
    y         REAL,
    digest    TEXT,                       -- of the sound itself: equal = the same sample twice
    features  BLOB,                       -- float32 numbers of core/samples.py
    error     TEXT
);
CREATE INDEX idx_samples_folder ON samples (folder_id);
CREATE INDEX idx_samples_digest ON samples (digest);
