-- Optional brand logo on the sendable picture. The logo image itself lives in photos/_assets/logo.png;
-- defaults (mode, position, size, opacity) are in the setting table. NULL below = follow the default.
ALTER TABLE photo ADD COLUMN logo TEXT
  CHECK (logo IS NULL OR logo IN ('none', 'color', 'white'));
ALTER TABLE photo ADD COLUMN logo_position TEXT
  CHECK (logo_position IS NULL OR logo_position IN
         ('top_left', 'top_center', 'top_right', 'bottom_left', 'bottom_center', 'bottom_right'));
