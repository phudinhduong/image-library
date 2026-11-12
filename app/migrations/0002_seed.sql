-- Seed: collections and lookup values known so far. Flower codes are free text (product_flower), not seeded.

INSERT INTO collection (code, name, code_template, qty_multiplier, photo_dir, attributes) VALUES
  ('lan', 'Chậu hoa lan', '{flower}-{qty}-{style}-{seq:02d}', 3, 'lan',
   '["style","flowers","pot_type","pot_product_id","retail_price","wholesale_price","note"]'),
  ('pot', 'Kho chậu',     '{model}-{finish}-{pattern}',      1, 'pot',
   '["pot_model","finish","pattern","note"]');

-- Cultivation style ("kiểu trồng")
INSERT INTO category (kind, code, name, sort_order) VALUES
  ('style', 'TT', 'Truyền thống', 1),
  ('style', 'TC', 'Tiểu cảnh',    2);

-- Coarse pot type used by an arrangement before an exact pot is chosen
INSERT INTO category (kind, code, name, sort_order) VALUES
  ('pot_type', 'BT', 'Bát Tràng',            1),
  ('pot_type', 'CP', 'Composite khảm trai',  2),
  ('pot_type', 'GS', 'Gốm sứ khác',          3),
  ('pot_type', 'NH', 'Nhựa',                 4),
  ('pot_type', 'GO', 'Gỗ / lũa / giỏ',       5);

-- Pot catalog families (from the Nghĩa Hưng price lists)
INSERT INTO category (kind, code, name, sort_order) VALUES
  ('pot_family', 'composite', 'Chậu composite khảm trai', 1),
  ('pot_family', 'bat_don',   'Bát đôn khảm trai',        2),
  ('pot_family', 'gia_lua',   'Giá lũa',                  3),
  ('pot_family', 'don_go',    'Đôn gỗ',                   4);

-- Surface finish = one price column
INSERT INTO category (kind, code, name, sort_order) VALUES
  ('finish', 'BK',  'Bóng kính',         1),
  ('finish', 'SA',  'Sần',               2),
  ('finish', 'VE',  'Vênh',              3),
  ('finish', 'KH',  'Khảm hình',         4),
  ('finish', 'SO',  'Sơn',               5),
  ('finish', 'TCD', 'Trai chặt đen',     6),
  ('finish', 'K1',  'Khảm hình loại 1',  7),
  ('finish', 'K2',  'Khảm hình loại 2',  8),
  ('finish', 'K3',  'Khảm hình loại 3',  9),
  ('finish', 'K4',  'Khảm hình loại 4', 10),
  ('finish', 'K5',  'Khảm hình loại 5', 11);

-- Price lists. Which one is supplier cost vs sale price is still to be confirmed by the owner.
INSERT INTO category (kind, code, name, sort_order) VALUES
  ('price_list', 'supplier', 'Giá nhập (Nghĩa Hưng)', 1),
  ('price_list', 'retail',   'Giá bán lẻ',            2);
