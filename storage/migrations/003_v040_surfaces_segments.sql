-- 003_v040_surfaces_segments.sql — v0.4.0: AI surfaces, segments, hourly.
--
-- Six tables, four of them new per-day grains following the 001 pattern
-- (short controlled vocabularies key indexes directly; see 001's header for
-- why grains are separate tables rather than one cross-product).
--
-- Every CREATE below has a matching DROP in 003_v040_surfaces_segments_down.sql.

-- ── Hourly totals ───────────────────────────────────────────────────────────
-- Google's hourly data (dataState=HOURLY_ALL) covers only a short rolling
-- window and is then gone. The sync upserts that window every run, so this
-- table accumulates permanent hourly history. `hour_ts` is the timestamp
-- exactly as the API returns it (Pacific-time wall clock with offset);
-- hour-of-day rollups convert with AT TIME ZONE in the query.

CREATE TABLE IF NOT EXISTS gsc_hourly (
    site_url        TEXT NOT NULL,
    hour_ts         TIMESTAMPTZ NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, hour_ts)
);

CREATE INDEX IF NOT EXISTS idx_gsc_hourly_ts ON gsc_hourly (hour_ts DESC);


-- ── Search appearance per day ───────────────────────────────────────────────
-- Appearance values are a short controlled vocabulary from Google
-- (REVIEW_SNIPPET, PRODUCT_SNIPPETS, TRANSLATED_RESULT, VIDEO, ...).

CREATE TABLE IF NOT EXISTS gsc_appearance_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    appearance      TEXT NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, appearance)
);

CREATE INDEX IF NOT EXISTS idx_gsc_appearance_daily_date
    ON gsc_appearance_daily (site_url, date DESC);


-- ── Visual search (web multimodal) per day ──────────────────────────────────
-- Whole-property totals for type=webMultimodal (Google Lens, Circle to
-- Search, image uploads). One row per property per day, like gsc_daily.

CREATE TABLE IF NOT EXISTS gsc_multimodal_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date)
);

CREATE INDEX IF NOT EXISTS idx_gsc_multimodal_daily_date
    ON gsc_multimodal_daily (date DESC);


-- ── Google's branded classification per day ─────────────────────────────────
-- The API's own BRANDED / NON_BRANDED split (brandedClassification dimension,
-- data from 2026-02-21). Kept separate from the regex-based is_branded flag on
-- gsc_query_daily: the two disagree in interesting ways, and Google's version
-- only exists for top-level properties with sufficient volume — absent rows
-- mean "Google doesn't classify this property", not zero traffic.

CREATE TABLE IF NOT EXISTS gsc_branded_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    classification  TEXT NOT NULL,              -- BRANDED | NON_BRANDED
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, classification)
);

CREATE INDEX IF NOT EXISTS idx_gsc_branded_daily_date
    ON gsc_branded_daily (site_url, date DESC);


-- ── Query segments ──────────────────────────────────────────────────────────
-- Named regex patterns that classify stored queries, the generalisation of the
-- brand pattern. Patterns are validated and evaluated by Postgres only (`~*`),
-- same single-engine rule as 002_brand.sql. `built_in` rows are seeded by the
-- plugin (ensure_default_segments) and can be edited or disabled but not
-- deleted — a deleted built-in would just be re-seeded.

CREATE TABLE IF NOT EXISTS gsc_segments (
    id          BIGSERIAL PRIMARY KEY,
    slug        TEXT NOT NULL UNIQUE,
    label       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    pattern     TEXT NOT NULL,
    built_in    BOOLEAN NOT NULL DEFAULT false,
    enabled     BOOLEAN NOT NULL DEFAULT true,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ── Segment daily rollups ───────────────────────────────────────────────────
-- One row per property × day × segment, recomputed from gsc_query_daily by
-- rollup_segments() after every sync and on every pattern edit. A rollup, not
-- a flag column on gsc_query_daily, because one query can belong to many
-- segments. Note these sums inherit gsc_query_daily's limitation: they cover
-- only queries Google is willing to name.

CREATE TABLE IF NOT EXISTS gsc_segment_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    segment_id      BIGINT NOT NULL REFERENCES gsc_segments (id) ON DELETE CASCADE,
    queries         INTEGER NOT NULL DEFAULT 0,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, segment_id)
);

CREATE INDEX IF NOT EXISTS idx_gsc_segment_daily_segment
    ON gsc_segment_daily (segment_id, date DESC);
