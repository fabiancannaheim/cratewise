-- 0024_library_version (D-087): a number that goes up with every change to what songs are matched
-- by (core/playlist_match.py), so that nothing has to look through all tracks to notice one.
CREATE TABLE library_version (n INTEGER NOT NULL);
INSERT INTO library_version VALUES (1);

CREATE TRIGGER library_version_ti AFTER INSERT ON tracks BEGIN
    UPDATE library_version SET n = n + 1;
END;
CREATE TRIGGER library_version_td AFTER DELETE ON tracks BEGIN
    UPDATE library_version SET n = n + 1;
END;
CREATE TRIGGER library_version_tu AFTER UPDATE OF
    path, root_id, filename, ext, size_bytes, content_hash, status, is_lossless, bitrate_kbps,
    sample_rate, duration_s, artist, title, mix, label, year, has_artwork, cutoff_hz,
    quality_verdict, match_key, isrc, bpm, key_camelot, energy
ON tracks
WHEN old.path IS NOT new.path
  OR old.root_id IS NOT new.root_id
  OR old.filename IS NOT new.filename
  OR old.ext IS NOT new.ext
  OR old.size_bytes IS NOT new.size_bytes
  OR old.content_hash IS NOT new.content_hash
  OR old.status IS NOT new.status
  OR old.is_lossless IS NOT new.is_lossless
  OR old.bitrate_kbps IS NOT new.bitrate_kbps
  OR old.sample_rate IS NOT new.sample_rate
  OR old.duration_s IS NOT new.duration_s
  OR old.artist IS NOT new.artist
  OR old.title IS NOT new.title
  OR old.mix IS NOT new.mix
  OR old.label IS NOT new.label
  OR old.year IS NOT new.year
  OR old.has_artwork IS NOT new.has_artwork
  OR old.cutoff_hz IS NOT new.cutoff_hz
  OR old.quality_verdict IS NOT new.quality_verdict
  OR old.match_key IS NOT new.match_key
  OR old.isrc IS NOT new.isrc
  OR old.bpm IS NOT new.bpm
  OR old.key_camelot IS NOT new.key_camelot
  OR old.energy IS NOT new.energy
BEGIN
    UPDATE library_version SET n = n + 1;
END;

-- ISRCs found online count for matching too.
CREATE TRIGGER library_version_vi AFTER INSERT ON track_values WHEN new.field = 'isrc' BEGIN
    UPDATE library_version SET n = n + 1;
END;
CREATE TRIGGER library_version_vd AFTER DELETE ON track_values WHEN old.field = 'isrc' BEGIN
    UPDATE library_version SET n = n + 1;
END;
CREATE TRIGGER library_version_vu AFTER UPDATE ON track_values
WHEN old.field = 'isrc' OR new.field = 'isrc' BEGIN
    UPDATE library_version SET n = n + 1;
END;

CREATE TRIGGER library_version_r AFTER UPDATE OF path, enabled ON library_roots BEGIN
    UPDATE library_version SET n = n + 1;
END;
