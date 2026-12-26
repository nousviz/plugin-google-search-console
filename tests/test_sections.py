#!/usr/bin/env python3
"""The Sections tab (v0.18.0): which part of a website moved, and was it one
page or many.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: what is said about a set of pages between two
   periods (one page, a few, across the section, steady, new), the counts
   behind it, and the lists of gains and losses.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): the
   migration both ways, the writes and their refusals, first match wins, the
   rollups, and every block against a small known data set.

USAGE
-----
    python tests/test_sections.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_sections.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_sections as sec  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B = th.A, th.B
LATEST = th.LATEST
day = dt.timedelta(days=1)
HOST = "https://alpha.test"


def page(path, before, now, position=5.0):
    """One page as read_pages returns it: (clicks, impressions) each period."""
    (c0, i0), (c, i) = before, now
    return {"page": HOST + path, "section_id": 1, "c": c, "i": i, "pw": position * i,
            "c0": c0, "i0": i0, "pw0": position * i0}


def pure_checks() -> None:
    print("what is said about a section")
    spike = [page("/programs/one", (5, 1000), (60, 60000))] + [
        page(f"/programs/p{n}", (2, 1000), (2, 1010)) for n in range(20)]
    s = sec.summarise(spike, "impressions")
    check("one page carries it", s["reading"]["kind"] == "one_page" and "/programs/one is 100% of the gain" in s["reading"]["text"], s["reading"]["text"])
    check("and the sentence says the rest barely moved", "the rest of the section barely moved" in s["reading"]["text"])
    check("the top page's share is of the gain, not of the total", s["top_gain"] == {"page": HOST + "/programs/one", "change": 59000, "share": 0.9966}, str(s["top_gain"]))

    lift = [page(f"/programs/p{n}", (10, 1000), (14, 1430)) for n in range(40)]
    s = sec.summarise(lift, "impressions")
    check("every page up 43%: across the section", s["reading"]["kind"] == "broad"
          and s["reading"]["text"] == "Across the section: 40 pages rose and 0 fell; the typical page moved by +43%.", s["reading"]["text"])
    check("its total rose 43% too", s["change_pct"] == 0.43 and s["change"] == 17200)
    check("the top five carry an eighth of it", s["top5_gain_share"] == 0.125)

    few = [page(f"/reviews/big{n}", (10, 1000), (10, 9000)) for n in range(3)] + [
        page(f"/reviews/r{n}", (1, 1000), (1, 1300)) for n in range(30)]
    s = sec.summarise(few, "impressions")
    check("three of thirty-three carry most: a few pages", s["reading"]["kind"] == "few_pages"
          and "the top five are 75% of the gain, led by /reviews/big0 (24%)" in s["reading"]["text"], s["reading"]["text"])

    flat = [page(f"/blog/b{n}", (10, 1000), (10, 1020)) for n in range(10)]
    check("2% is steady", sec.summarise(flat, "impressions")["reading"]["kind"] == "steady")
    churn = [page(f"/blog/up{n}", (10, 1000), (10, 2000)) for n in range(5)] + [
        page(f"/blog/down{n}", (10, 2000), (10, 1000)) for n in range(5)]
    s = sec.summarise(churn, "impressions")
    check("no net change but half up and half down is said", s["reading"]["kind"] == "steady"
          and "pages moved both ways: +5,000 on the ones that rose, −5,000 on the ones that fell" in s["reading"]["text"], s["reading"]["text"])

    falling = [page(f"/blog/b{n}", (10, 1000), (6, 600)) for n in range(12)] + [page("/blog/gone", (3, 500), (0, 0))]
    s = sec.summarise(falling, "impressions")
    check("a fall across the section, with what is no longer shown", s["reading"]["kind"] == "broad"
          and s["reading"]["text"] == "Across the section: 0 pages rose and 12 fell, and 1 is no longer shown; the typical page moved by −40%.", s["reading"]["text"])
    drop = [page("/blog/was-big", (50, 50000), (1, 500))] + [page(f"/blog/b{n}", (5, 1000), (5, 1000)) for n in range(10)]
    s = sec.summarise(drop, "impressions")
    check("one page carries a loss", s["reading"]["kind"] == "one_page" and "/blog/was-big is 100% of the loss" in s["reading"]["text"], s["reading"]["text"])

    wide = [page(f"/programs/big{n}", (10, 2000), (10, 12000)) for n in range(5)] + [
        page(f"/programs/p{n}", (2, 1000), (2, 1500)) for n in range(200)]
    s = sec.summarise(wide, "impressions")
    check("a wide rise with a few large pages says both", s["reading"]["kind"] == "broad"
          and s["reading"]["text"] == "Across the section: 205 pages rose and 0 fell; the typical page moved by +50%; the top five are 33% of the gain.", s["reading"]["text"])
    drift = [page(f"/programs/h{n}", (20, 1000), (10, 1500)) for n in range(6)] + [
        page(f"/programs/l{n}", (1, 1000), (12, 1500)) for n in range(6)]
    check("the typical change is not taken only from pages that did well before",
          sec.summarise(drift, "clicks")["typical_pct"] == round((-0.5 + 11) / 2, 4), str(sec.summarise(drift, "clicks")["typical_pct"]))

    fresh = [page(f"/new/n{n}", (0, 0), (3, 400)) for n in range(4)]
    s = sec.summarise(fresh, "impressions")
    check("nothing before: new", s["reading"]["kind"] == "new" and s["new"] == 4 and s["change_pct"] is None)
    check("nothing in either period", sec.summarise([page("/x", (0, 0), (0, 0))], "clicks")["reading"]["kind"] == "none")
    check("no pages at all", sec.summarise([], "clicks")["reading"]["kind"] == "none")

    print("\nclick-through, and whether position explains it")
    m = lambda c, i, pos: sec._metrics(c, i, pos * i)  # noqa: E731
    said = lambda now, before: sec.click_rate_reading(now, before)  # noqa: E731
    for name, now, before, kind, text in [
        ("rose at the same position", m(90, 10000, 7.6), m(30, 10000, 7.9), "rate_up_same",
         "Click-through rose from 0.30% to 0.90% at about the same position (7.9 to 7.6), so ranking does not explain it."),
        ("fell at the same position", m(30, 10000, 7.9), m(90, 10000, 7.6), "rate_down_same",
         "Click-through fell from 0.90% to 0.30% at about the same position (7.6 to 7.9), so ranking does not explain it."),
        ("rose as position improved", m(90, 10000, 5.0), m(30, 10000, 9.0), "rate_up_position",
         "Click-through rose from 0.30% to 0.90% as position improved (9.0 to 5.0)."),
        ("fell as position slipped", m(30, 10000, 9.0), m(90, 10000, 5.0), "rate_down_position",
         "Click-through fell from 0.90% to 0.30% as position slipped (5.0 to 9.0)."),
        ("fell although position improved", m(60, 30000, 5.0), m(50, 10000, 9.0), "rate_down_despite",
         "Click-through fell from 0.50% to 0.20% although position improved (9.0 to 5.0): the added impressions are clicked less."),
        ("rose although position slipped", m(90, 10000, 9.0), m(30, 10000, 5.0), "rate_up_despite",
         "Click-through rose from 0.30% to 0.90% although position slipped (5.0 to 9.0)."),
        ("a difference chance could give", m(33, 10000, 7.0), m(30, 10000, 7.0), "rate_unclear",
         "Click-through 0.30% to 0.33%: no clear change."),
    ]:
        got = said(now, before)
        check(f"click-through: {name}", got == {"kind": kind, "text": text}, str(got))
    check("click-through: nothing said under 500 impressions in either period",
          said(m(9, 499, 5.0), m(1, 10000, 5.0)) is None and said(m(9, 10000, 5.0), m(1, 499, 5.0)) is None)
    check("click-through: nothing said without a period before", said(m(9, 10000, 5.0), None) is None)
    check("click-through: no clicks in either period is no clear change, not an error",
          said(m(0, 10000, 5.0), m(0, 10000, 5.0))["kind"] == "rate_unclear")
    check("click-through: a section's summary carries it, and has none when the period before is thin",
          sec.summarise([page("/a", (30, 10000), (90, 10000))], "clicks")["click_rate"]["kind"] == "rate_up_same"
          and sec.summarise([page("/a", (30, 10000), (90, 10000))], "clicks", compare=False)["click_rate"] is None)
    row = lambda i, label, c, n, pos=6.0, enabled=True: {"id": i, "label": label, "enabled": enabled, "now": m(c, n, pos)}  # noqa: E731
    rows = [row(1, "Hubs", 54, 3741, 9.0), row(2, "Listings", 42, 12737, 7.5), row(3, "Blog", 18, 1659), row(4, "Events", 9, 405),
            row(5, "Old", 900, 1000, enabled=False)]
    check("converting: the highest and lowest click-through, thin and switched-off sections left out",
          sec.converting(rows) == {"best": 1, "worst": 2, "text": "Hubs turns the largest share of impressions into clicks (1.44%, position 9.0); Listings the smallest (0.33%, position 7.5)."}, str(sec.converting(rows)))
    check("converting: nothing with one section, or when they are level",
          sec.converting(rows[:1]) is None and sec.converting([row(1, "A", 10, 1000), row(2, "B", 10, 1000)]) is None)
    entry = sec.page_entry(page("/a", (30, 10000), (90, 5000)), "clicks")
    check("a page in a list carries click-through for both periods", (entry["previous_ctr"], entry["ctr"]) == (0.003, 0.018), str(entry))

    print("\nthe counts behind it")
    mixed = [page("/a", (10, 1000), (20, 1500)), page("/b", (10, 1000), (5, 800)), page("/c", (0, 0), (4, 300)),
             page("/d", (2, 200), (0, 0)), page("/e", (3, 100), (3, 100))]
    s = sec.summarise(mixed, "impressions")
    check("rose, fell, new, gone", (s["rose"], s["fell"], s["new"], s["gone"]) == (1, 1, 1, 1), str((s["rose"], s["fell"], s["new"], s["gone"])))
    check("pages shown now and before", (s["pages"], s["pages_before"]) == (4, 4))
    check("gain and loss are kept apart from the net", (s["gain"], s["loss"], s["change"]) == (800, 400, 400))
    c = sec.summarise(mixed, "clicks")
    check("the same pages read by clicks", (c["rose"], c["fell"], c["change"], c["now"]["clicks"], c["before"]["clicks"]) == (1, 1, 7, 32, 25), str(c["change"]))
    check("click rate and position come from the sums", c["now"]["ctr"] == round(32 / 2700, 6) and c["now"]["position"] == 5.0)
    check("too few pages with enough before: no typical change", s["typical_pct"] is None)
    check("a page going from 1 to 3 does not set the typical change",
          sec.summarise([page(f"/t{n}", (1, 60), (3, 66)) for n in range(6)], "clicks")["typical_pct"] is None)
    early = sec.summarise(mixed, "impressions", compare=False)
    check("without a stored period before, no change is claimed",
          early["before"] is None and early["change"] is None and early["reading"] is None and early["now"]["impressions"] == 2700)

    print("\ngains and losses")
    m = sec.movers(mixed, "impressions", each=2)
    check("largest gain first", [e["page"] for e in m["gains"]] == [HOST + "/a", HOST + "/c"] and m["gains"][0]["change"] == 500)
    check("largest loss first", [e["page"] for e in m["losses"]] == [HOST + "/b", HOST + "/d"] and m["losses"][0]["change"] == -200)
    check("a page with nothing before is new, with no percentage", m["gains"][1]["status"] == "new" and m["gains"][1]["change_pct"] is None)
    check("a page with nothing now is gone", m["losses"][1]["status"] == "gone" and m["losses"][1]["reason"] == "No longer shown")
    check("each page carries the likely reason", m["gains"][0]["reason"] == "More searches", m["gains"][0]["reason"])
    check("a page that did not move is in neither list", all(e["page"] != HOST + "/e" for e in m["gains"] + m["losses"]))


def rows(site, path, first_ago, last_ago, clicks, impressions, position=5, host=HOST):
    url = host + path
    sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
           SELECT %s, g::date, %s, %s, %s, %s, 0, %s FROM generate_series(%s::date, %s::date, '1 day') g""",
        (site, store.text_hash(url), url, clicks, impressions, position, LATEST - first_ago * day, LATEST - last_ago * day))


def seed() -> None:
    th.reset_database()
    for site in (A, B):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled) VALUES (%s, 'domain', true)", (site,))
    # 56 days: 28 before (55 to 28 days ago), 28 now (27 to 0). Clicks, impressions a day.
    for path, before, now in (
        ("/blog/a", (10, 100), (10, 100)),
        ("/blog/b", (5, 50), (5, 50)),
        ("/programs/x", (2, 100), (20, 1000)),
        ("/programs/y", (1, 100), (1, 100)),
        ("/about", (2, 20), (2, 20)),
    ):
        rows(A, path, 55, 28, *before)
        rows(A, path, 27, 0, *now)
    rows(A, "/programs/new", 27, 0, 3, 30)            # shown only in this period
    rows(A, "/blog/a#part", 27, 0, 1, 10)             # a link to a heading inside /blog/a
    rows(B, "/blog/z", 27, 0, 7, 70, host="https://beta.test")


def totals(out) -> tuple[int, int]:
    return sum(s["now"]["clicks"] for s in out["sections"]), sum(s["now"]["impressions"] for s in out["sections"])


def refused(name, call, words) -> None:
    try:
        call()
        check(f"refused: {name}", False, "it was accepted")
    except sec.SectionError as exc:
        check(f"refused: {name}", words in str(exc), str(exc))


def database_checks() -> None:
    print("\nthe migration")
    th.reset_database()
    names = lambda: {r[0] for r in sql("SELECT tablename FROM pg_tables WHERE tablename IN ('gsc_sections', 'gsc_section_daily')", fetch=True)}  # noqa: E731
    up = (th.ROOT / "storage" / "migrations" / "009_v0180_sections.sql").read_text()
    check("009 creates both tables", names() == {"gsc_sections", "gsc_section_daily"})
    sql((th.ROOT / "storage" / "migrations" / "009_v0180_sections_down.sql").read_text())
    check("its down file removes them", names() == set())
    sql(up)
    sql(up)
    check("and applying it twice is harmless", names() == {"gsc_sections", "gsc_section_daily"})

    seed()
    print("\na website with no sections")
    out = sec.build_sections(A)
    check("nothing is rolled up and nothing is listed", sec.rollup_sections() == 0 and out["sections"] == [] and out["defined"] == 0)
    check("the website's own total and biggest movers are still given",
          out["total"]["now"]["clicks"] == 42 * 28 and out["movers"]["gains"][0]["page"] == HOST + "/programs/x", str(out["total"]["now"]))
    check("folders are suggested, most clicks first, as patterns",
          [(s["label"], s["pattern"], s["pages"]) for s in out["suggested"]] == [("Programs", "^https?://[^/]+/programs/", 3)],
          str(out["suggested"]))
    check("a link to a heading is the same page", out["total"]["pages"] == 6, str(out["total"]["pages"]))

    print("\nadding a section")
    seen = sec.preview(A, "/blog/")
    check("the preview counts pages and clicks and saves nothing",
          (seen["matched_pages"], seen["total_pages"], seen["clicks"]) == (2, 6, 16 * 28) and sql("SELECT count(*) FROM gsc_sections", fetch=True)[0][0] == 0, str(seen))
    check("and says none of them has a section yet", seen["currently_in"] == [{"label": "No section yet", "pages": 2}])
    blog = sec.save_section(A, None, "  Blog ", "/blog/")["id"]
    out = sec.build_sections(A)
    by = {s["label"]: s for s in out["sections"]}
    check("'Other' appears with it", list(by) == ["Blog", "Other"] and by["Other"]["built_in"])
    check("the two add up to the page total", totals(out) == (out["total"]["now"]["clicks"], out["total"]["now"]["impressions"]), str(totals(out)))
    check("Blog holds its two pages, heading link included", by["Blog"]["pages"] == 2 and by["Blog"]["now"]["clicks"] == 16 * 28)
    check("its line has one point per stored day", len(by["Blog"]["series"]) == 28 and set(by["Blog"]["series"]) == {16})
    check("what is left is listed under Other, most clicks first", [u["page"] for u in out["unmatched"]][:2] == [HOST + "/programs/x", HOST + "/programs/new"], str(out["unmatched"]))
    check("the folder now covered is no longer suggested, the other still is", [s["label"] for s in out["suggested"]] == ["Programs"])

    programs = sec.save_section(A, None, "Programs", "^https?://[^/]+/programs/")["id"]
    out = sec.build_sections(A, metric="impressions")
    by = {s["label"]: s for s in out["sections"]}
    check("three sections still add up", totals(out) == (out["total"]["now"]["clicks"], out["total"]["now"]["impressions"]))
    p = by["Programs"]
    check("Programs: impressions before and now", (p["before"]["impressions"], p["now"]["impressions"]) == (200 * 28, 1130 * 28), str(p["before"]))
    check("one rose, none fell, one is new", (p["rose"], p["fell"], p["new"], p["pages"], p["pages_before"]) == (1, 0, 1, 3, 2))
    check("and it reads as one page", p["reading"]["kind"] == "one_page" and "/programs/x is 97% of the gain" in p["reading"]["text"], p["reading"]["text"])
    check("Blog is steady apart from the heading link", by["Blog"]["reading"]["kind"] in ("steady", "one_page"), by["Blog"]["reading"]["text"])
    check("the website's movers name each page's section", out["movers"]["gains"][0]["section_id"] == programs)
    check("every section carries a click-through reading or none, and the website has a converting line or none",
          all("click_rate" in s for s in out["sections"]) and "converting" in out
          and (out["converting"] is None or {out["converting"]["best"], out["converting"]["worst"]} <= {s["id"] for s in out["sections"]}), str(out.get("converting")))
    check("by clicks the figures follow", sec.build_sections(A, metric="clicks")["sections"][1]["change"] == (24 - 3) * 28)
    check("an unknown range or metric falls back", (sec.build_sections(A, days=7, metric="x")["days"], sec.build_sections(A, days=7, metric="x")["metric"]) == (28, "clicks"))

    print("\ninside a section")
    inside = sec.section_pages(A, programs, metric="impressions")
    check("gains listed largest first, with the new page marked",
          [(e["page"], e["status"]) for e in inside["gains"]] == [(HOST + "/programs/x", "both"), (HOST + "/programs/new", "new")], str(inside["gains"]))
    check("before, now and the percentage", (inside["gains"][0]["before"], inside["gains"][0]["now"], inside["gains"][0]["change_pct"]) == (2800, 28000, 9.0))
    check("a page that did not move is not a loss", inside["losses"] == [] and inside["pages"] == 3)

    print("\nfirst match wins")
    b_only = sec.save_section(A, None, "Blog B", "/blog/b")["id"]
    check("a narrower section added last takes nothing", {s["label"]: s["pages"] for s in sec.build_sections(A)["sections"]}["Blog B"] == 0)
    check("the preview says where its pages are now", sec.preview(A, "/blog/b")["currently_in"] == [{"label": "Blog", "pages": 1}])
    sec.reorder_sections(A, [b_only, blog, programs])
    out = sec.build_sections(A)
    by = {s["label"]: s for s in out["sections"]}
    check("moved first, it takes its page from Blog", (by["Blog B"]["pages"], by["Blog"]["pages"]) == (1, 1) and [s["label"] for s in out["sections"]] == ["Blog B", "Blog", "Programs", "Other"])
    check("and the total has not changed", totals(out) == (out["total"]["now"]["clicks"], out["total"]["now"]["impressions"]))
    refused("a partial order", lambda: sec.reorder_sections(A, [blog]), "changed while you were reordering")
    refused("an order naming a section twice", lambda: sec.reorder_sections(A, [blog, blog, programs]), "changed while you were reordering")

    print("\nchanging, switching off, deleting")
    sec.save_section(A, blog, "Blog", "/nowhere/")
    check("a pattern that stops matching empties the section for every stored day",
          sql("SELECT count(*) FROM gsc_section_daily WHERE section_id = %s", (blog,), fetch=True)[0][0] == 0
          and sql("SELECT count(DISTINCT date) FROM gsc_section_daily WHERE site_url = %s", (A,), fetch=True)[0][0] == 56)
    sec.save_section(A, blog, "Blog", "/blog/")
    sec.save_section(A, b_only, "Blog B", "/blog/b", enabled=False)
    by = {s["label"]: s for s in sec.build_sections(A)["sections"]}
    check("switched off, its page goes back to Blog", (by["Blog B"]["pages"], by["Blog"]["pages"], by["Blog B"]["enabled"]) == (0, 2, False))
    check("the Explorer's list leaves it out", [o["label"] for o in sec.section_options(A)] == ["Blog", "Programs", "Other"])
    other = by["Other"]["id"]
    before = sql("SELECT count(*) FROM gsc_sections", fetch=True)[0][0]
    refused("a pattern Postgres rejects", lambda: sec.save_section(A, None, "Bad", "("), "Not a valid pattern")
    refused("no pattern", lambda: sec.save_section(A, None, "Empty", "   "), "needs a pattern")
    refused("no name", lambda: sec.save_section(A, None, "  ", "/x/"), "needs a name")
    refused("a name already used", lambda: sec.save_section(A, None, "blog", "/x/"), "already has a section called")
    refused("the name of the built-in section", lambda: sec.save_section(A, None, "Other", "/x/"), "already has a section called")
    refused("an unknown website", lambda: sec.save_section("sc-domain:nope.test", None, "X", "/x/"), "not one the plugin knows")
    refused("no website", lambda: sec.save_section("", None, "X", "/x/"), "Choose a website")
    refused("changing 'Other'", lambda: sec.save_section(A, other, "Mine", "/x/"), "no longer exists")
    refused("another website's section", lambda: sec.save_section(B, blog, "Blog", "/x/"), "no longer exists")
    refused("deleting 'Other'", lambda: sec.delete_section(other), "cannot be deleted")
    check("nothing refused was written", sql("SELECT count(*) FROM gsc_sections", fetch=True)[0][0] == before)

    print("\nthe sync's rollup")
    snapshot = lambda: sql("SELECT site_url, date, section_id, pages, clicks, impressions, position_weighted FROM gsc_section_daily ORDER BY 1, 2, 3", fetch=True)  # noqa: E731
    was = snapshot()
    sec.rollup_sections(A, since=LATEST - 3 * day, until=LATEST)
    sec.rollup_sections(B, since=LATEST - 3 * day)
    check("redoing the newest days changes nothing", snapshot() == was)
    check("a website with no sections still has no rows", sql("SELECT count(*) FROM gsc_section_daily WHERE site_url = %s", (B,), fetch=True)[0][0] == 0)
    rows(A, "/blog/late", 0, 0, 9, 90)
    sec.rollup_sections(A, since=LATEST, until=LATEST)
    check("a page that arrives is counted on its day only",
          sql("SELECT pages, clicks FROM gsc_section_daily WHERE section_id = %s AND date = %s", (blog, LATEST), fetch=True)[0] == (3, 25)
          and sql("SELECT pages, clicks FROM gsc_section_daily WHERE section_id = %s AND date = %s", (blog, LATEST - day), fetch=True)[0] == (2, 16))
    check("position is weighted by impressions", sql(
        "SELECT round(sum(position_weighted) / sum(impressions), 2) FROM gsc_section_daily WHERE section_id = %s", (blog,), fetch=True)[0][0] == 5)

    print("\nnot enough of the period before")
    sql("DELETE FROM gsc_page_daily WHERE site_url = %s AND date < %s", (A, LATEST - 30 * day))
    sec.rollup_sections(A)
    out = sec.build_sections(A)
    check("no change is claimed, and the days stored are given",
          out["enough"] is False and out["previous_days_stored"] == 3 and out["sections"][0]["change"] is None and out["movers"]["gains"] == [], str(out["previous_days_stored"]))

    print("\nthe plain table under the widget")
    try:
        import yaml
        panels = yaml.safe_load((th.ROOT / "dashboards" / "sections.yaml").read_text())["panels"]
        query = next(p["query"] for p in panels if p["id"] == "section_totals")
        listed = sql(query, fetch=True)
        check("its SQL runs as written, one row per section switched on",
              [r[1] for r in listed] == ["Blog", "Programs", "Other"] and listed[0][2] == 16 * 28 + 9, str(listed[0]))
    except ImportError:
        print("  skip  dashboard SQL (PyYAML not installed)")

    print("\ndeleting")
    check("once yes, twice no", sec.delete_section(b_only) is True and sec.delete_section(b_only) is False)
    sec.delete_section(programs)
    check("'Other' stays while one section is left", [s["label"] for s in sec.build_sections(A)["sections"]] == ["Blog", "Other"])
    sec.delete_section(blog)
    check("the last one takes 'Other' and every rollup with it",
          sql("SELECT count(*) FROM gsc_sections", fetch=True)[0][0] == 0 and sql("SELECT count(*) FROM gsc_section_daily", fetch=True)[0][0] == 0)


def main() -> int:
    pure_checks()
    if th.DSN:
        database_checks()
    else:
        print("\nGSC_TEST_DSN not set: database checks skipped")
    print()
    if th.failures:
        print(f"{th.failures} problem(s)")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
