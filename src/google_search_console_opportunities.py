"""
src/google_search_console_opportunities.py — everything the Opportunities tab shows.

Same shape as google_search_console_overview: one read-only query per block
and `build_opportunities` to assemble them, so tests/test_opportunities.py
can run the lot against a real Postgres.

Three rules hold for every block:

  * Non-brand searches only. A search for the brand name is clicked at a
    rate no ordinary search reaches; mixed in, it would set a click-rate
    yardstick nothing else could meet.
  * Named searches only. Google hides the rest (see the Overview), so every
    count here is a floor.
  * Position is impression-weighted over the period, never an average of
    daily positions.

Reference: PLAN.md "v0.8.0".
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_pg_conn, DictCursor

from google_search_console_context import click_values, value_for
from google_search_console_overview import _iso, _scope
from google_search_console_query_pages import supporting_topics

CURVE_DAYS = 90     # the site's own click rate is measured over this
PERIOD = 28         # missed clicks and close-to-the-top look at this
YEAR_WEEKS = 16

# A position needs this many impressions before its click rate is trusted as
# a yardstick. Below it the position is left empty and nothing is compared
# with it.
MIN_BUCKET_IMPRESSIONS = 200
# A search needs this many impressions in the period to be listed. Fewer, and
# its click rate is one or two clicks either way.
MIN_SEARCH_IMPRESSIONS = 100

# Positions 1 to 10 each get their own click rate. 11 to 20 share one
# (bucket 11): page two is clicked so rarely that single positions are noise.
PAGE_TWO = 11
LIST_LIMIT = 50


def _bucket(position: float) -> int | None:
    """Which click-rate bucket a position falls in; None beyond page two."""
    if position is None or position >= 20.5:
        return None
    rounded = max(1, int(position + 0.5))
    return rounded if rounded <= 10 else PAGE_TWO


def curve_block(cur: Any, site_url: str | None, end: dt.date) -> list[dict[str, Any]]:
    """The site's own click rate at positions 1 to 10, and for 11 to 20."""
    cur.execute(
        f"""
        WITH s AS (
            SELECT SUM(q.clicks) AS c, SUM(q.impressions) AS i,
                   SUM(q.position * q.impressions) / NULLIF(SUM(q.impressions), 0) AS pos
            FROM gsc_query_daily q
            WHERE {_scope('q', site_url)} AND NOT q.is_branded
              AND q.date BETWEEN %(a)s AND %(b)s
            GROUP BY q.site_url, q.query_hash
            HAVING SUM(q.impressions) > 0
        )
        SELECT CASE WHEN pos < 10.5 THEN GREATEST(1, floor(pos + 0.5))::int ELSE {PAGE_TWO} END AS bucket,
               SUM(c) AS clicks, SUM(i) AS impressions, COUNT(*) AS searches
        FROM s WHERE pos < 20.5
        GROUP BY 1
        """,
        {"site": site_url, "a": end - dt.timedelta(days=CURVE_DAYS - 1), "b": end},
    )
    got = {int(r["bucket"]): r for r in cur.fetchall()}
    out = []
    for bucket in range(1, PAGE_TWO + 1):
        row = got.get(bucket) or {}
        clicks, impressions = int(row.get("clicks") or 0), int(row.get("impressions") or 0)
        out.append({
            "position": bucket,
            "label": str(bucket) if bucket <= 10 else "11 to 20",
            "clicks": clicks, "impressions": impressions, "searches": int(row.get("searches") or 0),
            "ctr": round(clicks / impressions, 6) if impressions >= MIN_BUCKET_IMPRESSIONS else None,
        })
    return out


def _searches(cur: Any, site_url: str | None, end: dt.date) -> list[dict[str, Any]]:
    """Every listable search for the period, with the period before beside it
    and its own share of the 90-day yardstick (see missed_clicks)."""
    a = end - dt.timedelta(days=PERIOD - 1)
    cur.execute(
        f"""
        SELECT q.site_url, MAX(q.query) AS query,
               SUM(q.clicks)      FILTER (WHERE q.date >= %(a)s) AS c,
               SUM(q.impressions) FILTER (WHERE q.date >= %(a)s) AS i,
               SUM(q.position * q.impressions) FILTER (WHERE q.date >= %(a)s) AS pw,
               SUM(q.impressions) FILTER (WHERE q.date <  %(a)s AND q.date >= %(a0)s) AS i0,
               SUM(q.position * q.impressions) FILTER (WHERE q.date <  %(a)s AND q.date >= %(a0)s) AS pw0,
               SUM(q.clicks) AS c90, SUM(q.impressions) AS i90,
               SUM(q.position * q.impressions) AS pw90
        FROM gsc_query_daily q
        WHERE {_scope('q', site_url)} AND NOT q.is_branded
          AND q.date BETWEEN %(c0)s AND %(b)s
        GROUP BY q.site_url, q.query_hash
        HAVING COALESCE(SUM(q.impressions) FILTER (WHERE q.date >= %(a)s), 0) >= %(min)s
        ORDER BY 4 DESC, 2
        LIMIT 2000
        """,
        {"site": site_url, "a": a, "a0": a - dt.timedelta(days=PERIOD), "b": end,
         "c0": end - dt.timedelta(days=CURVE_DAYS - 1), "min": MIN_SEARCH_IMPRESSIONS},
    )
    rows = []
    for r in cur.fetchall():
        impressions = int(r["i"] or 0)
        before = int(r["i0"] or 0)
        rows.append({
            "site_url": r["site_url"], "query": r["query"],
            "clicks": int(r["c"] or 0), "impressions": impressions,
            "ctr": round(int(r["c"] or 0) / impressions, 6),
            "position": round(float(r["pw"]) / impressions, 2),
            "previous_position": round(float(r["pw0"]) / before, 2) if before and r["pw0"] is not None else None,
            # What this search itself put into the yardstick, and where.
            "curve_clicks": int(r["c90"] or 0), "curve_impressions": int(r["i90"] or 0),
            "curve_bucket": _bucket(float(r["pw90"]) / int(r["i90"])) if r["i90"] else None,
        })
    return rows


def missed_clicks(searches: list[dict[str, Any]], curve: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Searches clicked less than the site's own rate for their position.

    `missed` is impressions x (usual rate - this search's rate): the clicks
    the search would have had at the usual rate. A search whose position has
    no trusted rate is left out rather than compared with a guess.

    The usual rate is measured WITHOUT the search itself. On a real site one
    search can carry most of a position's impressions; left in, it would be
    its own yardstick and could never fall short of it.
    """
    by_position = {c["position"]: c for c in curve}
    out = []
    for s in searches:
        bucket = _bucket(s["position"])
        entry = by_position.get(bucket) if bucket else None
        rate = entry["ctr"] if entry else None
        if entry and s.get("curve_bucket") == bucket and "impressions" in entry:
            others = entry["impressions"] - s["curve_impressions"]
            rate = (
                round((entry["clicks"] - s["curve_clicks"]) / others, 6)
                if others >= MIN_BUCKET_IMPRESSIONS else None
            )
        if rate is None or rate <= s["ctr"]:
            continue
        missed = s["impressions"] * (rate - s["ctr"])
        if missed < 1:
            continue
        note = ""
        if s["position"] < 2.5 and s["ctr"] < rate / 2:
            note = "Near the top and rarely clicked: an AI answer or a rich result may sit above it."
        row = {k: v for k, v in s.items() if not k.startswith("curve_")}
        out.append({**row, "usual_ctr": rate, "missed": int(missed + 0.5), "note": note})
    out.sort(key=lambda r: (-r["missed"], r["query"]))
    return out[:LIST_LIMIT]


def close_to_top(searches: list[dict[str, Any]], curve: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Searches at positions 4 to 20, with what position 3 would bring."""
    third = next((c["ctr"] for c in curve if c["position"] == 3), None)
    out = []
    for s in searches:
        if not 3.5 <= s["position"] < 20.5:
            continue
        at_three = int(s["impressions"] * third + 0.5) if third is not None else None
        moved = (
            round(s["position"] - s["previous_position"], 1) if s["previous_position"] is not None else None
        )
        row = {k: v for k, v in s.items() if not k.startswith("curve_")}
        out.append({**row, "moved": moved, "clicks_at_three": at_three,
                    "gain": (at_three - s["clicks"]) if at_three is not None else None})
    out.sort(key=lambda r: (-(r["gain"] if r["gain"] is not None else r["impressions"]), r["query"]))
    return out[:LIST_LIMIT]


def never_ranked(cur: Any, site_url: str | None, limit: int = 25) -> list[dict[str, Any]]:
    """Searches whose best position, in everything stored, is 30 or worse."""
    cur.execute(
        f"""
        SELECT q.site_url, MAX(q.query) AS query, MIN(q.position) AS best,
               SUM(q.impressions) AS impressions, SUM(q.clicks) AS clicks,
               COUNT(*) AS days, MAX(q.date) AS last_seen
        FROM gsc_query_daily q
        WHERE {_scope('q', site_url)} AND NOT q.is_branded
        GROUP BY q.site_url, q.query_hash
        HAVING MIN(q.position) >= 30 AND SUM(q.impressions) >= %(min)s
        ORDER BY SUM(q.impressions) DESC, 2
        LIMIT %(limit)s
        """,
        {"site": site_url, "min": MIN_SEARCH_IMPRESSIONS, "limit": limit},
    )
    return [{
        "site_url": r["site_url"], "query": r["query"], "best_position": round(float(r["best"]), 1),
        "impressions": int(r["impressions"]), "clicks": int(r["clicks"] or 0),
        "days_seen": int(r["days"]), "last_seen": _iso(r["last_seen"]),
    } for r in cur.fetchall()]


def _matching(cur: Any, site_url: str | None, pattern: str, start: dt.date, end: dt.date,
              limit: int) -> list[dict[str, Any]]:
    cur.execute(
        f"""
        SELECT q.site_url, MAX(q.query) AS query, SUM(q.impressions) AS i, SUM(q.clicks) AS c,
               SUM(q.position * q.impressions) / NULLIF(SUM(q.impressions), 0) AS pos
        FROM gsc_query_daily q
        WHERE {_scope('q', site_url)} AND NOT q.is_branded
          AND q.date BETWEEN %(a)s AND %(b)s AND q.query ~* %(pattern)s
        GROUP BY q.site_url, q.query_hash
        HAVING SUM(q.impressions) > 0
        ORDER BY SUM(q.impressions) DESC, 2
        LIMIT %(limit)s
        """,
        {"site": site_url, "a": start, "b": end, "pattern": pattern, "limit": limit},
    )
    return [{
        "site_url": r["site_url"], "query": r["query"], "impressions": int(r["i"]), "clicks": int(r["c"] or 0),
        "position": round(float(r["pos"]), 1),
    } for r in cur.fetchall()]


def pdf_searches(cur: Any, site_url: str | None, end: dt.date, limit: int = 25) -> list[dict[str, Any]]:
    """Searches containing the word "pdf", last 90 days."""
    return _matching(cur, site_url, r"\mpdf\M", end - dt.timedelta(days=CURVE_DAYS - 1), end, limit)


def year_block(cur: Any, site_url: str | None, end: dt.date) -> dict[str, Any]:
    """Searches naming this year against searches naming next year."""
    this_year, next_year = end.year, end.year + 1
    patterns = {"cur": rf"\m{this_year}\M", "next": rf"\m{next_year}\M"}
    cur.execute(
        f"""
        SELECT date_trunc('week', q.date)::date AS week,
               COALESCE(SUM(q.impressions) FILTER (WHERE q.query ~ %(cur)s), 0)  AS this_year,
               COALESCE(SUM(q.impressions) FILTER (WHERE q.query ~ %(next)s), 0) AS next_year,
               COUNT(DISTINCT q.date) AS days
        FROM gsc_query_daily q
        WHERE {_scope('q', site_url)} AND q.date BETWEEN %(a)s AND %(b)s
        GROUP BY 1 ORDER BY 1
        """,
        {"site": site_url, "a": end - dt.timedelta(days=YEAR_WEEKS * 7 - 1), "b": end, **patterns},
    )
    weeks = [dict(r) for r in cur.fetchall()]
    if len(weeks) > 2:
        if weeks[0]["days"] < 7:
            weeks = weeks[1:]
        if weeks[-1]["days"] < 7:
            weeks = weeks[:-1]
    series = [{"week": w["week"].isoformat(), "this_year": int(w["this_year"]), "next_year": int(w["next_year"])}
              for w in weeks]

    # The week from which next year stays ahead. A single week ahead followed
    # by a week behind is not a crossing.
    crossed = None
    for i in range(len(series) - 1, -1, -1):
        if series[i]["next_year"] > series[i]["this_year"]:
            crossed = series[i]["week"]
        else:
            break

    top = _matching(cur, site_url, patterns["next"], end - dt.timedelta(days=PERIOD - 1), end, 10)
    return {
        "this_year": this_year, "next_year": next_year, "weeks": series, "crossed_week": crossed,
        "any": any(w["this_year"] or w["next_year"] for w in series),
        "next_year_searches": top,
    }


VALUE_PAGES = 15    # rows in "what each page is worth"


def page_value(cur: Any, site_url: str | None, end: dt.date) -> dict[str, Any]:
    """The most-clicked pages of the last 28 days, each with its value of a
    click and what those clicks are worth.

    The value is the owner's (the Onboarding tab's "What is a click worth?"):
    the page's own, else the one given for every page, else none. A page with
    its own value is always listed; the rest of the list is filled by clicks.
    Worth is clicks times value, for the same 28 days, in whatever currency
    the owner had in mind: Google supplies no cost and no currency.
    """
    start = end - dt.timedelta(days=PERIOD - 1)
    cur.execute(
        f"""
        SELECT p.site_url, split_part(p.page, '#', 1) AS page, SUM(p.clicks) AS clicks
          FROM gsc_page_daily p
         WHERE {_scope('p', site_url)} AND p.date BETWEEN %(start)s AND %(end)s
      GROUP BY p.site_url, split_part(p.page, '#', 1)
        HAVING SUM(p.clicks) > 0
      ORDER BY SUM(p.clicks) DESC, 2
         LIMIT 500
        """, {"site": site_url, "start": start, "end": end})
    pages = cur.fetchall()
    values = click_values(cur, sorted({r["site_url"] for r in pages}))
    rows = []
    for r in pages:
        value, source = value_for(values.get(r["site_url"]), r["page"])
        clicks = int(r["clicks"])
        rows.append({"site_url": r["site_url"], "page": r["page"], "clicks": clicks, "value": value, "source": source,
                     "worth": round(clicks * value, 2) if value is not None else None})
    own = [r for r in rows if r["source"] == "own"]
    rest = [r for r in rows if r["source"] != "own"][:max(0, VALUE_PAGES - len(own))]
    shown = sorted(own + rest, key=lambda r: (r["worth"] is None, -(r["worth"] or 0), -r["clicks"], r["page"]))
    return {
        "from": _iso(start), "to": _iso(end), "rows": shown,
        "any_value": bool(values), "valued": sum(1 for r in shown if r["value"] is not None),
        "worth": round(sum(r["worth"] for r in shown if r["worth"] is not None), 2),
    }


def build_opportunities(site_url: str | None = None) -> dict[str, Any]:
    """Everything the Opportunities widget draws, for one property or all enabled."""
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            f"SELECT MAX(q.date) AS last FROM gsc_query_daily q WHERE {_scope('q', site_url)}",
            {"site": site_url},
        )
        end = (cur.fetchone() or {}).get("last")
        if end is None:
            return {"site_url": site_url, "empty": True, "last_date": None}

        curve = curve_block(cur, site_url, end)
        searches = _searches(cur, site_url, end)
        return {
            "site_url": site_url, "empty": False, "last_date": end.isoformat(),
            "period_days": PERIOD, "curve_days": CURVE_DAYS,
            "from": (end - dt.timedelta(days=PERIOD - 1)).isoformat(), "to": end.isoformat(),
            "min_impressions": MIN_SEARCH_IMPRESSIONS,
            "curve": curve,
            "missed": missed_clicks(searches, curve),
            "close": close_to_top(searches, curve),
            "supporting": supporting_topics(cur, site_url),
            "never_ranked": never_ranked(cur, site_url),
            "pdf": pdf_searches(cur, site_url, end),
            "year": year_block(cur, site_url, end),
            "value": page_value(cur, site_url, end),
        }
