-- 008_v0170_genai_api_down.sql — undo 008_v0170_genai_api.sql.
ALTER TABLE gsc_sites DROP COLUMN IF EXISTS handle;
ALTER TABLE gsc_sites DROP COLUMN IF EXISTS platform;
DROP INDEX IF EXISTS idx_gsc_genai_page_daily_date;
DROP TABLE IF EXISTS gsc_genai_page_daily;
ALTER TABLE gsc_genai_daily DROP COLUMN IF EXISTS synced_at;
ALTER TABLE gsc_genai_daily DROP COLUMN IF EXISTS source;
