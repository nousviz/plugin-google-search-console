"""
src/google_search_console_changes.py — the Changes tab: what the operator
changed on a page, and whether it worked.

Same shape as the overview and opportunities modules: one read-only query per
block and `build_changes` to assemble them, plus the two writes (log, delete).

The verdicts are computed on read from gsc_page_daily and never stored, so a
day that arrives late, or a revised one, changes the answer the next time the
page is opened instead of leaving a stale one behind.

Reference: PLAN.md "v0.9.0".
"""

from __future__ import annotations

import datetime as dt
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_pg_conn, DictCursor

from google_search_console_overview import YEAR, _iso, _metrics, _scope, notes_for
from google_search_console_query_pages import competing_pages
from google_search_console_store import text_hash

WINDOW = 28          # days compared each side of a change
SEASON = 91          # days compared year on year for pages losing clicks
MAX_NOTE = 500
MAX_PAGE = 2000      # same cap the sync applies before hashing a page
LIST_LIMIT = 100
SERIES_FOR = 40      # the newest changes carry their daily series

# A difference smaller than this is never called a win or a loss.
MIN_CHANGE = 0.10
# Year on year, a page is "losing" at this fall or more, from this many clicks.
LOSING_FALL = 0.20
LOSING_MIN_CLICKS = 30

KINDS: dict[str, str] = {
    "title": "Title and description",
    "content": "Content",
    "images": "Images",
    "links": "Internal links",
    "schema": "Structured data",
    "other": "Something else",
}


class ChangeError(ValueError):
    """Something the operator typed cannot be logged. The message is shown."""


# ── Writes ──────────────────────────────────────────────────────────────────


def resolve_page(cur: Any, site_url: str, page: str) -> str:
    """The stored address a typed page refers to.

    Accepts a full address or a path ("/guides/boots"). Only a page with
    stored data can be logged: a before-and-after needs a before. A path is
    matched against the stored addresses with the scheme and host removed,
    with and without a trailing slash; when several match, the one with the
    most clicks wins.
    """
    typed = (page or "").strip()[:MAX_PAGE]
    if not typed:
        raise ChangeError("Give the page's address or its path, for example /guides/boots.")
    if typed.lower().startswith(("http://", "https://")):
        cur.execute(
            "SELECT page FROM gsc_page_daily WHERE site_url = %s AND page_hash = %s LIMIT 1",
            (site_url, text_hash(typed)),
        )
        row = cur.fetchone()
        if row:
            return row["page"]
        raise ChangeError("No search data is stored for that address on this website. Check it against the Explorer's page list.")
    if not typed.startswith("/"):
        raise ChangeError("Give a full address starting with https:// or a path starting with /.")
    bare = typed.rstrip("/") or "/"
    cur.execute(
        """
        SELECT p.page, SUM(p.clicks) AS clicks
        FROM gsc_page_daily p
        WHERE p.site_url = %s
          AND rtrim(regexp_replace(p.page, '^https?://[^/]+', ''), '/') = %s
        GROUP BY p.page
        ORDER BY SUM(p.clicks) DESC, p.page
        LIMIT 1
        """,
        (site_url, "" if bare == "/" else bare),
    )
    row = cur.fetchone()
    if row:
        return row["page"]
    raise ChangeError("No search data is stored for a page with that path on this website.")


def add_change(site_url: str, page: str, changed_on: str, kind: str, note: str = "",
               today: dt.date | None = None) -> dict[str, Any]:
    """Log one change. Raises ChangeError with a message for the operator."""
    today = today or dt.date.today()
    if kind not in KINDS:
        raise ChangeError("Pick what changed from the list.")
    try:
        when = dt.date.fromisoformat(str(changed_on)[:10])
    except ValueError:
        raise ChangeError("Give the date as YYYY-MM-DD.") from None
    if when > today:
        raise ChangeError("The date is in the future. Log a change once it is live.")
    note = " ".join(str(note or "").split())[:MAX_NOTE]

    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute("SELECT 1 AS ok FROM gsc_sites WHERE site_url = %s", (site_url,))
        if not cur.fetchone():
            raise ChangeError("Pick a website first.")
        stored = resolve_page(cur, site_url, page)
        cur.execute(
            """
            INSERT INTO gsc_changes (site_url, page, page_hash, changed_on, kind, note)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (site_url, stored, text_hash(stored), when, kind, note),
        )
        new_id = cur.fetchone()["id"]
        conn.commit()
    return {"id": int(new_id), "site_url": site_url, "page": stored, "changed_on": when.isoformat(),
            "kind": kind, "note": note}


def delete_change(change_id: int) -> bool:
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM gsc_changes WHERE id = %s RETURNING id", (change_id,))
        gone = cur.fetchone() is not None
        conn.commit()
    return gone


# ── Before and after ────────────────────────────────────────────────────────


def _window(days: list[dict[str, Any]]) -> dict[str, Any]:
    clicks = sum(d["clicks"] for d in days)
    impressions = sum(d["impressions"] for d in days)
    weighted = sum(d["position"] * d["impressions"] for d in days)
    figures = _metrics(clicks, impressions, weighted if impressions else None)
    return {**figures, "days": len(days), "clicks_per_day": round(clicks / len(days), 2) if days else None}


def weekly_swing(days: list[dict[str, Any]]) -> float:
    """How much a page's weekly clicks vary by themselves: the standard
    deviation of the weekly totals over their mean, from whole weeks only."""
    weeks = [sum(d["clicks"] for d in days[i:i + 7]) for i in range(0, len(days) - 6, 7)]
    if len(weeks) < 2:
        return 0.0
    mean = statistics.fmean(weeks)
    return round(statistics.pstdev(weeks) / mean, 4) if mean else 0.0


def judge(before: dict[str, Any], after: dict[str, Any], swing: float) -> dict[str, Any]:
    """Result and one-line reading for a change, from the two periods.

    A result needs the full 28 days after. "No clear change" covers any
    difference smaller than 10% or than the page's own week-to-week swing,
    whichever is larger. The reading names the likely cause in the order a
    drop is usually diagnosed: ranking, then click rate, then demand.
    """
    if after["days"] < WINDOW:
        left = WINDOW - after["days"]
        return {"result": "early", "label": f"Too early, {after['days']} of {WINDOW} days",
                "change": None, "threshold": None,
                "reading": f"{left} more {'day is' if left == 1 else 'days are'} needed before the two periods can be compared fairly."}

    a, b = before["clicks_per_day"] or 0.0, after["clicks_per_day"] or 0.0
    threshold = max(MIN_CHANGE, swing)
    if not a and not b:
        return {"result": "flat", "label": "No clear change", "change": 0.0, "threshold": threshold,
                "reading": "The page had no clicks in either period."}
    change = (b - a) / a if a else 1.0
    if abs(change) < threshold:
        why = (
            f"this page's usual week-to-week swing of {swing * 100:.0f}%" if swing > MIN_CHANGE
            else "10%, too small to tell from noise"
        )
        return {"result": "flat", "label": "No clear change", "change": round(change, 4), "threshold": threshold,
                "reading": f"Clicks a day moved by {change * 100:+.0f}%, which is smaller than {why}."}

    result = "better" if change > 0 else "worse"
    reading = "Clicks moved without one clear cause in position, click rate or demand."
    pos_a, pos_b = before["position"], after["position"]
    ctr_a, ctr_b = before["ctr"], after["ctr"]
    if pos_a is not None and pos_b is not None and abs(pos_b - pos_a) >= 1:
        reading = f"Position went from {pos_a:.1f} to {pos_b:.1f} and clicks followed."
    elif ctr_a and ctr_b is not None and abs(ctr_b - ctr_a) / ctr_a >= 0.15:
        reading = (f"Click rate went from {ctr_a * 100:.1f}% to {ctr_b * 100:.1f}% while position held, "
                   "so the change to the page is the likely cause.")
    elif before["impressions"] and abs(after["impressions"] - before["impressions"]) / before["impressions"] >= 0.15:
        moved = (after["impressions"] - before["impressions"]) / before["impressions"] * 100
        reading = (f"Impressions moved by {moved:+.0f}% while position and click rate held: "
                   "demand changed, not the page.")
    return {"result": result, "label": "Better" if result == "better" else "Worse",
            "change": round(change, 4), "threshold": threshold, "reading": reading}


def before_after(cur: Any, change: dict[str, Any], last_stored: dt.date | None,
                 with_series: bool = True) -> dict[str, Any]:
    """The 28 days each side of one change, for its page."""
    when = change["changed_on"]
    first = when - dt.timedelta(days=WINDOW)
    last = when + dt.timedelta(days=WINDOW - 1)
    if last_stored is not None:
        last = min(last, last_stored)
    cur.execute(
        """
        SELECT p.date, p.clicks, p.impressions, p.position
        FROM gsc_page_daily p
        WHERE p.site_url = %s AND p.page_hash = %s AND p.date BETWEEN %s AND %s
        """,
        (change["site_url"], change["page_hash"], first, last),
    )
    got = {r["date"]: r for r in cur.fetchall()}
    # A day with no row is a day the page was not shown: zero, not missing.
    days = []
    day = first
    while day <= last:
        row = got.get(day)
        days.append({
            "date": day, "after": day >= when,
            "clicks": int(row["clicks"]) if row else 0,
            "impressions": int(row["impressions"]) if row else 0,
            "position": float(row["position"]) if row else 0.0,
        })
        day += dt.timedelta(days=1)
    before = _window([d for d in days if not d["after"]])
    after = _window([d for d in days if d["after"]])
    swing = weekly_swing([d for d in days if not d["after"]])
    out = {"before": before, "after": after, "swing": swing, **judge(before, after, swing)}
    if with_series:
        out["series"] = [{"date": d["date"].isoformat(), "clicks": d["clicks"], "after": d["after"]} for d in days]
    return out


def list_changes(cur: Any, site_url: str | None) -> list[dict[str, Any]]:
    cur.execute(
        f"""
        SELECT c.id, c.site_url, c.page, c.page_hash, c.changed_on, c.kind, c.note
        FROM gsc_changes c
        WHERE {_scope('c', site_url)}
        ORDER BY c.changed_on DESC, c.id DESC
        LIMIT %(limit)s
        """,
        {"site": site_url, "limit": LIST_LIMIT},
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.execute(
        f"SELECT d.site_url, MAX(d.date) AS last FROM gsc_daily d WHERE {_scope('d', site_url)} GROUP BY d.site_url",
        {"site": site_url},
    )
    last = {r["site_url"]: r["last"] for r in cur.fetchall()}
    out = []
    for i, row in enumerate(rows):
        out.append({
            "id": int(row["id"]), "site_url": row["site_url"], "page": row["page"],
            "changed_on": row["changed_on"].isoformat(), "kind": row["kind"],
            "kind_label": KINDS.get(row["kind"], row["kind"]), "note": row["note"],
            **before_after(cur, row, last.get(row["site_url"]), with_series=i < SERIES_FOR),
        })
    return out


# ── Pages losing clicks ─────────────────────────────────────────────────────

_NEXT_STEP = {
    "Ranking fell": "Compare the page with what now ranks above it, and check for a change you made around the drop.",
    "Fewer people searching": "Nothing is wrong with the page. Check Google Trends before touching it.",
    "Seen as often, clicked less": "Ranking held. Look at the title and description, and at whether an AI answer now sits above the result.",
    "No single cause": "Position, demand and click rate each moved a little. Open the page in the Explorer.",
}


def losing_cause(now: dict[str, Any], then: dict[str, Any]) -> str:
    if now["position"] is not None and then["position"] is not None and now["position"] - then["position"] >= 1:
        return "Ranking fell"
    if then["impressions"] and (now["impressions"] - then["impressions"]) / then["impressions"] <= -0.15:
        return "Fewer people searching"
    if then["ctr"] and now["ctr"] is not None and (now["ctr"] - then["ctr"]) / then["ctr"] <= -0.15:
        return "Seen as often, clicked less"
    return "No single cause"


def losing_pages(cur: Any, site_url: str | None, end: dt.date, limit: int = 12) -> dict[str, Any]:
    """Pages well down on the same three months a year ago."""
    now = (end - dt.timedelta(days=SEASON - 1), end)
    then = (now[0] - dt.timedelta(days=YEAR), now[1] - dt.timedelta(days=YEAR))
    cur.execute(
        f"SELECT COUNT(DISTINCT p.date) AS days FROM gsc_page_daily p WHERE {_scope('p', site_url)} "
        "AND p.date BETWEEN %(a)s AND %(b)s",
        {"site": site_url, "a": then[0], "b": then[1]},
    )
    stored = int((cur.fetchone() or {}).get("days") or 0)
    base = {
        "from": now[0].isoformat(), "to": now[1].isoformat(),
        "then_from": then[0].isoformat(), "then_to": then[1].isoformat(),
        "then_days_stored": stored, "days": SEASON,
        "caution": notes_for(now[0], now[1], then)["caution"],
    }
    if stored < 0.9 * SEASON:
        return {**base, "enough": False, "pages": []}

    cur.execute(
        f"""
        WITH pages AS (
            SELECT MAX(p.page) AS page,
                   SUM(p.clicks)      FILTER (WHERE p.date >= %(na)s) AS c,
                   SUM(p.impressions) FILTER (WHERE p.date >= %(na)s) AS i,
                   SUM(p.position * p.impressions) FILTER (WHERE p.date >= %(na)s) AS pw,
                   SUM(p.clicks)      FILTER (WHERE p.date <= %(tb)s) AS c0,
                   SUM(p.impressions) FILTER (WHERE p.date <= %(tb)s) AS i0,
                   SUM(p.position * p.impressions) FILTER (WHERE p.date <= %(tb)s) AS pw0
            FROM gsc_page_daily p
            WHERE {_scope('p', site_url)}
              AND (p.date BETWEEN %(ta)s AND %(tb)s OR p.date BETWEEN %(na)s AND %(nb)s)
            GROUP BY p.site_url, p.page_hash
        )
        SELECT * FROM pages
        WHERE COALESCE(c0, 0) >= %(min)s AND COALESCE(c, 0) <= (1 - %(fall)s) * c0
        ORDER BY c0 - COALESCE(c, 0) DESC, page
        LIMIT %(limit)s
        """,
        {"site": site_url, "na": now[0], "nb": now[1], "ta": then[0], "tb": then[1],
         "min": LOSING_MIN_CLICKS, "fall": LOSING_FALL, "limit": limit},
    )
    pages = []
    for r in cur.fetchall():
        current, earlier = _metrics(r["c"], r["i"], r["pw"]), _metrics(r["c0"], r["i0"], r["pw0"])
        cause = losing_cause(current, earlier)
        pages.append({
            "page": r["page"], "clicks": current["clicks"], "clicks_then": earlier["clicks"],
            "change": round((current["clicks"] - earlier["clicks"]) / earlier["clicks"], 4),
            "impressions": current["impressions"], "impressions_then": earlier["impressions"],
            "ctr": current["ctr"], "ctr_then": earlier["ctr"],
            "position": current["position"], "position_then": earlier["position"],
            "cause": cause, "next": _NEXT_STEP[cause],
        })
    return {**base, "enough": True, "pages": pages}


# ── The page ────────────────────────────────────────────────────────────────


def build_changes(site_url: str | None = None) -> dict[str, Any]:
    """Everything the Changes widget draws, for one property or all enabled."""
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(f"SELECT MAX(p.date) AS last FROM gsc_page_daily p WHERE {_scope('p', site_url)}", {"site": site_url})
        end = (cur.fetchone() or {}).get("last")
        return {
            "site_url": site_url, "last_date": _iso(end), "window": WINDOW,
            "kinds": [{"value": k, "label": v} for k, v in KINDS.items()],
            "changes": list_changes(cur, site_url),
            "losing": losing_pages(cur, site_url, end) if end is not None else None,
            "competing": competing_pages(cur, site_url),
        }
