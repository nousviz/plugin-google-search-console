-- 009_v0180_sections.sql
--
-- Sections: a website's pages grouped by address (v0.18.0, the Sections tab).
--
-- A section is a name and a pattern matched against the page address in
-- gsc_page_daily: "/blog/", "/reviews/". Unlike query segments, sections
-- never overlap. A page belongs to the enabled section with the lowest
-- `priority` whose pattern matches (ties by id).
--
-- A website with at least one section of its own also has one built-in row,
-- "Other" (built_in, empty pattern, highest priority). An empty pattern
-- matches every address, so "Other" takes whatever the rest did not, and
-- that is what makes the sections add up to the page total.
--
-- A result can link to a heading inside a page (/guide#sizes). Sections are
-- matched against the address before the '#', as every reader of
-- gsc_page_daily does.

CREATE TABLE IF NOT EXISTS gsc_sections (
    id          BIGSERIAL PRIMARY KEY,
    site_url    TEXT NOT NULL,
    slug        TEXT NOT NULL,
    label       TEXT NOT NULL,
    pattern     TEXT NOT NULL DEFAULT '',
    priority    INTEGER NOT NULL DEFAULT 0,
    built_in    BOOLEAN NOT NULL DEFAULT false,
    enabled     BOOLEAN NOT NULL DEFAULT true,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (site_url, slug)
);

CREATE INDEX IF NOT EXISTS idx_gsc_sections_site_priority
    ON gsc_sections (site_url, priority, id);


-- One row per website, day and section, rebuilt from gsc_page_daily after
-- every sync and whenever a website's sections change. Membership is first
-- match wins, so changing one section can move pages in or out of every
-- other; a change therefore rebuilds the whole website, not one section.
--
-- position_weighted is SUM(position * impressions). Average position is
-- position_weighted / impressions, and stays right when rows are added
-- together across days or sections.

CREATE TABLE IF NOT EXISTS gsc_section_daily (
    site_url            TEXT NOT NULL,
    date                DATE NOT NULL,
    section_id          BIGINT NOT NULL REFERENCES gsc_sections (id) ON DELETE CASCADE,
    pages               INTEGER NOT NULL DEFAULT 0,
    clicks              BIGINT NOT NULL DEFAULT 0,
    impressions         BIGINT NOT NULL DEFAULT 0,
    position_weighted   NUMERIC(24, 3) NOT NULL DEFAULT 0,
    synced_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, date, section_id)
);

CREATE INDEX IF NOT EXISTS idx_gsc_section_daily_section
    ON gsc_section_daily (section_id, date DESC);
