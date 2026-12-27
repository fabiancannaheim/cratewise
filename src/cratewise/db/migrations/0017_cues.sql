-- 0017_cues (M34, D-065): hot cues, memory points and loops the user set. Times are whole
-- milliseconds from the start of the audio as Cratewise plays it.
CREATE TABLE cues (
    id             INTEGER PRIMARY KEY,
    track_id       INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    kind           TEXT NOT NULL CHECK (kind IN ('hot', 'memory')),
    slot           INTEGER,             -- hot cues: 0 to 7 for the buttons A to H
    time_ms        INTEGER NOT NULL CHECK (time_ms >= 0),
    end_ms         INTEGER,             -- a loop's end
    beats          REAL,                -- a loop's length when it was chosen in beats
    color          TEXT NOT NULL,
    name           TEXT NOT NULL DEFAULT '',
    updated_at     TEXT NOT NULL,
    inherited_from INTEGER,             -- copied from a removed duplicate; undo removes it
    CHECK ((kind = 'hot') = (slot IS NOT NULL)),
    CHECK (slot IS NULL OR slot BETWEEN 0 AND 7),
    CHECK (end_ms IS NULL OR end_ms > time_ms)
);
CREATE UNIQUE INDEX ux_cues_slot ON cues (track_id, slot) WHERE slot IS NOT NULL;
CREATE UNIQUE INDEX ux_cues_memory ON cues (track_id, time_ms) WHERE kind = 'memory';
