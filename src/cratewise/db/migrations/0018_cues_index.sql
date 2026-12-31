-- 0018_cues_index (M34): the library asks "has this song cues?" for every row.
CREATE INDEX ix_cues_track ON cues (track_id);
