-- Pot type and pot price are gone: the reference price is the flower price only (formula without gia_chau).
UPDATE setting SET value = replace(value, 'gia_chau', '0') WHERE key = 'price_formula';
UPDATE setting SET value = replace(value, '{pot}', '') WHERE key = 'caption_template';
ALTER TABLE product DROP COLUMN pot_type;
ALTER TABLE product DROP COLUMN pot_price;
DELETE FROM category WHERE kind = 'pot_type';
