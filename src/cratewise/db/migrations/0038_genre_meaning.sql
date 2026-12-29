-- 0038_genre_meaning (D-117): how well a song fits a genre, and what genres have to do with each
-- other besides "is a kind of".
-- fit, only on the user's own answers: 'core' = a typical example, 'borderline' = just about
-- (both accepted), 'near' = close, but not it (rejected). Empty: said without that detail.
ALTER TABLE track_genres ADD COLUMN fit TEXT CHECK (fit IN ('core', 'borderline', 'near'));
ALTER TABLE kept_answers ADD COLUMN fit TEXT CHECK (fit IN ('core', 'borderline', 'near'));

-- Notes between two genres. Never part of the tree: no song gets a genre through them.
-- 'influenced': from_id comes from to_id. 'confused': often mixed up, the same both ways
-- (from_id < to_id).
CREATE TABLE genre_links (
    from_id    INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    to_id      INTEGER NOT NULL REFERENCES genres (id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('influenced', 'confused')),
    note       TEXT,                    -- how the user tells them apart
    created_at TEXT NOT NULL,
    PRIMARY KEY (from_id, to_id, kind),
    CHECK (from_id != to_id AND (kind != 'confused' OR from_id < to_id))
) WITHOUT ROWID;
CREATE INDEX idx_genre_links_to ON genre_links (to_id);
