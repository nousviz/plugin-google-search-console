"""
src/google_search_console_ai.py — everything the AI page shows (v0.12.0).

Same shape as google_search_console_overview and _opportunities: one
read-only query per block and `build_ai` to assemble them, so
tests/test_ai.py can run the lot against a real Postgres.

TWO KINDS OF NUMBER, NEVER MIXED
--------------------------------
Counted by Google   Google's own AI figures. Since v0.17.0 the sync fetches
                    them (the API's `scope: "generativeAi"`, from 2026-05-18):
                    gsc_genai_daily holds each day's totals,
                    gsc_genai_page_daily each day's pages. Before that they
                    came only from a file the user downloads from Search
                    Console and uploads on the Imports tab; such days are
                    still in gsc_genai_daily (source 'import'), and the
                    file's page list, one total over its dates, is in
                    gsc_genai_pages.
Guessed from words  Google counts AI Overviews and AI Mode inside the normal
                    totals and does not mark which searches they were. The
                    groups below go by how a search is worded, over the named
                    searches in gsc_query_daily.

Three things hold for every guessed number:

  * Named searches only. Google hides the searches behind a large share of
    impressions, and a long one-off prompt is exactly the kind it hides, so
    every count is a floor.
  * One search can sit in several groups. Groups are never added together;
    the one figure that combines them counts each search once.
  * Brand searches are kept in. A prompt that names the brand is still a
    prompt.

Reference: PLAN.md "v0.12.0".
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_pg_conn, DictCursor

from google_search_console_overview import _iso, _scope
from google_search_console_segments import DEFAULT_SEGMENTS

PERIOD = 28          # days in every "now" figure; the 28 before are "previous"
YEAR = 364           # a year back, on the same weekday
TREND_WEEKS = 27     # about six months of whole weeks on the chart
EXAMPLES = 5
PAGE_LIMIT = 25

# "Likely tracking tools" is not a wording pattern. It is a long search shown
# on at least this many of the 28 days, about the same number of times each
# day, and never clicked: software asking the same prompt on a schedule.
TRACK_MIN_WORDS = 8
TRACK_MIN_DAYS = 14

def source_block(cur: Any, site_url: str | None) -> dict[str, Any]:
    """Where each website's AI figures come from, counted over the selection.

    `api` websites have days the sync fetched; `upload_only` have days from an
    uploaded file and none from the sync; `none` have neither. `from` and
    `through` are the first and last day the sync has fetched.
    """
    cur.execute(
        f"""
        SELECT COUNT(*)                                             AS websites,
               COUNT(*) FILTER (WHERE x.api_days > 0)               AS api,
               COUNT(*) FILTER (WHERE x.api_days = 0 AND x.days > 0) AS upload_only,
               MIN(x.api_from)                                      AS api_from,
               MAX(x.api_through)                                   AS api_through
          FROM (
            SELECT s.site_url,
                   COUNT(g.date)                                    AS days,
                   COUNT(g.date) FILTER (WHERE g.source = 'api')    AS api_days,
                   MIN(g.date) FILTER (WHERE g.source = 'api')      AS api_from,
                   MAX(g.date) FILTER (WHERE g.source = 'api')      AS api_through
              FROM gsc_sites s
              LEFT JOIN gsc_genai_daily g ON g.site_url = s.site_url
             WHERE {_scope('s', site_url)}
          GROUP BY s.site_url
          ) x
        """, {"site": site_url})
    row = cur.fetchone() or {}
    websites, api, upload_only = (int(row.get(k) or 0) for k in ("websites", "api", "upload_only"))
    return {
        "websites": websites, "api": api, "upload_only": upload_only,
        "none": max(0, websites - api - upload_only),
        "from": _iso(row.get("api_from")), "through": _iso(row.get("api_through")),
    }


# What a page's reading turns on.
HIGH_SHARE = 0.40    # this much of a page's impressions inside AI answers is "mostly"
SOME_SHARE = 0.15    # below this, AI is a small part of how the page is seen
DROP = -0.10         # clicks down by this much on a year earlier is a fall
RANK_FELL = 1.0      # average position worse by this many places is a ranking fall

_DEFAULTS = {s["slug"]: s["pattern"] for s in DEFAULT_SEGMENTS}

# The six groups, in the order the page lists them. A group with `segment`
# uses the operator's own pattern for that built-in group when there is one,
# so this page and the group tiles under it agree. `prompt` marks the groups
# that go into "searches that read like prompts".
GROUPS: list[dict[str, Any]] = [
    {
        "id": "long", "prompt": True,
        "label": "Long, spoken-style (10 words or more)",
        "what": "Full sentences nobody types into a search box. The clearest sign of someone talking to AI Mode.",
        "pattern": r"^(\S+\s+){9,}\S+$",
    },
    {
        "id": "followup", "prompt": True,
        "label": "Follow-up replies",
        "what": ("Fragments that only make sense as the second turn of a conversation. "
                 "Google logs each follow-up in AI Mode as a new search."),
        "pattern": (
            r"^(and|but|ok|okay|also|what about|how about|why not|make it|same (but|for)"
            r"|tell me more|give me more|show me more|explain (that|this|it)|what else"
            r"|any other|which one|the (first|second|third|last) one"
            r"|now (do|show|give|make|tell|list|compare))\y"
        ),
    },
    {
        "id": "instructions", "prompt": True, "segment": "prompt-verbs",
        "label": "Instructions to an assistant",
        "what": ("Searches that start with a task word such as write, compare, summarise or act as. "
                 "The person wants an answer built for them, not a page."),
    },
    {
        "id": "questions", "prompt": False, "segment": "questions",
        "label": "Questions",
        "what": ("Searches that open with who, what, how, can, should and similar. Common in classic "
                 "search too, so this is the widest and least certain group."),
    },
    {
        "id": "comparisons", "prompt": False, "segment": "comparisons",
        "label": "Comparisons (best, vs, compared to)",
        "what": "People weighing options. These are the searches most likely to get an AI summary above your result.",
    },
    {
        "id": "tracking", "prompt": False,
        "label": "Likely tracking tools",
        "what": ("Long searches repeated about the same number of times every day and never clicked. These are "
                 "almost certainly software checking AI answers, not people. They also show which prompts "
                 "someone in your market is monitoring."),
    },
]


def _change(now: Any, before: Any) -> float | None:
    """Relative change, or None when there is nothing to compare with."""
    if now is None or not before:
        return None
    return round((float(now) - float(before)) / float(before), 4)


def _rate(clicks: Any, impressions: Any) -> float | None:
    return round(float(clicks) / float(impressions), 6) if impressions else None


def patterns(cur: Any) -> dict[str, str]:
    """The pattern each wording group uses. Tracking tools has none."""
    cur.execute("SELECT slug, pattern FROM gsc_segments WHERE slug = ANY(%(slugs)s)",
                {"slugs": [g["segment"] for g in GROUPS if g.get("segment")]})
    saved = {r["slug"]: r["pattern"] for r in cur.fetchall() if (r.get("pattern") or "").strip()}
    out: dict[str, str] = {}
    for g in GROUPS:
        if g.get("segment"):
            out[g["id"]] = saved.get(g["segment"]) or _DEFAULTS[g["segment"]]
        elif g.get("pattern"):
            out[g["id"]] = g["pattern"]
    return out


# ── Google's own figures ─────────────────────────────────────────────────────


def google_block(cur: Any, site_url: str | None) -> dict[str, Any]:
    """Times shown in AI answers and clicks from them: the 28 days up to the
    last day held, the 28 before, and all search over the same 28.

    `imported` means "there are figures", however they arrived; the name is
    from when an upload was the only way. `source` is 'api' when the sync
    fetched any of the 28 days, else 'import'."""
    params: dict[str, Any] = {"site": site_url}
    cur.execute(f"SELECT MAX(g.date) AS last FROM gsc_genai_daily g WHERE {_scope('g', site_url)}", params)
    through = (cur.fetchone() or {}).get("last")
    if through is None:
        return {"imported": False, "through": None}
    start = through - dt.timedelta(days=PERIOD - 1)
    params.update(start=start, through=through, before=start - dt.timedelta(days=PERIOD))
    cur.execute(
        f"""
        SELECT COALESCE(SUM(g.impressions) FILTER (WHERE g.date >= %(start)s), 0) AS impressions,
               COALESCE(SUM(g.clicks)      FILTER (WHERE g.date >= %(start)s), 0) AS clicks,
               SUM(g.impressions) FILTER (WHERE g.date < %(start)s)               AS previous_impressions,
               SUM(g.clicks)      FILTER (WHERE g.date < %(start)s)               AS previous_clicks,
               COUNT(*) FILTER (WHERE g.date >= %(start)s AND g.source = 'api')   AS api_days
          FROM gsc_genai_daily g
         WHERE {_scope('g', site_url)} AND g.date >= %(before)s AND g.date <= %(through)s
        """, params)
    ai = cur.fetchone() or {}
    cur.execute(
        f"""
        SELECT COALESCE(SUM(d.impressions), 0) AS impressions, COALESCE(SUM(d.clicks), 0) AS clicks
          FROM gsc_daily d
         WHERE {_scope('d', site_url)} AND d.date BETWEEN %(start)s AND %(through)s
        """, params)
    everything = cur.fetchone() or {}
    return {
        "imported": True, "through": _iso(through), "from": _iso(start),
        "source": "api" if int(ai.get("api_days") or 0) else "import",
        "impressions": int(ai["impressions"]), "clicks": int(ai["clicks"]),
        "previous_impressions": int(ai["previous_impressions"]) if ai["previous_impressions"] is not None else None,
        "impressions_change": _change(ai["impressions"], ai["previous_impressions"]),
        "ctr": _rate(ai["clicks"], ai["impressions"]),
        "all_ctr": _rate(everything.get("clicks"), everything.get("impressions")),
    }


def import_block(cur: Any, site_url: str | None, today: dt.date) -> dict[str, Any]:
    """When the Generative AI report was last uploaded and what it covers."""
    cur.execute(
        f"""
        SELECT i.imported_at, i.date_min, i.date_max
          FROM gsc_imports i
         WHERE i.kind = 'genai' AND {_scope('i', site_url)}
      ORDER BY i.imported_at DESC
         LIMIT 1
        """, {"site": site_url})
    row = cur.fetchone()
    if not row:
        return {"imported": False}
    at = row["imported_at"].date() if isinstance(row["imported_at"], dt.datetime) else row["imported_at"]
    return {
        "imported": True, "imported_on": _iso(at), "days_ago": (today - at).days if at else None,
        "covers_from": _iso(row["date_min"]), "covers_to": _iso(row["date_max"]),
    }


# ── The chart ────────────────────────────────────────────────────────────────


def index_weeks(weeks: list[dict[str, Any]]) -> dict[str, Any]:
    """Set both lines to 100 in the first week that has a whole week of each.

    `weeks` are whole weeks of all search, oldest first, each with `all` and
    `ai` (None where the import does not cover the whole week). With no AI
    week at all, all search alone is indexed from its first week.
    """
    base = next((w for w in weeks if w.get("ai") and w.get("all")), None)
    has_ai = base is not None
    if base is None:
        base = next((w for w in weeks if w.get("all")), None)
    out = []
    for w in weeks:
        before_base = base is not None and w["week"] < base["week"]
        out.append({
            "week": w["week"], "all": w.get("all"), "ai": w.get("ai"),
            "all_index": None if base is None or before_base or not w.get("all") else round(100.0 * w["all"] / base["all"], 1),
            "ai_index": None if not has_ai or before_base or w.get("ai") is None else round(100.0 * w["ai"] / base["ai"], 1),
        })
    return {"base_week": base["week"] if base else None, "has_ai": has_ai, "weeks": out}


def trend_block(cur: Any, site_url: str | None, end: dt.date) -> dict[str, Any]:
    """Weekly impressions, AI answers and all search, whole weeks only."""
    monday = end - dt.timedelta(days=end.weekday())           # the week `end` falls in
    first = monday - dt.timedelta(weeks=TREND_WEEKS)
    params = {"site": site_url, "first": first, "end": end}

    def weekly(table: str, alias: str) -> dict[dt.date, int]:
        cur.execute(
            f"""
            SELECT date_trunc('week', {alias}.date)::date AS week, SUM({alias}.impressions) AS impressions,
                   COUNT(DISTINCT {alias}.date) AS days
              FROM {table} {alias}
             WHERE {_scope(alias, site_url)} AND {alias}.date >= %(first)s AND {alias}.date <= %(end)s
          GROUP BY 1
            """, params)
        return {r["week"]: int(r["impressions"] or 0) for r in cur.fetchall() if int(r["days"]) == 7}

    everything, ai = weekly("gsc_daily", "d"), weekly("gsc_genai_daily", "g")
    weeks = [{"week": _iso(w), "all": everything[w], "ai": ai.get(w)} for w in sorted(everything)][-TREND_WEEKS:]
    return index_weeks(weeks)


# ── Searches that read like prompts ──────────────────────────────────────────


def _examples(rows: list[dict[str, Any]]) -> dict[str, Any]:
    first = rows[0] if rows else {}
    impressions, clicks = int(first.get("total_impressions") or 0), int(first.get("total_clicks") or 0)
    return {
        "searches": int(first.get("searches") or 0), "impressions": impressions, "clicks": clicks,
        "ctr": _rate(clicks, impressions),
        "examples": [{"query": r["query"], "impressions": int(r["impressions"]), "clicks": int(r["clicks"])} for r in rows],
    }


def groups_block(cur: Any, site_url: str | None, end: dt.date, pats: dict[str, str]) -> list[dict[str, Any]]:
    """Each group over the last 28 days: how many searches, their impressions
    and clicks, and the biggest few as examples."""
    params: dict[str, Any] = {"site": site_url, "start": end - dt.timedelta(days=PERIOD - 1), "end": end, "n": EXAMPLES}
    tail = """
        SELECT query, impressions, clicks, COUNT(*) OVER () AS searches,
               SUM(impressions) OVER () AS total_impressions, SUM(clicks) OVER () AS total_clicks
          FROM m
      ORDER BY impressions DESC, query
         LIMIT %(n)s
    """
    out = []
    for g in GROUPS:
        if g["id"] == "tracking":
            cur.execute(
                f"""
                WITH d AS (
                    SELECT q.query, q.date, SUM(q.impressions) AS impressions, SUM(q.clicks) AS clicks
                      FROM gsc_query_daily q
                     WHERE {_scope('q', site_url)} AND q.date BETWEEN %(start)s AND %(end)s
                       AND q.query ~ %(long)s
                  GROUP BY q.query, q.date
                ), m AS (
                    SELECT query, SUM(impressions) AS impressions, SUM(clicks) AS clicks
                      FROM d
                  GROUP BY query
                    HAVING COUNT(*) >= %(days)s AND SUM(clicks) = 0
                       AND MAX(impressions) <= GREATEST(MIN(impressions) * 1.5, MIN(impressions) + 2)
                )
                """ + tail,
                {**params, "long": rf"^(\S+\s+){{{TRACK_MIN_WORDS - 1},}}\S+$", "days": TRACK_MIN_DAYS})
        else:
            cur.execute(
                f"""
                WITH m AS (
                    SELECT q.query, SUM(q.impressions) AS impressions, SUM(q.clicks) AS clicks
                      FROM gsc_query_daily q
                     WHERE {_scope('q', site_url)} AND q.date BETWEEN %(start)s AND %(end)s
                       AND q.query ~* %(pattern)s
                  GROUP BY q.query
                )
                """ + tail,
                {**params, "pattern": pats[g["id"]]})
        out.append({"id": g["id"], "label": g["label"], "what": g["what"], **_examples(cur.fetchall())})
    return out


def prompts_block(cur: Any, site_url: str | None, end: dt.date, pats: dict[str, str]) -> dict[str, Any]:
    """Searches in the long, follow-up or instruction groups, each counted
    once, in the last 28 days and in the 28 before."""
    wanted = [pats[g["id"]] for g in GROUPS if g["prompt"]]
    start = end - dt.timedelta(days=PERIOD - 1)
    cur.execute(
        f"""
        SELECT COUNT(DISTINCT q.query) FILTER (WHERE q.date >= %(start)s) AS searches,
               COUNT(DISTINCT q.query) FILTER (WHERE q.date <  %(start)s) AS previous
          FROM gsc_query_daily q
         WHERE {_scope('q', site_url)} AND q.date BETWEEN %(before)s AND %(end)s
           AND q.query ~* ANY(%(patterns)s)
        """,
        {"site": site_url, "start": start, "before": start - dt.timedelta(days=PERIOD), "end": end, "patterns": wanted})
    row = cur.fetchone() or {}
    return {"searches": int(row.get("searches") or 0), "previous": int(row.get("previous") or 0)}


def hidden_block(cur: Any, site_url: str | None, end: dt.date) -> dict[str, Any]:
    """The share of impressions that come from searches Google does not name."""
    params = {"site": site_url, "start": end - dt.timedelta(days=PERIOD - 1), "end": end}
    cur.execute(f"""SELECT COALESCE(SUM(d.impressions), 0) AS n FROM gsc_daily d
                     WHERE {_scope('d', site_url)} AND d.date BETWEEN %(start)s AND %(end)s""", params)
    total = int((cur.fetchone() or {}).get("n") or 0)
    cur.execute(f"""SELECT COALESCE(SUM(q.impressions), 0) AS n FROM gsc_query_daily q
                     WHERE {_scope('q', site_url)} AND q.date BETWEEN %(start)s AND %(end)s""", params)
    named = min(int((cur.fetchone() or {}).get("n") or 0), total)
    return {"total": total, "named": named, "share": round(1 - named / total, 4) if total else None}


# ── Pages Google's AI shows ──────────────────────────────────────────────────


def reading(share: float | None, clicks_change: float | None, position_change: float | None) -> tuple[str, str]:
    """(kind, sentence) for one page. `share` is the part of the page's
    impressions that were inside AI answers; `clicks_change` is clicks against
    the same dates a year earlier; `position_change` is how many places the
    average position moved (above zero is worse). Kinds: ai, part, rank,
    other, good, quiet, unknown."""
    if share is None:
        return "unknown", "No ordinary figures stored for this page in these dates"
    if clicks_change is None:
        if share >= HIGH_SHARE:
            return "unknown", "Mostly seen inside AI answers. No clicks a year earlier to compare"
        return "unknown", "No clicks a year earlier to compare"
    fell = position_change is not None and position_change >= RANK_FELL
    if clicks_change <= DROP:
        if share >= HIGH_SHARE:
            return "ai", "Read inside the AI answer instead of visited"
        if share >= SOME_SHARE:
            return "part", "AI is part of it, and ranking fell too" if fell else "AI is part of it"
        if fell:
            return "rank", "Not an AI effect: ranking fell"
        return "other", "Clicks fell, and little of this page is seen in AI answers"
    if share >= SOME_SHARE:
        return "good", "Cited often and still clicked"
    return "quiet", "Rarely in AI answers, clicks holding"


def pages_block(cur: Any, site_url: str | None) -> dict[str, Any]:
    """Pages shown in Google's AI answers, each set against its ordinary
    figures for the same dates and its clicks a year earlier.

    A website the sync has fetched page rows for (gsc_genai_page_daily) is
    listed over the 28 days up to its last such day. A website with only an
    uploaded page list (gsc_genai_pages) is listed from its latest upload,
    over that file's own dates. `source` says which the list is made of:
    'api', 'import' or 'mixed'.
    """
    params: dict[str, Any] = {"site": site_url, "n": PAGE_LIMIT, "span": PERIOD - 1}
    cur.execute(
        f"""
        WITH last AS (
            SELECT d.site_url, MAX(d.date) AS through
              FROM gsc_genai_page_daily d WHERE {_scope('d', site_url)} GROUP BY d.site_url
        ),
        latest AS (
            SELECT p.site_url, MAX(p.snapshot_date) AS snapshot_date
              FROM gsc_genai_pages p
             WHERE {_scope('p', site_url)} AND p.site_url NOT IN (SELECT site_url FROM last)
          GROUP BY p.site_url
        )
        SELECT x.* FROM (
            SELECT d.site_url, NULL::date AS snapshot_date, MAX(d.page) AS page,
                   SUM(d.impressions) AS impressions, SUM(d.clicks) AS clicks,
                   l.through - %(span)s AS lo, l.through AS hi
              FROM gsc_genai_page_daily d JOIN last l ON l.site_url = d.site_url
             WHERE d.date BETWEEN l.through - %(span)s AND l.through
          GROUP BY d.site_url, d.page_hash, l.through
            UNION ALL
            SELECT p.site_url, p.snapshot_date, p.page, p.impressions, p.clicks, NULL::date, NULL::date
              FROM gsc_genai_pages p JOIN latest l ON l.site_url = p.site_url AND l.snapshot_date = p.snapshot_date
        ) x
      ORDER BY x.impressions DESC, x.page
         LIMIT %(n)s
        """, params)
    listed = cur.fetchall()
    if not listed:
        return {"imported": False, "rows": []}

    # The dates each site's list covers. From the sync: the 28 days above.
    # From an upload: its last import's dates, or failing that the days of AI
    # figures held for it.
    ranges: dict[str, tuple[dt.date, dt.date] | None] = {
        r["site_url"]: (r["lo"], r["hi"]) for r in listed if r["hi"] is not None}
    for site in {r["site_url"] for r in listed} - set(ranges):
        cur.execute(
            """
            SELECT COALESCE((SELECT i.date_min FROM gsc_imports i WHERE i.kind = 'genai' AND i.site_url = %(s)s
                               AND i.date_min IS NOT NULL ORDER BY i.imported_at DESC LIMIT 1),
                            (SELECT MIN(g.date) FROM gsc_genai_daily g WHERE g.site_url = %(s)s)) AS lo,
                   COALESCE((SELECT i.date_max FROM gsc_imports i WHERE i.kind = 'genai' AND i.site_url = %(s)s
                               AND i.date_max IS NOT NULL ORDER BY i.imported_at DESC LIMIT 1),
                            (SELECT MAX(g.date) FROM gsc_genai_daily g WHERE g.site_url = %(s)s)) AS hi
            """, {"s": site})
        row = cur.fetchone() or {}
        ranges[site] = (row["lo"], row["hi"]) if row.get("lo") and row.get("hi") else None

    ordinary: dict[tuple[str, str], dict[str, Any]] = {}
    for site, span in ranges.items():
        if span is None:
            continue
        lo, hi = span
        cur.execute(
            """
            SELECT pd.page,
                   SUM(pd.impressions) FILTER (WHERE pd.date >= %(lo)s)               AS impressions,
                   SUM(pd.clicks)      FILTER (WHERE pd.date >= %(lo)s)               AS clicks,
                   SUM(pd.position * pd.impressions) FILTER (WHERE pd.date >= %(lo)s) AS weighted,
                   SUM(pd.impressions) FILTER (WHERE pd.date <= %(yhi)s)              AS y_impressions,
                   SUM(pd.clicks)      FILTER (WHERE pd.date <= %(yhi)s)              AS y_clicks,
                   SUM(pd.position * pd.impressions) FILTER (WHERE pd.date <= %(yhi)s) AS y_weighted
              FROM gsc_page_daily pd
             WHERE pd.site_url = %(s)s AND pd.page = ANY(%(pages)s)
               AND (pd.date BETWEEN %(lo)s AND %(hi)s OR pd.date BETWEEN %(ylo)s AND %(yhi)s)
          GROUP BY pd.page
            """,
            {"s": site, "pages": [r["page"] for r in listed if r["site_url"] == site], "lo": lo, "hi": hi,
             "ylo": lo - dt.timedelta(days=YEAR), "yhi": hi - dt.timedelta(days=YEAR)})
        for row in cur.fetchall():
            ordinary[(site, row["page"])] = row

    rows = []
    for r in listed:
        o = ordinary.get((r["site_url"], r["page"])) or {}
        every = int(o["impressions"]) if o.get("impressions") else None
        ai = int(r["impressions"])
        share = round(min(1.0, ai / every), 4) if every else None
        clicks = int(o["clicks"]) if o.get("clicks") is not None else None
        year_ago = int(o["y_clicks"]) if o.get("y_impressions") else None     # None: the page was not stored then
        change = _change(clicks, year_ago) if year_ago else None
        position = float(o["weighted"]) / every if every and o.get("weighted") is not None else None
        y_position = (float(o["y_weighted"]) / float(o["y_impressions"])
                      if o.get("y_impressions") and o.get("y_weighted") is not None else None)
        moved = round(position - y_position, 2) if position is not None and y_position is not None else None
        kind, sentence = reading(share, change, moved)
        rows.append({
            "site_url": r["site_url"], "page": r["page"], "ai_impressions": ai, "ai_clicks": int(r["clicks"]),
            "all_impressions": every, "share": share, "clicks": clicks, "clicks_year_ago": year_ago,
            "clicks_change": change, "position": round(position, 1) if position is not None else None,
            "position_change": moved, "reading_kind": kind, "reading": sentence,
        })
    spans = [s for s in ranges.values() if s]
    kinds = {"api" if r["hi"] is not None else "import" for r in listed}
    snapshots = [r["snapshot_date"] for r in listed if r["snapshot_date"] is not None]
    return {
        "imported": True, "rows": rows, "source": kinds.pop() if len(kinds) == 1 else "mixed",
        "from": _iso(min(s[0] for s in spans)) if spans else None,
        "to": _iso(max(s[1] for s in spans)) if spans else None,
        "snapshot": _iso(max(snapshots)) if snapshots else None,
        "thresholds": {"high_share": HIGH_SHARE, "some_share": SOME_SHARE, "drop": DROP, "rank_fell": RANK_FELL},
    }


# ── The page ─────────────────────────────────────────────────────────────────


def build_ai(site_url: str | None = None, today: dt.date | None = None) -> dict[str, Any]:
    """Everything the AI widget draws, for one property or all enabled."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(f"SELECT MAX(d.date) AS last FROM gsc_daily d WHERE {_scope('d', site_url)}", {"site": site_url})
        end = (cur.fetchone() or {}).get("last")
        if end is None:
            return {"site_url": site_url, "empty": True, "last_date": None}
        pats = patterns(cur)
        return {
            "site_url": site_url, "empty": False, "last_date": end.isoformat(),
            "period_days": PERIOD, "from": (end - dt.timedelta(days=PERIOD - 1)).isoformat(), "to": end.isoformat(),
            "google": google_block(cur, site_url),
            "last_import": import_block(cur, site_url, today),
            "ai_source": source_block(cur, site_url),
            "trend": trend_block(cur, site_url, end),
            "prompts": prompts_block(cur, site_url, end, pats),
            "hidden": hidden_block(cur, site_url, end),
            "groups": groups_block(cur, site_url, end, pats),
            "pages": pages_block(cur, site_url),
            "tracking_rule": {"min_words": TRACK_MIN_WORDS, "min_days": TRACK_MIN_DAYS},
        }
