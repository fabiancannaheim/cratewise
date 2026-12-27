-- 0020_played (M38, D-075): what players noted as played on a stick. Read before an export replaces
-- the stick's list, so nothing is lost. Songs are named as on the stick: they may leave the library.
CREATE TABLE played_lists (
    id       INTEGER PRIMARY KEY,
    stick_id TEXT NOT NULL,
    name     TEXT NOT NULL,          -- as the player calls it: HISTORY 001
    found_at TEXT NOT NULL,          -- when it was read; players don't note the day
    songs    TEXT NOT NULL           -- JSON: [{track_id, path, title}], in the order played
);
CREATE INDEX ix_played_lists ON played_lists (stick_id, name);
