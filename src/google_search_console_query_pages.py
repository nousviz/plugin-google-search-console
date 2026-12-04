"""
src/google_search_console_query_pages.py — each search with its page (v0.13.0).

The one dataset that says which page Google showed for which search, and the
two lists built on it. See storage/migrations/007_v0130_query_page.sql for
why it is a single 90-day window per website and not a daily history.

WRITING   `fetch_window` asks Google for the window in pages of 25,000 rows;
          `replace_window` swaps a website's rows for the new ones in one
          transaction, so a reader never sees half a window.
READING   `supporting_topics` (the Opportunities tab) and `competing_pages`
          (the Changes tab).

Three rules hold for both lists:

  * A page listed under several addresses (/guide and /guide#sizes) is one
    page: rows are added together under the address without its # part.
  * Brand searches are left out. A search for the brand name is rightly
    answered by several pages.
  * Position is impression-weighted when rows are added together.

Reference: PLAN.md "v0.13.0".
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_pg_conn

from google_search_console_overview import _iso, _scope
from google_search_console_store import text_hash

WINDOW_DAYS = 90
PAGE_SIZE = 25_000       # the most Google returns in one request
MAX_ROWS = 50_000        # per website; beyond this the pairs with the fewest clicks are lost
MAX_TEXT_LENGTH = 2000
BATCH_SIZE = 500

# Supporting topics.
MAIN_PAGES = 20          # with no money pages named, the site's main pages are its top this many by clicks
SUPPORT_POSITION = 50    # the main page ranks here or worse for the search
SUPPORT_BEST = 30        # and no page of the site ranks better than this for it
SUPPORT_MIN_IMPRESSIONS = 30
# Competing pages.
COMPETE_MIN_CLICKS = 10      # the search has at least this many clicks in the window
COMPETE_SECOND_CLICKS = 3    # and its second page at least this many
COMPETE_SECOND_SHARE = 0.20  # and at least this share of them
COMPETE_PAGES = 4            # pages listed per search

# One row per search per page for the non-brand searches in scope, with
# addresses that differ only after a # added together.
_PAIRS = """
    SELECT x.site_url, x.query_hash, MAX(x.query) AS query, split_part(x.page, '#', 1) AS page,
           SUM(x.clicks) AS clicks, SUM(x.impressions) AS impressions,
           SUM(x.position * x.impressions) / NULLIF(SUM(x.impressions), 0) AS position
      FROM gsc_query_page x
      JOIN gsc_sites s ON s.site_url = x.site_url
     WHERE {scope}
       AND NOT (CASE WHEN COALESCE(s.brand_pattern, '') = '' THEN false ELSE x.query ~* s.brand_pattern END)
  GROUP BY x.site_url, x.query_hash, split_part(x.page, '#', 1)
"""


# ── Writing ──────────────────────────────────────────────────────────────────


def fetch_window(client: Any, site_url: str, start: dt.date, end: dt.date, data_state: str = "final") -> list[dict[str, Any]]:
    """Every search-and-page pair Google will give for the window, most
    clicked first, up to MAX_ROWS."""
    rows: list[dict[str, Any]] = []
    while len(rows) < MAX_ROWS:
        page = client.query_search_analytics(
            site_url, start_date=start.isoformat(), end_date=end.isoformat(),
            dimensions=["query", "page"], row_limit=PAGE_SIZE, start_row=len(rows), data_state=data_state,
        )
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            break
    return rows[:MAX_ROWS]


def replace_window(site_url: str, start: dt.date, end: dt.date, api_rows: list[dict[str, Any]]) -> int:
    """Swap a website's stored window for these rows. Returns rows written."""
    seen: dict[tuple[str, str], tuple[Any, ...]] = {}
    for row in api_rows:
        keys = row.get("keys") or []
        if len(keys) < 2:
            continue
        query, page = str(keys[0])[:MAX_TEXT_LENGTH], str(keys[1])[:MAX_TEXT_LENGTH]
        key = (text_hash(query), text_hash(page))
        if key in seen:          # the same pair twice (after cutting long text): the first, most clicked, stands
            continue
        seen[key] = (site_url, key[0], key[1], query, page, int(row.get("clicks") or 0), int(row.get("impressions") or 0),
                     float(row.get("position") or 0), start, end)
    params = list(seen.values())
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM gsc_query_page WHERE site_url = %s", (site_url,))
        for i in range(0, len(params), BATCH_SIZE):
            cur.executemany(
                """
                INSERT INTO gsc_query_page (site_url, query_hash, page_hash, query, page, clicks, impressions,
                                            position, window_start, window_end, synced_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                """, params[i:i + BATCH_SIZE])
        conn.commit()
    return len(params)


def stored_window_end(site_url: str) -> dt.date | None:
    """The last day the stored window covers for a website, or None."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT MAX(window_end) FROM gsc_query_page WHERE site_url = %s", (site_url,))
        row = cur.fetchone()
    return row[0] if row else None


# ── Reading ──────────────────────────────────────────────────────────────────


def window_block(cur: Any, site_url: str | None) -> dict[str, Any]:
    """What is stored for the selection: the days covered and how many pairs."""
    cur.execute(
        f"""
        SELECT MIN(x.window_start) AS lo, MAX(x.window_end) AS hi, COUNT(*) AS n,
               MAX(per.n) AS most
          FROM gsc_query_page x
          JOIN (SELECT site_url, COUNT(*) AS n FROM gsc_query_page GROUP BY site_url) per ON per.site_url = x.site_url
         WHERE {_scope('x', site_url)}
        """, {"site": site_url})
    row = cur.fetchone() or {}
    count = int(row.get("n") or 0)
    return {"stored": count > 0, "from": _iso(row.get("lo")), "to": _iso(row.get("hi")), "pairs": count,
            "days": WINDOW_DAYS, "capped": int(row.get("most") or 0) >= MAX_ROWS}


def _money_paths(cur: Any, site_url: str | None) -> dict[str, list[str]]:
    """The money pages each website's owner named on the Onboarding tab, as
    paths without a trailing slash. A website with none is absent."""
    cur.execute(
        f"""SELECT o.site_url, o.value FROM gsc_onboarding o
             WHERE o.question_id = 'money_pages' AND {_scope('o', site_url)}""", {"site": site_url})
    out: dict[str, list[str]] = {}
    for row in cur.fetchall():
        paths = []
        for item in row["value"] if isinstance(row["value"], list) else []:
            if isinstance(item, str) and item.strip():
                rest = item.strip().split("://", 1)[-1]          # the same reading as the Onboarding tab's
                path = rest[rest.find("/"):] if "/" in rest else "/"
                paths.append(path.split("#", 1)[0].rstrip("/"))
        if paths:
            out[row["site_url"]] = paths
    return out


def supporting_topics(cur: Any, site_url: str | None, limit: int = 25) -> dict[str, Any]:
    """Searches Google ties to one of the site's main pages, where that page
    ranks at 50 or worse and no page of the site ranks better than 30.

    The main pages are the money pages named on the Onboarding tab; a website
    that has named none uses its twenty most-clicked pages."""
    money = _money_paths(cur, site_url)
    cur.execute(
        f"""
        WITH qp AS ({_PAIRS.format(scope=_scope('x', site_url))}),
        top AS (
            SELECT site_url, page, SUM(clicks) AS clicks,
                   ROW_NUMBER() OVER (PARTITION BY site_url ORDER BY SUM(clicks) DESC, page) AS rn
              FROM qp GROUP BY site_url, page
        ),
        main AS (
            SELECT t.site_url, t.page FROM top t
             WHERE CASE WHEN t.site_url = ANY(%(named_sites)s)
                        THEN (t.site_url || ' ' || rtrim(regexp_replace(t.page, '^https?://[^/]+', ''), '/')) = ANY(%(named)s)
                        ELSE t.rn <= %(main)s AND t.clicks > 0 END     -- a page nobody clicks is not a main page
        ),
        best AS (SELECT site_url, query_hash, MIN(position) AS best FROM qp GROUP BY site_url, query_hash)
        SELECT qp.site_url, qp.query, qp.page, qp.position, qp.impressions, qp.clicks
          FROM qp
          JOIN main ON main.site_url = qp.site_url AND main.page = qp.page
          JOIN best ON best.site_url = qp.site_url AND best.query_hash = qp.query_hash
         WHERE qp.position >= %(position)s AND best.best >= %(best)s AND qp.impressions >= %(min)s
      ORDER BY qp.impressions DESC, qp.query
         LIMIT %(limit)s
        """,
        {"site": site_url, "named_sites": list(money), "named": [f"{s} {p}" for s, paths in money.items() for p in paths],
         "main": MAIN_PAGES, "position": SUPPORT_POSITION, "best": SUPPORT_BEST, "min": SUPPORT_MIN_IMPRESSIONS,
         "limit": limit})
    rows = [{"site_url": r["site_url"], "query": r["query"], "page": r["page"], "position": round(float(r["position"]), 1),
             "impressions": int(r["impressions"]), "clicks": int(r["clicks"] or 0)} for r in cur.fetchall()]
    return {**window_block(cur, site_url), "rows": rows,
            "main_pages": "named" if site_url and site_url in money else "mixed" if money else "top",
            "main_count": MAIN_PAGES, "min_position": SUPPORT_POSITION, "min_impressions": SUPPORT_MIN_IMPRESSIONS}


def competing_pages(cur: Any, site_url: str | None, limit: int = 15) -> dict[str, Any]:
    """Searches where two of the site's pages both get clicks: the second page
    takes a real share. Each search comes with its pages, most clicked first."""
    cur.execute(
        f"""
        WITH qp AS ({_PAIRS.format(scope=_scope('x', site_url))}),
        ranked AS (
            SELECT qp.*, SUM(clicks) OVER w AS total,
                   ROW_NUMBER() OVER (PARTITION BY site_url, query_hash ORDER BY clicks DESC, page) AS rn
              FROM qp WHERE clicks > 0
            WINDOW w AS (PARTITION BY site_url, query_hash)
        ),
        split AS (
            SELECT site_url, query_hash, query, total FROM ranked
             WHERE rn = 2 AND total >= %(total)s AND clicks >= %(second)s AND clicks >= %(share)s * total
          ORDER BY total DESC, query, site_url
             LIMIT %(limit)s
        )
        SELECT r.site_url, r.query_hash, r.query, r.page, r.clicks, r.impressions, r.position, r.total, r.rn
          FROM ranked r JOIN split s ON s.site_url = r.site_url AND s.query_hash = r.query_hash
         WHERE r.rn <= %(pages)s
      ORDER BY r.total DESC, r.query, r.site_url, r.rn
        """,
        {"site": site_url, "total": COMPETE_MIN_CLICKS, "second": COMPETE_SECOND_CLICKS, "share": COMPETE_SECOND_SHARE,
         "limit": limit, "pages": COMPETE_PAGES})
    searches: list[dict[str, Any]] = []
    for r in cur.fetchall():
        if not searches or (searches[-1]["site_url"], searches[-1]["_hash"]) != (r["site_url"], r["query_hash"]):
            searches.append({"site_url": r["site_url"], "_hash": r["query_hash"], "query": r["query"],
                             "clicks": int(r["total"]), "pages": []})
        searches[-1]["pages"].append({
            "page": r["page"], "clicks": int(r["clicks"]), "impressions": int(r["impressions"]),
            "share": round(float(r["clicks"]) / float(r["total"]), 4), "position": round(float(r["position"]), 1),
        })
    for s in searches:
        del s["_hash"]
    return {**window_block(cur, site_url), "rows": searches, "min_clicks": COMPETE_MIN_CLICKS,
            "second_share": COMPETE_SECOND_SHARE}
