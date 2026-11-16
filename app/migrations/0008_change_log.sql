-- Who changed what on a product (ip = the device that sent the change).
CREATE TABLE change_log (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,   -- UTC
  product_id INTEGER NOT NULL REFERENCES product(id),
  action     TEXT NOT NULL,
  old_value  TEXT,
  new_value  TEXT,
  ip         TEXT
);
CREATE INDEX change_log_product ON change_log(product_id, id DESC);
