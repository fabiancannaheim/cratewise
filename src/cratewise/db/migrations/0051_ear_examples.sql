-- 0051_ear_examples (D-154): songs the user knows are "it" for one question of the ear. They are
-- asked about more often, and shown with their place on the learned scale.
CREATE TABLE ear_examples (
    scale      TEXT NOT NULL,
    track_id   INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (scale, track_id)
);
CREATE INDEX ix_ear_examples_track ON ear_examples (track_id);
