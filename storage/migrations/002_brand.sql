-- 002_brand.sql — branded vs non-branded query classification.
--
-- Classification happens in Postgres only (`query ~* brand_pattern`), in every
-- path — sync, pattern edits, and first-time backfill — so there is exactly one
-- regex engine deciding what "branded" means. Verified 2026-09-10 that
-- classifying stored rows reproduces Google's own INCLUDING_REGEX /
-- EXCLUDING_REGEX query filter to the click (see PLAN.md v0.3.0).
--
-- Columns only, added with IF NOT EXISTS so a re-run is harmless. Precedent for
-- ALTER in plugin migrations: plugin-ahrefs-data 004_extra.sql.

-- The operator-editable pattern. NULL = never set; the plugin fills in a
-- default derived from the domain. '' = deliberately cleared: nothing branded.
ALTER TABLE gsc_sites ADD COLUMN IF NOT EXISTS brand_pattern TEXT;

-- The pattern that gsc_query_daily.is_branded currently reflects for this site.
-- When it differs from brand_pattern, that site's history needs reclassifying.
-- Keeping this separately is what makes a pattern edit, a plugin upgrade, and a
-- newly discovered property all converge through the same code path.
ALTER TABLE gsc_sites ADD COLUMN IF NOT EXISTS brand_applied_pattern TEXT;

ALTER TABLE gsc_query_daily ADD COLUMN IF NOT EXISTS is_branded BOOLEAN NOT NULL DEFAULT false;
