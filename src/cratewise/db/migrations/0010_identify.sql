-- 0010_identify (M12, D-038, docs/PLAN_ENRICH.md sections 5, 6 and 11): online
-- identification with AcoustID + MusicBrainz + Cover Art Archive.
--
-- Values found this way go into `track_values` (source 'musicbrainz'); this migration
-- adds what's needed around it: the result per file, a cache of the services' answers,
-- the shared speed limits and the log of what was sent where.

-- One row per file: the latest identification result.
CREATE TABLE identifications (
    track_id       INTEGER PRIMARY KEY REFERENCES tracks (id) ON DELETE CASCADE,
    state          TEXT NOT NULL CHECK (state IN (
                       'auto',      -- accepted by the rules
                       'review',    -- waiting for the user
                       'accepted',  -- the user said yes
                       'rejected',  -- the user said no (decided_at set) or a rule did
                       'none',      -- nothing found
                       'failed'     -- the lookup failed; tried again next run
                   )),
    recording_mbid TEXT,            -- the chosen (or best) recording
    release_mbid   TEXT,            -- the chosen release (label, catalogue no., cover)
    cover          TEXT,            -- file name in <data>/online-covers ('' = none found)
    score          REAL,            -- AcoustID score, or 1.0 for an ISRC match
    length_diff_s  REAL,            -- file length minus recording length
    via            TEXT,            -- 'acoustid' | 'isrc'
    reason         TEXT,            -- plain-language reason for the state
    candidates     TEXT,            -- JSON list, best first (shown on Review / "why not")
    looked_up_at   TEXT NOT NULL,
    decided_at     TEXT             -- the user's yes / no
);
CREATE INDEX idx_identifications_state ON identifications (state);
CREATE INDEX idx_identifications_recording ON identifications (recording_mbid);

-- Raw answers, shared by every file that points to the same thing (MBID, ISRC,
-- fingerprint hash). Re-deriving values never needs the network.
CREATE TABLE ext_cache (
    source     TEXT NOT NULL,       -- 'acoustid', 'mb_recording', 'mb_release', 'mb_isrc', 'caa'
    key        TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    status     INTEGER NOT NULL,    -- HTTP status (200, or 404 for "not found")
    body       BLOB,                -- zlib-compressed JSON
    PRIMARY KEY (source, key)
) WITHOUT ROWID;

-- The next moment each service may be called (epoch seconds), shared by all jobs and
-- kept across restarts (R7).
CREATE TABLE rate_limits (
    service TEXT PRIMARY KEY,
    next_at REAL NOT NULL
) WITHOUT ROWID;

-- What was sent where (R12). Never keys: only the service, what was asked and for
-- which track.
CREATE TABLE request_log (
    id       INTEGER PRIMARY KEY,
    at       TEXT NOT NULL,
    service  TEXT NOT NULL,
    what     TEXT NOT NULL,
    track_id INTEGER,
    status   INTEGER,               -- HTTP status, or NULL when the request failed
    ms       INTEGER
);
CREATE INDEX idx_request_log_at ON request_log (at);
