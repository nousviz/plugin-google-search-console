"""
src/google_search_console_overview.py — everything the Overview tab shows.

One function per block of the page, each a single read-only query, and
`build_overview` to assemble them. The route in api/routes.py does nothing
but call it; the queries live here so tests/test_overview.py can run them
against a real Postgres without a web server.

Scope: one property when `site_url` is given, otherwise every ENABLED
property, the same rule the declarative tables below the widget use.

Dates: every period ends at the newest day stored for the scope, not at
"today", so a period is never short by the two days Google is still
finalising.

Reference: PLAN.md "v0.7.0".
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_pg_conn, DictCursor

from google_search_console_client import LATEST_DATA_LAG_DAYS
from google_search_console_context import context_block
from google_search_console_onboarding import events_as_notes, overview_block, read_answers
from google_search_console_setup import setup_block
from google_search_console_store import (
    full_history_enabled,
    history_status,
    oldest_available_day,
    site_states,
)

# The three ranges the page offers. 480 stands for "16 months": the window
# then runs from the oldest day Google still serves to the newest day stored.
RANGES = (28, 90, 480)
YEAR = 364  # 52 weeks, so a day is compared with the same weekday last year
BRAND_DAYS = 91

# A comparison period counts only when at least this share of its days is
# stored. Below it the page says "not enough history" instead of showing a
# change computed from a partial period.
ENOUGH = 0.9

# Tables the history strip reports on. Fixed here: the names go into SQL.
DATASETS: tuple[tuple[str, str], ...] = (
    ("gsc_daily", "Daily totals"),
    ("gsc_query_daily", "Searches"),
    ("gsc_page_daily", "Pages"),
    ("gsc_dim_daily", "Device and country"),
)

# Reports Google does not offer through its API. They reach the plugin only
# when the operator downloads them from Search Console and drops them on the
# Imports tab. The first, Generative AI, has been in the API since 2026-12-09
# (v0.17.0): uploads_block leaves it out once the sync has fetched any day of
# it for the selection, so nobody is asked for a file they no longer need. `stale_after` follows the cadence the README recommends:
# monthly for the first three, quarterly for links.
UPLOADS: tuple[dict[str, Any], ...] = (
    {
        "kind": "genai", "label": "Generative AI", "table": "gsc_genai_daily", "column": "date",
        "feeds": "Google's own AI Overviews and AI Mode figures on the AI & Surfaces tab",
        "where": "Generative AI performance report, Export",
        "stale_after": 35,
    },
    {
        "kind": "crawl", "label": "Crawl stats", "table": "gsc_crawl_daily", "column": "date",
        "feeds": "How often Google visits the site and how fast it answers",
        "where": "Settings, Crawl stats, Open report, Export",
        "stale_after": 35,
    },
    {
        "kind": "coverage", "label": "Page indexing", "table": "gsc_coverage_daily", "column": "date",
        "feeds": "Pages in and out of Google's index",
        "where": "Indexing, Pages, Export",
        "stale_after": 35,
    },
    {
        "kind": "links", "label": "Latest links", "table": "gsc_links_latest", "column": "last_crawled",
        "feeds": "New sites linking to you",
        "where": "Links, Export external links, Latest links",
        "stale_after": 100,
    },
)

# Changes in how Google counts. Each one makes a comparison across it (or a
# year-on-year comparison whose earlier period falls inside it) misleading for
# the metrics listed. `confirmed` separates what Google documents from what
# the trade press reports; the page shows the source either way.
KNOWN_CHANGES: tuple[dict[str, Any], ...] = (
    {
        "id": "impressions-logging-2025",
        "start": dt.date(2025, 5, 13), "end": dt.date(2026, 4, 27),
        "affects": ("impressions", "ctr", "position"),
        "title": "Google under-reported impressions",
        "text": (
            "A logging error kept Search Console from reporting impressions accurately "
            "from 13 May 2025 to 27 Apr 2026. CTR and average position for those days "
            "are affected too. Clicks are not."
        ),
        "source": "Google, Search Console data anomalies",
        "url": "https://support.google.com/webmasters/answer/6211453",
        "confirmed": True,
    },
    {
        "id": "deep-results-2025",
        "start": dt.date(2025, 9, 11), "end": None,
        "affects": ("impressions", "position"),
        "title": "Impressions fell and position improved for most sites",
        "text": (
            "From about this date Google stopped serving 100 results on one page, so "
            "results deep in the list stopped being counted as seen. Impressions fell "
            "and average position improved without any change in real traffic. Clicks "
            "were not affected."
        ),
        "source": "Reported by the SEO trade press; not listed by Google",
        "url": "https://searchengineland.com/why-google-search-console-impressions-dropped-interpret-data-463677",
        "confirmed": False,
    },
    {
        "id": "faq-rich-results-2026",
        "start": dt.date(2026, 5, 7), "end": None,
        "affects": ("impressions",),
        "title": "FAQ rich results stopped appearing",
        "text": (
            "Google no longer shows FAQ rich results in Search from 7 May 2026, so "
            "impressions counted for the FAQ appearance drop from this date."
        ),
        "source": "Google, Search Console data anomalies",
        "url": "https://support.google.com/webmasters/answer/6211453",
        "confirmed": True,
        # Touches one kind of result only: worth a note, not a warning on
        # every year-on-year impressions figure for a year.
        "minor": True,
    },
)


# ── Small helpers ───────────────────────────────────────────────────────────


def _scope(alias: str, site_url: str | None) -> str:
    """SQL limiting `alias` to one property or to every enabled one."""
    if site_url:
        return f"{alias}.site_url = %(site)s"
    return f"{alias}.site_url IN (SELECT site_url FROM gsc_sites WHERE enabled)"


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _metrics(clicks: Any, impressions: Any, weighted_position: Any) -> dict[str, Any]:
    """Clicks and impressions as stored; CTR and position recomputed from sums."""
    c, i = int(clicks or 0), int(impressions or 0)
    return {
        "clicks": c,
        "impressions": i,
        "ctr": round(c / i, 6) if i else None,
        "position": round(float(weighted_position) / i, 2) if i and weighted_position is not None else None,
    }


def _overlaps(change: dict[str, Any], start: dt.date, end: dt.date) -> bool:
    """A dated change touches [start, end]. A change with no end is one day."""
    last = change["end"] or change["start"]
    return change["start"] <= end and last >= start


def reason_for(cur: dict[str, Any], prev: dict[str, Any]) -> str:
    """The likely cause of a page's change in clicks, in the order Google's
    own traffic-drop guide checks them: ranking first, then demand, then how
    often the result is clicked."""
    if not prev["clicks"] and not prev["impressions"]:
        return "New in search results"
    if not cur["clicks"] and not cur["impressions"]:
        return "No longer shown"
    if cur["position"] is not None and prev["position"] is not None:
        moved = cur["position"] - prev["position"]
        if moved <= -1:
            return f"Position up from {prev['position']:.1f}"
        if moved >= 1:
            return f"Position down from {prev['position']:.1f}"
    if prev["impressions"]:
        demand = (cur["impressions"] - prev["impressions"]) / prev["impressions"]
        if demand >= 0.15:
            return "More searches"
        if demand <= -0.15:
            return "Fewer searches"
    if cur["ctr"] is not None and prev["ctr"]:
        rate = (cur["ctr"] - prev["ctr"]) / prev["ctr"]
        if rate >= 0.15:
            return "Seen as often, clicked more"
        if rate <= -0.15:
            return "Seen as often, clicked less"
    return "No single cause"


# ── Blocks ──────────────────────────────────────────────────────────────────


def history_block(cur: Any, site_url: str | None, today: dt.date) -> dict[str, Any]:
    """How much of Google's window is stored, per dataset."""
    oldest = oldest_available_day(today)
    newest = today - dt.timedelta(days=LATEST_DATA_LAG_DAYS)
    window = (newest - oldest).days + 1
    params = {"site": site_url}

    cur.execute(
        f"SELECT s.site_url, s.enabled FROM gsc_sites s WHERE {_scope('s', site_url)}", params
    )
    sites = [r["site_url"] for r in cur.fetchall()]

    datasets = []
    for table, label in DATASETS:
        cur.execute(
            f"""
            SELECT MIN(x.date) AS first, MAX(x.date) AS last, COUNT(*) AS days
            FROM (SELECT DISTINCT t.site_url, t.date FROM {table} t WHERE {_scope('t', site_url)}) x
            """,
            params,
        )
        row = cur.fetchone() or {}
        first, last, days = row.get("first"), row.get("last"), int(row.get("days") or 0)
        left = width = 0.0
        if first is not None and last is not None and last >= oldest:
            start = max(first, oldest)
            left = (start - oldest).days / window * 100
            width = ((min(last, newest) - start).days + 1) / window * 100
        datasets.append({
            "id": table, "label": label, "first": _iso(first), "last": _iso(last),
            "days": days, "expected": window * len(sites),
            "left_pct": round(max(0.0, left), 2), "width_pct": round(max(0.0, min(100.0, width)), 2),
        })

    cur.execute(
        f"SELECT d.site_url, MIN(d.date) AS first, MAX(d.date) AS last FROM gsc_daily d "
        f"WHERE {_scope('d', site_url)} GROUP BY d.site_url",
        params,
    )
    spans = {r["site_url"]: r for r in cur.fetchall()}
    firsts = {s: r["first"] for s, r in spans.items()}
    # The recent end, judged by the website furthest behind: "everything is
    # stored" must not be said while its newest day is still at Google.
    lasts = [r["last"] for r in spans.values() if r["last"] is not None]
    newest_stored = min(lasts) if lasts else None
    states = site_states()
    full = full_history_enabled()
    per_site = [
        history_status(states.get(s, {}), firsts.get(s), full_history=full, today=today) for s in sites
    ]
    return {
        "available_from": oldest.isoformat(),
        "newest_expected": newest.isoformat(),
        "window_days": window,
        "properties": len(sites),
        "properties_complete": sum(1 for h in per_site if h["status"] == "complete"),
        "properties_empty": sum(1 for h in per_site if h["status"] == "empty"),
        "older_days_left": sum(int(h["days_left"]) for h in per_site),
        "newest_stored": _iso(newest_stored),
        "days_behind": max(0, (newest - newest_stored).days) if newest_stored is not None else None,
        "full_history": full,
        "datasets": datasets,
    }


def uploads_block(cur: Any, site_url: str | None, today: dt.date) -> list[dict[str, Any]]:
    """The reports that only arrive by upload, and how fresh each is.

    Four on an install whose AI figures have never come through the sync,
    three once they have (see UPLOADS).
    """
    params = {"site": site_url}
    cur.execute(
        f"SELECT EXISTS (SELECT 1 FROM gsc_genai_daily g WHERE {_scope('g', site_url)} AND g.source = 'api') AS fed",
        params,
    )
    ai_from_sync = bool((cur.fetchone() or {}).get("fed"))
    cur.execute(
        f"""
        SELECT i.kind, MAX(i.imported_at) AS last_imported, COUNT(*) AS files
        FROM gsc_imports i WHERE {_scope('i', site_url)} GROUP BY i.kind
        """,
        params,
    )
    log = {r["kind"]: r for r in cur.fetchall()}

    out = []
    for spec in UPLOADS:
        if spec["kind"] == "genai" and ai_from_sync:
            continue
        cur.execute(
            f"SELECT MAX(t.{spec['column']}) AS through, COUNT(*) AS n FROM {spec['table']} t "
            f"WHERE {_scope('t', site_url)}",
            params,
        )
        row = cur.fetchone() or {}
        through, rows = row.get("through"), int(row.get("n") or 0)
        entry = log.get(spec["kind"]) or {}
        imported = entry.get("last_imported")
        # Links are a snapshot, not a daily series: their age is the age of
        # the upload. The others are judged by the last day they cover.
        if spec["kind"] == "links":
            age = (today - imported.date()).days if imported is not None else None
        else:
            age = (today - through).days if through is not None else None
        if not rows or age is None:
            status = "never"
        elif age > spec["stale_after"]:
            status = "behind"
        else:
            status = "current"
        out.append({
            "kind": spec["kind"], "label": spec["label"], "feeds": spec["feeds"], "where": spec["where"],
            "through": _iso(through), "last_imported": _iso(imported), "files": int(entry.get("files") or 0),
            "days_old": age, "status": status,
        })
    return out


def _window_totals(cur: Any, site_url: str | None, start: dt.date, end: dt.date) -> dict[str, Any]:
    cur.execute(
        f"""
        SELECT SUM(d.clicks) AS clicks, SUM(d.impressions) AS impressions,
               SUM(d.position * d.impressions) AS pw, COUNT(DISTINCT d.date) AS days
        FROM gsc_daily d
        WHERE {_scope('d', site_url)} AND d.date BETWEEN %(a)s AND %(b)s
        """,
        {"site": site_url, "a": start, "b": end},
    )
    row = cur.fetchone() or {}
    return {**_metrics(row.get("clicks"), row.get("impressions"), row.get("pw")), "days": int(row.get("days") or 0)}


def _series(cur: Any, site_url: str | None, start: dt.date, end: dt.date, weekly: bool) -> list[dict[str, Any]]:
    bucket = "date_trunc('week', d.date)::date" if weekly else "d.date"
    cur.execute(
        f"""
        SELECT {bucket} AS day, SUM(d.clicks) AS clicks, SUM(d.impressions) AS impressions,
               SUM(d.position * d.impressions) AS pw, COUNT(DISTINCT d.date) AS days
        FROM gsc_daily d
        WHERE {_scope('d', site_url)} AND d.date BETWEEN %(a)s AND %(b)s
        GROUP BY 1 ORDER BY 1
        """,
        {"site": site_url, "a": start, "b": end},
    )
    rows = [dict(r) for r in cur.fetchall()]
    if weekly and len(rows) > 2:
        # A week cut short by the edge of the window would draw as a false dip.
        if rows[0]["days"] < 7:
            rows = rows[1:]
        if rows[-1]["days"] < 7:
            rows = rows[:-1]
    return [{"date": r["day"], **_metrics(r["clicks"], r["impressions"], r["pw"])} for r in rows]


def _regime(change: dict[str, Any], start: dt.date, end: dt.date) -> str:
    """Which way of counting a period falls under, for one change.

    A change with an end date is a spell of wrong counting: a period is
    inside it or outside. A change with no end is a switch: a period is
    before it, after it, or runs across it.
    """
    if change["end"] is not None:
        return "inside" if _overlaps(change, start, end) else "outside"
    if start >= change["start"]:
        return "after"
    return "before" if end < change["start"] else "across"


def notes_for(start: dt.date, end: dt.date, last_year: tuple[dt.date, dt.date] | None) -> dict[str, Any]:
    """Known measurement changes that matter for the period shown.

    A change is listed when it falls inside the period, or when this period
    and last year's were counted differently because of it. In the second
    case the metrics it affects are returned in `caution`, so the page can
    warn beside the year-on-year figures. A `minor` change is listed but
    never raises a caution.

    `mark` is the day to draw a marker on, when the change starts or ends
    inside the period.
    """
    notes = []
    caution: set[str] = set()
    for change in KNOWN_CHANGES:
        in_period = _overlaps(change, start, end)
        differs = bool(last_year) and _regime(change, start, end) != _regime(change, *last_year)
        if differs and not change.get("minor"):
            caution.update(change["affects"])
        if not in_period and not (differs and not change.get("minor")):
            continue
        mark = None
        if change["end"] is not None and start <= change["end"] <= end:
            mark = change["end"]
        elif start <= change["start"] <= end:
            mark = change["start"]
        notes.append({
            "id": change["id"], "title": change["title"], "text": change["text"],
            "source": change["source"], "url": change["url"], "confirmed": change["confirmed"],
            "start": change["start"].isoformat(), "end": _iso(change["end"]),
            "affects": list(change["affects"]), "mark": _iso(mark),
            "applies_to": "this period" if in_period else "last year's figures",
        })
    # Markers are numbered left to right on the chart, so list them in date
    # order; notes with no marker follow.
    notes.sort(key=lambda n: (n["mark"] is None, n["mark"] or n["start"]))
    return {"notes": notes, "caution": sorted(caution)}


def brand_block(cur: Any, site_url: str | None, end: dt.date) -> dict[str, Any]:
    """Brand against non-brand clicks: the last three months, and the same
    three months a year earlier when they are stored."""
    now = (end - dt.timedelta(days=BRAND_DAYS - 1), end)
    then = (now[0] - dt.timedelta(days=YEAR), now[1] - dt.timedelta(days=YEAR))

    def split(window: tuple[dt.date, dt.date]) -> dict[str, Any]:
        cur.execute(
            f"""
            SELECT SUM(q.clicks) FILTER (WHERE q.is_branded)     AS branded,
                   SUM(q.clicks) FILTER (WHERE NOT q.is_branded) AS non_branded,
                   COUNT(DISTINCT q.date) AS days
            FROM gsc_query_daily q
            WHERE {_scope('q', site_url)} AND q.date BETWEEN %(a)s AND %(b)s
            """,
            {"site": site_url, "a": window[0], "b": window[1]},
        )
        row = cur.fetchone() or {}
        branded, non_branded = int(row.get("branded") or 0), int(row.get("non_branded") or 0)
        named = branded + non_branded
        return {
            "branded": branded, "non_branded": non_branded, "days": int(row.get("days") or 0),
            "non_branded_share": round(non_branded / named, 4) if named else None,
            "from": window[0].isoformat(), "to": window[1].isoformat(),
        }

    current, earlier = split(now), split(then)
    cur.execute(
        f"""
        SELECT SUM(b.clicks) FILTER (WHERE b.classification = 'BRANDED') AS branded, SUM(b.clicks) AS total
        FROM gsc_branded_daily b
        WHERE {_scope('b', site_url)} AND b.date BETWEEN %(a)s AND %(b)s
        """,
        {"site": site_url, "a": now[0], "b": now[1]},
    )
    google = cur.fetchone() or {}
    google_total = int(google.get("total") or 0)
    return {
        "now": current,
        "then": earlier if earlier["days"] >= ENOUGH * BRAND_DAYS else None,
        "then_days_stored": earlier["days"],
        "google_branded_share": (
            round(int(google.get("branded") or 0) / google_total, 4) if google_total else None
        ),
    }


def named_block(cur: Any, site_url: str | None, end: dt.date) -> dict[str, Any]:
    """Share of the last 28 days' clicks that come from searches Google names."""
    params = {"site": site_url, "a": end - dt.timedelta(days=27), "b": end}
    cur.execute(
        f"SELECT SUM(q.clicks) AS clicks, COUNT(DISTINCT q.query_hash) AS searches FROM gsc_query_daily q "
        f"WHERE {_scope('q', site_url)} AND q.date BETWEEN %(a)s AND %(b)s",
        params,
    )
    named = cur.fetchone() or {}
    cur.execute(
        f"SELECT SUM(d.clicks) AS clicks FROM gsc_daily d WHERE {_scope('d', site_url)} AND d.date BETWEEN %(a)s AND %(b)s",
        params,
    )
    total = int((cur.fetchone() or {}).get("clicks") or 0)
    named_clicks = min(int(named.get("clicks") or 0), total) if total else int(named.get("clicks") or 0)
    return {
        "named_clicks": named_clicks, "total_clicks": total, "hidden_clicks": max(0, total - named_clicks),
        "searches": int(named.get("searches") or 0),
        "named_share": round(named_clicks / total, 4) if total else None,
    }


def movers_block(cur: Any, site_url: str | None, end: dt.date, days: int, each: int = 4) -> dict[str, Any]:
    """Pages whose clicks changed most between this period and the one before."""
    a, b = end - dt.timedelta(days=days - 1), end
    a2, b2 = a - dt.timedelta(days=days), a - dt.timedelta(days=1)
    cur.execute(
        f"SELECT COUNT(DISTINCT p.date) AS days FROM gsc_page_daily p WHERE {_scope('p', site_url)} "
        "AND p.date BETWEEN %(a2)s AND %(b2)s",
        {"site": site_url, "a2": a2, "b2": b2},
    )
    prev_days = int((cur.fetchone() or {}).get("days") or 0)
    base = {"days": days, "from": a.isoformat(), "to": b.isoformat(), "previous_days_stored": prev_days}
    if prev_days < ENOUGH * days:
        return {**base, "enough": False, "gains": [], "losses": []}

    cur.execute(
        f"""
        WITH pages AS (
            SELECT p.page_hash, MAX(p.page) AS page,
                   SUM(p.clicks)      FILTER (WHERE p.date >= %(a)s) AS c,
                   SUM(p.impressions) FILTER (WHERE p.date >= %(a)s) AS i,
                   SUM(p.position * p.impressions) FILTER (WHERE p.date >= %(a)s) AS pw,
                   SUM(p.clicks)      FILTER (WHERE p.date <  %(a)s) AS c0,
                   SUM(p.impressions) FILTER (WHERE p.date <  %(a)s) AS i0,
                   SUM(p.position * p.impressions) FILTER (WHERE p.date <  %(a)s) AS pw0
            FROM gsc_page_daily p
            WHERE {_scope('p', site_url)} AND p.date BETWEEN %(a2)s AND %(b)s
            GROUP BY p.site_url, p.page_hash
        ), ranked AS (
            SELECT *, COALESCE(c, 0) - COALESCE(c0, 0) AS diff FROM pages
        )
        (SELECT * FROM ranked WHERE diff > 0 ORDER BY diff DESC, page LIMIT %(each)s)
        UNION ALL
        (SELECT * FROM ranked WHERE diff < 0 ORDER BY diff ASC, page LIMIT %(each)s)
        """,
        {"site": site_url, "a": a, "b": b, "a2": a2, "each": each},
    )
    gains, losses = [], []
    for r in cur.fetchall():
        now, before = _metrics(r["c"], r["i"], r["pw"]), _metrics(r["c0"], r["i0"], r["pw0"])
        entry = {
            "page": r["page"], "clicks": now["clicks"], "change": int(r["diff"]),
            "ctr": now["ctr"], "position": now["position"],
            "previous_clicks": before["clicks"], "previous_position": before["position"],
            "reason": reason_for(now, before),
        }
        (gains if entry["change"] > 0 else losses).append(entry)
    return {**base, "enough": True, "gains": gains, "losses": losses}


def countries_block(cur: Any, site_url: str | None, start: dt.date, end: dt.date,
                    compare: bool = True) -> dict[str, Any]:
    """Clicks by country for the period shown, largest first, and each
    country's change against the period before when that period is stored.

    Read from gsc_dim_daily, whose rows are one device in one country, so a
    country is summed across devices. `share` is of this table's own total,
    so the shares add up to one. Codes are ISO 3166-1 alpha-3, upper case;
    Google uses ZZZ for a region it does not know.
    """
    span = (end - start).days + 1
    a2, b2 = start - dt.timedelta(days=span), start - dt.timedelta(days=1)
    prev_days = 0
    if compare:
        cur.execute(
            f"SELECT COUNT(DISTINCT m.date) AS days FROM gsc_dim_daily m WHERE {_scope('m', site_url)} "
            "AND m.date BETWEEN %(a2)s AND %(b2)s",
            {"site": site_url, "a2": a2, "b2": b2},
        )
        prev_days = int((cur.fetchone() or {}).get("days") or 0)
    enough = compare and prev_days >= ENOUGH * span

    cur.execute(
        f"""
        SELECT UPPER(m.country) AS code,
               SUM(m.clicks)      FILTER (WHERE m.date >= %(a)s) AS c,
               SUM(m.impressions) FILTER (WHERE m.date >= %(a)s) AS i,
               SUM(m.position * m.impressions) FILTER (WHERE m.date >= %(a)s) AS pw,
               SUM(m.clicks)      FILTER (WHERE m.date <  %(a)s) AS c0
        FROM gsc_dim_daily m
        WHERE {_scope('m', site_url)} AND m.date BETWEEN %(lo)s AND %(b)s AND m.country <> ''
        GROUP BY UPPER(m.country)
        """,
        {"site": site_url, "a": start, "b": end, "lo": a2 if enough else start},
    )
    rows = []
    for r in cur.fetchall():
        now = _metrics(r["c"], r["i"], r["pw"])
        before = int(r["c0"] or 0) if enough else None
        # A country seen in neither period has nothing to draw.
        if not now["impressions"] and not before:
            continue
        rows.append({
            "code": r["code"], **now,
            "previous_clicks": before,
            "change": now["clicks"] - before if before is not None else None,
        })
    rows.sort(key=lambda r: (-r["clicks"], -r["impressions"], r["code"]))
    total = sum(r["clicks"] for r in rows)
    for r in rows:
        r["share"] = round(r["clicks"] / total, 4) if total else None
    return {
        "days": span, "from": start.isoformat(), "to": end.isoformat(),
        "enough": enough, "previous_days_stored": prev_days,
        "total_clicks": total, "with_clicks": sum(1 for r in rows if r["clicks"] > 0),
        "rows": rows,
    }


def top_queries_block(cur: Any, site_url: str | None, end: dt.date, days: int,
                      limit: int = 25) -> dict[str, Any]:
    """The searches with the most clicks in the period, each with a line of
    its clicks over the period and its change against the period before.

    The line is one point a day up to 28 days and one point a week beyond
    that. A week is seven days counted back from the newest day, so the
    newest week is never short; days left over at the old end are dropped.
    A stored day with no row for a search counts as zero. A day (or a week
    with a day) that is not stored at all is left out, not drawn as zero.
    `dates` holds the first day of each point, the same for every row.
    """
    a, b = end - dt.timedelta(days=days - 1), end
    a2, b2 = a - dt.timedelta(days=days), a - dt.timedelta(days=1)
    params = {"site": site_url, "a": a, "b": b, "a2": a2, "b2": b2, "limit": limit}

    cur.execute(
        f"SELECT DISTINCT q.date AS day FROM gsc_query_daily q WHERE {_scope('q', site_url)} "
        "AND q.date BETWEEN %(a2)s AND %(b)s",
        params,
    )
    stored = {r["day"] for r in cur.fetchall()}
    prev_days = sum(1 for d in stored if d < a)
    enough = prev_days >= ENOUGH * days

    weekly = days > 28
    # Each point: (first day, last day), oldest first.
    if weekly:
        spans = [(b - dt.timedelta(days=7 * k + 6), b - dt.timedelta(days=7 * k)) for k in range(days // 7)]
        spans.reverse()
    else:
        spans = [(a + dt.timedelta(days=k),) * 2 for k in range(days)]
    spans = [
        (first, last) for first, last in spans
        if all(first + dt.timedelta(days=k) in stored for k in range((last - first).days + 1))
    ]
    base = {
        "days": days, "from": a.isoformat(), "to": b.isoformat(),
        "grain": "week" if weekly else "day", "dates": [first.isoformat() for first, _ in spans],
        "enough": enough, "previous_days_stored": prev_days,
    }

    cur.execute(
        f"""
        SELECT q.query_hash, MAX(q.query) AS query, BOOL_OR(q.is_branded) AS branded,
               SUM(q.clicks)      FILTER (WHERE q.date >= %(a)s) AS c,
               SUM(q.impressions) FILTER (WHERE q.date >= %(a)s) AS i,
               SUM(q.position * q.impressions) FILTER (WHERE q.date >= %(a)s) AS pw,
               SUM(q.clicks)      FILTER (WHERE q.date <  %(a)s) AS c0,
               SUM(q.impressions) FILTER (WHERE q.date <  %(a)s) AS i0,
               SUM(q.position * q.impressions) FILTER (WHERE q.date <  %(a)s) AS pw0
        FROM gsc_query_daily q
        WHERE {_scope('q', site_url)} AND q.date BETWEEN %(a2)s AND %(b)s
        GROUP BY q.query_hash
        HAVING COALESCE(SUM(q.impressions) FILTER (WHERE q.date >= %(a)s), 0) > 0
        ORDER BY c DESC NULLS LAST, i DESC NULLS LAST, MAX(q.query)
        LIMIT %(limit)s
        """,
        params,
    )
    top = cur.fetchall()
    if not top:
        return {**base, "rows": []}

    cur.execute(
        f"""
        SELECT q.query_hash, q.date AS day, SUM(q.clicks) AS clicks
        FROM gsc_query_daily q
        WHERE {_scope('q', site_url)} AND q.date BETWEEN %(a)s AND %(b)s
          AND q.query_hash = ANY(%(hashes)s::char(32)[])
        GROUP BY q.query_hash, q.date
        """,
        {**params, "hashes": [r["query_hash"] for r in top]},
    )
    daily: dict[str, dict[dt.date, int]] = {}
    for r in cur.fetchall():
        daily.setdefault(r["query_hash"], {})[r["day"]] = int(r["clicks"] or 0)

    rows = []
    for r in top:
        now, before = _metrics(r["c"], r["i"], r["pw"]), _metrics(r["c0"], r["i0"], r["pw0"])
        days_of = daily.get(r["query_hash"], {})
        rows.append({
            "query": r["query"], "branded": bool(r["branded"]), **now,
            "previous_clicks": before["clicks"] if enough else None,
            "previous_position": before["position"] if enough else None,
            "change": now["clicks"] - before["clicks"] if enough else None,
            "series": [
                sum(days_of.get(first + dt.timedelta(days=k), 0) for k in range((last - first).days + 1))
                for first, last in spans
            ],
        })
    return {**base, "rows": rows}


def logged_changes(cur: Any, site_url: str | None, start: dt.date, end: dt.date,
                   limit: int = 12) -> list[dict[str, Any]]:
    """The operator's own logged changes inside the period, as chart notes."""
    from google_search_console_changes import KINDS  # late: that module imports this one

    cur.execute(
        f"""
        SELECT c.id, c.page, c.changed_on, c.kind, c.note
        FROM gsc_changes c
        WHERE {_scope('c', site_url)} AND c.changed_on BETWEEN %(a)s AND %(b)s
        ORDER BY c.changed_on DESC, c.id DESC
        LIMIT %(limit)s
        """,
        {"site": site_url, "a": start, "b": end, "limit": limit},
    )
    notes = []
    for r in cur.fetchall():
        path = r["page"].split("://", 1)[-1]
        path = path[path.find("/"):] if "/" in path else "/"
        notes.append({
            "id": f"change-{r['id']}", "title": f"{KINDS.get(r['kind'], r['kind'])} changed on {path}",
            "text": r["note"] or "Logged by you.",
            "source": "Your change log", "url": "/plugin/google-search-console/changes", "confirmed": True,
            "start": r["changed_on"].isoformat(), "end": None, "affects": [],
            "mark": r["changed_on"].isoformat(), "applies_to": "this period", "yours": True,
        })
    return notes


# ── The page ────────────────────────────────────────────────────────────────


def build_overview(site_url: str | None = None, days: int = 28, today: dt.date | None = None) -> dict[str, Any]:
    """Everything the Overview widget draws, for one property or all enabled."""
    if days not in RANGES:
        days = 28
    today = today or dt.date.today()
    params = {"site": site_url}

    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        history = history_block(cur, site_url, today)
        uploads = uploads_block(cur, site_url, today)

        cur.execute(f"SELECT MAX(d.date) AS last FROM gsc_daily d WHERE {_scope('d', site_url)}", params)
        end = (cur.fetchone() or {}).get("last")
        out: dict[str, Any] = {
            "site_url": site_url, "days": days, "history": history, "uploads": uploads,
            "onboarding": overview_block(cur, site_url),
            "context": context_block(cur, site_url, today),
            "uploads_current": sum(1 for u in uploads if u["status"] == "current"),
            "setup": setup_block(cur),
            "last_date": _iso(end), "empty": end is None,
        }
        if end is None:
            return out

        whole = days == 480
        start = oldest_available_day(today) if whole else end - dt.timedelta(days=days - 1)
        span = (end - start).days + 1
        totals = _window_totals(cur, site_url, start, end)

        previous = last_year = None
        last_year_window = None
        if not whole:
            before = _window_totals(cur, site_url, start - dt.timedelta(days=span), start - dt.timedelta(days=1))
            if before["days"] >= ENOUGH * span:
                previous = before
            window = (start - dt.timedelta(days=YEAR), end - dt.timedelta(days=YEAR))
            earlier = _window_totals(cur, site_url, window[0], window[1])
            if earlier["days"] >= ENOUGH * span:
                last_year, last_year_window = earlier, window

        series = _series(cur, site_url, start, end, weekly=whole)
        compare: dict[dt.date, dict[str, Any]] = {}
        if last_year_window:
            for point in _series(cur, site_url, last_year_window[0], last_year_window[1], weekly=False):
                compare[point["date"] + dt.timedelta(days=YEAR)] = point
        points = []
        for point in series:
            ly = compare.get(point["date"])
            points.append({
                "date": point["date"].isoformat(),
                "clicks": point["clicks"], "impressions": point["impressions"],
                "ctr": point["ctr"], "position": point["position"],
                "last_year": (
                    {k: ly[k] for k in ("clicks", "impressions", "ctr", "position")} if ly else None
                ),
            })

        noted = notes_for(start, end, last_year_window)
        # Events told to the plugin in onboarding are shown for one website;
        # on the combined chart nobody could tell whose they were.
        told = events_as_notes(read_answers(cur, site_url), start, end) if site_url else []
        noted["notes"] = sorted(
            noted["notes"] + logged_changes(cur, site_url, start, end) + told,
            key=lambda n: (n["mark"] is None, n["mark"] or n["start"]),
        )
        out.update({
            "from": start.isoformat(), "to": end.isoformat(), "grain": "week" if whole else "day",
            "totals": totals, "previous": previous, "last_year": last_year,
            "series": points, "notes": noted["notes"], "caution": noted["caution"],
            "brand": brand_block(cur, site_url, end),
            "named": named_block(cur, site_url, end),
            "movers": movers_block(cur, site_url, end, 28 if whole else days),
            "countries": countries_block(cur, site_url, start, end, compare=not whole),
            "top_queries": top_queries_block(cur, site_url, end, 28 if whole else days),
        })
    return out
