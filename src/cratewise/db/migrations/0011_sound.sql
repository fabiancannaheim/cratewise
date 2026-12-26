-- 0011_sound (M13, D-047, docs/PLAN_ENRICH.md section 8): what the optional sound models
-- hear. Written by the `sound` analyzer (analyzers/sound.py), NULL until it has run.
-- The full model output (embedding, styles, themes) is in `track_blobs` as 'sound'.

-- Arousal (calm to intense) and valence (dark to bright), 1-9.
ALTER TABLE tracks ADD COLUMN arousal REAL;
ALTER TABLE tracks ADD COLUMN valence REAL;
-- Probabilities 0-1.
ALTER TABLE tracks ADD COLUMN mood_happy REAL;
ALTER TABLE tracks ADD COLUMN mood_sad REAL;
ALTER TABLE tracks ADD COLUMN mood_relaxed REAL;
ALTER TABLE tracks ADD COLUMN mood_aggressive REAL;
ALTER TABLE tracks ADD COLUMN mood_party REAL;
ALTER TABLE tracks ADD COLUMN sound_electronic REAL;
ALTER TABLE tracks ADD COLUMN sound_acoustic REAL;
ALTER TABLE tracks ADD COLUMN danceability REAL;
ALTER TABLE tracks ADD COLUMN voice REAL;
-- Place on the sound map, 0-1 (core/sound_map.py): tracks that sound alike are close.
ALTER TABLE tracks ADD COLUMN sound_x REAL;
ALTER TABLE tracks ADD COLUMN sound_y REAL;
