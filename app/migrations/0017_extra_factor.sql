-- A price adjustment is either money per spike (category.price) or a multiplier of the planting-style price (category.factor, e.g. dyed = 2).
ALTER TABLE category ADD COLUMN factor REAL;
UPDATE category SET factor = 2, price = NULL WHERE kind = 'extra' AND code = 'NHUOM';
