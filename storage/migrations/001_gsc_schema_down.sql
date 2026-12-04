-- 001_gsc_schema_down.sql
--
-- Down companion to 001_gsc_schema.sql. Core runs every *_down.sql in reverse
-- lexicographic order when the operator picks "Uninstall with Remove data".
-- The filename convention is load-bearing: core strips `_down.sql` and matches
-- the remainder against schema_migrations.filename.
--
-- Drops mirror the up file in reverse order: indexes before their tables,
-- tables in reverse creation order. DROP ... IF EXISTS throughout so a partial
-- migration can still be rolled back.

DROP TABLE IF EXISTS gsc_sync_state;

DROP INDEX IF EXISTS idx_gsc_dim_daily_site_date;
DROP TABLE IF EXISTS gsc_dim_daily;

DROP INDEX IF EXISTS idx_gsc_page_daily_hash;
DROP INDEX IF EXISTS idx_gsc_page_daily_site_date_clicks;
DROP TABLE IF EXISTS gsc_page_daily;

DROP INDEX IF EXISTS idx_gsc_query_daily_hash;
DROP INDEX IF EXISTS idx_gsc_query_daily_position;
DROP INDEX IF EXISTS idx_gsc_query_daily_site_date_clicks;
DROP TABLE IF EXISTS gsc_query_daily;

DROP INDEX IF EXISTS idx_gsc_daily_date;
DROP TABLE IF EXISTS gsc_daily;

DROP INDEX IF EXISTS idx_gsc_sites_enabled;
DROP TABLE IF EXISTS gsc_sites;
