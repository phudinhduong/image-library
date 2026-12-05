-- Loose photos (/anh-roi): pictures with no product, only the shop logo and an optional free text.
-- layout NULL = follow the common loose layout (setting loose_layout / loose_text); set = this photo's own layout and text.
CREATE TABLE loose_photo (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,      -- never reused: the trash folder roi-<id> stays unique
    name          TEXT NOT NULL,                          -- the uploaded file name
    original_path TEXT NOT NULL DEFAULT '',
    stamped_path  TEXT NOT NULL DEFAULT '',
    thumb_path    TEXT NOT NULL DEFAULT '',
    width_px      INTEGER,
    height_px     INTEGER,
    layout        TEXT,
    text          TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
