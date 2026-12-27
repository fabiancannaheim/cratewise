-- 0019_friends (M35, D-070): the libraries of friends. Tables of their own on purpose: no page,
-- number, search, duplicate finder or export of the own library can pick up a friend's song.
-- A version is written in small steps under a new `load_id`; `friends.load_id` then switches to it.
CREATE TABLE friends (
    id         INTEGER PRIMARY KEY,
    share_id   TEXT NOT NULL UNIQUE,    -- the random id in their file
    name       TEXT NOT NULL,           -- as they call themselves
    own_name   TEXT,                    -- as the user calls them, if renamed
    serial     INTEGER NOT NULL,
    updated_at TEXT NOT NULL,           -- when they wrote it
    loaded_at  TEXT NOT NULL,
    songs      INTEGER NOT NULL,
    load_id    INTEGER NOT NULL UNIQUE  -- the version shown
);
CREATE TABLE friend_tracks (
    id          INTEGER PRIMARY KEY,
    load_id     INTEGER NOT NULL,
    place       INTEGER NOT NULL,       -- in their file; their playlists point to it
    artist      TEXT NOT NULL,
    title       TEXT NOT NULL,
    mix         TEXT,
    album       TEXT,
    label       TEXT,
    year        INTEGER,
    genres      TEXT,                   -- joined with ", "
    bpm         REAL,
    key_camelot TEXT,
    energy      REAL,
    duration_s  REAL,
    format      TEXT,
    isrc        TEXT,
    match_key   TEXT
);
CREATE UNIQUE INDEX ux_friend_tracks_place ON friend_tracks (load_id, place);
CREATE TABLE friend_playlists (
    id        INTEGER PRIMARY KEY,
    load_id   INTEGER NOT NULL,
    position  INTEGER NOT NULL,
    name      TEXT NOT NULL,
    places    TEXT NOT NULL             -- JSON list of friend_tracks.place
);
CREATE INDEX ix_friend_playlists ON friend_playlists (load_id, position);

CREATE VIRTUAL TABLE friend_tracks_fts USING fts5 (
    artist, title, mix, album, label,
    content = 'friend_tracks',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TRIGGER friend_tracks_fts_ai AFTER INSERT ON friend_tracks BEGIN
    INSERT INTO friend_tracks_fts (rowid, artist, title, mix, album, label)
    VALUES (new.id, new.artist, new.title, new.mix, new.album, new.label);
END;
CREATE TRIGGER friend_tracks_fts_ad AFTER DELETE ON friend_tracks BEGIN
    INSERT INTO friend_tracks_fts (friend_tracks_fts, rowid, artist, title, mix, album, label)
    VALUES ('delete', old.id, old.artist, old.title, old.mix, old.album, old.label);
END;
