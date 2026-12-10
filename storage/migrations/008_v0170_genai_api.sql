-- 008_v0170_genai_api.sql
--
-- Google's AI figures from the API, and social profiles (v0.17.0).
--
-- On 2026-12-09 Google added `scope: "generativeAi"` to searchanalytics.query:
-- clicks, impressions and CTR from AI Overviews, AI Mode and Discover's AI
-- features, from 2026-05-18 on. No average position, no breakdown by search.
-- Until then these figures reached the plugin only through an uploaded file
-- (004_v050_imports.sql).
--
-- The same day, sites.list began returning verified YouTube, Instagram,
-- TikTok and X profiles ("platform properties"), whose siteUrl starts
-- `sc-creator-profile:`.

-- Where each day's AI totals came from. A day the sync fetched is 'api'; a
-- day read from an uploaded file is 'import'. The sync overwrites an imported
-- day; the importer never overwrites an 'api' day.
ALTER TABLE gsc_genai_daily ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'import';
ALTER TABLE gsc_genai_daily ADD COLUMN IF NOT EXISTS synced_at TIMESTAMPTZ;

-- Pages shown in Google's AI answers, per day. The uploaded file's page list
-- (gsc_genai_pages) is one total over the file's whole date range; this is
-- the same list with dates, so it can be added up over any period.
-- No position column: Google returns none for these figures.
CREATE TABLE IF NOT EXISTS gsc_genai_page_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    page_hash       CHAR(32) NOT NULL,          -- md5(page)
    page            TEXT NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, page_hash)
);

CREATE INDEX IF NOT EXISTS idx_gsc_genai_page_daily_date
    ON gsc_genai_page_daily (date DESC);

-- A social profile: site_type 'platform', with the platform's name as Google
-- sends it (youtube | instagram | tiktok | x) and the profile's handle when
-- Google gives one. Both NULL for a website.
ALTER TABLE gsc_sites ADD COLUMN IF NOT EXISTS platform TEXT;
ALTER TABLE gsc_sites ADD COLUMN IF NOT EXISTS handle TEXT;
