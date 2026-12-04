#!/usr/bin/env python3
"""The Overview's numbers (v0.7.0), block by block.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: which measurement changes are noted for a
   period, when a year-on-year caution is raised, and the likely reason
   given for a page's change in clicks.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): every
   block of the page against a small known data set, including (v0.15.0)
   clicks by country and the top searches with their lines.

USAGE
-----
    python tests/test_overview.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_overview.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_overview as ov  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B, C = th.A, th.B, th.C
TODAY, LATEST, OLDEST = th.TODAY, th.LATEST, th.OLDEST
day = dt.timedelta(days=1)


def pure_checks() -> None:
    d = dt.date
    print("what gets a note, and when year on year gets a caution")

    def ids(result):
        return [n["id"] for n in result["notes"]]

    r = ov.notes_for(d(2026, 11, 3), d(2026, 11, 30), (d(2025, 11, 4), d(2025, 12, 1)))
    check("Nov 2026 against Nov 2025: last year sits inside Google's logging error",
          ids(r) == ["impressions-logging-2025"] and r["notes"][0]["applies_to"] == "last year's figures"
          and r["caution"] == ["ctr", "impressions", "position"], str(r["caution"]))
    check("clicks are never cautioned", "clicks" not in r["caution"])

    r = ov.notes_for(d(2025, 8, 2), d(2026, 11, 30), None)
    marks = {n["id"]: n["mark"] for n in r["notes"]}
    check("notes are listed in the order their markers appear on the chart",
          ids(r) == ["deep-results-2025", "impressions-logging-2025", "faq-rich-results-2026"], str(ids(r)))
    check("16 months, no last year: all three noted with a marker, no caution",
          marks == {"impressions-logging-2025": "2026-04-27", "deep-results-2025": "2025-09-11",
                    "faq-rich-results-2026": "2026-05-07"} and r["caution"] == [], str(marks))

    r = ov.notes_for(d(2026, 8, 1), d(2026, 8, 28), (d(2025, 8, 2), d(2025, 8, 29)))
    check("Aug 2026 against Aug 2025: both the logging error and the Sept 2025 switch apply",
          set(ids(r)) == {"impressions-logging-2025", "deep-results-2025"}
          and r["caution"] == ["ctr", "impressions", "position"], str(ids(r)))

    r = ov.notes_for(d(2027, 6, 1), d(2027, 6, 28), (d(2026, 6, 2), d(2026, 6, 29)))
    check("Jun 2027 against Jun 2026: both counted the same way, nothing to say",
          r["notes"] == [] and r["caution"] == [], str(ids(r)))

    kept = ov.KNOWN_CHANGES
    ov.KNOWN_CHANGES = tuple(c for c in kept if c["id"] == "faq-rich-results-2026")
    try:
        r = ov.notes_for(d(2026, 6, 1), d(2026, 6, 28), (d(2025, 6, 2), d(2025, 6, 29)))
        check("a minor change raises no caution and is not listed for last year alone",
              r["caution"] == [] and r["notes"] == [])
        r = ov.notes_for(d(2026, 4, 20), d(2026, 5, 17), None)
        check("but it is listed when it falls inside the period",
              ids(r) == ["faq-rich-results-2026"] and r["notes"][0]["mark"] == "2026-05-07")
    finally:
        ov.KNOWN_CHANGES = kept
    check("every known change names its source and a link",
          all(c["source"] and c["url"].startswith("https://") and c["affects"] for c in ov.KNOWN_CHANGES))

    print("\nthe likely reason for a page's change")

    def m(clicks, impressions, position):
        return {"clicks": clicks, "impressions": impressions, "position": position,
                "ctr": clicks / impressions if impressions else None}

    for name, cur, prev, want in [
        ("ranking improved", m(30, 500, 3.0), m(10, 500, 8.0), "Position up from 8.0"),
        ("ranking fell", m(10, 500, 6.0), m(30, 500, 3.0), "Position down from 3.0"),
        ("more people searching", m(20, 1000, 5.0), m(10, 500, 5.0), "More searches"),
        ("fewer people searching", m(8, 400, 5.0), m(10, 500, 5.0), "Fewer searches"),
        ("same visibility, fewer clicks", m(10, 500, 2.0), m(20, 500, 2.0), "Seen as often, clicked less"),
        ("same visibility, more clicks", m(20, 500, 2.0), m(10, 500, 2.0), "Seen as often, clicked more"),
        ("a new page", m(5, 100, 4.0), m(0, 0, None), "New in search results"),
        ("a page that vanished", m(0, 0, None), m(8, 200, 4.0), "No longer shown"),
        ("small changes all round", m(11, 520, 5.2), m(10, 500, 5.0), "No single cause"),
        ("position wins over demand", m(30, 1000, 3.0), m(10, 500, 8.0), "Position up from 8.0"),
    ]:
        got = ov.reason_for(cur, prev)
        check(name, got == want, got)


def seed() -> None:
    th.reset_database()
    for site, enabled in ((A, True), (B, True), (C, False)):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', %s, 'acme')",
            (site, enabled))
    recent = LATEST - 200 * day
    # A: everything Google holds. 100 clicks a day lately, 50 a day before that.
    sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
           SELECT %s, g::date, CASE WHEN g::date > %s THEN 100 ELSE 50 END,
                  CASE WHEN g::date > %s THEN 2000 ELSE 3000 END, 0, CASE WHEN g::date > %s THEN 10 ELSE 20 END
           FROM generate_series(%s::date, %s::date, '1 day') g""", (A, recent, recent, recent, OLDEST, LATEST))
    # B: thirty days only. C: switched off, and must never count.
    for site, clicks in ((B, 10), (C, 999)):
        sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
               SELECT %s, g::date, %s, 200, 0, 5 FROM generate_series(%s::date, %s::date, '1 day') g""",
            (site, clicks, LATEST - 29 * day, LATEST))
    # Searches for A: 91 days now and the same 91 days a year earlier.
    for shift, branded, plain in ((0, 30, 20), (ov.YEAR, 10, 10)):
        for query, flag, clicks in (("acme boots", True, branded), ("how to lace boots", False, plain)):
            sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
                   SELECT %s, g::date, %s, %s, %s, 400, 0, 4, %s FROM generate_series(%s::date, %s::date, '1 day') g""",
                (A, store.text_hash(query), query, clicks, flag,
                 LATEST - (90 + shift) * day, LATEST - shift * day))
    sql("""INSERT INTO gsc_branded_daily (site_url, date, classification, clicks, impressions, ctr, position)
           SELECT %s, g::date, c.k, c.n, 100, 0, 3 FROM generate_series(%s::date, %s::date, '1 day') g,
                  (VALUES ('BRANDED', 55), ('NON_BRANDED', 45)) AS c(k, n)""", (A, LATEST - 90 * day, LATEST))
    # Pages for A: (page, clicks/impressions/position before, then now); None = no rows.
    split = LATEST - 27 * day
    for page, before, now in (
        ("/up-position", (10, 500, 8), (30, 500, 3)),
        ("/down-position", (30, 500, 3), (10, 500, 6)),
        ("/more-searches", (10, 500, 5), (20, 1000, 5)),
        ("/clicked-less", (20, 500, 2), (10, 500, 2)),
        ("/new", None, (5, 100, 4)),
        ("/gone", (8, 200, 4), None),
        ("/flat", (7, 300, 9), (7, 300, 9)),
    ):
        url = "https://alpha.test" + page
        for values, first, last in ((before, split - 28 * day, split - day), (now, split, LATEST)):
            if values:
                sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
                       SELECT %s, g::date, %s, %s, %s, %s, 0, %s FROM generate_series(%s::date, %s::date, '1 day') g""",
                    (A, store.text_hash(url), url, values[0], values[1], values[2], first, last))
    # Uploads for A: one current, one behind, one never, links uploaded ten days ago.
    sql("INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions) SELECT %s, g::date, 1, 50 FROM generate_series(%s::date, %s::date, '1 day') g",
        (A, LATEST - 40 * day, LATEST - 5 * day))
    sql("INSERT INTO gsc_crawl_daily (site_url, date, requests) SELECT %s, g::date, 10 FROM generate_series(%s::date, %s::date, '1 day') g",
        (A, LATEST - 90 * day, LATEST - 60 * day))
    sql("INSERT INTO gsc_links_latest (site_url, linking_page, last_crawled) VALUES (%s, 'https://elsewhere.test/a', %s)",
        (A, LATEST - 300 * day))
    for kind, age in (("genai", 3), ("crawl", 58), ("links", 10)):
        sql("INSERT INTO gsc_imports (site_url, kind, filename, rows_imported, imported_at) VALUES (%s, %s, 'export.zip', 5, now() - %s * interval '1 day')",
            (A, kind, age))


def places_and_searches() -> None:
    """Where the clicks come from, and the top searches (v0.15.0).

    Seeded here, after the checks above, because those count on the device
    and country table being empty and on A having exactly two searches.
    """
    split = LATEST - 27 * day
    now, before = (split, LATEST), (split - 28 * day, split - day)

    def place(site, window, device, country, clicks, position=3):
        sql("""INSERT INTO gsc_dim_daily (site_url, date, device, country, clicks, impressions, ctr, position)
               SELECT %s, g::date, %s, %s, %s, 100, 0, %s FROM generate_series(%s::date, %s::date, '1 day') g""",
            (site, device, country, clicks, position, window[0], window[1]))

    def search(site, window, query, clicks, position=4, branded=False, impressions=400):
        sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
               SELECT %s, g::date, %s, %s, %s, %s, 0, %s, %s FROM generate_series(%s::date, %s::date, '1 day') g""",
            (site, store.text_hash(query), query, clicks, impressions, position, branded, window[0], window[1]))

    # A now: one country on two devices, a second, and one too small for a map.
    place(A, now, "DESKTOP", "usa", 6, 2)
    place(A, now, "MOBILE", "usa", 4, 4)
    place(A, now, "MOBILE", "gbr", 5)
    place(A, now, "DESKTOP", "mlt", 1)
    place(A, now, "DESKTOP", "", 50)          # a row with no country is not a country
    # A before: one smaller, one larger, one that has since gone.
    place(A, before, "DESKTOP", "usa", 5)
    place(A, before, "MOBILE", "gbr", 10)
    place(A, before, "DESKTOP", "deu", 2)
    # B: this period only. C is switched off.
    place(B, now, "MOBILE", "usa", 1)
    place(B, now, "MOBILE", "can", 3)
    place(C, now, "DESKTOP", "usa", 999)

    print("\nwhere the clicks come from")
    c = ov.build_overview(A, 28, today=TODAY)["countries"]
    by = {r["code"]: r for r in c["rows"]}
    check("largest first, by upper-case code; a country that has gone is still listed",
          [r["code"] for r in c["rows"]] == ["USA", "GBR", "MLT", "DEU"], str([r["code"] for r in c["rows"]]))
    check("a country is summed across devices, CTR and position recomputed",
          (by["USA"]["clicks"], by["USA"]["impressions"], by["USA"]["ctr"], by["USA"]["position"]) == (280, 5600, 0.05, 3.0),
          str(by["USA"]))
    check("shares are of the countries' own total and add up to one",
          c["total_clicks"] == 448 and by["USA"]["share"] == 0.625
          and abs(sum(r["share"] for r in c["rows"]) - 1) < 0.001, str(c["total_clicks"]))
    check("change against the period before: up, down, new, gone",
          c["enough"] is True and [(k, by[k]["change"]) for k in ("USA", "GBR", "MLT", "DEU")]
          == [("USA", 140), ("GBR", -140), ("MLT", 28), ("DEU", -56)], str({k: v["change"] for k, v in by.items()}))
    check("countries with clicks are counted apart from those only seen before",
          c["with_clicks"] == 3 and by["DEU"]["clicks"] == 0 and by["DEU"]["previous_clicks"] == 56)
    check("the period is the one on the page", (c["from"], c["to"], c["days"]) == (split.isoformat(), LATEST.isoformat(), 28))
    both = {r["code"]: r for r in ov.build_overview(None, 28, today=TODAY)["countries"]["rows"]}
    check("all websites: added together, the switched-off one not",
          both["USA"]["clicks"] == 308 and both["CAN"]["clicks"] == 84, str(both["USA"]["clicks"]))
    alone = ov.build_overview(B, 28, today=TODAY)["countries"]
    check("no period before stored: no change given, and that is said",
          alone["enough"] is False and [r["code"] for r in alone["rows"]] == ["CAN", "USA"]
          and all(r["change"] is None and r["previous_clicks"] is None for r in alone["rows"]))
    long = ov.build_overview(A, 480, today=TODAY)["countries"]
    lby = {r["code"]: r for r in long["rows"]}
    check("16 months: every stored day, no comparison",
          long["enough"] is False and lby["USA"]["clicks"] == 420 and lby["DEU"]["clicks"] == 56
          and lby["USA"]["change"] is None, str(lby["USA"]))

    # Searches for A, beside the two the seed gave it (30 and 20 clicks a day).
    search(A, (LATEST - 9 * day, LATEST), "boot polish", 50, position=2)
    search(A, now, "leather care", 5, position=3)
    search(A, before, "leather care", 40, position=9)
    search(A, now, "boot laces", 0, impressions=10)
    search(A, before, "last year's boots", 60)
    search(B, now, "acme boots", 10)
    search(C, now, "gamma secret", 999)

    print("\ntop searches")
    t = ov.build_overview(A, 28, today=TODAY)["top_queries"]
    rows = {r["query"]: r for r in t["rows"]}
    check("most clicks first; one with no clicks last; one only seen before is not listed",
          [r["query"] for r in t["rows"]] == ["acme boots", "how to lace boots", "boot polish", "leather care", "boot laces"],
          str([r["query"] for r in t["rows"]]))
    check("28 days: one point a day, oldest first",
          t["grain"] == "day" and len(t["dates"]) == 28 and (t["dates"][0], t["dates"][-1]) == (split.isoformat(), LATEST.isoformat())
          and rows["acme boots"]["series"] == [30] * 28)
    check("a stored day without the search is zero, not missing",
          rows["boot polish"]["series"] == [0] * 18 + [50] * 10, str(rows["boot polish"]["series"]))
    check("a new search: all of it is change, and it has no earlier position",
          (rows["boot polish"]["clicks"], rows["boot polish"]["change"], rows["boot polish"]["previous_clicks"],
           rows["boot polish"]["previous_position"]) == (500, 500, 0, None), str(rows["boot polish"]))
    check("a falling search: change, position now and position before",
          (rows["leather care"]["clicks"], rows["leather care"]["change"], rows["leather care"]["position"],
           rows["leather care"]["previous_position"]) == (140, -980, 3.0, 9.0), str(rows["leather care"]))
    check("brand searches are tagged", rows["acme boots"]["branded"] is True and rows["boot polish"]["branded"] is False)
    with th.get_pg_conn() as conn:
        two = ov.top_queries_block(th.DictCursor(conn.cursor()), A, LATEST, 28, limit=2)
    check("the list stops at its limit", [r["query"] for r in two["rows"]] == ["acme boots", "how to lace boots"])
    every = {r["query"]: r for r in ov.build_overview(None, 28, today=TODAY)["top_queries"]["rows"]}
    check("all websites: the same search added together, branded if any website calls it so, the switched-off one left out",
          every["acme boots"]["clicks"] == 840 + 280 and every["acme boots"]["branded"] is True and "gamma secret" not in every,
          str(every["acme boots"]["clicks"]))
    q = ov.build_overview(A, 90, today=TODAY)["top_queries"]
    qrows = {r["query"]: r for r in q["rows"]}
    check("three months: one point a week, twelve whole weeks counted back from the newest day",
          q["grain"] == "week" and len(q["dates"]) == 12 and q["dates"][-1] == (LATEST - 6 * day).isoformat()
          and q["dates"][0] == (LATEST - 83 * day).isoformat() and qrows["acme boots"]["series"] == [210] * 12,
          str(q["dates"][:2]))
    check("three months with one earlier day stored: no change given",
          q["enough"] is False and q["previous_days_stored"] == 1 and qrows["acme boots"]["change"] is None
          and qrows["acme boots"]["previous_position"] is None, str(q["previous_days_stored"]))
    whole = ov.build_overview(A, 480, today=TODAY)["top_queries"]
    check("16 months: the last 28 days, as for pages that moved", whole["days"] == 28 and whole["grain"] == "day")
    sql("DELETE FROM gsc_query_daily WHERE site_url = %s AND date = %s", (A, LATEST - 3 * day))
    gap = ov.build_overview(A, 28, today=TODAY)["top_queries"]
    check("a day that is not stored is left out of the line, not drawn as zero",
          len(gap["dates"]) == 27 and (LATEST - 3 * day).isoformat() not in gap["dates"]
          and len(gap["rows"][0]["series"]) == 27 and 0 not in gap["rows"][0]["series"])
    check("and a week with a day missing is left out too",
          len(ov.build_overview(A, 90, today=TODAY)["top_queries"]["dates"]) == 11)


def database_checks() -> None:
    seed()
    window = (LATEST - OLDEST).days + 1

    print("\nhistory strip")
    h = ov.build_overview(None, 28, today=TODAY)["history"]
    by = {x["id"]: x for x in h["datasets"]}
    check("all websites: two enabled properties, the switched-off one left out",
          h["properties"] == 2 and h["window_days"] == window and h["available_from"] == OLDEST.isoformat(), str(h["properties"]))
    check("one holds everything, the other has older days to fetch",
          h["properties_complete"] == 1 and h["older_days_left"] == (LATEST - 29 * day - OLDEST).days, str(h["older_days_left"]))
    check("daily totals: stored days counted across both, bar spans the window",
          by["gsc_daily"]["days"] == window + 30 and by["gsc_daily"]["expected"] == 2 * window
          and by["gsc_daily"]["left_pct"] == 0 and by["gsc_daily"]["width_pct"] == 100, str(by["gsc_daily"]))
    check("searches: 91 days now and a year ago", by["gsc_query_daily"]["days"] == 182, str(by["gsc_query_daily"]["days"]))
    check("a dataset with nothing stored has an empty bar",
          by["gsc_dim_daily"]["days"] == 0 and by["gsc_dim_daily"]["width_pct"] == 0 and by["gsc_dim_daily"]["first"] is None)
    check("the recent end: newest day stored, and nothing behind when it is Google's newest",
          (h["newest_stored"], h["days_behind"]) == (LATEST.isoformat(), 0), str((h["newest_stored"], h["days_behind"])))
    sql("DELETE FROM gsc_daily WHERE site_url = %s AND date > %s", (B, LATEST - 3 * day))
    lag = ov.build_overview(None, 28, today=TODAY)["history"]
    check("several websites: judged by the one furthest behind",
          (lag["newest_stored"], lag["days_behind"]) == ((LATEST - 3 * day).isoformat(), 3), str((lag["newest_stored"], lag["days_behind"])))
    check("one website on its own is judged by itself", ov.build_overview(A, 28, today=TODAY)["history"]["days_behind"] == 0)
    sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
           SELECT %s, g::date, 10, 200, 0, 5 FROM generate_series(%s::date, %s::date, '1 day') g""", (B, LATEST - 2 * day, LATEST))
    hb = {x["id"]: x for x in ov.build_overview(B, 28, today=TODAY)["history"]["datasets"]}["gsc_daily"]
    check("one website with 30 days: a short bar at the right-hand end",
          hb["days"] == 30 and abs(hb["left_pct"] + hb["width_pct"] - 100) < 0.05 and hb["width_pct"] < 8, str(hb))

    print("\nreports you have to upload")
    out = ov.build_overview(A, 28, today=TODAY)
    ups = {u["kind"]: u for u in out["uploads"]}
    check("four reports, in a fixed order", [u["kind"] for u in out["uploads"]] == ["genai", "crawl", "coverage", "links"])
    check("Generative AI: reaches 7 days ago, current",
          ups["genai"]["status"] == "current" and ups["genai"]["through"] == (LATEST - 5 * day).isoformat() and ups["genai"]["days_old"] == 7, str(ups["genai"]))
    check("crawl stats: reaches 62 days ago, behind", ups["crawl"]["status"] == "behind" and ups["crawl"]["days_old"] == 62)
    check("page indexing: never uploaded", ups["coverage"]["status"] == "never" and ups["coverage"]["through"] is None)
    check("links: judged by the age of the upload, not of the oldest link",
          ups["links"]["status"] == "current" and ups["links"]["days_old"] == 10, str(ups["links"]))
    check("two of four current; each says where to download it",
          out["uploads_current"] == 2 and all(u["where"] and u["feeds"] for u in out["uploads"]))
    check("another website's uploads do not count for this one",
          all(u["status"] == "never" for u in ov.build_overview(B, 28, today=TODAY)["uploads"]))

    print("\nheadline numbers and the chart")
    t = out["totals"]
    check("28 days: sums, CTR and position recomputed",
          (t["clicks"], t["impressions"], t["ctr"], t["position"]) == (2800, 56000, 0.05, 10.0), str(t))
    check("the period before, and the same days last year",
          out["previous"]["clicks"] == 2800 and out["last_year"]["clicks"] == 1400 and out["last_year"]["position"] == 20.0)
    check("the period ends at the newest stored day",
          out["to"] == LATEST.isoformat() and out["from"] == (LATEST - 27 * day).isoformat() and out["grain"] == "day")
    check("28 points, each with last year's value beside it",
          len(out["series"]) == 28 and all(p["clicks"] == 100 and p["last_year"]["clicks"] == 50 for p in out["series"]))
    check("the notes and the caution are filled from the same windows",
          out["caution"] == ov.notes_for(LATEST - 27 * day, LATEST, (LATEST - 27 * day - ov.YEAR * day, LATEST - ov.YEAR * day))["caution"])
    both = ov.build_overview(None, 28, today=TODAY)
    check("all websites: enabled ones added together, the switched-off one not",
          both["totals"]["clicks"] == 2800 + 280, str(both["totals"]["clicks"]))
    small = ov.build_overview(B, 28, today=TODAY)
    check("30 days stored: no period before, no last year, and that is said, not guessed",
          small["totals"]["clicks"] == 280 and small["previous"] is None and small["last_year"] is None
          and all(p["last_year"] is None for p in small["series"]))
    long = ov.build_overview(A, 480, today=TODAY)
    check("16 months: weekly points, whole weeks only, no comparison",
          long["grain"] == "week" and long["previous"] is None and long["last_year"] is None
          and 66 <= len(long["series"]) <= 70 and long["series"][-1]["clicks"] == 700 and long["series"][0]["clicks"] == 350,
          f"{len(long['series'])} points")
    check("16 months: the total covers every stored day", long["totals"]["clicks"] == 200 * 100 + (window - 200) * 50, str(long["totals"]["clicks"]))
    check("an unknown range is read as 28 days", ov.build_overview(A, 7, today=TODAY)["days"] == 28)

    print("\nbrand, named searches, pages that moved")
    b = out["brand"]
    check("brand: three months now", (b["now"]["branded"], b["now"]["non_branded"]) == (91 * 30, 91 * 20) and b["now"]["non_branded_share"] == 0.4)
    check("brand: the same three months last year", b["then"] and (b["then"]["branded"], b["then"]["non_branded"]) == (910, 910))
    check("brand: Google's own split alongside", b["google_branded_share"] == 0.55)
    check("brand: no last year when it is not stored",
          small["brand"]["then"] is None and small["brand"]["then_days_stored"] == 0)
    n = out["named"]
    check("named searches: half the clicks, two searches",
          (n["named_clicks"], n["total_clicks"], n["hidden_clicks"], n["named_share"], n["searches"]) == (1400, 2800, 1400, 0.5, 2), str(n))
    mv = out["movers"]
    gains = [(x["page"].rsplit("/", 1)[1], x["change"], x["reason"]) for x in mv["gains"]]
    losses = [(x["page"].rsplit("/", 1)[1], x["change"], x["reason"]) for x in mv["losses"]]
    check("gains, largest first, each with its reason",
          gains == [("up-position", 560, "Position up from 8.0"), ("more-searches", 280, "More searches"),
                    ("new", 140, "New in search results")], str(gains))
    check("losses, largest first, each with its reason",
          losses == [("down-position", -560, "Position down from 3.0"), ("clicked-less", -280, "Seen as often, clicked less"),
                     ("gone", -224, "No longer shown")], str(losses))
    check("a page that did not move is not listed", all("flat" not in x["page"] for x in mv["gains"] + mv["losses"]))
    check("no pages listed when the period before is not stored",
          small["movers"]["enough"] is False and small["movers"]["gains"] == [])

    places_and_searches()

    print("\nnothing stored")
    th.reset_database()
    empty = ov.build_overview(None, 28, today=TODAY)
    check("an empty install answers without error and says so",
          empty["empty"] is True and "totals" not in empty and empty["history"]["properties"] == 0
          and all(u["status"] == "never" for u in empty["uploads"]))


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
