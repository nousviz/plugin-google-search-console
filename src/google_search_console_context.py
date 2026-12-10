"""
src/google_search_console_context.py — "Your context" on the Overview (v0.14.0).

Google supplies the numbers. Which pages earn money, what was changed and
when, what a click is worth: only the owner knows, and the plugin's lists
lean on it. This module says how much of that has been added, as one score
out of 100 made of five things worth twenty points each:

  brand        a brand pattern is set for the website           20 or 0
  money_pages  money pages named on the Onboarding tab          4 a page, 5 for all 20
  changes      changes logged in the last 90 days               4 a change, 5 for all 20
  ai_report    how recent Google's AI figures are               20 up to 10 days behind,
                                                                10 up to 35, else 0
               (since v0.17.0 the sync fetches them, so this
               one fills by itself; before, it took an upload)
  click_value  a value of a click                               20 for every page ("all"),
                                                                else 4 a page, 5 for all 20

It is a second score, next to the semantic score (which measures how well
the plugin explains its data): this one measures what the owner has added.
For "All websites" each thing is the average over the enabled websites.

`click_values` (the value-of-a-click answer) is also read here for the
Opportunities tab: one definition of "which value applies to this page".

Reference: PLAN.md "v0.14.0".
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

EACH = 20
PER_ITEM = 4            # points for one money page, one change, one page's click value
CHANGE_DAYS = 90
AI_FRESH_DAYS = 10
AI_BEHIND_DAYS = 35
EVERY_PAGE = "all"      # the page written for a value that applies to every page


def path_of(page: str) -> str:
    """An address or a path as a path with no # part and no last slash."""
    rest = page.strip().split("://", 1)[-1]
    path = rest[rest.find("/"):] if "/" in rest else "/"
    return path.split("#", 1)[0].rstrip("/")


def click_values(cur: Any, site_urls: list[str]) -> dict[str, dict[str, float]]:
    """Each website's values of a click: {website: {path: value}}, with the
    value for every page under EVERY_PAGE. A website with none is absent."""
    if not site_urls:
        return {}
    cur.execute("SELECT site_url, value FROM gsc_onboarding WHERE question_id = 'click_values' AND site_url = ANY(%s)", (site_urls,))
    out: dict[str, dict[str, float]] = {}
    for row in cur.fetchall():
        values: dict[str, float] = {}
        for item in row["value"] if isinstance(row["value"], list) else []:
            if not isinstance(item, dict):
                continue
            page, value = str(item.get("page") or "").strip(), item.get("value")
            if not page or not isinstance(value, (int, float)) or value <= 0:
                continue
            values[EVERY_PAGE if page.lower() == EVERY_PAGE else path_of(page)] = float(value)
        if values:
            out[row["site_url"]] = values
    return out


def value_for(values: dict[str, float] | None, page: str) -> tuple[float | None, str | None]:
    """(value, where it came from) for one page: its own value, else the one
    for every page, else nothing."""
    if not values:
        return None, None
    own = values.get(path_of(page))
    if own is not None:
        return own, "own"
    if EVERY_PAGE in values:
        return values[EVERY_PAGE], "all"
    return None, None


def _points(count: int) -> int:
    return min(EACH, PER_ITEM * max(0, count))


def ai_points(days_behind: int | None) -> int:
    if days_behind is None:
        return 0
    return EACH if days_behind <= AI_FRESH_DAYS else EACH // 2 if days_behind <= AI_BEHIND_DAYS else 0


def site_facts(cur: Any, site_url: str, today: dt.date) -> dict[str, Any]:
    """What one website's owner has added, as plain facts."""
    cur.execute("SELECT COALESCE(brand_pattern, '') <> '' AS brand FROM gsc_sites WHERE site_url = %s", (site_url,))
    brand = bool((cur.fetchone() or {}).get("brand"))
    cur.execute("SELECT value FROM gsc_onboarding WHERE site_url = %s AND question_id = 'money_pages'", (site_url,))
    row = cur.fetchone()
    money = len([p for p in (row["value"] if row and isinstance(row["value"], list) else []) if isinstance(p, str) and p.strip()])
    cur.execute("SELECT COUNT(*) AS n FROM gsc_changes WHERE site_url = %s AND changed_on > %s", (site_url, today - dt.timedelta(days=CHANGE_DAYS)))
    changes = int((cur.fetchone() or {}).get("n") or 0)
    cur.execute("SELECT MAX(date) AS through, COUNT(*) FILTER (WHERE source = 'api') AS api "
                "FROM gsc_genai_daily WHERE site_url = %s", (site_url,))
    ai_row = cur.fetchone() or {}
    through = ai_row.get("through")
    values = click_values(cur, [site_url]).get(site_url, {})
    return {"brand": brand, "money_pages": money, "changes": changes, "ai_through": through,
            "ai_from_sync": bool(ai_row.get("api")),
            "ai_days_behind": (today - through).days if through is not None else None,
            "value_all": EVERY_PAGE in values, "value_pages": len([k for k in values if k != EVERY_PAGE])}


def site_points(facts: dict[str, Any]) -> dict[str, int]:
    return {
        "brand": EACH if facts["brand"] else 0,
        "money_pages": _points(facts["money_pages"]),
        "changes": _points(facts["changes"]),
        "ai_report": ai_points(facts["ai_days_behind"]),
        "click_value": EACH if facts["value_all"] else _points(facts["value_pages"]),
    }


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _day(value: dt.date) -> str:
    return f"{value.day} {value.strftime('%b')}"


def _details(f: dict[str, Any]) -> dict[str, str]:
    """One sentence per thing for a single website: what is there, what is missing."""
    if f["ai_through"] is None:
        ai = "None yet. They arrive with the next sync, or import Google's report."
    elif f["ai_days_behind"] <= AI_FRESH_DAYS:
        ai = f"Covers up to {_day(f['ai_through'])}. Up to date." + (" Arrives with each sync." if f.get("ai_from_sync") else "")
    elif f.get("ai_from_sync"):
        ai = (f"Fetched up to {_day(f['ai_through'])}. {_plural(f['ai_days_behind'], 'day is', 'days are')} missing: "
              "check that syncs are running.")
    else:
        ai = f"Last import covers up to {_day(f['ai_through'])}. {_plural(f['ai_days_behind'], 'day is', 'days are')} missing."
    if f["value_all"]:
        value = "Set for every page" + (
            f", with {_plural(f['value_pages'], 'page that has its own', 'pages that have their own')}." if f["value_pages"] else ".")
    elif f["value_pages"]:
        value = f"{_plural(f['value_pages'], 'page has', 'pages have')} one. Five, or a value for every page, gives the full score."
    else:
        value = "None set. Without it, page value cannot be shown."
    return {
        "brand": "Set. Splits every report into brand and non-brand." if f["brand"]
                 else "Not set. Brand and non-brand searches are mixed together.",
        "money_pages": (f"{_plural(f['money_pages'], 'page', 'pages')} named." + ("" if f["money_pages"] >= 5 else " Five gives the full score."))
                       if f["money_pages"] else "None named. Lists that need them use your most-clicked pages instead.",
        "changes": (f"{f['changes']} in the last {CHANGE_DAYS} days. Each one gets a before and after."
                    if f["changes"] else f"None in the last {CHANGE_DAYS} days. A change you log gets a before and after."),
        "ai_report": ai,
        "click_value": value,
    }


ITEMS = [
    {"id": "brand", "label": "Brand terms", "action": "Edit terms", "tab": "properties"},
    {"id": "money_pages", "label": "Money pages", "action": "Name pages", "tab": "onboarding"},
    {"id": "changes", "label": "Changes logged", "action": "Log a change", "tab": "changes"},
    {"id": "ai_report", "label": "Google's AI figures", "action": "Import the latest", "tab": "imports"},
    {"id": "click_value", "label": "Value of a click", "action": "Add values", "tab": "onboarding"},
]


def context_block(cur: Any, site_url: str | None, today: dt.date | None = None) -> dict[str, Any]:
    """The score and its five things, for one website or all enabled."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if site_url:
        facts = site_facts(cur, site_url, today)
        points, details = site_points(facts), _details(facts)
        items = [{**i, "points": points[i["id"]], "of": EACH, "detail": details[i["id"]]} for i in ITEMS]
        if facts["ai_from_sync"]:
            # Nothing to import: the sync brings them. Point at the website's
            # sync status instead.
            items = [{**i, "action": "Check syncs", "tab": "properties"} if i["id"] == "ai_report" else i for i in items]
        return {"site_url": site_url, "score": sum(points.values()), "items": items}

    cur.execute("SELECT site_url FROM gsc_sites WHERE enabled ORDER BY site_url")
    sites = [r["site_url"] for r in cur.fetchall()]
    scored = [site_points(site_facts(cur, s, today)) for s in sites]
    items = []
    for i in ITEMS:
        got = [p[i["id"]] for p in scored]
        full = sum(1 for g in got if g >= EACH)
        some = sum(1 for g in got if 0 < g < EACH)
        detail = (f"Complete on {full} of {_plural(len(sites), 'website', 'websites')}"
                  + (f", started on {some} more." if some else ".")) if sites else "No website is switched on."
        items.append({**i, "points": round(sum(got) / len(got)) if got else 0, "of": EACH, "detail": detail})
    return {"site_url": None, "websites": len(sites), "score": sum(i["points"] for i in items), "items": items}
