-- Who made the arrangement (category kind 'maker'), and one row per Zalo message turned into a product.
ALTER TABLE product ADD COLUMN maker TEXT;
CREATE INDEX product_maker ON product(maker);

CREATE TABLE quick_entry (
  message_id TEXT PRIMARY KEY,            -- Pancake message id: the same message never creates two products
  product_id INTEGER NOT NULL REFERENCES product(id),
  text       TEXT NOT NULL,
  sender     TEXT,
  at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP   -- UTC
);

-- Flower colours: category kind 'flower', code = flower code, name = colour. Fill in from flower codes already used.
INSERT OR IGNORE INTO category (kind, code, name)
SELECT DISTINCT 'flower', flower_code, '' FROM product_flower;
