-- 0045_genre_addresses (D-128): where one of the user's own genres is found in the world's words, for shops and friends.
-- Only what the user confirmed. A genre with a public name needs none. first, second: public names, not genres of the tree.
CREATE TABLE genre_addresses (
    genre_id   INTEGER PRIMARY KEY REFERENCES genres(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('same', 'kind_of', 'mix', 'mine')),
    first      TEXT,
    second     TEXT,
    created_at TEXT NOT NULL,
    CHECK ((first IS NULL) = (kind = 'mine') AND (second IS NULL) = (kind != 'mix'))
);
