-- 0048_slow_tempos (D-134): version 5 of tempo_key only decides differently at 150 BPM and more. The
-- others count as read with it, so the next analysis listens again to a few songs, not to all.
UPDATE analysis_runs SET version = 5 WHERE analyzer = 'tempo_key' AND version = 4
    AND track_id IN (SELECT id FROM tracks WHERE bpm IS NULL OR bpm < 149.5);
