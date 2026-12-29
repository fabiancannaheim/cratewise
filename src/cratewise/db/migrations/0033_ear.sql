-- 0033_ear (D-108): the user's answers to "which of these two is more ...?", and the place of every
-- song by what was learned from them (NULL until the user switches it on).
CREATE TABLE comparisons (
    id         INTEGER PRIMARY KEY,
    scale      TEXT NOT NULL,           -- 'peak': from warm-up to peak time
    left_id    INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    right_id   INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    answer     TEXT NOT NULL CHECK (answer IN ('left', 'right', 'same')),
    again      INTEGER NOT NULL DEFAULT 0, -- 1: asked before, to see how sure the answer is
    created_at TEXT NOT NULL
);
CREATE INDEX ix_comparisons_scale ON comparisons (scale, id);
CREATE INDEX ix_comparisons_left ON comparisons (left_id);
CREATE INDEX ix_comparisons_right ON comparisons (right_id);
ALTER TABLE track_traits ADD COLUMN peak_time REAL;
