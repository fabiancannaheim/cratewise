-- 0001_initial: all version-1 tables (docs/DATA_MODEL.md).
-- Statuses and kinds are validated in code, not with CHECK constraints, so new values
-- don't require rebuilding tables.

CREATE TABLE library_roots (
    id        INTEGER PRIMARY KEY,
    path      TEXT NOT NULL,
    path_key  TEXT NOT NULL UNIQUE,
    added_at  TEXT NOT NULL,
    enabled   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE tracks (
    id              INTEGER PRIMARY KEY,
    root_id         INTEGER NOT NULL REFERENCES library_roots (id) ON DELETE CASCADE,
    path            TEXT NOT NULL,
    path_key        TEXT NOT NULL UNIQUE,
    rel_path        TEXT,
    filename        TEXT,
    ext             TEXT,
    size_bytes      INTEGER,
    mtime_ns        INTEGER,
    content_hash    TEXT,
    status          TEXT NOT NULL DEFAULT 'present',
    first_seen_at   TEXT,
    last_seen_at    TEXT,
    -- file info
    codec           TEXT,
    container       TEXT,
    is_lossless     INTEGER,
    bitrate_kbps    INTEGER,
    bitrate_mode    TEXT,
    sample_rate     INTEGER,
    bit_depth       INTEGER,
    channels        INTEGER,
    duration_s      REAL,
    -- tags as read from the file
    artist          TEXT,
    title           TEXT,
    mix             TEXT,
    album           TEXT,
    album_artist    TEXT,
    label           TEXT,
    catalog_no      TEXT,
    year            INTEGER,
    genre_tag       TEXT,
    comment         TEXT,
    isrc            TEXT,
    tag_bpm         REAL,
    tag_key         TEXT,
    has_artwork     INTEGER,
    -- audio analysis
    bpm             REAL,
    bpm_confidence  REAL,
    key             TEXT,
    key_camelot     TEXT,
    key_confidence  REAL,
    lufs            REAL,
    true_peak_db    REAL,
    energy          REAL,
    -- quality
    cutoff_hz       INTEGER,
    quality_verdict TEXT,
    clipping_ratio  REAL,
    -- fingerprint
    fingerprint            BLOB,
    fingerprint_duration_s REAL,
    -- normalized key for matching
    match_key       TEXT
);

CREATE INDEX idx_tracks_root            ON tracks (root_id);
CREATE INDEX idx_tracks_status          ON tracks (status);
CREATE INDEX idx_tracks_bpm             ON tracks (bpm);
CREATE INDEX idx_tracks_key_camelot     ON tracks (key_camelot);
CREATE INDEX idx_tracks_ext             ON tracks (ext);
CREATE INDEX idx_tracks_is_lossless     ON tracks (is_lossless);
CREATE INDEX idx_tracks_quality_verdict ON tracks (quality_verdict);
CREATE INDEX idx_tracks_match_key       ON tracks (match_key);
CREATE INDEX idx_tracks_content_hash    ON tracks (content_hash);
CREATE INDEX idx_tracks_duration        ON tracks (duration_s);
CREATE INDEX idx_tracks_artist          ON tracks (artist);
CREATE INDEX idx_tracks_title           ON tracks (title);
CREATE INDEX idx_tracks_year            ON tracks (year);
CREATE INDEX idx_tracks_genre_tag       ON tracks (genre_tag);
CREATE INDEX idx_tracks_isrc            ON tracks (isrc);

-- Full-text search over the main text fields; accents ignored (Bjork finds Björk).
CREATE VIRTUAL TABLE tracks_fts USING fts5 (
    artist, title, mix, album, label, filename,
    content = 'tracks',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER tracks_fts_ai AFTER INSERT ON tracks BEGIN
    INSERT INTO tracks_fts (rowid, artist, title, mix, album, label, filename)
    VALUES (new.id, new.artist, new.title, new.mix, new.album, new.label, new.filename);
END;

CREATE TRIGGER tracks_fts_ad AFTER DELETE ON tracks BEGIN
    INSERT INTO tracks_fts (tracks_fts, rowid, artist, title, mix, album, label, filename)
    VALUES ('delete', old.id, old.artist, old.title, old.mix, old.album, old.label, old.filename);
END;

CREATE TRIGGER tracks_fts_au AFTER UPDATE OF artist, title, mix, album, label, filename
ON tracks BEGIN
    INSERT INTO tracks_fts (tracks_fts, rowid, artist, title, mix, album, label, filename)
    VALUES ('delete', old.id, old.artist, old.title, old.mix, old.album, old.label, old.filename);
    INSERT INTO tracks_fts (rowid, artist, title, mix, album, label, filename)
    VALUES (new.id, new.artist, new.title, new.mix, new.album, new.label, new.filename);
END;

CREATE TABLE analysis_runs (
    track_id      INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    analyzer      TEXT NOT NULL,
    version       INTEGER NOT NULL,
    status        TEXT NOT NULL,
    error         TEXT,
    file_mtime_ns INTEGER,
    ran_at        TEXT,
    duration_ms   INTEGER,
    extra         TEXT,
    PRIMARY KEY (track_id, analyzer)
);

CREATE TABLE jobs (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,
    params      TEXT,
    status      TEXT NOT NULL DEFAULT 'queued',
    total       INTEGER,
    done        INTEGER NOT NULL DEFAULT 0,
    errors      INTEGER NOT NULL DEFAULT 0,
    message     TEXT,
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT
);
CREATE INDEX idx_jobs_status ON jobs (status);

CREATE TABLE job_errors (
    id       INTEGER PRIMARY KEY,
    job_id   INTEGER NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    track_id INTEGER REFERENCES tracks (id) ON DELETE SET NULL,
    path     TEXT,
    analyzer TEXT,
    error    TEXT,
    at       TEXT NOT NULL
);
CREATE INDEX idx_job_errors_job ON job_errors (job_id);

CREATE TABLE duplicate_groups (
    id              INTEGER PRIMARY KEY,
    kind            TEXT NOT NULL,
    confidence      REAL,
    keeper_track_id INTEGER REFERENCES tracks (id) ON DELETE SET NULL,
    keeper_source   TEXT NOT NULL DEFAULT 'auto',
    status          TEXT NOT NULL DEFAULT 'open',
    created_at      TEXT NOT NULL,
    updated_at      TEXT
);
CREATE INDEX idx_duplicate_groups_status ON duplicate_groups (status);

CREATE TABLE duplicate_members (
    group_id INTEGER NOT NULL REFERENCES duplicate_groups (id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    score    REAL,
    reasons  TEXT,
    PRIMARY KEY (group_id, track_id)
);
CREATE INDEX idx_duplicate_members_track ON duplicate_members (track_id);

CREATE TABLE issues (
    id         INTEGER PRIMARY KEY,
    track_id   INTEGER NOT NULL REFERENCES tracks (id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    severity   TEXT NOT NULL,
    details    TEXT,
    status     TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    UNIQUE (track_id, kind)
);
CREATE INDEX idx_issues_kind_status ON issues (kind, status);

-- History of file actions. Rows are kept even if the track row goes away.
CREATE TABLE action_log (
    id         INTEGER PRIMARY KEY,
    batch_id   TEXT NOT NULL,
    action     TEXT NOT NULL,
    track_id   INTEGER REFERENCES tracks (id) ON DELETE SET NULL,
    src_path   TEXT,
    dst_path   TEXT,
    status     TEXT NOT NULL DEFAULT 'planned',
    error      TEXT,
    created_at TEXT NOT NULL,
    applied_at TEXT,
    undone_at  TEXT
);
CREATE INDEX idx_action_log_batch ON action_log (batch_id);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
