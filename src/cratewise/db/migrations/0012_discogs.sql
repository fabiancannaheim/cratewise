-- 0012_discogs (M14, D-048): the release Discogs' free monthly data (CC0) has for a file.
-- Label, catalogue number, year and album go into `track_values` (source 'discogs'); the
-- styles stay here and are mapped to the user's genres (core/genres.py).
CREATE TABLE discogs_matches (
    track_id   INTEGER PRIMARY KEY REFERENCES tracks (id) ON DELETE CASCADE,
    release_id INTEGER NOT NULL,    -- https://www.discogs.com/release/<id>
    dump       TEXT NOT NULL,       -- which month's data: 20261201
    data       TEXT NOT NULL,       -- JSON: title, artist, label, catalog_no, year, styles, …
    found_at   TEXT NOT NULL
);
