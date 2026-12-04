-- 002_brand_down.sql — reverses 002_brand.sql, in reverse order.
ALTER TABLE gsc_query_daily DROP COLUMN IF EXISTS is_branded;
ALTER TABLE gsc_sites DROP COLUMN IF EXISTS brand_applied_pattern;
ALTER TABLE gsc_sites DROP COLUMN IF EXISTS brand_pattern;
