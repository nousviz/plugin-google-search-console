-- 001_gsc_schema.sql — Google Search Console storage.
--
-- WHY FOUR TABLES INSTEAD OF ONE
--
-- The 1Engine version of this plugin stored a single ClickHouse table at
-- date × query × page × device × country grain. That cross-product is a
-- ClickHouse shape, not a Postgres one: it runs to 100k-1M+ rows per property
-- per day. Measured against real properties on 2026-08-30 (7-day windows):
--
--   property                    date   date+query  date+page  date+device+country
--   a domain property              7      ~14,000     ~7,000               ~2,000
--   a URL-prefix property          7      ~22,000     ~5,500               ~2,000
--   a second domain property       7       ~9,000     ~6,500               ~2,000
--
-- Asking Search Console for each breakdown separately costs one extra API
-- request per grain and stores ~2% of the rows, because Google does the
-- aggregation. Each of these tables answers a different question and none of
-- them is a cross-product.
--
-- HASH COLUMNS
--
-- `query` and `page` are unbounded text. A btree index entry can't exceed
-- ~2704 bytes, so a long landing-page URL in a composite unique index would
-- fail the INSERT at runtime, not at migration time — the worst place to find
-- out. Uniqueness is therefore keyed on an MD5 hex digest computed by the sync
-- (`query_hash` / `page_hash`), and the readable text rides along beside it.
-- MD5 is a dedupe key here, not a security control.
--
-- Every CREATE below has a matching DROP in 001_gsc_schema_down.sql.

-- ── Properties ──────────────────────────────────────────────────────────────
-- Discovered from the Search Console `sites.list` endpoint. `enabled` is the
-- operator's choice on the Properties tab and MUST survive re-discovery — the
-- sync upserts every other column but never overwrites this one.

CREATE TABLE IF NOT EXISTS gsc_sites (
    id                  BIGSERIAL PRIMARY KEY,
    site_url            TEXT NOT NULL UNIQUE,   -- "sc-domain:example.com" or "https://example.com/"
    site_type           TEXT NOT NULL DEFAULT 'url_prefix',  -- domain | url_prefix
    permission_level    TEXT,                   -- siteOwner | siteFullUser | siteRestrictedUser
    enabled             BOOLEAN NOT NULL DEFAULT true,
    first_seen_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_discovered_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_synced_at      TIMESTAMPTZ,
    last_sync_status    TEXT,                   -- success | error | skipped | cancelled
    last_sync_error     TEXT,
    rows_last_sync      BIGINT NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_gsc_sites_enabled ON gsc_sites (enabled);


-- ── Daily totals ────────────────────────────────────────────────────────────
-- One row per property per day. Drives every headline KPI and trend line.
-- These are Google's own property-level aggregates and will NOT equal the sum
-- of the breakdown tables. Measured against live properties: query rows summed
-- to 27 clicks against a property total of 102 (Search Console withholds rare
-- queries to protect user privacy), and page rows summed to 103 against the
-- same 102 (page rows are aggregated by page, not by property, and can land
-- either side). Neither is a bug, and neither is fixable plugin-side. Read
-- headline numbers from here; read "which query / which page" from the
-- breakdowns.

CREATE TABLE IF NOT EXISTS gsc_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date)
);

CREATE INDEX IF NOT EXISTS idx_gsc_daily_date ON gsc_daily (date DESC);


-- ── Per query per day ───────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS gsc_query_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    query_hash      CHAR(32) NOT NULL,          -- md5(query), see header note
    query           TEXT NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, query_hash)
);

-- Ordering by clicks within a property+window is the Explorer's default read.
CREATE INDEX IF NOT EXISTS idx_gsc_query_daily_site_date_clicks
    ON gsc_query_daily (site_url, date DESC, clicks DESC);

-- Striking-distance scans filter on position across a window.
CREATE INDEX IF NOT EXISTS idx_gsc_query_daily_position
    ON gsc_query_daily (site_url, date DESC, position);

-- Following one query's history across the whole window.
CREATE INDEX IF NOT EXISTS idx_gsc_query_daily_hash
    ON gsc_query_daily (site_url, query_hash, date DESC);


-- ── Per landing page per day ────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS gsc_page_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    page_hash       CHAR(32) NOT NULL,          -- md5(page), see header note
    page            TEXT NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, page_hash)
);

CREATE INDEX IF NOT EXISTS idx_gsc_page_daily_site_date_clicks
    ON gsc_page_daily (site_url, date DESC, clicks DESC);

CREATE INDEX IF NOT EXISTS idx_gsc_page_daily_hash
    ON gsc_page_daily (site_url, page_hash, date DESC);


-- ── Per device × country per day ────────────────────────────────────────────
-- Both dimensions are short controlled vocabularies (DESKTOP/MOBILE/TABLET and
-- ISO-3166-1 alpha-3), so they key the index directly — no hash needed.

CREATE TABLE IF NOT EXISTS gsc_dim_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    device          TEXT NOT NULL DEFAULT '',   -- DESKTOP | MOBILE | TABLET
    country         TEXT NOT NULL DEFAULT '',   -- ISO-3166-1 alpha-3, lowercase
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, device, country)
);

CREATE INDEX IF NOT EXISTS idx_gsc_dim_daily_site_date
    ON gsc_dim_daily (site_url, date DESC);


-- ── Sync state ──────────────────────────────────────────────────────────────
-- Per-property watermarks, keyed 'site:<site_url>'. Per-property rather than
-- one global cursor because a property enabled today needs its own backfill
-- while its siblings only need last night's delta.

CREATE TABLE IF NOT EXISTS gsc_sync_state (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
