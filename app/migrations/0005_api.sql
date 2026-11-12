-- API keys for outside programs (e.g. the owner's AI assistant) and settings editable from the UI.

CREATE TABLE api_key (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  name         TEXT NOT NULL,
  token_hash   TEXT NOT NULL UNIQUE,            -- sha256 of the token; the token itself is shown once and never stored
  token_hint   TEXT NOT NULL,                   -- last 4 characters, to recognise a key
  scopes       TEXT NOT NULL,                   -- JSON list of permission names (see app/api.py SCOPES)
  active       INTEGER NOT NULL DEFAULT 1,
  note         TEXT,
  created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_used_at TEXT,
  use_count    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE setting (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
