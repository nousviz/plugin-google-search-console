-- 005_v090_changes_down.sql — reverses 005_v090_changes.sql.
-- Runs in reverse lexicographic order on "Uninstall with Remove data".

DROP INDEX IF EXISTS idx_gsc_changes_site_date;
DROP TABLE IF EXISTS gsc_changes;
