-- Highest photo number ever issued for a product, so a number is never reused after the last photo is deleted.
ALTER TABLE product ADD COLUMN photo_seq INTEGER NOT NULL DEFAULT 0;
UPDATE product SET photo_seq = COALESCE((SELECT MAX(photo_no) FROM photo WHERE photo.product_id = product.id), 0);
