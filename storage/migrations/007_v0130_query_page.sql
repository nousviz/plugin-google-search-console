-- 007_v0130_query_page.sql
--
-- Each search together with the page Google showed for it (v0.13.0).
--
-- The other tables know a search was shown and know a page was shown, never
-- which page for which search. Two lists need exactly that: supporting topics
-- (Opportunities) and pages competing for the same search (Changes).
--
-- ONE WINDOW, NOT A HISTORY. Both lists are about the site as it stands now,
-- so this holds a single set of rows per website: the last 90 days, added up
-- by Google, fetched in one or two requests and replaced in full on every
-- sync. There is no date column and nothing to backfill; window_start and
-- window_end say which days the figures cover and are the same on every row
-- of a website. A website has at most 50,000 rows here.
--
-- A page can appear under several addresses when a result links to a heading
-- inside it (/guide#sizes). Rows are stored as Google sends them; readers add
-- those together with split_part(page, '#', 1).

CREATE TABLE IF NOT EXISTS gsc_query_page (
    site_url        TEXT NOT NULL,
    query_hash      CHAR(32) NOT NULL,          -- md5(query)
    page_hash       CHAR(32) NOT NULL,          -- md5(page)
    query           TEXT NOT NULL,
    page            TEXT NOT NULL,
    clicks          BIGINT NOT NULL DEFAULT 0,
    impressions     BIGINT NOT NULL DEFAULT 0,
    position        NUMERIC(8, 3) NOT NULL DEFAULT 0,
    window_start    DATE NOT NULL,
    window_end      DATE NOT NULL,
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, query_hash, page_hash)
);

CREATE INDEX IF NOT EXISTS idx_gsc_query_page_page ON gsc_query_page (site_url, page_hash);
