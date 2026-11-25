-- A photo's own logo and code layout (full layout JSON, see app/layout.py). NULL = follow the shop layout.
ALTER TABLE photo ADD COLUMN layout TEXT;
