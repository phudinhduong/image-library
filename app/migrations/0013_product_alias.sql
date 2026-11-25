-- Old product codes after the 2026-11-25 renumbering (app/recode.py): searching or sending by an old code still finds the product.
CREATE TABLE product_alias (
  old_code   TEXT PRIMARY KEY,
  product_id INTEGER NOT NULL REFERENCES product(id)
);
CREATE INDEX product_alias_product ON product_alias(product_id);
