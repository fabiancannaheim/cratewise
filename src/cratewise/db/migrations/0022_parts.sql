-- 0022_parts (S1): how a song is built, in bars, for the Library's filters. The parts themselves with
-- their times are in analysis_runs.extra (analyzer 'parts'). NULL: not read yet, or no clear beat.
ALTER TABLE tracks ADD COLUMN intro_bars INTEGER;    -- before the main sound; 0 = starts right away
ALTER TABLE tracks ADD COLUMN bass_in_bars INTEGER;  -- bars until kick and bass play
ALTER TABLE tracks ADD COLUMN breaks INTEGER;        -- how many; NULL if only the beginning was read
ALTER TABLE tracks ADD COLUMN outro_bars INTEGER;    -- the same
