-- 0047_new_releases (D-132): recent releases by the user's artists and labels, from Discogs' monthly
-- data. Replaced by every reading. What the user wants goes on the wishlist; what they don't, stays
-- known here.
CREATE TABLE new_releases (
    release_id INTEGER PRIMARY KEY,      -- https://www.discogs.com/release/<id>
    place      INTEGER NOT NULL,         -- 1 fits best
    data       TEXT NOT NULL             -- JSON: core/new_releases.py
);
CREATE TABLE releases_not_for_me (
    release_id INTEGER PRIMARY KEY,
    said_at    TEXT NOT NULL
);
