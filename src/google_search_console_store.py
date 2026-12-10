"""
src/google_search_console_store.py — configuration + property storage.

Shared by the sync script, the API routes, and the lifecycle hooks so all
three read configuration and upsert discovered properties exactly the same
way. Slug-prefixed filename per appendix-gotchas.md G-1.

Nothing in here talks to Google directly beyond accepting a GscClient — that
separation keeps the routes testable and keeps credential parsing in one place.
"""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

import sys
from pathlib import Path

# See the note in google_search_console_sync.py: src/ is on sys.path when the
# worker runs the sync as a script, but not when tooling imports this module as
# `src.<module>`. Routes and hooks add it themselves before importing; adding it
# here too makes the module self-sufficient.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_credential, get_pg_conn, DictCursor, log_event
from nousviz_sdk.settings import get_connection_field

from google_search_console_client import (
    PLATFORM_PREFIX,
    GscClient,
    GscCredentialError,
    parse_service_account,
)
from google_search_console_segments import ensure_default_segments

PLUGIN_SLUG = "google-search-console"

# Defaults mirror the `default:` values in plugin.yaml's connections block.
# They're repeated here because get_connection_field returns None until the
# operator saves the form even once — the manifest default is a UI pre-fill,
# not a stored value.
DEFAULT_BACKFILL_DAYS = 90
DEFAULT_LOOKBACK_DAYS = 3
DEFAULT_MAX_ROWS_PER_DAY = 5000
DEFAULT_DATA_STATE = "final"

# Search Console retains roughly 16 months.
MAX_BACKFILL_DAYS = 480

# The window Google serves, in calendar months. `oldest_available_day` turns it
# into a date; the history phase of the sync fetches back to that day.
HISTORY_MONTHS = 16

# Discovery auto-enables every property only when the key sees at most this
# many in total; see discover_properties for the reasoning.
MAX_AUTO_ENABLED = 3


def _coerce_int(value: Any, default: int, *, low: int, high: int) -> int:
    """Connection fields come back as whatever the operator typed.

    A `type: number` field still round-trips through JSON and can arrive as a
    string, a float, or an empty string. Clamp rather than raise: a nonsense
    backfill window should degrade to the default, not fail the nightly sync.
    """
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, parsed))


@dataclass
class GscConfig:
    """Everything the sync needs, resolved once per run."""

    service_account: dict[str, Any] = field(repr=False)
    impersonate_email: str | None = None
    backfill_days: int = DEFAULT_BACKFILL_DAYS
    lookback_days: int = DEFAULT_LOOKBACK_DAYS
    max_rows_per_day: int = DEFAULT_MAX_ROWS_PER_DAY
    data_state: str = DEFAULT_DATA_STATE
    full_history: bool = True

    def client(self) -> GscClient:
        return GscClient(self.service_account, subject=self.impersonate_email)


def load_config() -> GscConfig:
    """Read credential + settings through the SDK.

    Never reads os.environ: env-as-transport for plugin credentials was removed
    in core v0.9.2 (B134/B136) and reading it would silently yield None.

    Raises GscCredentialError when the key is absent or malformed — callers
    turn that into an operator-facing message rather than a stack trace.
    """
    raw_key = get_credential(PLUGIN_SLUG, "service_account_json")
    service_account = parse_service_account(raw_key)

    # Domain-wide delegation: when set, the service account acts as this
    # Workspace user and inherits their whole property list. Empty means the
    # v0.1.0 behaviour — only explicitly granted properties.
    impersonate = get_connection_field(PLUGIN_SLUG, "impersonate_email")
    impersonate = str(impersonate).strip() if impersonate else ""

    return GscConfig(
        service_account=service_account,
        impersonate_email=impersonate or None,
        backfill_days=_coerce_int(
            get_connection_field(PLUGIN_SLUG, "backfill_days"),
            DEFAULT_BACKFILL_DAYS,
            low=1,
            high=MAX_BACKFILL_DAYS,
        ),
        lookback_days=_coerce_int(
            get_connection_field(PLUGIN_SLUG, "lookback_days"),
            DEFAULT_LOOKBACK_DAYS,
            low=0,
            high=90,
        ),
        max_rows_per_day=_coerce_int(
            get_connection_field(PLUGIN_SLUG, "max_rows_per_day"),
            DEFAULT_MAX_ROWS_PER_DAY,
            low=100,
            high=25000,
        ),
        data_state=(
            "all"
            if str(get_connection_field(PLUGIN_SLUG, "data_state") or "").lower() == "all"
            else "final"
        ),
        full_history=full_history_enabled(),
    )


def full_history_enabled() -> bool:
    """The Full history setting. On unless the operator chose "no".

    Separate from load_config so the Properties route can read it without a
    credential (load_config raises when the key is missing).
    """
    raw = str(get_connection_field(PLUGIN_SLUG, "full_history") or "").strip().lower()
    return raw not in ("no", "off", "false", "0")


def oldest_available_day(today: dt.date | None = None) -> dt.date:
    """The oldest day Search Console still serves: 16 calendar months back.

    Google states the window in months, so this is calendar arithmetic, not a
    day count (16 months is 485 to 489 days depending on the months crossed).
    Asking for a day Google has already dropped returns no rows and costs
    nothing but the request, so being a day generous is harmless.
    """
    today = today or dt.date.today()
    index = today.year * 12 + (today.month - 1) - HISTORY_MONTHS
    year, month = divmod(index, 12)
    month += 1
    return dt.date(year, month, min(today.day, calendar.monthrange(year, month)[1]))


def _as_day(value: Any) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def history_status(
    state: dict[str, Any],
    first_stored: Any,
    *,
    full_history: bool = True,
    today: dt.date | None = None,
) -> dict[str, Any]:
    """How much of Google's window one property holds, for the Properties tab.

    `state` is the property's gsc_sync_state value; its `history` entry is
    written by the sync's history phase:

        floor   first day that was already stored when the phase began
        cursor  next older day to fetch (the phase walks forward to floor)
        from    the first day the phase asked Google for
        done    true once cursor reached floor

    status is one of:
        empty     nothing stored yet (first sync has not run, or no traffic)
        complete  everything Google still serves is stored
        fetching  the phase has started and days remain
        waiting   days remain and the phase has not started
        off       days remain and Full history is switched off
    """
    oldest = oldest_available_day(today)
    history = state.get("history") if isinstance(state.get("history"), dict) else {}
    first = _as_day(first_stored)
    floor = _as_day(history.get("floor")) or first
    cursor = _as_day(history.get("cursor"))

    out: dict[str, Any] = {
        "available_from": oldest.isoformat(),
        "asked_from": history.get("from"),
        "days_left": 0,
    }
    if first is None or floor is None:
        return {**out, "status": "empty"}
    if history.get("done") or floor <= oldest:
        return {**out, "status": "complete"}

    days_left = max(0, (floor - max(cursor or oldest, oldest)).days)
    out["days_left"] = days_left
    if days_left == 0:
        return {**out, "status": "complete"}
    if not full_history:
        return {**out, "status": "off"}
    return {**out, "status": "fetching" if cursor else "waiting"}


def first_stored_day(site_url: str) -> dt.date | None:
    """Oldest day in gsc_daily for one property, or None when it has no rows."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT MIN(date) FROM gsc_daily WHERE site_url = %s", (site_url,))
        row = cur.fetchone()
    return _as_day(row[0]) if row and row[0] else None


def text_hash(value: str) -> str:
    """Dedupe key for unbounded text columns (`query`, `page`).

    See storage/migrations/001_gsc_schema.sql for why uniqueness is keyed on a
    digest rather than the text itself. MD5 is a dedupe key, not a security
    control.
    """
    return hashlib.md5(value.encode("utf-8")).hexdigest()


def site_type_for(site_url: str) -> str:
    if site_url.startswith(PLATFORM_PREFIX):
        return "platform"
    return "domain" if site_url.startswith("sc-domain:") else "url_prefix"


PLATFORMS = ("youtube", "instagram", "tiktok", "x")


def platform_for(entry: dict[str, Any]) -> tuple[str | None, str | None]:
    """(platform, handle) of a sites.list entry; (None, None) for a website.

    Google sends `platformProperty: {platform, handle}` on a social profile.
    The platform is stored lowercase whichever case Google used (its reference
    says "tiktok", its discovery document TIKTOK). When the object is missing
    on an address that is plainly a profile, the platform is read from the
    address itself (`sc-creator-profile:tiktok.com/user/name`); an address
    that names no known platform is stored with platform NULL and still
    treated as a profile.
    """
    site_url = str(entry.get("siteUrl") or "")
    if not site_url.startswith(PLATFORM_PREFIX):
        return None, None
    info = entry.get("platformProperty")
    info = info if isinstance(info, dict) else {}
    platform = str(info.get("platform") or "").strip().lower() or None
    handle = str(info.get("handle") or "").strip()[:200] or None
    if platform not in PLATFORMS:
        host = site_url[len(PLATFORM_PREFIX):].split("/", 1)[0].lower()
        platform = next(
            (p for p in PLATFORMS if host in (f"{p}.com", f"www.{p}.com")), None
        )
    return platform, handle


# ── Branded classification ──────────────────────────────────────────────────
#
# One regex engine decides what "branded" means: Postgres (`query ~* pattern`),
# used by every path. Python never evaluates a brand pattern — its `re` dialect
# differs from Postgres' in small ways, and two engines would eventually
# disagree about the same query. Verified 2026-09-10: classifying stored query
# rows this way reproduces Google's own INCLUDING_REGEX filter to the click.

MAX_BRAND_PATTERN_LENGTH = 500

# Second-level labels that sit under a two-letter country code, so the brand
# is one label further left: example.co.uk -> "example", not "co".
_MULTIPART_SECOND_LEVEL = frozenset({"co", "com", "net", "org", "gov", "ac", "edu"})

# The classification expression, shared by every UPDATE below. Reads the
# pattern from gsc_sites *inside* the statement rather than taking it as a
# parameter, so a sync and a concurrent pattern edit can never write flags
# computed from a stale pattern.
_BRANDED_EXPR = (
    "CASE WHEN COALESCE(s.brand_pattern, '') = '' THEN false "
    "ELSE q.query ~* s.brand_pattern END"
)

# Postgres SQLSTATE for "invalid regular expression".
_PG_INVALID_REGEX = "2201B"


class BrandPatternError(ValueError):
    """An operator-supplied brand pattern Postgres won't accept."""


def default_brand_pattern(site_url: str) -> str:
    """Starting pattern for a property: the name part of its domain.

    `sc-domain:acmeboots.com` -> `acmeboots`; `https://www.example.co.uk/`
    -> `example`. Hyphens become an optional hyphen-or-space, so
    `acme-boot-shop` also matches the query "acme boot shop".

    Deliberately does **not** split joined words. `bootrepair` could be split
    into "boot repair", but that's a generic search phrase, and marking it
    branded would quietly move real SEO traffic into the brand bucket. Only the
    operator knows their brand variants; the default is a starting point.
    """
    if site_url.startswith(PLATFORM_PREFIX):
        # A social profile's address names the platform, not the brand
        # ("tiktok.com/user/..."): a pattern taken from it would mark every
        # search for the platform as a brand search. Left for the owner.
        return ""
    host = re.sub(r"^(sc-domain:|[a-z][a-z0-9+.-]*://)", "", site_url.strip().lower())
    host = host.split("/", 1)[0].split(":", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    labels = [label for label in host.split(".") if label]
    if not labels:
        return ""
    if len(labels) >= 3 and labels[-2] in _MULTIPART_SECOND_LEVEL and len(labels[-1]) == 2:
        name = labels[-3]
    elif len(labels) >= 2:
        name = labels[-2]
    else:
        name = labels[0]
    parts = [part for part in re.sub(r"[^a-z0-9-]", "", name).split("-") if part]
    return "[- ]?".join(parts)


def validate_brand_pattern(pattern: str | None) -> str:
    """Normalise a pattern and prove Postgres accepts it. Returns the pattern.

    Validated by Postgres itself — the engine that will run it — rather than by
    Python's `re`. Only an invalid-regex error is translated into a
    BrandPatternError; anything else (a lost connection) propagates, so a
    database outage is never reported to the operator as "your pattern is bad".
    """
    value = (pattern or "").strip()
    if len(value) > MAX_BRAND_PATTERN_LENGTH:
        raise BrandPatternError(
            f"Brand pattern is {len(value)} characters; the limit is "
            f"{MAX_BRAND_PATTERN_LENGTH}."
        )
    if not value:
        return ""
    try:
        with get_pg_conn() as conn:
            conn.cursor().execute("SELECT 'x' ~* %s", (value,))
    except Exception as exc:
        if getattr(exc, "pgcode", None) == _PG_INVALID_REGEX:
            detail = (getattr(exc, "pgerror", None) or str(exc)).strip().splitlines()[0]
            raise BrandPatternError(f"Not a valid pattern — {detail}") from None
        raise
    return value


def reclassify_branded(site_url: str, since: Any = None, until: Any = None) -> int:
    """Recompute is_branded for one site's stored queries. Returns rows changed.

    Only touches rows whose flag actually flips, so re-running is cheap and a
    pattern edit doesn't rewrite a whole table's worth of unchanged rows. Pass
    `since` to limit the work to days a sync just wrote, and `until` as well
    when those days are old ones (the history phase), so the days after them
    are not rescanned.

    When classifying full history (no `since` or `until`), also records the pattern as
    applied, which is what tells `ensure_brand_classification` this site is
    up to date.
    """
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"""
            UPDATE gsc_query_daily q
            SET is_branded = {_BRANDED_EXPR}
            FROM gsc_sites s
            WHERE s.site_url = q.site_url
              AND q.site_url = %s
              AND (%s::date IS NULL OR q.date >= %s::date)
              AND (%s::date IS NULL OR q.date <= %s::date)
              AND q.is_branded IS DISTINCT FROM ({_BRANDED_EXPR})
            """,
            (site_url, since, since, until, until),
        )
        changed = cur.rowcount
        if since is None and until is None:
            cur.execute(
                """
                UPDATE gsc_sites
                SET brand_applied_pattern = COALESCE(brand_pattern, '')
                WHERE site_url = %s
                """,
                (site_url,),
            )
        conn.commit()
    return changed


def ensure_brand_classification() -> dict[str, Any]:
    """Converge every property's branded flags with its pattern.

    Called after property discovery, which happens on Test connection, Refresh
    properties, credential save and the start of every sync. That one entry
    point covers all three ways a site can be out of date: a plugin upgrade
    (patterns never set), a newly discovered property, and a pattern edited
    while something else was running.

    Each site is its own transaction, so one site with a broken pattern (only
    possible by editing the database directly — the API validates) is logged
    and skipped rather than blocking the rest.
    """
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT site_url FROM gsc_sites WHERE brand_pattern IS NULL")
        for (site_url,) in cur.fetchall():
            cur.execute(
                "UPDATE gsc_sites SET brand_pattern = %s "
                "WHERE site_url = %s AND brand_pattern IS NULL",
                (default_brand_pattern(site_url), site_url),
            )
        cur.execute(
            "SELECT site_url FROM gsc_sites "
            "WHERE brand_applied_pattern IS DISTINCT FROM COALESCE(brand_pattern, '')"
        )
        stale = [row[0] for row in cur.fetchall()]
        conn.commit()

    rows_changed = 0
    failed: list[str] = []
    for site_url in stale:
        try:
            rows_changed += reclassify_branded(site_url)
        except Exception as exc:
            failed.append(site_url)
            log_event(
                "error",
                f"Could not classify branded queries for {site_url}",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )
    return {"sites_reclassified": len(stale) - len(failed), "rows_changed": rows_changed,
            "failed": failed}


def set_brand_pattern(site_url: str, pattern: str | None) -> dict[str, Any] | None:
    """Validate, save and apply one property's pattern. None if unknown site.

    Returns what the new pattern does to the last 28 days, so the operator sees
    the effect of an edit immediately instead of having to go and look.
    """
    value = validate_brand_pattern(pattern)
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE gsc_sites SET brand_pattern = %s WHERE site_url = %s RETURNING id",
            (value, site_url),
        )
        found = cur.fetchone() is not None
        conn.commit()
    if not found:
        return None

    changed = reclassify_branded(site_url)
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            """
            SELECT
                COALESCE(SUM(clicks) FILTER (WHERE is_branded), 0)     AS branded_clicks,
                COALESCE(SUM(clicks) FILTER (WHERE NOT is_branded), 0) AS non_branded_clicks,
                COUNT(DISTINCT query_hash) FILTER (WHERE is_branded)   AS branded_queries
            FROM gsc_query_daily
            WHERE site_url = %s AND date > CURRENT_DATE - 28
            """,
            (site_url,),
        )
        summary = dict(cur.fetchone() or {})
    return {
        "site_url": site_url,
        "brand_pattern": value,
        "rows_changed": changed,
        "branded_clicks_28d": int(summary.get("branded_clicks") or 0),
        "non_branded_clicks_28d": int(summary.get("non_branded_clicks") or 0),
        "branded_queries_28d": int(summary.get("branded_queries") or 0),
    }


# ── Property discovery ──────────────────────────────────────────────────────


def discover_properties(client: GscClient) -> dict[str, Any]:
    """Ask Google which properties this key can read; upsert into gsc_sites.

    `enabled` is deliberately absent from the UPDATE clause: it belongs to the
    operator, and re-running discovery must never silently re-enable a property
    they switched off.

    New properties arrive enabled only when the key can see at most
    MAX_AUTO_ENABLED properties in total. A first sync costs roughly ten
    minutes per property (90 days x 7 report types against Google's rate
    limit), so a key that sees a large portfolio must not silently queue
    hours of backfill — beyond the threshold, new properties arrive disabled
    and the operator switches on the ones they want.

    A social profile (v0.17.0) always arrives disabled, whatever the count:
    its figures are not a website's, and an enabled property is added into
    every "all websites" total.
    """
    entries = client.list_sites()

    if not entries:
        return {"total": 0, "new": 0, "sites": []}

    # Counted over websites: a profile never switches itself on, so it must
    # not push three websites over the limit either.
    websites = [e for e in entries if site_type_for(e["siteUrl"]) != "platform"]
    enable_new = len(websites) <= MAX_AUTO_ENABLED
    new_count = 0
    with get_pg_conn() as conn:
        cur = conn.cursor()
        for entry in entries:
            site_url = entry["siteUrl"]
            site_type = site_type_for(site_url)
            platform, handle = platform_for(entry)
            cur.execute(
                """
                INSERT INTO gsc_sites (
                    site_url, site_type, permission_level, last_discovered_at,
                    enabled, platform, handle
                )
                VALUES (%s, %s, %s, now(), %s, %s, %s)
                ON CONFLICT (site_url) DO UPDATE SET
                    site_type          = EXCLUDED.site_type,
                    permission_level   = EXCLUDED.permission_level,
                    platform           = EXCLUDED.platform,
                    handle             = EXCLUDED.handle,
                    last_discovered_at = now()
                RETURNING (xmax = 0) AS inserted
                """,
                (
                    site_url,
                    site_type,
                    entry.get("permissionLevel"),
                    enable_new and site_type != "platform",
                    platform,
                    handle,
                ),
            )
            row = cur.fetchone()
            if row and row[0]:
                new_count += 1
        conn.commit()

    # New properties need a default brand pattern and their history
    # classified; an upgraded install needs every property done once. Segment
    # presets piggyback on the same entry point (first discovery after the
    # v0.4.0 upgrade seeds them and builds their rollups).
    ensure_brand_classification()
    ensure_default_segments()

    return {
        "total": len(entries),
        "new": new_count,
        "sites": [e["siteUrl"] for e in entries],
    }


def list_properties(enabled_only: bool = False) -> list[dict[str, Any]]:
    """Properties with their coverage stats, for the Properties tab.

    The row counts and date ranges come from gsc_daily (one row per property
    per day) rather than the breakdown tables — cheap, and it's the table that
    defines whether a property has been synced at all.
    """
    where = "WHERE s.enabled" if enabled_only else ""
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            f"""
            SELECT
                s.site_url,
                s.site_type,
                s.platform,
                s.handle,
                s.permission_level,
                s.enabled,
                s.last_synced_at,
                s.last_sync_status,
                s.last_sync_error,
                s.rows_last_sync,
                COALESCE(s.brand_pattern, '') AS brand_pattern,
                d.days_covered,
                d.first_date,
                d.last_date,
                COALESCE(d.clicks_28d, 0)      AS clicks_28d,
                COALESCE(d.impressions_28d, 0) AS impressions_28d
            FROM gsc_sites s
            LEFT JOIN (
                SELECT
                    site_url,
                    COUNT(*)     AS days_covered,
                    MIN(date)    AS first_date,
                    MAX(date)    AS last_date,
                    SUM(clicks)      FILTER (WHERE date > CURRENT_DATE - 28) AS clicks_28d,
                    SUM(impressions) FILTER (WHERE date > CURRENT_DATE - 28) AS impressions_28d
                FROM gsc_daily
                GROUP BY site_url
            ) d ON d.site_url = s.site_url
            {where}
            ORDER BY s.enabled DESC, COALESCE(d.clicks_28d, 0) DESC, s.site_url
            """
        )
        rows = [dict(r) for r in cur.fetchall()]

    states = site_states()
    full = full_history_enabled()
    for row in rows:
        row["history"] = history_status(
            states.get(row["site_url"], {}), row.get("first_date"), full_history=full
        )
        for key in ("last_synced_at", "first_date", "last_date"):
            value = row.get(key)
            if value is not None and hasattr(value, "isoformat"):
                row[key] = value.isoformat()
        for key in ("days_covered", "clicks_28d", "impressions_28d", "rows_last_sync"):
            row[key] = int(row.get(key) or 0)
    return rows


def enabled_site_urls() -> list[str]:
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT site_url FROM gsc_sites WHERE enabled ORDER BY site_url"
        )
        return [r[0] for r in cur.fetchall()]


def set_property_enabled(site_url: str, enabled: bool) -> bool:
    """Toggle one property. Returns False if the property isn't known."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE gsc_sites SET enabled = %s WHERE site_url = %s RETURNING id",
            (enabled, site_url),
        )
        updated = cur.fetchone() is not None
        conn.commit()
    return updated


def record_site_sync(
    site_url: str,
    *,
    status: str,
    rows: int,
    error: str | None = None,
) -> None:
    """Per-property outcome, shown on the Properties tab.

    Truncates the error: this column is rendered in a table cell, and a full
    traceback there is unreadable. The full detail goes to app_logs via
    log_event.
    """
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE gsc_sites
            SET last_synced_at   = now(),
                last_sync_status = %s,
                last_sync_error  = %s,
                rows_last_sync   = %s
            WHERE site_url = %s
            """,
            (status, error[:500] if error else None, rows, site_url),
        )
        conn.commit()


# ── Watermarks ──────────────────────────────────────────────────────────────


def _state_key(site_url: str) -> str:
    return f"site:{site_url}"


def get_site_state(site_url: str) -> dict[str, Any]:
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT value FROM gsc_sync_state WHERE key = %s", (_state_key(site_url),)
        )
        row = cur.fetchone()
    if not row or not row[0]:
        return {}
    value = row[0]
    # psycopg2 decodes jsonb to dict already; tolerate a text column just in case.
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


def site_states() -> dict[str, dict[str, Any]]:
    """Every property's sync state in one query, keyed by site_url."""
    prefix = _state_key("")
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT key, value FROM gsc_sync_state WHERE left(key, %s) = %s",
            (len(prefix), prefix),
        )
        fetched = cur.fetchall()
    out: dict[str, dict[str, Any]] = {}
    for key, value in fetched:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                continue
        if isinstance(value, dict):
            out[str(key)[len(prefix):]] = value
    return out


def set_site_state(site_url: str, state: dict[str, Any]) -> None:
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO gsc_sync_state (key, value, updated_at)
            VALUES (%s, %s::jsonb, now())
            ON CONFLICT (key) DO UPDATE SET
                value = EXCLUDED.value,
                updated_at = EXCLUDED.updated_at
            """,
            (_state_key(site_url), json.dumps(state)),
        )
        conn.commit()


__all__ = [
    "PLUGIN_SLUG",
    "BrandPatternError",
    "default_brand_pattern",
    "ensure_brand_classification",
    "reclassify_branded",
    "set_brand_pattern",
    "validate_brand_pattern",
    "GscConfig",
    "GscCredentialError",
    "discover_properties",
    "enabled_site_urls",
    "get_site_state",
    "list_properties",
    "load_config",
    "record_site_sync",
    "set_property_enabled",
    "set_site_state",
    "site_type_for",
    "platform_for",
    "PLATFORMS",
    "text_hash",
]
