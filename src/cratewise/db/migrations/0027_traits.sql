-- 0027_traits (D-096): where a song stands in the user's own library, 0 (least) to 1 (most),
-- for everything that can be heard. Made from stored analysis by core/traits.py; can be made
-- again at any time.
CREATE TABLE track_traits (
    track_id     INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    valence      REAL,
    arousal      REAL,
    danceability REAL,
    party        REAL,
    happy        REAL,
    sad          REAL,
    relaxed      REAL,
    aggressive   REAL,
    dark         REAL,
    dreamy       REAL,
    emotional    REAL,
    groovy       REAL,
    voice        REAL,
    acoustic     REAL,
    loudness     REAL,
    busy         REAL,
    bright       REAL,
    bass         REAL,
    contrast     REAL
);
-- The tempo and energy landscape is the first thing on the Overview: read it without the songs.
-- Tempo comes first, not status: otherwise SQLite takes it for every question about present songs.
CREATE INDEX idx_tracks_axes ON tracks (bpm, energy, status, genre_names);
