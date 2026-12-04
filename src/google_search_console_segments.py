"""
src/google_search_console_segments.py — query segments (regex classification).

The generalisation of the brand pattern: named regular expressions that
classify stored queries into segments, with daily rollups for trending. The
headline use is spotting AI/LLM-originated searches — the built-in presets
encode the phrasing signals the SEO community uses for that (full-sentence
questions, 8+ word conversational queries, first-person phrasing, prompt
verbs) — but a segment is just a pattern; operators add their own.

Same single-engine rule as the brand classifier (002_brand.sql): patterns are
validated and evaluated by Postgres only (`~*`). Python never runs one.

Membership lives in gsc_segment_daily as a rollup per property × day ×
segment, not as a flag on gsc_query_daily, because one query can belong to
many segments. Rollups are recomputed by the sync for the days it just wrote
and in full whenever a pattern changes — like brand reclassification, no
re-download from Google is ever needed.

Rollups inherit gsc_query_daily's limitation: they cover only the queries
Google is willing to name, so segment totals understate reality exactly as the
branded split does.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import DictCursor, get_pg_conn, log_event

MAX_SEGMENT_PATTERN_LENGTH = 500
MAX_SEGMENT_LABEL_LENGTH = 80

# Postgres SQLSTATE for "invalid regular expression".
_PG_INVALID_REGEX = "2201B"


class SegmentError(ValueError):
    """An operator-supplied segment that can't be saved (pattern, label, slug)."""


# Built-in presets. Patterns are written in Postgres' regex dialect — `\y` is
# a word boundary (RE2/GSC-UI equivalent: \b), `\S`/`\s` as usual. Each one is
# a heuristic: long or question-shaped queries also come from voice search and
# from humans who type in full sentences. The high-confidence preset leans on
# artifacts humans essentially never type into a search box (trailing question
# marks, "my location is …", leaked prompt fragments like "context:").
#
# Verified against a live property 2026-12-01: these six on 3 months of
# its queries surfaced several hundred unmistakably machine-phrased queries
# with a CTR about an eighth of the site-wide one (see CHANGELOG 0.4.0).
DEFAULT_SEGMENTS: list[dict[str, str]] = [
    {
        "slug": "llm-high-confidence",
        "label": "LLM-style (high confidence)",
        "description": (
            "Queries phrased the way AI assistants search: trailing question "
            "marks, \"i'm looking for\", \"my location is\", \"can you "
            "recommend\", leaked prompt fragments, or 8+ words."
        ),
        "pattern": (
            r"(^(\S+\s+){7,}\S+$)"
            r"|\?$"
            r"|\yi'?m looking for\y"
            r"|\ymy location is\y"
            r"|context:"
            r"|\ycan you recommend\y"
            r"|\yplease (provide|list|give|recommend)\y"
        ),
    },
    {
        "slug": "questions",
        "label": "Questions",
        "description": "Queries that open with a question word.",
        "pattern": (
            r"^(who|what|where|when|why|how|which|can|could|should|would"
            r"|does|do|did|is|are|will)\y"
        ),
    },
    {
        "slug": "long-tail-8w",
        "label": "Long-tail (8+ words)",
        "description": (
            "Conversational-length queries. The strongest single AI-search "
            "proxy; tune the {7,} to raise or lower the word floor."
        ),
        "pattern": r"^(\S+\s+){7,}\S+$",
    },
    {
        "slug": "first-person",
        "label": "First-person",
        "description": "Queries that talk about the searcher: me, my, i, we, our.",
        "pattern": r"\y(me|my|i|i'?m|we|our)\y",
    },
    {
        "slug": "prompt-verbs",
        "label": "Prompt verbs",
        "description": "Queries that read like instructions to an assistant.",
        "pattern": (
            r"^(write|draft|generate|create|summarise|summarize|explain"
            r"|compare|list|give me|show me|help me|act as)\y"
        ),
    },
    {
        "slug": "comparisons",
        "label": "Comparisons",
        "description": "Decision-stage phrasing: vs, difference between, alternatives.",
        "pattern": (
            r"\y(vs|versus|compared to|difference between|alternatives? to"
            r"|pros and cons)\y|\ybest .+ for\y"
        ),
    },
]


def validate_segment_pattern(pattern: str | None) -> str:
    """Normalise a pattern and prove Postgres accepts it. Returns the pattern.

    Same contract as validate_brand_pattern: Postgres — the engine that will
    run the pattern — does the validating, and only an invalid-regex error
    becomes a SegmentError; anything else (a lost connection) propagates.
    Unlike a brand pattern, an empty segment pattern is meaningless, so it's
    rejected rather than treated as "match nothing".
    """
    value = (pattern or "").strip()
    if not value:
        raise SegmentError("A segment needs a pattern.")
    if len(value) > MAX_SEGMENT_PATTERN_LENGTH:
        raise SegmentError(
            f"Pattern is {len(value)} characters; the limit is "
            f"{MAX_SEGMENT_PATTERN_LENGTH}."
        )
    try:
        with get_pg_conn() as conn:
            conn.cursor().execute("SELECT 'x' ~* %s", (value,))
    except Exception as exc:
        if getattr(exc, "pgcode", None) == _PG_INVALID_REGEX:
            detail = (getattr(exc, "pgerror", None) or str(exc)).strip().splitlines()[0]
            raise SegmentError(f"Not a valid pattern — {detail}") from None
        raise
    return value


def ensure_default_segments() -> int:
    """Seed any missing built-in segments. Returns how many were created.

    ON CONFLICT DO NOTHING on the slug: an operator's edits to a built-in
    (pattern tweaks, disabling) are never overwritten by re-seeding. Runs on
    every discovery, like ensure_brand_classification — cheap when there's
    nothing to do.
    """
    created = 0
    with get_pg_conn() as conn:
        cur = conn.cursor()
        for seg in DEFAULT_SEGMENTS:
            cur.execute(
                """
                INSERT INTO gsc_segments (slug, label, description, pattern, built_in)
                VALUES (%s, %s, %s, %s, true)
                ON CONFLICT (slug) DO NOTHING
                RETURNING id
                """,
                (seg["slug"], seg["label"], seg["description"], seg["pattern"]),
            )
            if cur.fetchone() is not None:
                created += 1
        conn.commit()
    if created:
        # New segments have no rollups yet; build their full history.
        try:
            rollup_segments()
        except Exception as exc:  # noqa: BLE001
            log_event(
                "warning",
                "Seeded query segments but could not build their rollups",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )
    return created


def rollup_segments(
    site_url: str | None = None,
    since: Any = None,
    segment_id: int | None = None,
    until: Any = None,
) -> int:
    """Recompute gsc_segment_daily from stored queries. Returns rows written.

    Delete-then-insert in one transaction rather than an upsert: a query that
    *stops* matching after a pattern edit must lose its old rows, which an
    upsert would leave behind. Readers never see the empty intermediate state.

    Scope narrows with the arguments: the sync passes (site_url, since) to
    redo just the days it wrote, plus `until` when those are old days fetched
    by the history phase; a pattern edit passes segment_id to redo one
    segment's full history; no arguments means everything (first seed,
    upgrades).
    """
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            DELETE FROM gsc_segment_daily
            WHERE (%s::text IS NULL OR site_url = %s)
              AND (%s::date IS NULL OR date >= %s::date)
              AND (%s::date IS NULL OR date <= %s::date)
              AND (%s::bigint IS NULL OR segment_id = %s)
            """,
            (site_url, site_url, since, since, until, until, segment_id, segment_id),
        )
        cur.execute(
            """
            INSERT INTO gsc_segment_daily
                (site_url, date, segment_id, queries, clicks, impressions, synced_at)
            SELECT q.site_url, q.date, seg.id,
                   COUNT(*), SUM(q.clicks), SUM(q.impressions), now()
            FROM gsc_query_daily q
            JOIN gsc_segments seg
              ON seg.enabled AND q.query ~* seg.pattern
            WHERE (%s::text IS NULL OR q.site_url = %s)
              AND (%s::date IS NULL OR q.date >= %s::date)
              AND (%s::date IS NULL OR q.date <= %s::date)
              AND (%s::bigint IS NULL OR seg.id = %s)
            GROUP BY q.site_url, q.date, seg.id
            """,
            (site_url, site_url, since, since, until, until, segment_id, segment_id),
        )
        written = cur.rowcount
        conn.commit()
    return written


def list_segments(days: int = 28) -> list[dict[str, Any]]:
    """Every segment with its stats over the trailing window."""
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            """
            SELECT seg.id, seg.slug, seg.label, seg.description, seg.pattern,
                   seg.built_in, seg.enabled,
                   COALESCE(SUM(sd.queries), 0)::bigint      AS queries,
                   COALESCE(SUM(sd.clicks), 0)::bigint       AS clicks,
                   COALESCE(SUM(sd.impressions), 0)::bigint  AS impressions
            FROM gsc_segments seg
            LEFT JOIN gsc_segment_daily sd
              ON sd.segment_id = seg.id AND sd.date > CURRENT_DATE - %s::int
            GROUP BY seg.id
            ORDER BY seg.built_in DESC, impressions DESC, seg.label
            """,
            (days,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    for row in rows:
        for key in ("queries", "clicks", "impressions"):
            row[key] = int(row[key] or 0)
    return rows


def upsert_segment(
    *,
    segment_id: int | None = None,
    label: str,
    pattern: str,
    description: str = "",
    enabled: bool = True,
    slug: str | None = None,
) -> dict[str, Any]:
    """Create or update one segment, then rebuild its rollups.

    Raises SegmentError for anything the operator can fix. Returns the saved
    row plus how many rollup rows the pattern now produces.
    """
    label = (label or "").strip()
    if not label:
        raise SegmentError("A segment needs a label.")
    if len(label) > MAX_SEGMENT_LABEL_LENGTH:
        raise SegmentError(f"Label is too long (max {MAX_SEGMENT_LABEL_LENGTH}).")
    value = validate_segment_pattern(pattern)

    with get_pg_conn() as conn:
        cur = conn.cursor()
        if segment_id is not None:
            cur.execute(
                """
                UPDATE gsc_segments
                SET label = %s, description = %s, pattern = %s, enabled = %s,
                    updated_at = now()
                WHERE id = %s
                RETURNING id
                """,
                (label, description or "", value, enabled, segment_id),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                raise SegmentError("Unknown segment.")
        else:
            seg_slug = (slug or "").strip() or _slugify(label)
            cur.execute(
                """
                INSERT INTO gsc_segments (slug, label, description, pattern, enabled)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (slug) DO NOTHING
                RETURNING id
                """,
                (seg_slug, label, description or "", value, enabled),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                raise SegmentError(f"A segment with the slug '{seg_slug}' already exists.")
            segment_id = row[0]
        conn.commit()

    rows = rollup_segments(segment_id=segment_id)
    return {"id": segment_id, "label": label, "pattern": value, "rollup_rows": rows}


def delete_segment(segment_id: int) -> bool:
    """Remove a custom segment (rollups cascade). Built-ins can only be
    disabled — deleting one would just see it re-seeded on the next discovery,
    which reads as a bug. Returns False for an unknown id."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT built_in FROM gsc_segments WHERE id = %s", (segment_id,))
        row = cur.fetchone()
        if row is None:
            return False
        if row[0]:
            raise SegmentError(
                "Built-in segments can't be deleted — disable it instead "
                "(it would only be re-created)."
            )
        cur.execute("DELETE FROM gsc_segments WHERE id = %s", (segment_id,))
        conn.commit()
    return True


def _slugify(label: str) -> str:
    import re

    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    return slug[:64] or "segment"


__all__ = [
    "DEFAULT_SEGMENTS",
    "SegmentError",
    "delete_segment",
    "ensure_default_segments",
    "list_segments",
    "rollup_segments",
    "upsert_segment",
    "validate_segment_pattern",
]
