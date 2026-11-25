-- Dyed flowers (hoa nhuộm) are priced differently: a flag on the product (replaced by product_extra in 0016).
ALTER TABLE product ADD COLUMN dyed INTEGER NOT NULL DEFAULT 0;
