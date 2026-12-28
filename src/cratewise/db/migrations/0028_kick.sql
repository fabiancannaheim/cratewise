-- 0028_kick (D-097): the tone a song's kick comes to rest on, and how long it lasts.
-- Written by the `kick` analyzer; NULL = not read yet, or not sure.
ALTER TABLE tracks ADD COLUMN kick_hz REAL;
ALTER TABLE tracks ADD COLUMN kick_ms REAL;
