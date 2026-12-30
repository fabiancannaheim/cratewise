-- How well a friend's song fits my library (D-125, core/fit.py), and the reasons as JSON:
-- [{"kind": "artist" | "label" | "genre", "name": ..., "songs": how many I have}].
ALTER TABLE friend_matches ADD COLUMN fit REAL;
ALTER TABLE friend_matches ADD COLUMN why TEXT;
