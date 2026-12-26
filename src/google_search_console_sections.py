"""
src/google_search_console_sections.py — the Sections tab: which part of a
website moved, and whether it was one page or many.

A section is a name and a pattern matched against the page address, for one
website: "/blog/", "/reviews/", "/product/[^/]+/$".

HOW THIS DIFFERS FROM QUERY SEGMENTS
------------------------------------
Segments overlap on purpose (a search can be a question AND long). Sections
must not: someone reading "Blog 40%, Reviews 35%" expects the rest to be 25%.
So a page belongs to the first enabled section, in `priority` order, whose
pattern matches, and a built-in "Other" section with an empty pattern takes
whatever is left. Sections therefore always add up to the stored page total.

The consequence: changing, reordering, switching off or deleting one section
can move pages between all of a website's sections, so every write rebuilds
that website's whole rollup history in the same transaction. Readers never
see definitions and rollups disagree.

Same shape as the changes module: writes, one read-only query per block, and
`build_sections` to assemble them. What is said about a section ("one page",
"across the section") is `summarise`, a pure function over per-page figures,
so it is tested without a database.

Patterns are Postgres ~* dialect, checked and run only by Postgres.

Tables: storage/migrations/009_v0180_sections.sql. Reference: PLAN.md "v0.18.0".
"""

from __future__ import annotations

import datetime as dt
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import DictCursor, get_pg_conn

from google_search_console_overview import ENOUGH, _iso, _metrics, reason_for

RANGES = (28, 90)
METRICS = ("clicks", "impressions")

MAX_PATTERN = 500
MAX_LABEL = 80
MAX_SECTIONS = 50

OTHER_SLUG = "other"
OTHER_LABEL = "Other"
# Sorts after anything the operator sets; the empty pattern then takes the rest.
OTHER_PRIORITY = 2147483647

# SQLSTATE for invalid_regular_expression.
_PG_INVALID_REGEX = "2201B"

# How a section's change is read. A change smaller than STEADY of the period
# before is not called a rise or a fall. One page "is" the change when it
# carries at least CARRIED of the gain (or loss); so do the top five.
STEADY = 0.05
CARRIED = 0.5
# The typical page's change is a median over pages shown in both periods that
# average at least this much per period: a page going from 1 to 3 is +200%
# and says nothing. The floor is on the average of the two periods, not on
# the one before. Choosing pages by how they did before picks the ones that
# happened to do well then, and those drift back down whatever else happens,
# which made the "typical" page fall in a section whose total had doubled.
# Fewer than TYPICAL_PAGES such pages and no typical change is given.
TYPICAL_FLOOR = {"clicks": 5, "impressions": 50}
TYPICAL_PAGES = 5
# "Across the section" also names the top five's share when it is this large:
# a wide rise can still have a few pages doing a good part of it.
WORTH_NAMING = 0.25

# Click-through is read only with this many impressions in each period, and
# position within this many places counts as the same position.
RATE_FLOOR = 500
SAME_PLACE = 1.0
RATE_Z = 1.96        # 95%: a smaller difference is what chance gives

PAGES_SHOWN = 25     # gains and losses listed inside one section
SITE_MOVERS = 10     # gains and losses listed for the whole website
UNMATCHED_SHOWN = 15
SUGGESTED = 12
SUGGEST_MIN_PAGES = 3

# The address a section is matched against: the page without the part after
# '#'. Google reports /guide#sizes as its own row when a result links to a
# heading; it is the same page.
_ADDRESS = "split_part({alias}.page, '#', 1)"

# First match wins: the one section an address belongs to. Used by the
# rollup, the per-page read and the Explorer filter, so they always agree.
_FIRST_MATCH = """
    SELECT g.id
    FROM gsc_sections g
    WHERE g.site_url = {site}
      AND g.enabled
      AND {address} ~* g.pattern
    ORDER BY g.priority, g.id
    LIMIT 1
"""


class SectionError(ValueError):
    """Something the operator typed cannot be saved. The message is shown."""


def first_match_sql(alias: str) -> str:
    """Subquery giving the section id of the page row at `alias`."""
    return _FIRST_MATCH.format(site=f"{alias}.site_url", address=_ADDRESS.format(alias=alias))


def check_pattern(pattern: str | None) -> str:
    """Trim a pattern and prove Postgres accepts it. Returns the pattern.

    Only an invalid-pattern error becomes a SectionError; anything else (a
    lost connection) propagates. An empty pattern is refused: it would match
    every address, which is what "Other" is for.
    """
    value = (pattern or "").strip()
    if not value:
        raise SectionError("A section needs a pattern.")
    if len(value) > MAX_PATTERN:
        raise SectionError(f"The pattern is {len(value)} characters; the limit is {MAX_PATTERN}.")
    try:
        with get_pg_conn() as conn:
            conn.cursor().execute("SELECT 'x' ~* %s", (value,))
    except Exception as exc:
        if getattr(exc, "pgcode", None) == _PG_INVALID_REGEX:
            detail = (getattr(exc, "pgerror", None) or str(exc)).strip().splitlines()[0]
            raise SectionError(f"Not a valid pattern: {detail}") from None
        raise
    return value


# ── Rollups ─────────────────────────────────────────────────────────────────


def _rollup(cur: Any, site_url: str | None, since: Any = None, until: Any = None) -> int:
    """Rebuild gsc_section_daily on an open cursor. Returns rows written.

    Delete then insert, not an upsert: a page that moves to another section
    has to leave the old one. A website with no sections matches nothing and
    gets no rows.
    """
    scope = (site_url, site_url, since, since, until, until)
    cur.execute(
        """
        DELETE FROM gsc_section_daily
        WHERE (%s::text IS NULL OR site_url = %s)
          AND (%s::date IS NULL OR date >= %s::date)
          AND (%s::date IS NULL OR date <= %s::date)
        """,
        scope,
    )
    cur.execute(
        f"""
        INSERT INTO gsc_section_daily
            (site_url, date, section_id, pages, clicks, impressions, position_weighted, synced_at)
        SELECT p.site_url, p.date, m.id,
               COUNT(DISTINCT {_ADDRESS.format(alias='p')}), SUM(p.clicks), SUM(p.impressions),
               SUM(p.position * p.impressions), now()
        FROM gsc_page_daily p
        CROSS JOIN LATERAL ({first_match_sql('p')}) m
        WHERE (%s::text IS NULL OR p.site_url = %s)
          AND (%s::date IS NULL OR p.date >= %s::date)
          AND (%s::date IS NULL OR p.date <= %s::date)
        GROUP BY p.site_url, p.date, m.id
        """,
        scope,
    )
    return cur.rowcount


def rollup_sections(site_url: str | None = None, since: Any = None, until: Any = None) -> int:
    """Recompute section rollups from stored pages. Returns rows written.

    The sync passes the website and the days it wrote; no arguments rebuilds
    everything.
    """
    with get_pg_conn() as conn:
        cur = conn.cursor()
        written = _rollup(cur, site_url, since, until)
        conn.commit()
    return written


def _keep_other(cur: Any, site_url: str) -> None:
    """Keep the built-in "Other" row in step with the operator's sections:
    there while the website has a section of its own, gone otherwise, so a
    website with no sections has no rollups and the page shows its start."""
    cur.execute("SELECT COUNT(*) FROM gsc_sections WHERE site_url = %s AND NOT built_in", (site_url,))
    if (cur.fetchone() or [0])[0] > 0:
        cur.execute(
            """
            INSERT INTO gsc_sections (site_url, slug, label, pattern, priority, built_in, enabled)
            VALUES (%s, %s, %s, '', %s, true, true)
            ON CONFLICT (site_url, slug) DO NOTHING
            """,
            (site_url, OTHER_SLUG, OTHER_LABEL, OTHER_PRIORITY),
        )
    else:
        cur.execute("DELETE FROM gsc_sections WHERE site_url = %s AND built_in", (site_url,))


# ── Writes ──────────────────────────────────────────────────────────────────


def save_section(site_url: str, section_id: int | None, label: str, pattern: str,
                 enabled: bool = True) -> dict[str, Any]:
    """Add (no id) or change one section, then rebuild the website's rollups.
    A new section goes last, just above "Other"."""
    site_url = (site_url or "").strip()
    if not site_url:
        raise SectionError("Choose a website first.")
    label = " ".join((label or "").split())
    if not label:
        raise SectionError("A section needs a name.")
    if len(label) > MAX_LABEL:
        raise SectionError(f"The name is too long (the limit is {MAX_LABEL} characters).")
    value = check_pattern(pattern)

    with get_pg_conn() as conn:
        cur = conn.cursor()
        if section_id is not None:
            cur.execute(
                """
                UPDATE gsc_sections SET label = %s, pattern = %s, enabled = %s, updated_at = now()
                WHERE id = %s AND site_url = %s AND NOT built_in
                """,
                (label, value, enabled, section_id, site_url),
            )
            if cur.rowcount == 0:
                raise SectionError("That section no longer exists.")
        else:
            cur.execute("SELECT 1 FROM gsc_sites WHERE site_url = %s", (site_url,))
            if cur.fetchone() is None:
                raise SectionError("That website is not one the plugin knows.")
            cur.execute(
                "SELECT COUNT(*), COALESCE(MAX(priority), -1) FROM gsc_sections WHERE site_url = %s AND NOT built_in",
                (site_url,),
            )
            count, last = cur.fetchone()
            if count >= MAX_SECTIONS:
                raise SectionError(f"A website can have at most {MAX_SECTIONS} sections.")
            cur.execute(
                """
                INSERT INTO gsc_sections (site_url, slug, label, pattern, priority, enabled)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (site_url, slug) DO NOTHING
                RETURNING id
                """,
                (site_url, _slug(label), label, value, last + 1, enabled),
            )
            row = cur.fetchone()
            if row is None:
                raise SectionError(f"This website already has a section called '{label}'.")
            section_id = row[0]
        _keep_other(cur, site_url)
        _rollup(cur, site_url)
        conn.commit()
    return {"id": section_id, "label": label, "pattern": value}


def delete_section(section_id: int) -> bool:
    """Remove a section; its pages go to the next match. False if unknown."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT site_url, built_in FROM gsc_sections WHERE id = %s", (section_id,))
        row = cur.fetchone()
        if row is None:
            return False
        site_url, built_in = row
        if built_in:
            raise SectionError("'Other' cannot be deleted: it holds the pages no section matches.")
        cur.execute("DELETE FROM gsc_sections WHERE id = %s", (section_id,))
        _keep_other(cur, site_url)
        _rollup(cur, site_url)
        conn.commit()
    return True


def reorder_sections(site_url: str, ordered_ids: list[int]) -> None:
    """Set the order from a full list of the website's own section ids. A
    partial list is refused: it would leave the rest in an order nobody chose."""
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM gsc_sections WHERE site_url = %s AND NOT built_in", (site_url,))
        existing = {r[0] for r in cur.fetchall()}
        if len(ordered_ids) != len(set(ordered_ids)) or set(ordered_ids) != existing:
            raise SectionError("The sections changed while you were reordering. Reload and try again.")
        for position, sid in enumerate(ordered_ids):
            cur.execute("UPDATE gsc_sections SET priority = %s, updated_at = now() WHERE id = %s", (position, sid))
        _rollup(cur, site_url)
        conn.commit()


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:64] or "section"


# ── Reading a section: pure, no database ────────────────────────────────────


def _path(page: str) -> str:
    """The address without scheme and host, for sentences."""
    return re.sub(r"^https?://[^/]+", "", page) or "/"


def _pct(now: float, before: float) -> float | None:
    return round((now - before) / before, 4) if before else None


def page_entry(page: dict[str, Any], metric: str) -> dict[str, Any]:
    """One page as the lists show it: before, now, the change and why."""
    now = _metrics(page["c"], page["i"], page["pw"])
    before = _metrics(page["c0"], page["i0"], page["pw0"])
    return {
        "page": page["page"],
        "section_id": page.get("section_id"),
        "now": now[metric], "before": before[metric],
        "change": now[metric] - before[metric],
        "change_pct": _pct(now[metric], before[metric]),
        "clicks": now["clicks"], "impressions": now["impressions"],
        "position": now["position"], "previous_position": before["position"],
        "ctr": now["ctr"], "previous_ctr": before["ctr"],
        "status": "new" if not before["impressions"] else "gone" if not now["impressions"] else "both",
        "reason": reason_for(now, before),
    }


def movers(pages: list[dict[str, Any]], metric: str, each: int) -> dict[str, list[dict[str, Any]]]:
    """The pages that gained most and lost most on `metric`."""
    entries = [page_entry(p, metric) for p in pages]
    gains = sorted((e for e in entries if e["change"] > 0), key=lambda e: (-e["change"], e["page"]))
    losses = sorted((e for e in entries if e["change"] < 0), key=lambda e: (e["change"], e["page"]))
    return {"gains": gains[:each], "losses": losses[:each]}


def summarise(pages: list[dict[str, Any]], metric: str, compare: bool = True) -> dict[str, Any]:
    """What happened to a set of pages between two periods.

    `pages` holds one dict per page with this period's clicks, impressions and
    weighted position (c, i, pw) and the period before's (c0, i0, pw0).
    With `compare` false the period before is not stored well enough to trust,
    so only this period's figures are returned.
    """
    key, key0 = ("c", "c0") if metric == "clicks" else ("i", "i0")
    num = lambda v: int(v or 0)  # noqa: E731
    now = _metrics(sum(num(p["c"]) for p in pages), sum(num(p["i"]) for p in pages),
                   sum(float(p["pw"] or 0) for p in pages))
    out: dict[str, Any] = {"now": now, "pages": sum(1 for p in pages if num(p["i"]) > 0)}
    if not compare:
        return {**out, "before": None, "change": None, "change_pct": None, "reading": None, "click_rate": None}

    before = _metrics(sum(num(p["c0"]) for p in pages), sum(num(p["i0"]) for p in pages),
                      sum(float(p["pw0"] or 0) for p in pages))
    diffs = sorted(((num(p[key]) - num(p[key0]), p["page"]) for p in pages), key=lambda d: (-d[0], d[1]))
    gain = sum(d for d, _ in diffs if d > 0)
    loss = -sum(d for d, _ in diffs if d < 0)
    net = now[metric] - before[metric]

    both = [p for p in pages if num(p["i"]) > 0 and num(p["i0"]) > 0]
    based = [p for p in both if num(p[key0]) > 0 and (num(p[key]) + num(p[key0])) / 2 >= TYPICAL_FLOOR[metric]]
    typical = (
        round(statistics.median((num(p[key]) - num(p[key0])) / num(p[key0]) for p in based), 4)
        if len(based) >= TYPICAL_PAGES else None
    )
    up, down = [d for d in diffs if d[0] > 0], [d for d in reversed(diffs) if d[0] < 0]
    out.update({
        "before": before, "change": net, "change_pct": _pct(now[metric], before[metric]),
        "pages_before": sum(1 for p in pages if num(p["i0"]) > 0),
        "rose": sum(1 for p in both if num(p[key]) > num(p[key0])),
        "fell": sum(1 for p in both if num(p[key]) < num(p[key0])),
        "new": sum(1 for p in pages if num(p["i"]) > 0 and not num(p["i0"])),
        "gone": sum(1 for p in pages if not num(p["i"]) and num(p["i0"]) > 0),
        "gain": gain, "loss": loss,
        "top_gain": {"page": up[0][1], "change": up[0][0], "share": round(up[0][0] / gain, 4)} if up else None,
        "top5_gain_share": round(sum(d for d, _ in up[:5]) / gain, 4) if gain else None,
        "top_loss": {"page": down[0][1], "change": down[0][0], "share": round(-down[0][0] / loss, 4)} if down else None,
        "top5_loss_share": round(-sum(d for d, _ in down[:5]) / loss, 4) if loss else None,
        "typical_pct": typical,
    })
    out["reading"] = reading(out, metric)
    out["click_rate"] = click_rate_reading(now, before)
    return out


def click_rate_reading(now: dict[str, Any], before: dict[str, Any] | None) -> dict[str, str] | None:
    """One sentence on click-through against the period before, and whether
    position moved with it. None when either period is too thin to read.

    The test treats impressions as independent, which they are not quite (one
    search shown daily is many impressions), so it calls a change clear a
    little too readily. It is there to keep noise out, not to prove anything.
    """
    if not before or min(now["impressions"], before["impressions"]) < RATE_FLOOR:
        return None
    if now["position"] is None or before["position"] is None:
        return None
    r1, r0 = now["clicks"] / now["impressions"], before["clicks"] / before["impressions"]
    pooled = (now["clicks"] + before["clicks"]) / (now["impressions"] + before["impressions"])
    error = math.sqrt(pooled * (1 - pooled) * (1 / now["impressions"] + 1 / before["impressions"]))
    rates = f"{r0:.2%} to {r1:.2%}"
    if not error or abs(r1 - r0) / error < RATE_Z:
        return {"kind": "rate_unclear", "text": f"Click-through {rates}: no clear change."}
    up = r1 > r0
    gained = before["position"] - now["position"]      # places nearer the top
    places = f"{before['position']:.1f} to {now['position']:.1f}"
    verb = "rose" if up else "fell"
    if abs(gained) < SAME_PLACE:
        return {"kind": f"rate_{'up' if up else 'down'}_same",
                "text": f"Click-through {verb} from {rates} at about the same position ({places}), so ranking does not explain it."}
    better = gained > 0
    if up == better:
        return {"kind": f"rate_{'up' if up else 'down'}_position",
                "text": f"Click-through {verb} from {rates} as position {'improved' if better else 'slipped'} ({places})."}
    if up:
        return {"kind": "rate_up_despite",
                "text": f"Click-through rose from {rates} although position slipped ({places})."}
    return {"kind": "rate_down_despite",
            "text": f"Click-through fell from {rates} although position improved ({places}): "
                    "the added impressions are clicked less."}


def converting(sections: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The sections that turn the largest and the smallest share of their
    impressions into clicks, among those shown often enough to say."""
    known = [s for s in sections if s.get("enabled", True) and s["now"]["impressions"] >= RATE_FLOOR]
    if len(known) < 2:
        return None
    ranked = sorted(known, key=lambda s: (-s["now"]["ctr"], s["label"]))
    best, worst = ranked[0], ranked[-1]
    if best["now"]["ctr"] == worst["now"]["ctr"]:
        return None
    say = lambda s: f"{s['now']['ctr']:.2%}, position {s['now']['position']:.1f}"  # noqa: E731
    return {"best": best["id"], "worst": worst["id"],
            "text": f"{best['label']} turns the largest share of impressions into clicks ({say(best)}); "
                    f"{worst['label']} the smallest ({say(worst)})."}


def reading(s: dict[str, Any], metric: str) -> dict[str, str]:
    """One sentence on a section's change: one page, a few, or all of it."""
    before, now, net = s["before"][metric], s["now"][metric], s["change"]
    if not before and not now:
        return {"kind": "none", "text": f"No {metric} in either period."}
    if not before:
        return {"kind": "new", "text": f"New: these pages had no {metric} in the period before."}
    if abs(net) < STEADY * before:
        if s["gain"] >= 4 * abs(net) and s["gain"] >= STEADY * before:
            return {"kind": "steady", "text": (
                f"Steady overall, but pages moved both ways: +{s['gain']:,} on the ones that rose, "
                f"−{s['loss']:,} on the ones that fell.")}
        return {"kind": "steady", "text": "Steady: the total moved by less than 5%."}

    rising = net > 0
    top, top5 = (s["top_gain"], s["top5_gain_share"]) if rising else (s["top_loss"], s["top5_loss_share"])
    word = "gain" if rising else "loss"
    if top and top["share"] >= CARRIED:
        rest = "; the rest of the section barely moved" if (s["gain"] if rising else s["loss"]) * (1 - top["share"]) < STEADY * before else ""
        return {"kind": "one_page", "text": f"One page: {_path(top['page'])} is {top['share']:.0%} of the {word}{rest}."}
    # "The top five" only means something when more than five pages moved that way.
    movers_that_way = s["rose"] + s["new"] if rising else s["fell"] + s["gone"]
    if top and top5 is not None and top5 >= CARRIED and movers_that_way > 5:
        return {"kind": "few_pages", "text": (
            f"A few pages: the top five are {top5:.0%} of the {word}, led by {_path(top['page'])} ({top['share']:.0%}).")}
    typical = s["typical_pct"]
    usual = (
        f"; the typical page moved by {'+' if typical >= 0 else '−'}{abs(typical):.0%}" if typical is not None else ""
    )
    are = lambda n: "is" if n == 1 else "are"  # noqa: E731
    extra = (
        f", and {s['new']:,} {are(s['new'])} new" if rising and s["new"]
        else f", and {s['gone']:,} {are(s['gone'])} no longer shown" if not rising and s["gone"] else ""
    )
    lead = (
        f"; the top five are {top5:.0%} of the {word}"
        if top5 is not None and movers_that_way > 5
        # Not when five pages are simply a good part of a small section.
        and top5 >= max(WORTH_NAMING, 2 * 5 / movers_that_way) else ""
    )
    return {"kind": "broad", "text": (
        f"Across the section: {s['rose']:,} {'page' if s['rose'] == 1 else 'pages'} rose and {s['fell']:,} fell{extra}{usual}{lead}.")}


# ── Blocks ──────────────────────────────────────────────────────────────────


def _windows(end: dt.date, days: int) -> tuple[dt.date, dt.date, dt.date]:
    """(first day of the period before, first day of this period, last day)."""
    a = end - dt.timedelta(days=days - 1)
    return a - dt.timedelta(days=days), a, end


def read_pages(cur: Any, site_url: str, a2: dt.date, a: dt.date, b: dt.date) -> list[dict[str, Any]]:
    """One row per page over both periods, with the section it belongs to."""
    address = _ADDRESS.format(alias="p")
    cur.execute(
        f"""
        WITH pages AS (
            SELECT {address} AS page,
                   SUM(p.clicks)      FILTER (WHERE p.date >= %(a)s) AS c,
                   SUM(p.impressions) FILTER (WHERE p.date >= %(a)s) AS i,
                   SUM(p.position * p.impressions) FILTER (WHERE p.date >= %(a)s) AS pw,
                   SUM(p.clicks)      FILTER (WHERE p.date <  %(a)s) AS c0,
                   SUM(p.impressions) FILTER (WHERE p.date <  %(a)s) AS i0,
                   SUM(p.position * p.impressions) FILTER (WHERE p.date <  %(a)s) AS pw0
            FROM gsc_page_daily p
            WHERE p.site_url = %(site)s AND p.date BETWEEN %(a2)s AND %(b)s
            GROUP BY 1
        )
        SELECT pages.*, m.id AS section_id
        FROM pages
        LEFT JOIN LATERAL (
            SELECT g.id FROM gsc_sections g
            WHERE g.site_url = %(site)s AND g.enabled AND pages.page ~* g.pattern
            ORDER BY g.priority, g.id LIMIT 1
        ) m ON true
        """,
        {"site": site_url, "a2": a2, "a": a, "b": b},
    )
    return cur.fetchall()


def _stored_days(cur: Any, site_url: str, a2: dt.date, b: dt.date) -> list[dt.date]:
    cur.execute(
        "SELECT DISTINCT p.date AS day FROM gsc_page_daily p WHERE p.site_url = %(site)s "
        "AND p.date BETWEEN %(a2)s AND %(b)s ORDER BY 1",
        {"site": site_url, "a2": a2, "b": b},
    )
    return [r["day"] for r in cur.fetchall()]


def list_sections(cur: Any, site_url: str) -> list[dict[str, Any]]:
    cur.execute(
        """
        SELECT id, slug, label, pattern, priority, built_in, enabled
        FROM gsc_sections WHERE site_url = %(site)s ORDER BY priority, id
        """,
        {"site": site_url},
    )
    return cur.fetchall()


def suggestions(cur: Any, site_url: str, a: dt.date, b: dt.date) -> list[dict[str, Any]]:
    """First folders of the stored addresses that no section of the
    operator's matches yet, as ready-made patterns, most clicks first."""
    cur.execute(
        """
        WITH pages AS (
            SELECT split_part(p.page, '#', 1) AS page, SUM(p.clicks) AS clicks, SUM(p.impressions) AS impressions
            FROM gsc_page_daily p
            WHERE p.site_url = %(site)s AND p.date BETWEEN %(a)s AND %(b)s
            GROUP BY 1
        ), folders AS (
            SELECT split_part(regexp_replace(page, '^https?://[^/]+/', ''), '/', 1) AS folder,
                   regexp_replace(page, '^https?://[^/]+/', '') AS rest, clicks, impressions, page
            FROM pages
        )
        SELECT folder, COUNT(*) AS pages, SUM(clicks) AS clicks, SUM(impressions) AS impressions
        FROM folders f
        WHERE folder <> '' AND folder ~ '^[A-Za-z0-9_-]+$' AND rest LIKE folder || '/%%'
          AND NOT EXISTS (
              SELECT 1 FROM gsc_sections g
              WHERE g.site_url = %(site)s AND g.enabled AND NOT g.built_in AND f.page ~* g.pattern
          )
        GROUP BY folder
        HAVING COUNT(*) >= %(min)s
        ORDER BY SUM(clicks) DESC, SUM(impressions) DESC, folder
        LIMIT %(limit)s
        """,
        {"site": site_url, "a": a, "b": b, "min": SUGGEST_MIN_PAGES, "limit": SUGGESTED},
    )
    return [
        {
            "label": r["folder"].replace("-", " ").replace("_", " ").capitalize(),
            "pattern": f"^https?://[^/]+/{r['folder']}/",
            "pages": int(r["pages"]), "clicks": int(r["clicks"] or 0), "impressions": int(r["impressions"] or 0),
        }
        for r in cur.fetchall()
    ]


def _series(cur: Any, site_url: str, a: dt.date, b: dt.date, metric: str, days: list[dt.date]) -> dict[int, list[int]]:
    """Each section's `metric` per stored day of this period, oldest first.
    A stored day with no row for a section counts as zero."""
    cur.execute(
        "SELECT section_id, date AS day, clicks, impressions FROM gsc_section_daily "
        "WHERE site_url = %(site)s AND date BETWEEN %(a)s AND %(b)s",
        {"site": site_url, "a": a, "b": b},
    )
    found: dict[int, dict[dt.date, int]] = {}
    for r in cur.fetchall():
        found.setdefault(r["section_id"], {})[r["day"]] = int(r[metric] or 0)
    return {sid: [by_day.get(d, 0) for d in days] for sid, by_day in found.items()}


def build_sections(site_url: str, days: int = 28, metric: str = "clicks") -> dict[str, Any]:
    """Everything the Sections widget draws, for one website."""
    if days not in RANGES:
        days = 28
    if metric not in METRICS:
        metric = "clicks"
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute("SELECT MAX(p.date) AS last FROM gsc_page_daily p WHERE p.site_url = %(site)s", {"site": site_url})
        end = (cur.fetchone() or {}).get("last")
        sections = list_sections(cur, site_url)
        out: dict[str, Any] = {
            "site_url": site_url, "days": days, "metric": metric, "last_date": _iso(end),
            "empty": end is None, "defined": sum(1 for s in sections if not s["built_in"]),
        }
        if end is None:
            return {**out, "sections": [], "suggested": []}

        a2, a, b = _windows(end, days)
        stored = _stored_days(cur, site_url, a2, b)
        previous_days = sum(1 for d in stored if d < a)
        enough = previous_days >= ENOUGH * days
        pages = read_pages(cur, site_url, a2, a, b)
        series = _series(cur, site_url, a, b, metric, [d for d in stored if d >= a])

        rows = []
        for s in sections:
            mine = [p for p in pages if p["section_id"] == s["id"]]
            rows.append({**s, **summarise(mine, metric, enough), "series": series.get(s["id"], [])})
        site_wide = movers(pages, metric, SITE_MOVERS) if enough else {"gains": [], "losses": []}
        unmatched = sorted(
            (p for p in pages if any(s["built_in"] and s["id"] == p["section_id"] for s in sections) and int(p["i"] or 0) > 0),
            key=lambda p: (-int(p["c"] or 0), -int(p["i"] or 0), p["page"]),
        )[:UNMATCHED_SHOWN]
        out.update({
            "from": a.isoformat(), "to": b.isoformat(),
            "before_from": a2.isoformat(), "before_to": (a - dt.timedelta(days=1)).isoformat(),
            "enough": enough, "previous_days_stored": previous_days,
            "total": summarise(pages, metric, enough),
            "sections": rows,
            "converting": converting(rows),
            "movers": site_wide,
            "unmatched": [{"page": p["page"], "clicks": int(p["c"] or 0), "impressions": int(p["i"] or 0)} for p in unmatched],
            "suggested": suggestions(cur, site_url, a, b),
        })
    return out


def section_pages(site_url: str, section_id: int, days: int = 28, metric: str = "clicks") -> dict[str, Any]:
    """Inside one section: the pages that gained most and lost most."""
    if days not in RANGES:
        days = 28
    if metric not in METRICS:
        metric = "clicks"
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute("SELECT MAX(p.date) AS last FROM gsc_page_daily p WHERE p.site_url = %(site)s", {"site": site_url})
        end = (cur.fetchone() or {}).get("last")
        base = {"site_url": site_url, "section_id": section_id, "days": days, "metric": metric}
        if end is None:
            return {**base, "gains": [], "losses": [], "pages": 0}
        a2, a, b = _windows(end, days)
        mine = [p for p in read_pages(cur, site_url, a2, a, b) if p["section_id"] == section_id]
    return {**base, **movers(mine, metric, PAGES_SHOWN), "pages": len(mine)}


def preview(site_url: str, pattern: str, exclude_id: int | None = None, days: int = 28) -> dict[str, Any]:
    """What a pattern matches now, before anything is saved: how many stored
    pages, their clicks, a sample, and which section each is in today.
    `exclude_id` leaves out the section being edited."""
    value = check_pattern(pattern)
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute("SELECT MAX(p.date) AS last FROM gsc_page_daily p WHERE p.site_url = %(site)s", {"site": site_url})
        end = (cur.fetchone() or {}).get("last") or dt.date.today()
        params = {"site": site_url, "a": end - dt.timedelta(days=days - 1), "b": end,
                  "pattern": value, "exclude": exclude_id}
        cur.execute(
            """
            WITH pages AS (
                SELECT split_part(p.page, '#', 1) AS page, SUM(p.clicks) AS clicks
                FROM gsc_page_daily p
                WHERE p.site_url = %(site)s AND p.date BETWEEN %(a)s AND %(b)s
                GROUP BY 1
            )
            SELECT pages.page, pages.clicks, pages.page ~* %(pattern)s AS matched, o.label AS current_section
            FROM pages
            LEFT JOIN LATERAL (
                SELECT g.label FROM gsc_sections g
                WHERE g.site_url = %(site)s AND g.enabled AND NOT g.built_in
                  AND (%(exclude)s::bigint IS NULL OR g.id <> %(exclude)s::bigint)
                  AND pages.page ~* g.pattern
                ORDER BY g.priority, g.id LIMIT 1
            ) o ON true
            ORDER BY pages.clicks DESC, pages.page
            """,
            params,
        )
        rows = cur.fetchall()
    matched = [r for r in rows if r["matched"]]
    held: dict[str, int] = {}
    for r in matched:
        name = r["current_section"] or "No section yet"
        held[name] = held.get(name, 0) + 1
    return {
        "pattern": value, "days": days,
        "matched_pages": len(matched), "total_pages": len(rows),
        "clicks": sum(int(r["clicks"] or 0) for r in matched),
        "currently_in": [{"label": k, "pages": v} for k, v in sorted(held.items(), key=lambda kv: (-kv[1], kv[0]))],
        "sample": [{"page": r["page"], "clicks": int(r["clicks"] or 0)} for r in matched[:10]],
    }


def section_options(site_url: str) -> list[dict[str, Any]]:
    """Enabled sections of one website, in order (for the Explorer's filter)."""
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            "SELECT id, label, built_in FROM gsc_sections WHERE site_url = %(site)s AND enabled ORDER BY priority, id",
            {"site": site_url},
        )
        return cur.fetchall()


__all__ = [
    "SectionError", "build_sections", "check_pattern", "delete_section", "first_match_sql",
    "movers", "page_entry", "preview", "reading", "reorder_sections", "rollup_sections",
    "save_section", "section_options", "section_pages", "summarise",
]
