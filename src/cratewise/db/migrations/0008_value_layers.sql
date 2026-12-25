-- 0008_value_layers (M11, D-035, docs/PLAN_ENRICH.md section 3).
--
-- Three layers per text field: what the file's tags say (`tag_*`, written only by the
-- tags analyzer), values found elsewhere or set by the user (`track_values`), and the
-- shown value, which stays in the familiar columns (`artist`, `title`, …) so every
-- list, filter, sort, search and matcher reads it without a join. The shown value is
-- recomputed by core/values.py: user > accepted > tag > automatic found value.

ALTER TABLE tracks ADD COLUMN tag_artist TEXT;
ALTER TABLE tracks ADD COLUMN tag_title TEXT;
ALTER TABLE tracks ADD COLUMN tag_mix TEXT;
ALTER TABLE tracks ADD COLUMN tag_album TEXT;
ALTER TABLE tracks ADD COLUMN tag_label TEXT;
ALTER TABLE tracks ADD COLUMN tag_catalog_no TEXT;
ALTER TABLE tracks ADD COLUMN tag_year INTEGER;
ALTER TABLE tracks ADD COLUMN tag_isrc TEXT;
-- JSON {field: source} for shown values that don't come from the tag (NULL: all tag).
ALTER TABLE tracks ADD COLUMN value_sources TEXT;

-- Until now the familiar columns held the tag values: they become the tag layer.
UPDATE tracks SET
    tag_artist = artist, tag_title = title, tag_mix = mix, tag_album = album,
    tag_label = label, tag_catalog_no = catalog_no, tag_year = year, tag_isrc = isrc;

CREATE TABLE track_values (
    id             INTEGER PRIMARY KEY,
    track_id       INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    field          TEXT NOT NULL,      -- closed list in core/values.py
    value          TEXT,               -- '' = "explicitly empty" (user rows only)
    source         TEXT NOT NULL,      -- 'user', 'copy', later 'musicbrainz', 'discogs', …
    source_ref     TEXT,               -- e.g. the other copy's track id, an MBID
    confidence     REAL NOT NULL DEFAULT 1.0,
    status         TEXT NOT NULL
                   CHECK (status IN ('auto', 'review', 'accepted', 'rejected')),
    url            TEXT,               -- web findings: the page …
    quote          TEXT,               -- … and the exact supporting text
    fetched_at     TEXT NOT NULL,
    decided_at     TEXT,
    inherited_from INTEGER             -- copied from this track on a duplicate resolve
);
CREATE INDEX idx_track_values_track ON track_values (track_id, field);
CREATE INDEX idx_track_values_status ON track_values (status);
CREATE INDEX idx_track_values_source ON track_values (source);
-- One own value per file and field.
CREATE UNIQUE INDEX ux_track_values_user ON track_values (track_id, field)
    WHERE source = 'user';

-- Search finds the shown value and the old tag text ("search for the wrong tag still
-- finds the track", PLAN_ENRICH.md 3.4).
DROP TRIGGER tracks_fts_ai;
DROP TRIGGER tracks_fts_ad;
DROP TRIGGER tracks_fts_au;
DROP TABLE tracks_fts;

CREATE VIRTUAL TABLE tracks_fts USING fts5 (
    artist, title, mix, album, label, filename, tag_artist, tag_title, tag_mix,
    content = 'tracks',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER tracks_fts_ai AFTER INSERT ON tracks BEGIN
    INSERT INTO tracks_fts (rowid, artist, title, mix, album, label, filename,
                            tag_artist, tag_title, tag_mix)
    VALUES (new.id, new.artist, new.title, new.mix, new.album, new.label, new.filename,
            new.tag_artist, new.tag_title, new.tag_mix);
END;

CREATE TRIGGER tracks_fts_ad AFTER DELETE ON tracks BEGIN
    INSERT INTO tracks_fts (tracks_fts, rowid, artist, title, mix, album, label, filename,
                            tag_artist, tag_title, tag_mix)
    VALUES ('delete', old.id, old.artist, old.title, old.mix, old.album, old.label,
            old.filename, old.tag_artist, old.tag_title, old.tag_mix);
END;

CREATE TRIGGER tracks_fts_au AFTER UPDATE OF artist, title, mix, album, label, filename,
    tag_artist, tag_title, tag_mix
ON tracks BEGIN
    INSERT INTO tracks_fts (tracks_fts, rowid, artist, title, mix, album, label, filename,
                            tag_artist, tag_title, tag_mix)
    VALUES ('delete', old.id, old.artist, old.title, old.mix, old.album, old.label,
            old.filename, old.tag_artist, old.tag_title, old.tag_mix);
    INSERT INTO tracks_fts (rowid, artist, title, mix, album, label, filename,
                            tag_artist, tag_title, tag_mix)
    VALUES (new.id, new.artist, new.title, new.mix, new.album, new.label, new.filename,
            new.tag_artist, new.tag_title, new.tag_mix);
END;

INSERT INTO tracks_fts (tracks_fts) VALUES ('rebuild');
