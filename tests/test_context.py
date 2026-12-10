#!/usr/bin/env python3
"""Your context (the Overview's score) and what each page is worth (v0.14.0).

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: points for the AI report's age, which value
   applies to a page, a path from an address.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set). Every
   site, page and figure is invented.

USAGE
-----
    python tests/test_context.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_context.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_context as ctx  # noqa: E402
import google_search_console_onboarding as ob  # noqa: E402
import google_search_console_opportunities as op  # noqa: E402
import google_search_console_overview as ov  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B, C = th.A, th.B, th.C
LATEST, TODAY = th.LATEST, th.TODAY
day = dt.timedelta(days=1)


def pure_checks() -> None:
    print("points for the AI report's age")
    for behind, want in [(None, 0), (0, 20), (10, 20), (11, 10), (35, 10), (36, 0), (400, 0)]:
        check(f"{behind} days behind", ctx.ai_points(behind) == want, str(ctx.ai_points(behind)))

    print("\nwhich value applies to a page")
    values = {"/shoes": 2.5, "all": 0.4}
    check("its own", ctx.value_for(values, "https://alpha.test/shoes") == (2.5, "own"))
    check("its own, whatever the last slash or a # part", ctx.value_for(values, "https://alpha.test/shoes/#sizes") == (2.5, "own"))
    check("else the one for every page", ctx.value_for(values, "https://alpha.test/poles") == (0.4, "all"))
    check("else none", ctx.value_for({"/shoes": 2.5}, "https://alpha.test/poles") == (None, None) and ctx.value_for(None, "/x") == (None, None))
    check("a path from an address or a path", [ctx.path_of(p) for p in ("https://alpha.test/a/b/", "/a/b", "alpha.test/a/b#c", "https://alpha.test/", "https://alpha.test")]
          == ["/a/b", "/a/b", "/a/b", "", ""], str([ctx.path_of(p) for p in ("https://alpha.test/a/b/", "/a/b", "alpha.test/a/b#c", "https://alpha.test/", "https://alpha.test")]))


def answer(site, question, value):
    sql("""INSERT INTO gsc_onboarding (site_url, question_id, value) VALUES (%s, %s, %s::jsonb)
           ON CONFLICT (site_url, question_id) DO UPDATE SET value = EXCLUDED.value""", (site, question, json.dumps(value)))


def block(site):
    with th.get_pg_conn() as conn:
        return ctx.context_block(th.DictCursor(conn.cursor()), site, TODAY)


def database_checks() -> None:
    th.reset_database()
    for site, enabled, brand in ((A, True, ""), (B, True, "acme"), (C, False, "acme")):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', %s, %s)", (site, enabled, brand))
        sql("INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position) VALUES (%s, %s, 1, 10, 0, 5)", (site, LATEST))

    def points(site):
        return {i["id"]: i["points"] for i in block(site)["items"]}

    print("\na website with nothing added")
    b = block(A)
    check("five things, twenty each, none yet", [(i["id"], i["points"], i["of"]) for i in b["items"]] ==
          [("brand", 0, 20), ("money_pages", 0, 20), ("changes", 0, 20), ("ai_report", 0, 20), ("click_value", 0, 20)] and b["score"] == 0, str(b))
    details = {i["id"]: i["detail"] for i in b["items"]}
    check("each says what is missing", "Not set" in details["brand"] and "None named" in details["money_pages"] and "None in the last 90 days" in details["changes"]
          and "arrive with the next sync" in details["ai_report"] and "None set" in details["click_value"], str(details))
    check("each links to the tab where it is added", [(i["action"], i["tab"]) for i in b["items"]] ==
          [("Edit terms", "properties"), ("Name pages", "onboarding"), ("Log a change", "changes"), ("Import the latest", "imports"), ("Add values", "onboarding")])

    print("\npart way")
    answer(A, "money_pages", ["/shoes", "https://alpha.test/poles/", ""])                     # two named
    for n, ago in enumerate((3, 40, 89, 91)):                                                 # three inside 90 days, one outside
        sql("INSERT INTO gsc_changes (site_url, page, page_hash, changed_on, kind, note) VALUES (%s, %s, %s, %s, 'title', '')",
            (A, f"https://alpha.test/p{n}", store.text_hash(f"https://alpha.test/p{n}"), TODAY - ago * day))
    sql("INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr) VALUES (%s, %s, 1, 10, 0)", (A, TODAY - 16 * day))
    answer(A, "click_values", [{"page": "/shoes", "value": 2.5}, {"page": "https://alpha.test/poles", "value": 1}, {"page": "/zero", "value": 0}])
    p = points(A)
    check("four points a page, a change, a page's value; ten for a report 16 days behind",
          p == {"brand": 0, "money_pages": 8, "changes": 12, "ai_report": 10, "click_value": 8}, str(p))
    b = block(A)
    check("the score is their sum", b["score"] == 38)
    details = {i["id"]: i["detail"] for i in b["items"]}
    check("each says what is there", "2 pages named. Five gives the full score." in details["money_pages"] and "3 in the last 90 days" in details["changes"]
          and "16 days are missing" in details["ai_report"] and "2 pages have one" in details["click_value"], str(details))

    print("\nfull")
    sql("UPDATE gsc_sites SET brand_pattern = 'alpha' WHERE site_url = %s", (A,))
    answer(A, "money_pages", [f"/m{n}" for n in range(7)])
    for n in range(4, 9):
        sql("INSERT INTO gsc_changes (site_url, page, page_hash, changed_on, kind, note) VALUES (%s, %s, %s, %s, 'title', '')",
            (A, f"https://alpha.test/p{n}", store.text_hash(f"https://alpha.test/p{n}"), TODAY - 2 * day))
    sql("INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr) VALUES (%s, %s, 1, 10, 0)", (A, TODAY - 4 * day))
    answer(A, "click_values", [{"page": "ALL", "value": 0.4}, {"page": "/shoes", "value": 2.5}])
    b = block(A)
    check("never more than twenty each: 100", {i["id"]: i["points"] for i in b["items"]} ==
          {"brand": 20, "money_pages": 20, "changes": 20, "ai_report": 20, "click_value": 20} and b["score"] == 100, str(b["score"]))
    details = {i["id"]: i["detail"] for i in b["items"]}
    check("a value for every page is the full score, with pages that have their own named",
          details["click_value"] == "Set for every page, with 1 page that has its own.", details["click_value"])
    check("the report says it is up to date", "Up to date" in details["ai_report"])

    print("\nall websites")
    both = block(None)
    check("the average over the websites that are switched on (B has its brand terms and nothing else)",
          {i["id"]: i["points"] for i in both["items"]} == {"brand": 20, "money_pages": 10, "changes": 10, "ai_report": 10, "click_value": 10}
          and both["score"] == 60 and both["websites"] == 2, str(both))
    check("says on how many it is complete", both["items"][0]["detail"] == "Complete on 2 of 2 websites." and both["items"][1]["detail"] == "Complete on 1 of 2 websites.", str([i["detail"] for i in both["items"]]))

    print("\non the Overview")
    one = ov.build_overview(A, 28, today=TODAY)
    check("the Overview carries it", one["context"]["score"] == 100 and len(one["context"]["items"]) == 5 and one["onboarding"]["questions"] == 9, str(one.get("context")))

    print("\nthe ninth question")
    q = {x["id"]: x for x in ob.load_definition()["questions"]}["click_values"]
    saved = ob.validate_answer(q, [{"page": " /shoes ", "value": "2.50"}, {"page": "all", "value": 1}])
    check("a page and a value per row", saved == [{"page": "/shoes", "value": 2.5}, {"page": "all", "value": 1}], str(saved))
    for bad, why in (([{"page": "/x", "value": 0}], "at least"), ([{"page": "", "value": 1}], "is needed"), ([{"page": "/x", "value": "lots"}], "has to be a number")):
        try:
            ob.validate_answer(q, bad); check(f"refused: {why}", False)
        except ob.OnboardingError as exc:
            check(f"refused: {why}", why in str(exc), str(exc))

    print("\nwhat each page is worth")
    a = "https://alpha.test"

    def page(site, url, clicks, ago=1):
        sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
               VALUES (%s, %s, %s, %s, %s, 100, 0, 3)""", (site, LATEST - ago * day, store.text_hash(url), url, clicks))
    page(A, f"{a}/shoes", 100); page(A, f"{a}/shoes#sizes", 20); page(A, f"{a}/shoes", 30, ago=27)       # 150 in the 28 days
    page(A, f"{a}/shoes", 999, ago=28)                                                                   # the day before them
    page(A, f"{a}/poles/", 40); page(A, f"{a}/none", 0)
    for n in range(20):
        page(A, f"{a}/filler-{n:02d}", 300 - n)
    page(A, f"{a}/rare", 1)
    answer(A, "click_values", [{"page": "/shoes", "value": 2.5}, {"page": f"{a}/rare", "value": 10}])
    with th.get_pg_conn() as conn:
        v = op.page_value(th.DictCursor(conn.cursor()), A, LATEST)
    rows = {r["page"].replace(a, ""): r for r in v["rows"]}
    check("clicks in the 28 days, a heading's address counted with its page", rows["/shoes"]["clicks"] == 150, str(rows.get("/shoes")))
    check("worth is clicks times the page's own value", (rows["/shoes"]["value"], rows["/shoes"]["source"], rows["/shoes"]["worth"]) == (2.5, "own", 375.0))
    check("a page with its own value is listed however few its clicks", rows["/rare"]["worth"] == 10.0)
    check("fifteen rows: the valued ones first, by worth, then the most clicked without one",
          len(v["rows"]) == 15 and [r["page"].replace(a, "") for r in v["rows"]][:3] == ["/shoes", "/rare", "/filler-00"]
          and rows["/filler-00"]["worth"] is None and "/filler-13" not in rows, str([r["page"].replace(a, "") for r in v["rows"]]))
    check("how many have a value, and their total", v["any_value"] and v["valued"] == 2 and v["worth"] == 385.0
          and (v["from"], v["to"]) == ((LATEST - 27 * day).isoformat(), LATEST.isoformat()), str({k: x for k, x in v.items() if k != "rows"}))

    answer(A, "click_values", [{"page": "all", "value": 0.5}, {"page": "/shoes", "value": 2.5}])
    with th.get_pg_conn() as conn:
        v = op.page_value(th.DictCursor(conn.cursor()), A, LATEST)
    rows = {r["page"].replace(a, ""): r for r in v["rows"]}
    check("a value for every page fills the rest", rows["/filler-00"]["source"] == "all" and rows["/filler-00"]["worth"] == 150.0
          and rows["/shoes"]["source"] == "own" and v["valued"] == 15, str(rows["/filler-00"]))

    page(B, "https://beta.test/pegs", 500)
    with th.get_pg_conn() as conn:
        both = op.page_value(th.DictCursor(conn.cursor()), None, LATEST)
    by = {(r["site_url"], r["page"]): r for r in both["rows"]}
    check("all websites: each page uses its own website's values", by[(B, "https://beta.test/pegs")]["value"] is None
          and by[(A, f"{a}/shoes")]["value"] == 2.5 and all(r["site_url"] != C for r in both["rows"]), str(by[(B, "https://beta.test/pegs")]))
    sql("INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded) VALUES (%s, %s, %s, 'pegs', 1, 10, 0, 2, false)",
        (B, LATEST, store.text_hash("pegs")))
    o = op.build_opportunities(B)
    check("Opportunities carries it, and says when nothing is set", o["value"]["any_value"] is False and o["value"]["rows"][0]["worth"] is None, str(o.get("value")))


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
