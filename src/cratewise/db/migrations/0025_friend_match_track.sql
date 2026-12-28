-- 0025_friend_match_track (D-092): which file of mine a comparison means, to listen to it and to
-- say whether it is the same song. What was compared before is compared again (core/compare.py).
ALTER TABLE friend_matches ADD COLUMN track_id INTEGER;
