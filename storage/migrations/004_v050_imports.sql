-- 004_v050_imports.sql — v0.5.0: tables fed by the CSV/zip importer.
--
-- These tables are written by the Imports tab (src/google_search_console_import.py),
-- never by the nightly sync: they hold reports that exist only in the Search
-- Console UI and its export button. Every CREATE below has a matching DROP in
-- 004_v050_imports_down.sql.

-- ── Generative AI daily (Google-attributed) ──────────────────────────────────
-- The "Performance on Search - Generative AI Features" export's Chart.csv:
-- Google's OWN daily AI Overviews / AI Mode numbers. Not available in the API
-- at all — this table only fills from imports. ctr is stored as a fraction.

CREATE TABLE IF NOT EXISTS gsc_genai_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    ctr             NUMERIC(9, 6) NOT NULL DEFAULT 0,
    imported_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date)
);

CREATE INDEX IF NOT EXISTS idx_gsc_genai_daily_date ON gsc_genai_daily (date DESC);


-- ── Generative AI top pages (snapshot) ───────────────────────────────────────
-- The export's Pages.csv is an aggregate over the export's whole date range,
-- with no per-row dates — so rows are stored as a snapshot keyed by the day
-- they were imported. Compare snapshots over time, never sum them.

CREATE TABLE IF NOT EXISTS gsc_genai_pages (
    site_url        TEXT NOT NULL,
    snapshot_date   DATE NOT NULL,
    page            TEXT NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (site_url, snapshot_date, page)
);


-- ── Crawl stats daily ────────────────────────────────────────────────────────
-- "Summary crawl stats chart.csv" from the Crawl stats export.

CREATE TABLE IF NOT EXISTS gsc_crawl_daily (
    site_url            TEXT NOT NULL,
    date                DATE NOT NULL,
    requests            BIGINT NOT NULL DEFAULT 0,
    download_bytes      BIGINT NOT NULL DEFAULT 0,
    avg_response_ms     INTEGER NOT NULL DEFAULT 0,
    imported_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date)
);


-- ── Page indexing (Coverage) daily ───────────────────────────────────────────
-- Chart.csv from the Coverage export. Google leaves early rows blank, so the
-- counts are nullable: NULL means "Google didn't report", not zero.

CREATE TABLE IF NOT EXISTS gsc_coverage_daily (
    site_url        TEXT NOT NULL,
    date            DATE NOT NULL,
    indexed         INTEGER,
    not_indexed     INTEGER,
    impressions     BIGINT,
    imported_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date)
);


-- ── Latest links ─────────────────────────────────────────────────────────────
-- "Latest links" export: one row per external linking page with the date
-- Google last crawled it. Upserts keep the newest last_crawled per page.

CREATE TABLE IF NOT EXISTS gsc_links_latest (
    site_url        TEXT NOT NULL,
    linking_page    TEXT NOT NULL,
    last_crawled    DATE,
    imported_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, linking_page)
);


-- ── Import log ───────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS gsc_imports (
    id              BIGSERIAL PRIMARY KEY,
    site_url        TEXT NOT NULL,
    kind            TEXT NOT NULL,       -- genai | crawl | coverage | links
    filename        TEXT NOT NULL,
    rows_imported   INTEGER NOT NULL DEFAULT 0,
    date_min        DATE,
    date_max        DATE,
    imported_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_gsc_imports_at ON gsc_imports (imported_at DESC);
