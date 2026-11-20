-- Accounts (login + roles), reference price (pot price per product, price per planting style),
-- and who made each change. Retail / wholesale prices are removed.
CREATE TABLE app_user (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
  display_name    TEXT NOT NULL DEFAULT '',
  password_hash   TEXT NOT NULL,                       -- salt$pbkdf2
  role            TEXT NOT NULL DEFAULT 'staff' CHECK (role IN ('staff', 'admin')),
  active          INTEGER NOT NULL DEFAULT 1,
  session_version INTEGER NOT NULL DEFAULT 1,          -- bumped on password change / lock: old cookies stop working
  failed          INTEGER NOT NULL DEFAULT 0,
  locked_until    INTEGER NOT NULL DEFAULT 0,          -- unix time
  created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE product DROP COLUMN retail_price;
ALTER TABLE product DROP COLUMN wholesale_price;
ALTER TABLE collection DROP COLUMN price_visibility;
ALTER TABLE product ADD COLUMN pot_price INTEGER;       -- pot price, typed by admin
ALTER TABLE category ADD COLUMN price INTEGER;          -- price of one unit of a planting style (kind = 'style')
ALTER TABLE change_log ADD COLUMN username TEXT;
