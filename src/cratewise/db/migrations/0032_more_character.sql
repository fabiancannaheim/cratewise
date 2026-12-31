-- 0032_more_character (D-103): the tuning of a song in cents from 440 Hz, and nine more measured
-- attributes as places in the library.
ALTER TABLE tracks ADD COLUMN tuning REAL;
ALTER TABLE track_traits ADD COLUMN syncope REAL;
ALTER TABLE track_traits ADD COLUMN loop REAL;
ALTER TABLE track_traits ADD COLUMN gate REAL;
ALTER TABLE track_traits ADD COLUMN kick_weight REAL;
ALTER TABLE track_traits ADD COLUMN height REAL;
ALTER TABLE track_traits ADD COLUMN pitched REAL;
ALTER TABLE track_traits ADD COLUMN riser REAL;
ALTER TABLE track_traits ADD COLUMN break_level REAL;
ALTER TABLE track_traits ADD COLUMN loudness_range REAL;
