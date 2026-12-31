-- 0044_two_layers (D-128): what the world calls a song stays beside what the user calls it.
-- public: the genre the file tag and Discogs come to, as if the user had said nothing. `shown`
-- stays what the song is called: the user's own word, or the public one where there is none.
ALTER TABLE track_genres ADD COLUMN public INTEGER NOT NULL DEFAULT 0 CHECK (public IN (0, 1));
CREATE INDEX idx_track_genres_public ON track_genres (genre_id, track_id) WHERE public = 1;
-- genre_own: 1 = the genres in genre_names are the user's own word, 0 = borrowed or none, empty =
-- not worked out yet. genre_public: the public ones as text.
ALTER TABLE tracks ADD COLUMN genre_own INTEGER;
ALTER TABLE tracks ADD COLUMN genre_public TEXT;
