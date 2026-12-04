-- 005_v090_changes.sql
--
-- What the operator changed on a page, and when (v0.9.0, the Changes tab).
--
-- Google supplies the numbers; only the operator knows that a title was
-- rewritten on the 20th. One row per logged change. The before-and-after
-- comparison is computed on read from gsc_page_daily, never stored, so a
-- late-arriving day or a deleted change can never leave a stale verdict.
--
-- page is the full address exactly as gsc_page_daily holds it, and page_hash
-- is the same hash that table keys on, so the two join without a text
-- comparison. Who logged it is deliberately not recorded: it would put a
-- login into a table whose rows are shown on a dashboard.

CREATE TABLE IF NOT EXISTS gsc_changes (
    id          BIGSERIAL PRIMARY KEY,
    site_url    TEXT NOT NULL,
    page        TEXT NOT NULL,
    page_hash   TEXT NOT NULL,
    changed_on  DATE NOT NULL,
    kind        TEXT NOT NULL,          -- title | content | images | links | schema | other
    note        TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_gsc_changes_site_date ON gsc_changes (site_url, changed_on DESC);
