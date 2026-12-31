-- 0043_genre_share (D-127): a song between two genres, put there by ear. share: how much of it is
-- this genre, above 0 and below 1; the two add up to 1. Only on the user's own yes. It counts only
-- while exactly two genres of the song have one.
ALTER TABLE track_genres ADD COLUMN share REAL CHECK (share > 0 AND share < 1);
ALTER TABLE kept_answers ADD COLUMN share REAL CHECK (share > 0 AND share < 1);
