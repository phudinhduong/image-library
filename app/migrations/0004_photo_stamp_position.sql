-- Where the code is stamped on this photo. NULL = the collection default (collection.stamp_position).
ALTER TABLE photo ADD COLUMN stamp_position TEXT
  CHECK (stamp_position IS NULL OR stamp_position IN ('bottom_right', 'bottom_left', 'top_right', 'top_left'));
