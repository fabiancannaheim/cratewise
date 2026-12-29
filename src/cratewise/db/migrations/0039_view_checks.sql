-- 0039_view_checks (D-119): "Did your view change?" Two songs that sound alike, a yes and a later
-- (or earlier) no to the same genre, and what the user said about it, so nobody asks twice.
CREATE TABLE view_checks (
    id         INTEGER PRIMARY KEY,
    genre_id   INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    yes_id     INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    no_id      INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    said       TEXT NOT NULL CHECK (said IN ('both', 'newer', 'older')),
    changes    TEXT NOT NULL,           -- JSON: the changed song's answers before and after
    created_at TEXT NOT NULL,
    UNIQUE (genre_id, yes_id, no_id)
);
CREATE INDEX idx_view_checks_yes ON view_checks (yes_id);
CREATE INDEX idx_view_checks_no ON view_checks (no_id);
