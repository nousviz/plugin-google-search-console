-- 006_v0100_onboarding.sql
--
-- What the owner told the plugin about a website (v0.10.0, the Onboarding tab).
--
-- One row per website per question. The questions themselves are declared in
-- onboarding.yaml at the plugin root; this table only holds the answers, as
-- JSON, so a question can be added, reworded or retyped without a migration.
-- The shape is deliberately generic: nothing here is specific to Search
-- Console, so another plugin could use the same table design unchanged.
--
-- An answer that is cleared is deleted, not stored as empty: "has a row"
-- means "answered".

CREATE TABLE IF NOT EXISTS gsc_onboarding (
    site_url     TEXT NOT NULL,
    question_id  TEXT NOT NULL,
    value        JSONB NOT NULL,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (site_url, question_id)
);
