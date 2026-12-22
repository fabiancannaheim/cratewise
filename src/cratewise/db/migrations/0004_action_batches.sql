-- 0004_action_batches: one row per user action (a quarantine batch), for History and
-- undo. action_log keeps one row per file. docs/DATA_MODEL.md, docs/CLEANUP.md.
CREATE TABLE action_batches (
    batch_id   TEXT PRIMARY KEY,
    action     TEXT NOT NULL,
    label      TEXT,
    folder     TEXT,
    groups     TEXT,
    created_at TEXT NOT NULL
);

-- Size at the time of the action (the track row may change or disappear later), and
-- where an undo actually put the file (next to the original if that spot was taken).
ALTER TABLE action_log ADD COLUMN size_bytes INTEGER;
ALTER TABLE action_log ADD COLUMN restored_path TEXT;
CREATE INDEX idx_action_log_status ON action_log (status);
