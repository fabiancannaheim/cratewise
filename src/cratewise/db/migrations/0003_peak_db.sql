-- Loudness stores the sample peak, not the (slow to compute) true peak. D-018.
ALTER TABLE tracks RENAME COLUMN true_peak_db TO peak_db;
