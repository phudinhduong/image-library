-- Schema v1. Applied by app/db.py:migrate(); do not edit after release, add 0003_*.sql instead.
-- Conventions: English snake_case; money in VND integers; JSON stored as TEXT;
-- booleans are 0/1 integers.

-- ---------------------------------------------------------------------------
-- Lookup values. One table for every kind (style, pot_type, pot_family, finish,
-- pattern, price_list ...). New kind = new rows, no schema change.
-- parent_code links a value to a value of another kind (pattern -> finish).
-- ---------------------------------------------------------------------------
CREATE TABLE category (
  kind        TEXT NOT NULL,
  code        TEXT NOT NULL,
  name        TEXT NOT NULL,
  parent_code TEXT,
  sort_order  INTEGER NOT NULL DEFAULT 0,
  active      INTEGER NOT NULL DEFAULT 1,
  meta        TEXT,                              -- JSON, e.g. {"image": "patterns/ro-phuc.jpg"}
  PRIMARY KEY (kind, code)
);

-- ---------------------------------------------------------------------------
-- Collections: groups of items that share rules. A new kind of photo set is a
-- new row here (defaults below are the rules of the main collection 'lan').
-- ---------------------------------------------------------------------------
CREATE TABLE collection (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  code               TEXT NOT NULL UNIQUE,       -- 'lan', 'pot'
  name               TEXT NOT NULL,
  code_template      TEXT NOT NULL,              -- '{flower}-{qty}-{style}-{seq:02d}'; a trailing -{seq} is counted per prefix
  qty_multiplier     INTEGER NOT NULL DEFAULT 1, -- 'lan' uses 3 (obfuscates real quantity)
  stamp_enabled      INTEGER NOT NULL DEFAULT 1,
  stamp_position     TEXT    NOT NULL DEFAULT 'bottom_right',
  stamp_font_pct     REAL    NOT NULL DEFAULT 4.5,   -- text height, % of image height
  stamp_margin_pct   REAL    NOT NULL DEFAULT 3.5,   -- margin, % of short side
  long_edge_px       INTEGER NOT NULL DEFAULT 1600,
  jpeg_quality       INTEGER NOT NULL DEFAULT 85,
  strip_exif         INTEGER NOT NULL DEFAULT 1,
  default_shareable  INTEGER NOT NULL DEFAULT 1,
  default_postable   INTEGER NOT NULL DEFAULT 1,
  price_visibility   TEXT    NOT NULL DEFAULT 'retail',  -- 'none' | 'retail' | 'all' for staff
  attributes         TEXT,                       -- JSON: fields the add/edit form shows
  photo_dir          TEXT
);

-- ---------------------------------------------------------------------------
-- Item: anything that owns photos and has a human-readable code.
-- Collection-specific data lives in extension tables below (product_flower,
-- pot_item) or, for loose attributes of future collections, in attrs JSON.
-- ---------------------------------------------------------------------------
CREATE TABLE product (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  collection_id    INTEGER NOT NULL REFERENCES collection(id),
  code             TEXT NOT NULL UNIQUE,         -- generated once, never changes, never reused
  group_key        TEXT,                         -- code without the sequence, NULL if the template has none
  seq              INTEGER,
  style            TEXT,                         -- category(style)
  pot_type         TEXT,                         -- category(pot_type), coarse type
  pot_product_id   INTEGER REFERENCES product(id),  -- exact pot from the pot collection, optional
  retail_price     INTEGER,                      -- optional
  wholesale_price  INTEGER,                      -- optional
  attrs            TEXT,                         -- JSON for collections without their own table
  hidden           INTEGER NOT NULL DEFAULT 0,   -- 1 = hidden from lookup; the code stays reserved
  note             TEXT,
  created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       TEXT,
  UNIQUE (group_key, seq)
);
CREATE INDEX product_collection ON product(collection_id, hidden);

-- Running counter per group_key. Never decremented, so a code is not reused after a delete.
CREATE TABLE group_counter (
  group_key TEXT PRIMARY KEY,
  last_seq  INTEGER NOT NULL
);

-- ---------------------------------------------------------------------------
-- Collection 'lan': flower lines of an arrangement (>= 1 per product).
-- ---------------------------------------------------------------------------
CREATE TABLE product_flower (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id  INTEGER NOT NULL REFERENCES product(id) ON DELETE CASCADE,
  position    INTEGER NOT NULL,                  -- entry order, 1 = main flower (display only)
  flower_code TEXT NOT NULL CHECK (flower_code GLOB '[A-Z0-9]*' AND flower_code NOT GLOB '*[^A-Z0-9]*'),
  spikes      INTEGER NOT NULL DEFAULT 1 CHECK (spikes IN (1, 2)),   -- "vòi" per plant
  plants      INTEGER NOT NULL CHECK (plants > 0),
  UNIQUE (product_id, flower_code, spikes)
);
CREATE INDEX product_flower_code ON product_flower(flower_code);

CREATE VIEW product_totals AS
SELECT product_id, SUM(plants) AS plants, SUM(plants * spikes) AS spikes
FROM product_flower GROUP BY product_id;

-- ---------------------------------------------------------------------------
-- Collection 'pot': catalog. Sellable item = model x finish x pattern.
-- Price lives in a matrix model x finish, per price list (supplier, retail ...).
-- ---------------------------------------------------------------------------
CREATE TABLE pot_model (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  code            TEXT NOT NULL UNIQUE,          -- 'BOM85'
  name            TEXT NOT NULL,                 -- 'Bom 85'
  family          TEXT NOT NULL,                 -- category(pot_family)
  length_cm       REAL, width_cm REAL, height_cm REAL,
  mouth_length_cm REAL, mouth_width_cm REAL,     -- NULL = no mouth / not applicable
  capacity_min    INTEGER, capacity_max INTEGER, -- plants it holds (bát đôn)
  note            TEXT
);

CREATE TABLE pot_price (
  pot_model_id INTEGER NOT NULL REFERENCES pot_model(id) ON DELETE CASCADE,
  finish_code  TEXT NOT NULL,                    -- category(finish)
  price_list   TEXT NOT NULL,                    -- category(price_list)
  status       TEXT NOT NULL DEFAULT 'price' CHECK (status IN ('price', 'contact', 'unavailable')),
  price        INTEGER,
  PRIMARY KEY (pot_model_id, finish_code, price_list),
  CHECK ((status = 'price') = (price IS NOT NULL))
);

CREATE TABLE pot_item (
  product_id   INTEGER PRIMARY KEY REFERENCES product(id) ON DELETE CASCADE,
  pot_model_id INTEGER NOT NULL REFERENCES pot_model(id),
  finish_code  TEXT NOT NULL,
  pattern_code TEXT NOT NULL DEFAULT '',         -- '' = no pattern
  UNIQUE (pot_model_id, finish_code, pattern_code)
);

-- ---------------------------------------------------------------------------
-- Free-form labels across collections ("khuyến mãi", "Tết 2027" ...).
-- ---------------------------------------------------------------------------
CREATE TABLE tag (
  id   INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL
);
CREATE TABLE product_tag (
  product_id INTEGER NOT NULL REFERENCES product(id) ON DELETE CASCADE,
  tag_id     INTEGER NOT NULL REFERENCES tag(id) ON DELETE CASCADE,
  PRIMARY KEY (product_id, tag_id)
);

-- ---------------------------------------------------------------------------
-- Photos
-- ---------------------------------------------------------------------------
CREATE TABLE photo (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  photo_code    TEXT NOT NULL UNIQUE,            -- '<product.code>_<photo_no>'
  product_id    INTEGER NOT NULL REFERENCES product(id),
  photo_no      INTEGER NOT NULL,                -- 1 = main photo
  original_path TEXT NOT NULL,                   -- relative path, untouched copy
  stamped_path  TEXT,                            -- version with the code stamped on it
  thumb_path    TEXT,
  old_filename  TEXT,                            -- name before renaming (traceability)
  phash         TEXT,                            -- perceptual hash, near-duplicates
  sha256        TEXT,                            -- exact duplicates
  width_px      INTEGER, height_px INTEGER,
  shareable     INTEGER,                         -- NULL = use collection default
  postable      INTEGER,                         -- NULL = use collection default
  manual_stamp  INTEGER NOT NULL DEFAULT 0,      -- 1 = stamped by hand (Canva), never regenerate
  note          TEXT,
  created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (product_id, photo_no)
);
CREATE INDEX photo_sha256 ON photo(sha256);
CREATE INDEX photo_phash  ON photo(phash);

-- Old photos waiting to be assigned a code.
CREATE TABLE pending_photo (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  path      TEXT NOT NULL UNIQUE,
  phash     TEXT,
  sha256    TEXT,
  dup_group INTEGER,                             -- same value = suspected duplicates
  status    TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'assigned', 'skipped', 'duplicate'))
);
