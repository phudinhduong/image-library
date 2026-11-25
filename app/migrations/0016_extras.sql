-- Price adjustments (điều chỉnh giá), e.g. bent branches or dyed flowers: a list in /danh-muc (kind 'extra', price per spike),
-- ticked per product. The price of the ticked ones x the spike count is added to the formula result.
CREATE TABLE product_extra (
  product_id INTEGER NOT NULL REFERENCES product(id),
  code       TEXT NOT NULL,
  PRIMARY KEY (product_id, code)
);
INSERT INTO category (kind, code, name, sort_order, price) VALUES ('extra', 'UON', 'Uốn cành', 1, 30000), ('extra', 'NHUOM', 'Nhuộm', 2, NULL);
INSERT INTO product_extra (product_id, code) SELECT id, 'NHUOM' FROM product WHERE dyed = 1;
ALTER TABLE product DROP COLUMN dyed;
