"""
api/routes.py — HTTP routes for google-search-console.

Mounted at /api/plugins/google-search-console/* by the plugin loader. This
module must export a `router`.

Auth: core's middleware gates everything under /api/plugins/... except a small
allowlist of GETs (docs/03-data-and-routes.md "Route auth"). Every data route
here also declares Depends(_require_analyst) as defence in depth — plugin
routes had a public-readable history on older cores (G-11), and the cost of the
extra dependency is nil.

Reference: nousviz-plugin-authoring docs/03-data-and-routes.md
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from nousviz_sdk import DictCursor, get_pg_conn, log_event

# src/ holds the slug-prefixed shared modules (client + store). The loader only
# puts the plugin root on sys.path, so add src/ before importing from it.
_PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PLUGIN_ROOT / "src"))

from google_search_console_client import GscError  # noqa: E402
from google_search_console_import import (  # noqa: E402
    ImportError_,
    guess_site,
    list_imports,
    run_import,
)
from google_search_console_sections import (  # noqa: E402
    SectionError,
    build_sections,
    delete_section,
    first_match_sql,
    preview as preview_section,
    reorder_sections,
    save_section,
    section_options,
    section_pages,
)
from google_search_console_segments import (  # noqa: E402
    SegmentError,
    delete_segment,
    ensure_default_segments,
    list_segments,
    upsert_segment,
)
from google_search_console_changes import (  # noqa: E402
    ChangeError,
    add_change,
    build_changes,
    delete_change,
)
from google_search_console_onboarding import (  # noqa: E402
    OnboardingError,
    build_onboarding,
    save_answer,
)
from google_search_console_ai import build_ai  # noqa: E402
from google_search_console_opportunities import build_opportunities  # noqa: E402
from google_search_console_overview import (  # noqa: E402
    RANGES as OVERVIEW_RANGES,
    build_overview,
)
from google_search_console_store import (  # noqa: E402
    BrandPatternError,
    GscCredentialError,
    discover_properties,
    full_history_enabled,
    list_properties,
    load_config,
    set_brand_pattern,
    set_property_enabled,
)

router = APIRouter()
PLUGIN_SLUG = "google-search-console"
BASE = f"/plugins/{PLUGIN_SLUG}"


def _read_plugin_version() -> str:
    """Single-source the version from plugin.yaml.

    A bare regex read, not a YAML parse — the manifest is this plugin's own
    file, the field is one line, and a YAML library dependency isn't worth it.
    Falling back to 0.0.0 makes a broken read visible in /health-check rather
    than crashing route registration.
    """
    import re as _re

    try:
        text = (_PLUGIN_ROOT / "plugin.yaml").read_text(encoding="utf-8")
        match = _re.search(r"^version:\s*([0-9][0-9a-zA-Z.\-]*)\s*$", text, _re.M)
        return match.group(1) if match else "0.0.0"
    except OSError:
        return "0.0.0"


PLUGIN_VERSION = _read_plugin_version()

# Which breakdown the Explorer is looking at. Maps a caller-supplied token to
# the table and columns it selects — an allowlist, so the value can never reach
# SQL as arbitrary text.
DIMENSIONS: dict[str, dict[str, str]] = {
    "query": {
        "table": "gsc_query_daily",
        "text_column": "query",
        "hash_column": "query_hash",
        "label": "Query",
    },
    "page": {
        "table": "gsc_page_daily",
        "text_column": "page",
        "hash_column": "page_hash",
        "label": "Page",
    },
}

# Explorer segment filter values. Beyond these, "seg:<id>" selects a saved
# query segment from gsc_segments (see the explore route).
SEGMENTS: tuple[str, ...] = ("all", "branded", "non_branded")

# Search-box prefix that switches the Explorer's contains-search to a
# case-insensitive regex, validated before it reaches the data query.
REGEX_SEARCH_PREFIX = "re:"

# Sort keys the Explorer offers, mapped to the aggregate they order by.
SORT_COLUMNS: dict[str, str] = {
    "clicks": "clicks",
    "impressions": "impressions",
    "ctr": "ctr",
    "position": "position",
    "label": "label",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_analyst(request: Request) -> str:
    """Reject unauthenticated callers.

    The middleware already does this on core v0.9.4.9+; this is the
    belt-and-braces layer described in docs/03-data-and-routes.md.
    """
    identity = getattr(request.state, "user_identity", None)
    if not identity:
        raise HTTPException(status_code=401, detail="Authentication required")
    return identity


def _validate_regex_or_400(pattern: str) -> None:
    """Prove Postgres accepts a caller-supplied regex, or 400 with its reason.

    Same engine-validates rule as brand patterns and segments: the pattern is
    checked by the engine that will run it, in a throwaway statement, so an
    invalid one can never abort the data query mid-flight.
    """
    if len(pattern) > 500:
        raise HTTPException(status_code=400, detail="Pattern too long (max 500).")
    try:
        with get_pg_conn() as conn:
            conn.cursor().execute("SELECT 'x' ~* %s", (pattern,))
    except Exception as exc:
        if getattr(exc, "pgcode", None) == "2201B":
            detail = (getattr(exc, "pgerror", None) or str(exc)).strip().splitlines()[0]
            raise HTTPException(status_code=400, detail=f"Not a valid pattern — {detail}")
        raise


def _record_action_run(
    *, job_id: str, status: str, duration_ms: int, detail: dict[str, Any]
) -> None:
    """Write a job_runs row so setup-checklist predicates advance.

    `last_test_success` scans job_runs for the plugin's sync/hook rows. An
    action that only touched plugin tables would leave the checklist stuck on
    "Verify access" even after a green toast.
    """
    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO job_runs (
                    job_id, status, source, started_at, completed_at,
                    duration_ms, details
                )
                VALUES (%s, %s, 'manual', now(), now(), %s, %s::jsonb)
                """,
                (job_id, status, duration_ms, json.dumps(detail)),
            )
            conn.commit()
    except Exception as exc:
        log_event(
            "warning",
            f"Failed to write job_runs row for {job_id}",
            detail={"error": f"{exc.__class__.__name__}: {exc}"},
        )


# ── Health ──────────────────────────────────────────────────────────────────


@router.get(f"{BASE}/health-check")
def health_check() -> dict[str, Any]:
    """Liveness + deployed-version check.

    The version here is what's actually running on the host — the first thing
    to check when a fix "didn't work" after a release (G-10).
    """
    try:
        with get_pg_conn() as conn:
            cur = DictCursor(conn.cursor())
            cur.execute(
                """
                SELECT
                    (SELECT count(*) FROM gsc_sites)                   AS properties,
                    (SELECT count(*) FROM gsc_sites WHERE enabled)     AS properties_enabled,
                    (SELECT count(*) FROM gsc_daily)                   AS daily_rows,
                    (SELECT max(date) FROM gsc_daily)                  AS latest_date
                """
            )
            stats = dict(cur.fetchone() or {})
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Health check failed: {exc}")

    latest = stats.get("latest_date")
    return {
        "plugin": PLUGIN_SLUG,
        "version": PLUGIN_VERSION,
        "ok": True,
        "properties": int(stats.get("properties") or 0),
        "properties_enabled": int(stats.get("properties_enabled") or 0),
        "daily_rows": int(stats.get("daily_rows") or 0),
        "latest_date": latest.isoformat() if latest is not None else None,
        "as_of": _now_iso(),
    }


# ── Action: Test connection ─────────────────────────────────────────────────


@router.post(f"{BASE}/test-connection")
def test_connection(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Authenticate to Google, list properties, and store what came back.

    Doubles as the discovery path — an operator who clicks Test straight after
    saving their key lands on a populated Properties tab.
    """
    started = time.monotonic()

    def fail(message: str, stage: str) -> dict[str, Any]:
        duration_ms = int((time.monotonic() - started) * 1000)
        _record_action_run(
            job_id=f"hook:{PLUGIN_SLUG}:test_connection",
            status="error",
            duration_ms=duration_ms,
            detail={"stage": stage, "error": message},
        )
        log_event("error", "Search Console test connection failed",
                  detail={"stage": stage, "error": message})
        return {"ok": False, "level": "error", "toast": message[:400]}

    try:
        config = load_config()
    except GscCredentialError as exc:
        return fail(str(exc), "credentials")

    try:
        with config.client() as client:
            discovery = discover_properties(client)
    except GscError as exc:
        return fail(str(exc), "api")
    except Exception as exc:                                   # noqa: BLE001
        # Anything unexpected still has to produce a usable toast rather than a
        # 500 with an empty body.
        return fail(f"{exc.__class__.__name__}: {exc}", "unexpected")

    duration_ms = int((time.monotonic() - started) * 1000)
    account = config.service_account.get("client_email", "the service account")
    total, new = discovery["total"], discovery["new"]

    _record_action_run(
        job_id=f"hook:{PLUGIN_SLUG}:test_connection",
        status="success",
        duration_ms=duration_ms,
        detail={"properties": total, "new": new},
    )

    if total == 0:
        # Auth worked, so this is a permissions problem, and saying so saves
        # the operator from re-checking their key.
        return {
            "ok": True,
            "level": "warning",
            "toast": (
                f"Connected as {account}, but it can't see any Search Console "
                "properties. In Search Console open each property → Settings → "
                "Users and permissions → Add user, and paste that address."
            ),
            "refetch": True,
        }

    suffix = f" ({new} new)" if new else ""
    # Naming the identity in the success toast matters as much as in the
    # failure one: "11 properties found" with the wrong key looks like
    # success while the property the operator actually wants stays missing.
    toast = (
        f"Connected as {account} — "
        f"{total} propert{'y' if total == 1 else 'ies'} found{suffix}."
    )
    enabled_count = sum(1 for r in list_properties() if r["enabled"])
    if enabled_count == 0:
        toast += (
            " None are enabled yet: open the Properties tab and switch on "
            "the ones you want synced."
        )
    return {
        "ok": True,
        "level": "info",
        "toast": toast,
        "duration_ms": duration_ms,
        "refetch": True,
    }


# ── Action: Refresh properties ──────────────────────────────────────────────


@router.post(f"{BASE}/properties/refresh")
def refresh_properties(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Re-read the property list from Google without running a sync."""
    try:
        config = load_config()
        with config.client() as client:
            discovery = discover_properties(client)
    except (GscCredentialError, GscError) as exc:
        return {"ok": False, "level": "error", "toast": str(exc)[:400]}

    new = discovery["new"]
    return {
        "ok": True,
        "level": "info",
        "toast": (
            f"{discovery['total']} properties visible"
            + (f", {new} newly granted." if new else ".")
        ),
        "refetch": True,
    }


# ── Action: Run sync ────────────────────────────────────────────────────────


@router.post(f"{BASE}/sync-now")
def sync_now(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Enqueue a sync for the jobs-worker.

    Never runs the sync inline: a first backfill takes minutes and the HTTP
    path caps at 10.
    """
    job_id = f"sync:{PLUGIN_SLUG}"
    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM job_runs
                    WHERE job_id = %s
                      AND status IN ('queued', 'running', 'cancelling', 'paused')
                )
                """,
                (job_id,),
            )
            (active,) = cur.fetchone()
            if active:
                return {
                    "level": "warning",
                    "toast": "A sync is already running — watch the Overview tab.",
                    "navigate": f"/plugin/{PLUGIN_SLUG}/overview",
                }

            cur.execute(
                """
                INSERT INTO job_runs (job_id, status, source, started_at, details)
                VALUES (%s, 'queued', 'manual', now(), %s::jsonb)
                RETURNING id
                """,
                (job_id, json.dumps({"via": "plugin_action"})),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                raise RuntimeError("INSERT into job_runs returned no row")
            run_id = row[0]
            conn.commit()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not enqueue sync: {exc}")

    return {
        "level": "info",
        "toast": f"Sync queued (job #{run_id}). Watch the Overview tab.",
        "navigate": f"/plugin/{PLUGIN_SLUG}/overview",
    }


# ── Properties ──────────────────────────────────────────────────────────────


def _active_sync_run() -> dict[str, Any] | None:
    """The in-flight sync run for this plugin, if any, with its heartbeat
    progress — the Properties tab shows live backfill state from it.

    job_runs is a core table this plugin already reads in sync_now; progress
    is the JSONB the sync loop merges via nousviz_sdk.jobs.heartbeat().
    """
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            """
            SELECT id, status, started_at, heartbeat_at, progress
            FROM job_runs
            WHERE job_id = %s
              AND status IN ('queued', 'running', 'cancelling', 'paused')
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (f"sync:{PLUGIN_SLUG}",),
        )
        row = cur.fetchone()
    if row is None:
        return None
    run = dict(row)
    for key in ("started_at", "heartbeat_at"):
        value = run.get(key)
        if value is not None and hasattr(value, "isoformat"):
            run[key] = value.isoformat()
    if not isinstance(run.get("progress"), dict):
        run["progress"] = {}
    return run


@router.get(f"{BASE}/properties")
def properties(
    _: str = Depends(_require_analyst),
    enabled_only: bool = Query(False),
) -> dict[str, Any]:
    rows = list_properties(enabled_only=enabled_only)
    return {
        "rows": rows,
        "total": len(rows),
        "enabled": sum(1 for r in rows if r["enabled"]),
        "active_run": _active_sync_run(),
        "full_history": full_history_enabled(),
        "data_as_of": _now_iso(),
    }


@router.post(f"{BASE}/properties/toggle")
def toggle_property(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Enable or disable one property.

    Disabling stops future syncs; it deliberately leaves already-synced rows in
    place, so switching a property back on doesn't mean re-fetching its history.
    """
    site_url = payload.get("site_url")
    enabled = payload.get("enabled")

    if not isinstance(site_url, str) or not site_url:
        raise HTTPException(status_code=400, detail="site_url is required")
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled must be true or false")

    if not set_property_enabled(site_url, enabled):
        raise HTTPException(status_code=404, detail="Unknown property")

    return {
        "ok": True,
        "site_url": site_url,
        "enabled": enabled,
        "toast": f"{site_url} {'enabled' if enabled else 'disabled'}.",
    }


@router.post(f"{BASE}/properties/brand")
def save_brand_pattern(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Save a property's brand pattern and reclassify its history immediately.

    Postgres validates the pattern (it's the engine that will run it), so an
    invalid regex is a 400 with the database's own explanation and nothing is
    saved. An empty pattern is valid and means "nothing is branded".
    """
    site_url = payload.get("site_url")
    pattern = payload.get("pattern", "")
    if not isinstance(site_url, str) or not site_url:
        raise HTTPException(status_code=400, detail="site_url is required")
    if pattern is not None and not isinstance(pattern, str):
        raise HTTPException(status_code=400, detail="pattern must be text")

    try:
        result = set_brand_pattern(site_url, pattern)
    except BrandPatternError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if result is None:
        raise HTTPException(status_code=404, detail="Unknown property")

    branded, non_branded = result["branded_clicks_28d"], result["non_branded_clicks_28d"]
    attributable = branded + non_branded
    share = f" ({round(100 * branded / attributable)}% branded)" if attributable else ""
    return {
        "ok": True,
        **result,
        "toast": (
            f"Saved. Last 28 days: {branded:,} branded and {non_branded:,} "
            f"non-branded clicks{share}."
            if result["brand_pattern"]
            else "Brand pattern cleared — no queries are treated as branded."
        ),
    }


# ── Explorer ────────────────────────────────────────────────────────────────


@router.get(f"{BASE}/explore/filters")
def explore_filters(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Options for the Explorer's controls, read once at widget mount."""
    sites = [
        {"site_url": r["site_url"], "clicks_28d": r["clicks_28d"]}
        for r in list_properties(enabled_only=True)
    ]
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute("SELECT min(date) AS first_date, max(date) AS last_date FROM gsc_daily")
        coverage = dict(cur.fetchone() or {})

    for key in ("first_date", "last_date"):
        value = coverage.get(key)
        coverage[key] = value.isoformat() if value is not None else None

    try:
        segments = [
            {"id": s["id"], "slug": s["slug"], "label": s["label"], "enabled": s["enabled"]}
            for s in list_segments()
            if s["enabled"]
        ]
    except Exception:  # noqa: BLE001 — pre-migration installs have no table yet
        segments = []

    return {
        "sites": sites,
        "coverage": coverage,
        "dimensions": [
            {"value": key, "label": meta["label"]} for key, meta in DIMENSIONS.items()
        ],
        "segments": segments,
        "data_as_of": _now_iso(),
    }


@router.get(f"{BASE}/explore")
def explore(
    _: str = Depends(_require_analyst),
    site_url: str = Query(...),
    dimension: str = Query("query"),
    days: int = Query(28, ge=1, le=480),
    search: str | None = Query(None),
    sort: str = Query("clicks"),
    sort_dir: str = Query("desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    segment: str = Query("all"),
    section: int | None = Query(None),
) -> dict[str, Any]:
    """Aggregate one breakdown over a rolling window.

    `section` narrows pages to one section of the website (gsc_sections.id),
    by the same first-match rule as the Sections tab.

    `segment` narrows queries to branded or non-branded, using the flag the
    sync and pattern edits maintain. Pages have no brand classification — a
    landing page serves both kinds of search — so it's rejected for them rather
    than silently ignored.

    Rows are summed across the window rather than returned per-day: "which
    queries earned clicks this month" is the question the Explorer answers.
    Clicks and impressions sum; CTR is recomputed from the sums (averaging
    per-day CTRs would weight a 1-impression day the same as a 10,000-
    impression one) and position is impression-weighted, which is how Search
    Console itself averages it.

    Every dynamic fragment below comes from a module-level allowlist, never
    from the caller's string.
    """
    meta = DIMENSIONS.get(dimension)
    if meta is None:
        raise HTTPException(
            status_code=400,
            detail=f"dimension must be one of {', '.join(sorted(DIMENSIONS))}",
        )

    # "seg:<id>" selects a saved query segment; its pattern is read inside the
    # data query itself so a concurrent pattern edit can't half-apply.
    segment_id: int | None = None
    if segment.startswith("seg:"):
        try:
            segment_id = int(segment[4:])
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="segment must be all, branded, non_branded or seg:<id>",
            )
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT enabled FROM gsc_segments WHERE id = %s", (segment_id,)
            )
            seg_row = cur.fetchone()
        if seg_row is None:
            raise HTTPException(status_code=404, detail="Unknown segment")
        if not seg_row[0]:
            raise HTTPException(status_code=400, detail="That segment is disabled.")
    elif segment not in SEGMENTS:
        raise HTTPException(
            status_code=400,
            detail=f"segment must be one of {', '.join(SEGMENTS)} or seg:<id>",
        )
    if (segment != "all" or segment_id is not None) and dimension != "query":
        raise HTTPException(
            status_code=400,
            detail="Segment filters apply to queries only.",
        )

    if section is not None and dimension != "page":
        raise HTTPException(status_code=400, detail="Section filters apply to pages only.")

    sort_column = SORT_COLUMNS.get(sort, "clicks")
    direction = "ASC" if sort_dir.lower() == "asc" else "DESC"
    table = meta["table"]
    text_column = meta["text_column"]
    hash_column = meta["hash_column"]

    # Strictly-greater, so `days=28` spans exactly 28 dates. With `>=` it
    # would span 29, and the dashboard's "vs prior 28d" comparison would be
    # measuring a 29-day window against a 28-day one.
    where = [f"{table}.site_url = %s", f"{table}.date > CURRENT_DATE - %s::int"]
    params: list[Any] = [site_url, days]

    if search:
        if search.startswith(REGEX_SEARCH_PREFIX):
            pattern = search[len(REGEX_SEARCH_PREFIX):].strip()
            if pattern:
                _validate_regex_or_400(pattern)
                where.append(f"{table}.{text_column} ~* %s")
                params.append(pattern)
        else:
            where.append(f"{table}.{text_column} ILIKE %s")
            params.append(f"%{search}%")

    if segment_id is not None:
        where.append(
            f"{table}.{text_column} ~* "
            "(SELECT pattern FROM gsc_segments WHERE id = %s)"
        )
        params.append(segment_id)
    elif segment != "all":
        where.append(f"{table}.is_branded = %s")
        params.append(segment == "branded")

    if section is not None:
        where.append(f"({first_match_sql(table)}) = %s")
        params.append(section)

    # A query's branded flag is the same on every day (same text, same
    # pattern), so BOOL_OR just carries it through the aggregation.
    branded_select = "BOOL_OR(is_branded)" if dimension == "query" else "NULL::boolean"

    where_sql = " AND ".join(where)

    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            f"""
            SELECT
                {text_column}                       AS label,
                SUM(clicks)::bigint                 AS clicks,
                SUM(impressions)::bigint            AS impressions,
                CASE WHEN SUM(impressions) > 0
                     THEN ROUND(SUM(clicks)::numeric / SUM(impressions), 6)
                     ELSE 0 END                     AS ctr,
                CASE WHEN SUM(impressions) > 0
                     THEN ROUND(
                         SUM(position * impressions)::numeric / SUM(impressions), 2)
                     ELSE 0 END                     AS position,
                COUNT(*)::int                       AS days_present,
                {branded_select}                    AS branded
            FROM {table}
            WHERE {where_sql}
            GROUP BY {hash_column}, {text_column}
            ORDER BY {sort_column} {direction} NULLS LAST
            LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        )
        rows = [dict(r) for r in cur.fetchall()]

        cur.execute(
            f"""
            SELECT
                COUNT(DISTINCT {hash_column})::bigint AS total,
                SUM(clicks)::bigint                   AS clicks,
                SUM(impressions)::bigint              AS impressions
            FROM {table}
            WHERE {where_sql}
            """,
            params,
        )
        summary = dict(cur.fetchone() or {})

    for row in rows:
        row["clicks"] = int(row["clicks"] or 0)
        row["impressions"] = int(row["impressions"] or 0)
        row["ctr"] = float(row["ctr"] or 0)
        row["position"] = float(row["position"] or 0)

    return {
        "rows": rows,
        "total": int(summary.get("total") or 0),
        "totals": {
            "clicks": int(summary.get("clicks") or 0),
            "impressions": int(summary.get("impressions") or 0),
        },
        "dimension": dimension,
        "segment": segment,
        "site_url": site_url,
        "days": days,
        "data_as_of": _now_iso(),
    }



@router.get(f"{BASE}/overview")
def overview(
    _: str = Depends(_require_analyst),
    site_url: str | None = Query(None),
    days: int = Query(28),
) -> dict[str, Any]:
    """Everything the Overview widget draws, for one property or all enabled.

    `days` is 28, 90 or 480 (16 months); anything else is read as 28. The
    queries live in google_search_console_overview so they can be tested
    against a database without a web server.
    """
    if days not in OVERVIEW_RANGES:
        days = 28
    payload = build_overview(site_url=site_url or None, days=days)
    payload["data_as_of"] = _now_iso()
    if not payload["setup"]["done"]:
        # The guide's last step says "running now" while the first sync runs.
        payload["setup"]["sync_running"] = _active_sync_run() is not None
    return payload


# The Opportunities page reads every stored search (the "never ranked well"
# list has to), which takes seconds once 16 months are stored, and the data
# only changes when a sync runs. Keep each answer for a few minutes, per
# worker process. The SDK has no cache; this is the whole of it.
_OPPORTUNITIES_TTL = 600
_opportunities_cache: dict[str, tuple[float, dict[str, Any]]] = {}


@router.get(f"{BASE}/opportunities")
def opportunities(
    _: str = Depends(_require_analyst),
    site_url: str | None = Query(None),
) -> dict[str, Any]:
    """Everything the Opportunities widget draws, for one property or all
    enabled. The queries live in google_search_console_opportunities."""
    key = site_url or ""
    kept = _opportunities_cache.get(key)
    if kept and time.monotonic() - kept[0] < _OPPORTUNITIES_TTL:
        return kept[1]
    payload = build_opportunities(site_url=site_url or None)
    payload["data_as_of"] = _now_iso()
    if len(_opportunities_cache) > 64:
        _opportunities_cache.clear()
    _opportunities_cache[key] = (time.monotonic(), payload)
    return payload


# ── The AI page ─────────────────────────────────────────────────────────────
# Same reasoning as Opportunities: several passes over a month of searches,
# and nothing changes between syncs or uploads. Kept a few minutes per worker.
_ai_cache: dict[str, tuple[float, dict[str, Any]]] = {}


@router.get(f"{BASE}/ai")
def ai_page(
    _: str = Depends(_require_analyst),
    site_url: str | None = Query(None),
) -> dict[str, Any]:
    """Everything the AI widget draws, for one property or all enabled. The
    queries live in google_search_console_ai."""
    key = site_url or ""
    kept = _ai_cache.get(key)
    if kept and time.monotonic() - kept[0] < _OPPORTUNITIES_TTL:
        return kept[1]
    payload = build_ai(site_url=site_url or None)
    payload["data_as_of"] = _now_iso()
    if len(_ai_cache) > 64:
        _ai_cache.clear()
    _ai_cache[key] = (time.monotonic(), payload)
    return payload


# ── Changes ─────────────────────────────────────────────────────────────────
# What the operator changed on a page, and the before-and-after for it. The
# verdicts are computed on read (google_search_console_changes); nothing is
# cached, so a change logged a second ago is in the next answer.


@router.get(f"{BASE}/changes")
def changes(
    _: str = Depends(_require_analyst),
    site_url: str | None = Query(None),
) -> dict[str, Any]:
    payload = build_changes(site_url=site_url or None)
    payload["data_as_of"] = _now_iso()
    return payload


@router.post(f"{BASE}/changes")
def log_change(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Log one change. A refusal is a 400 with a sentence for the operator."""
    try:
        saved = add_change(
            str(payload.get("site_url") or ""),
            str(payload.get("page") or ""),
            str(payload.get("changed_on") or ""),
            str(payload.get("kind") or ""),
            str(payload.get("note") or ""),
        )
    except ChangeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, **saved, "toast": "Change logged."}


@router.delete(f"{BASE}/changes/{{change_id}}")
def remove_change(
    change_id: int,
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    if not delete_change(change_id):
        raise HTTPException(status_code=404, detail="That change is no longer in the log.")
    return {"ok": True, "id": change_id, "toast": "Change removed."}


# ── Sections (v0.18.0) ───────────────────────────────────────────────────────
# A website's pages grouped by address; first match wins, so sections add up
# to the page total. Every write rebuilds that website's rollups before it
# answers. A refusal is a 400 with a sentence for the operator.


def _wanted_site(payload: dict[str, Any]) -> str:
    site_url = str(payload.get("site_url") or "").strip()
    if not site_url:
        raise HTTPException(status_code=400, detail="site_url is required")
    return site_url


def _optional_id(payload: dict[str, Any]) -> int | None:
    value = payload.get("id")
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise HTTPException(status_code=400, detail="id must be a number")
    return value


@router.get(f"{BASE}/sections")
def sections(
    _: str = Depends(_require_analyst),
    site_url: str = Query(...),
    days: int = Query(28),
    metric: str = Query("clicks"),
) -> dict[str, Any]:
    payload = build_sections(site_url, days=days, metric=metric)
    payload["data_as_of"] = _now_iso()
    return payload


@router.get(f"{BASE}/sections/pages")
def sections_pages(
    _: str = Depends(_require_analyst),
    site_url: str = Query(...),
    section_id: int = Query(...),
    days: int = Query(28),
    metric: str = Query("clicks"),
) -> dict[str, Any]:
    """Inside one section: the pages that gained most and lost most."""
    return section_pages(site_url, section_id, days=days, metric=metric)


@router.get(f"{BASE}/sections/options")
def sections_options(
    _: str = Depends(_require_analyst),
    site_url: str = Query(...),
) -> dict[str, Any]:
    """Enabled sections of one website, for the Explorer's filter."""
    return {"rows": section_options(site_url), "site_url": site_url}


@router.post(f"{BASE}/sections/preview")
def sections_preview(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """What a pattern matches now. Saves nothing."""
    try:
        return preview_section(_wanted_site(payload), str(payload.get("pattern") or ""),
                               exclude_id=_optional_id(payload))
    except SectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post(f"{BASE}/sections")
def sections_save(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Add (no id) or change (with id) one section."""
    enabled = payload.get("enabled", True)
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled must be true or false")
    try:
        saved = save_section(
            str(payload.get("site_url") or ""),
            _optional_id(payload),
            str(payload.get("label") or ""),
            str(payload.get("pattern") or ""),
            enabled,
        )
    except SectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, **saved, "toast": f"Saved the section '{saved['label']}'."}


@router.post(f"{BASE}/sections/reorder")
def sections_reorder(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Set the order from the full list of the website's section ids."""
    ids = payload.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise HTTPException(status_code=400, detail="ids must be a list of numbers")
    try:
        reorder_sections(_wanted_site(payload), ids)
    except SectionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"ok": True, "toast": "Order saved."}


@router.delete(f"{BASE}/sections/{{section_id}}")
def sections_delete(
    section_id: int,
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    try:
        if not delete_section(section_id):
            raise HTTPException(status_code=404, detail="Unknown section")
    except SectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "toast": "Section deleted."}


# ── Onboarding ──────────────────────────────────────────────────────────────
# What the owner tells the plugin about a website. The questions are declared
# in onboarding.yaml; the engine is google_search_console_onboarding.


@router.get(f"{BASE}/onboarding")
def onboarding(
    _: str = Depends(_require_analyst),
    site_url: str | None = Query(None),
) -> dict[str, Any]:
    payload = build_onboarding(site_url or None)
    payload["data_as_of"] = _now_iso()
    return payload


@router.post(f"{BASE}/onboarding")
def answer_onboarding(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Save one answer. A refusal is a 400 with a sentence for the owner."""
    site_url = payload.get("site_url")
    question_id = payload.get("question_id")
    if not isinstance(site_url, str) or site_url not in {r["site_url"] for r in list_properties()}:
        raise HTTPException(status_code=400, detail="Pick a website first.")
    if not isinstance(question_id, str):
        raise HTTPException(status_code=400, detail="That question is not part of onboarding.")
    try:
        saved = save_answer(site_url, question_id, payload.get("value"))
    except OnboardingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "site_url": site_url, **saved, "toast": "Saved." if saved["answered"] else "Cleared."}


@router.get(f"{BASE}/onboarding/brief")
def onboarding_brief(
    _: str = Depends(_require_analyst),
    site_url: str = Query(...),
) -> dict[str, Any]:
    """The answers as one short text: what an agent reads before the numbers."""
    payload = build_onboarding(site_url)
    if payload["site_url"] != site_url:
        raise HTTPException(status_code=404, detail="Unknown or switched-off website.")
    return {"site_url": site_url, "score": payload["score"]["score"], "brief": payload["brief"],
            "data_as_of": _now_iso()}


# ── Query segments ──────────────────────────────────────────────────────────
# Named regex classifications of stored queries — the AI-traffic lens. The
# AI & Surfaces dashboard reads the rollups declaratively; these routes are
# for managing the definitions (a Settings UI is planned; until then this is
# the editing surface, and the presets cover the common cases out of the box).


@router.get(f"{BASE}/segments")
def segments_list(
    _: str = Depends(_require_analyst),
    days: int = Query(28, ge=1, le=480),
) -> dict[str, Any]:
    ensure_default_segments()
    return {"rows": list_segments(days=days), "days": days, "data_as_of": _now_iso()}


@router.post(f"{BASE}/segments")
def segments_save(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Create (no id) or update (with id) one segment.

    The pattern is validated by Postgres before anything is saved, and the
    segment's full-history rollups are rebuilt before the response returns —
    so the dashboard numbers are already correct when the toast shows.
    """
    seg_id = payload.get("id")
    if seg_id is not None and not isinstance(seg_id, int):
        raise HTTPException(status_code=400, detail="id must be a number")
    enabled = payload.get("enabled", True)
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=400, detail="enabled must be true or false")

    try:
        result = upsert_segment(
            segment_id=seg_id,
            label=str(payload.get("label") or ""),
            pattern=str(payload.get("pattern") or ""),
            description=str(payload.get("description") or ""),
            enabled=enabled,
            slug=payload.get("slug"),
        )
    except SegmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "ok": True,
        **result,
        "toast": (
            f"Saved '{result['label']}' — {result['rollup_rows']:,} "
            "site-day rows match it."
        ),
    }


@router.delete(f"{BASE}/segments/{{segment_id}}")
def segments_delete(
    segment_id: int,
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    try:
        if not delete_segment(segment_id):
            raise HTTPException(status_code=404, detail="Unknown segment")
    except SegmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "toast": "Segment deleted."}


# ── Imports (v0.5.0) ──────────────────────────────────────────────────────────
# The reports Google keeps out of the API arrive here as the UI's own exports:
# zips of CSVs (Generative AI, Crawl stats, Coverage) or a bare CSV (Latest
# links). Files travel as base64 in JSON — no multipart dependency on the
# host — and are parsed entirely in memory by src/google_search_console_import.
# The report kind is detected from content; the filename only suggests the
# property, which the operator confirms before anything is written.

_MAX_IMPORT_BYTES = 30 * 1024 * 1024  # decoded


@router.get(f"{BASE}/imports")
def imports_overview(
    _: str = Depends(_require_analyst),
    guess: str | None = Query(None, max_length=300),
) -> dict[str, Any]:
    """Import log + enabled properties for the dropdown (+ optional filename guess)."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT site_url FROM gsc_sites WHERE enabled ORDER BY site_url")
        sites = [r[0] for r in cur.fetchall()]
    out: dict[str, Any] = {
        "imports": list_imports(),
        "sites": sites,
        "data_as_of": _now_iso(),
    }
    if guess:
        out["suggested_site"] = guess_site(guess, sites)
    return out


@router.post(f"{BASE}/import")
def import_file(
    _: str = Depends(_require_analyst),
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """Import one Search Console UI export (zip or CSV, base64 in JSON)."""
    import base64
    import binascii

    site_url = str(payload.get("site_url") or "").strip()
    filename = str(payload.get("filename") or "upload").strip()
    content_b64 = payload.get("content_b64")
    if not site_url:
        raise HTTPException(status_code=400, detail="site_url is required")
    if not isinstance(content_b64, str) or not content_b64:
        raise HTTPException(status_code=400, detail="content_b64 is required")
    if len(content_b64) > _MAX_IMPORT_BYTES * 4 // 3 + 4:
        raise HTTPException(status_code=413, detail="File is above the 30 MB import cap.")
    try:
        data = base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="content_b64 is not valid base64")
    if len(data) > _MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="File is above the 30 MB import cap.")

    try:
        result = run_import(site_url, filename, data)
    except ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    kind_labels = {
        "genai": "Generative AI features",
        "crawl": "Crawl stats",
        "coverage": "Page indexing",
        "links": "Latest links",
    }
    span = (
        f" ({result['date_min']} → {result['date_max']})"
        if result.get("date_min") else ""
    )
    return {
        "ok": True,
        "kind": result["kind"],
        "rows": result["rows"],
        "detail": result["detail"],
        "toast": (
            f"Imported {kind_labels[result['kind']]}: {result['detail']}{span}."
        ),
    }
