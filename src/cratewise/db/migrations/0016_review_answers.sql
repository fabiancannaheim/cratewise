-- 0016_review_answers (U9, D-063): what an answer on Review changed, so it can be undone, also
-- after a restart. `changes`: JSON, per track the rows before and after (core/review.py).
CREATE TABLE review_answers (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('genre', 'detail', 'recording')),
    changes    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    undone_at  TEXT
);
