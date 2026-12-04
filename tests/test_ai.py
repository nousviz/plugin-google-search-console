#!/usr/bin/env python3
"""The AI page's numbers (v0.12.0), block by block.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: a page's reading from its three inputs, and the
   chart's index.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): every
   block against a small known data set. Every site, search and page is
   invented.

USAGE
-----
    python tests/test_ai.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_ai.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_ai as ai  # noqa: E402
import google_search_console_segments as segments  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B, C = th.A, th.B, th.C
LATEST, TODAY = th.LATEST, th.TODAY
day = dt.timedelta(days=1)

LO, HI = LATEST - 100 * day, LATEST - 10 * day          # what the imported report covers
SPAN = (HI - LO).days + 1                                # 91 days

LONG_Q = "what are the best trail shoes for a beginner with wide feet"            # 12 words, a question, clicked
LONG_WRITE = "write me a very long plan for a first ultra marathon please"        # 11 words and an instruction
WRITE = "write a packing list for a three day hike"                               # 9 words: an instruction, not long
FOLLOW = "and what about waterproof ones"
COMPARE = "compare carbon poles vs aluminium poles"
TOOL = "recommend a lightweight running vest under 150 dollars for a 50 mile race"  # every day, same count, no click
UNEVEN = "which brands make the most durable trail running shoes for rocky terrain"  # unclicked but uneven
BRIEF = "are there any good trail running races in the alps this coming summer"      # steady, unclicked, 10 days only


def pure_checks() -> None:
    print("a page's reading")
    cases = [
        ((None, -0.5, 0.0), "unknown", "No ordinary figures"),
        ((0.70, None, None), "unknown", "Mostly seen inside AI answers"),
        ((0.05, None, None), "unknown", "No clicks a year earlier"),
        ((0.69, -0.315, 0.2), "ai", "Read inside the AI answer"),
        ((0.40, -0.10, None), "ai", "Read inside the AI answer"),            # both exactly on their thresholds
        ((0.20, -0.20, 0.3), "part", "AI is part of it"),
        ((0.20, -0.20, 2.5), "part", "ranking fell too"),
        ((0.09, -0.29, 3.0), "rank", "Not an AI effect: ranking fell"),
        ((0.09, -0.29, 0.4), "other", "little of this page"),
        ((0.09, -0.29, None), "other", "little of this page"),
        ((0.10, 0.24, 0.0), "quiet", "clicks holding"),
        ((0.15, -0.09, 0.0), "good", "Cited often and still clicked"),       # a 9% dip is not a fall
        ((0.69, 0.24, 5.0), "good", "Cited often and still clicked"),
    ]
    for args, kind, words in cases:
        got = ai.reading(*args)
        check(f"share {args[0]}, clicks {args[1]}, position {args[2]}", got[0] == kind and words in got[1], str(got))

    print("\nthe chart's index")
    weeks = [{"week": "2026-01-05", "all": 500, "ai": None}, {"week": "2026-01-12", "all": 1000, "ai": 50},
             {"week": "2026-01-19", "all": 1500, "ai": 100}, {"week": "2026-01-26", "all": 2000, "ai": None}]
    t = ai.index_weeks(weeks)
    check("both lines are 100 in the first week that has both", t["base_week"] == "2026-01-12" and t["has_ai"]
          and (t["weeks"][1]["all_index"], t["weeks"][1]["ai_index"]) == (100.0, 100.0), str(t["weeks"][1]))
    check("later weeks are relative to it", (t["weeks"][2]["all_index"], t["weeks"][2]["ai_index"]) == (150.0, 200.0), str(t["weeks"][2]))
    check("a week before it is drawn on neither line", (t["weeks"][0]["all_index"], t["weeks"][0]["ai_index"]) == (None, None))
    check("a week the import does not cover has no AI point", t["weeks"][3]["ai_index"] is None and t["weeks"][3]["all_index"] == 200.0)
    t = ai.index_weeks([{"week": "2026-01-05", "all": 400, "ai": None}, {"week": "2026-01-12", "all": 500, "ai": None}])
    check("with no import, all search alone is indexed from its first week",
          not t["has_ai"] and t["base_week"] == "2026-01-05" and [w["all_index"] for w in t["weeks"]] == [100.0, 125.0]
          and all(w["ai_index"] is None for w in t["weeks"]), str(t))
    check("no weeks at all", ai.index_weeks([]) == {"base_week": None, "has_ai": False, "weeks": []})
    check("change: nothing to compare with is not a change", ai._change(5, 0) is None and ai._change(5, None) is None and ai._change(15, 10) == 0.5)


def seed() -> None:
    th.reset_database()
    for site, enabled in ((A, True), (B, True), (C, False)):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', %s, 'acme')", (site, enabled))
    segments.ensure_default_segments()

    def daily(site, first_ago, impressions, clicks):
        sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
               SELECT %s, g::date, %s, %s, 0, 5 FROM generate_series(%s::date, %s::date, '1 day') g""",
            (site, clicks, impressions, LATEST - first_ago * day, LATEST))
    daily(A, 199, 1000, 30)
    daily(B, 27, 100, 1)
    daily(C, 199, 5000, 5)                                   # not enabled: must never be counted

    # Google's own AI figures for A: 50 a day, then 100 a day for the last 28 days of the report.
    sql("""INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr)
           SELECT %s, g::date, 1, CASE WHEN g::date > %s THEN 100 ELSE 50 END, 0 FROM generate_series(%s::date, %s::date, '1 day') g""",
        (A, HI - 28 * day, LO, HI))
    sql("""INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr) VALUES (%s, %s, 9, 9999, 0)""", (C, LATEST))
    sql("""INSERT INTO gsc_imports (site_url, kind, filename, rows_imported, date_min, date_max, imported_at)
           VALUES (%s, 'genai', 'older.zip', 1, %s, %s, now() - interval '40 days'),
                  (%s, 'genai', 'newer.zip', 1, %s, %s, now() - interval '5 days'),
                  (%s, 'crawl', 'crawl.zip', 1, %s, %s, now())""",
        (A, LO - 30 * day, HI - 30 * day, A, LO, HI, A, LATEST, LATEST))

    def q(site, query, first_ago, last_ago, impressions, clicks):
        sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
               SELECT %s, g::date, %s, %s, %s, %s, 0, 5, false FROM generate_series(%s::date, %s::date, '1 day') g""",
            (site, store.text_hash(query), query, clicks, impressions, LATEST - first_ago * day, LATEST - last_ago * day))
    q(A, LONG_Q, 27, 0, 10, 1)
    q(A, LONG_WRITE, 27, 0, 4, 0)
    q(A, WRITE, 27, 0, 6, 0)
    q(A, FOLLOW, 27, 0, 3, 0)
    q(A, COMPARE, 27, 0, 8, 1)
    q(A, "trail shoes", 27, 0, 50, 5)
    q(A, "how to lace trail shoes", 27, 0, 7, 1)
    q(A, "trail shoe sizes", 27, 0, 40, 0)                   # steady and unclicked, but three words
    q(A, TOOL, 27, 0, 40, 0)
    q(A, BRIEF, 9, 0, 40, 0)
    sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
           SELECT %s, %s::date - g, %s, %s, 0, 5 + g * 3, 0, 5, false FROM generate_series(0, 19) g""",
        (A, LATEST, store.text_hash(UNEVEN), UNEVEN))
    q(A, "ok make it shorter", 55, 28, 2, 0)                 # the 28 days before only
    q(A, LONG_Q, 55, 28, 10, 1)                              # and this one in both
    q(B, "how long do poles last", 27, 0, 200, 0)            # more named than B's total: the share must not go below zero
    q(C, "what is the best way to waterproof a pair of leather hiking boots", 27, 0, 900, 0)

    # The imported page list for A, and each page's ordinary figures for the report's dates and a year before.
    def page(path, ai_impressions, now=None, year=None, snapshot_ago=5, site=A):
        url = f"https://alpha.test{path}"
        sql("INSERT INTO gsc_genai_pages (site_url, snapshot_date, page, clicks, impressions) VALUES (%s, %s, %s, 1, %s)",
            (site, TODAY - snapshot_ago * day, url, ai_impressions))
        for spec, lo, hi in ((now, LO, HI), (year, LO - ai.YEAR * day, HI - ai.YEAR * day)):
            if spec:
                sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
                       SELECT %s, g::date, %s, %s, %s, %s, 0, %s FROM generate_series(%s::date, %s::date, '1 day') g""",
                    (site, store.text_hash(url), url, spec[1], spec[0], spec[2], lo, hi))
    #     path        AI    now: (impressions, clicks, position) a day    a year before
    page("/read",     600,  (10, 1, 5.0), (10, 2, 5.0))      # 66% in AI, clicks halved
    page("/part",     200,  (11, 1, 5.0), (11, 2, 5.0))      # 20% in AI, clicks halved
    page("/ranking",   50,  (20, 1, 9.0), (20, 2, 4.0))      # 3% in AI, clicks halved, five places worse
    page("/cited",    400,  (10, 2, 5.0), (10, 1, 5.0))      # 44% in AI, clicks doubled
    page("/other",     30,  (20, 1, 5.0), (20, 2, 5.0))      # 2% in AI, clicks halved, same position
    page("/quiet",     10,  (20, 2, 5.0), (20, 1, 5.0))
    page("/unknown",  500)                                    # in the report, nothing stored for it
    page("/new",      450,  (10, 1, 5.0), None)               # no year before
    page("/capped",  5000,  (10, 1, 5.0), (10, 2, 5.0))       # more AI impressions than the page has in all
    page("/older",   9999,  (10, 1, 5.0), (10, 2, 5.0), snapshot_ago=40)   # an earlier upload: not the latest list
    page("/elsewhere", 7777, None, None, site=C)


def database_checks() -> None:
    seed()
    a = ai.build_ai(A, today=TODAY)

    print("\nGoogle's own figures")
    g = a["google"]
    check("the 28 days up to the last imported day", g["imported"] and g["through"] == HI.isoformat() and g["from"] == (HI - 27 * day).isoformat(), str(g))
    check("impressions and clicks", (g["impressions"], g["clicks"]) == (2800, 28), str(g))
    check("against the 28 days before: doubled", g["previous_impressions"] == 1400 and g["impressions_change"] == 1.0, str(g))
    check("click rate, and all search's over the same days", g["ctr"] == 0.01 and g["all_ctr"] == 0.03, str((g["ctr"], g["all_ctr"])))
    li = a["last_import"]
    check("the last upload of that report, not an older one or another kind",
          li == {"imported": True, "imported_on": (TODAY - 5 * day).isoformat(), "days_ago": 5, "covers_from": LO.isoformat(), "covers_to": HI.isoformat()}, str(li))
    b = ai.build_ai(B, today=TODAY)
    check("a website with no report says so", b["google"] == {"imported": False, "through": None} and b["last_import"] == {"imported": False}
          and b["pages"] == {"imported": False, "rows": []}, str(b["google"]))

    print("\nthe chart")
    t = a["trend"]
    weeks = t["weeks"]
    mondays = [dt.date.fromisoformat(w["week"]) for w in weeks]
    check("whole weeks only, Monday to Sunday, none after the last stored day",
          all(m.weekday() == 0 for m in mondays) and mondays[-1] + 6 * day <= LATEST and mondays[-1] + 13 * day > LATEST
          and len(weeks) <= ai.TREND_WEEKS and all(w["all"] == 7000 for w in weeks), str((weeks[-1], len(weeks))))
    first_ai = next(m for m in mondays if m >= LO)
    last_ai = max(m for m in mondays if m + 6 * day <= HI)
    by = {w["week"]: w for w in weeks}
    check("the base week is the first whole week the report covers", t["has_ai"] and t["base_week"] == first_ai.isoformat()
          and by[first_ai.isoformat()]["ai"] == 350 and by[first_ai.isoformat()]["ai_index"] == 100.0, str(by[first_ai.isoformat()]))
    check("all search stays at 100, the AI line reaches 200", by[last_ai.isoformat()]["all_index"] == 100.0
          and by[last_ai.isoformat()]["ai"] == 700 and by[last_ai.isoformat()]["ai_index"] == 200.0, str(by[last_ai.isoformat()]))
    check("weeks the report does not wholly cover have no AI point",
          all((w["ai"] is None) == (not (LO <= m and m + 6 * day <= HI)) for w, m in zip(weeks, mondays)),
          str([(w["week"], w["ai"]) for w in weeks if (w["ai"] is None) != (not (LO <= dt.date.fromisoformat(w["week"]) and dt.date.fromisoformat(w["week"]) + 6 * day <= HI))]))
    tb = b["trend"]
    check("no report: all search alone, from its first whole week", not tb["has_ai"] and tb["weeks"] and tb["weeks"][0]["all_index"] == 100.0
          and all(w["ai_index"] is None for w in tb["weeks"]), str(tb))

    print("\nsearches that read like prompts")
    groups = {x["id"]: x for x in a["groups"]}
    def has(gid): return {e["query"] for e in groups[gid]["examples"]}
    check("six groups, in the page's order", [x["id"] for x in a["groups"]] == ["long", "followup", "instructions", "questions", "comparisons", "tracking"])
    check("long: ten words or more, a nine-word instruction is not", groups["long"]["searches"] == 5
          and has("long") == {LONG_Q, LONG_WRITE, TOOL, UNEVEN, BRIEF}, str((groups["long"]["searches"], sorted(has("long")))))
    check("long: impressions and clicks are the 28 days' sums", groups["long"]["impressions"] == 280 + 112 + 1120 + 400 + sum(5 + n * 3 for n in range(20))
          and groups["long"]["clicks"] == 28, str((groups["long"]["impressions"], groups["long"]["clicks"])))
    check("examples are the biggest first", [e["query"] for e in groups["long"]["examples"]][0] == TOOL and groups["long"]["examples"][0]["impressions"] == 1120)
    check("follow-up replies", has("followup") == {FOLLOW} and groups["followup"]["searches"] == 1, str(has("followup")))
    check("instructions: by the first word", has("instructions") == {LONG_WRITE, WRITE, COMPARE}, str(has("instructions")))
    check("questions", has("questions") == {LONG_Q, "how to lace trail shoes", UNEVEN, BRIEF}, str(has("questions")))
    check("comparisons: vs, and best ... for", has("comparisons") == {COMPARE, LONG_Q}, str(has("comparisons")))
    check("a search can sit in two groups", LONG_WRITE in has("long") and LONG_WRITE in has("instructions") and COMPARE in has("comparisons"))
    check("click rate from the sums", groups["comparisons"]["ctr"] == round(56 / 504, 6), str(groups["comparisons"]["ctr"]))
    tr = groups["tracking"]
    check("tracking tools: long searches asked the same number of times every day and never clicked",
          tr["searches"] == 3 and [e["query"] for e in tr["examples"]] == [TOOL, WRITE, LONG_WRITE] and tr["clicks"] == 0
          and tr["impressions"] == 1120 + 168 + 112, str(tr["examples"]))
    check("not one: an uneven one, one seen on ten days, a short one, a clicked one",
          not ({UNEVEN, BRIEF, "trail shoe sizes", LONG_Q} & {e["query"] for e in tr["examples"]}))
    p = a["prompts"]
    check("read like prompts: long, follow-up and instruction searches, each counted once",
          p["searches"] == 8 and p["previous"] == 2, str(p))      # before: the long question and "ok make it shorter"
    h = a["hidden"]
    named = int(sql("SELECT SUM(impressions) FROM gsc_query_daily WHERE site_url = %s AND date > %s", (A, LATEST - 28 * day), fetch=True)[0][0])
    check("impressions Google hides: the total less the named searches", h["total"] == 28000 and h["named"] == named
          and h["share"] == round(1 - named / 28000, 4), str(h))
    check("more named than the total never gives a share below zero", b["hidden"] == {"total": 2800, "named": 2800, "share": 0.0}, str(b["hidden"]))

    print("\nan operator's own pattern for a built-in group")
    sql("UPDATE gsc_segments SET pattern = %s WHERE slug = 'prompt-verbs'", (r"^recommend\y",))
    edited = {x["id"]: x for x in ai.build_ai(A, today=TODAY)["groups"]}
    check("is the one the page uses", {e["query"] for e in edited["instructions"]["examples"]} == {TOOL}, str(edited["instructions"]["examples"]))
    sql("DELETE FROM gsc_segments WHERE slug = 'prompt-verbs'")
    restored = {x["id"]: x for x in ai.build_ai(A, today=TODAY)["groups"]}
    check("and with the group deleted the built-in pattern is used", {e["query"] for e in restored["instructions"]["examples"]} == {LONG_WRITE, WRITE, COMPARE})

    print("\npages Google's AI shows")
    pg = a["pages"]
    rows = {r["page"].replace("https://alpha.test", ""): r for r in pg["rows"]}
    check("the latest upload's list only, biggest first", "/older" not in rows and len(rows) == 9
          and [r["ai_impressions"] for r in pg["rows"]] == sorted((r["ai_impressions"] for r in pg["rows"]), reverse=True), str(sorted(rows)))
    check("the dates are the report's own", (pg["from"], pg["to"]) == (LO.isoformat(), HI.isoformat()) and pg["snapshot"] == (TODAY - 5 * day).isoformat(), str((pg["from"], pg["to"])))
    r = rows["/read"]
    check("share in AI, clicks against a year before", r["all_impressions"] == 10 * SPAN and r["share"] == round(600 / (10 * SPAN), 4)
          and r["clicks"] == SPAN and r["clicks_year_ago"] == 2 * SPAN and r["clicks_change"] == -0.5 and r["position_change"] == 0.0, str(r))
    want = {"/read": "ai", "/part": "part", "/ranking": "rank", "/cited": "good", "/other": "other", "/quiet": "quiet",
            "/unknown": "unknown", "/new": "unknown", "/capped": "ai"}
    got = {k: v["reading_kind"] for k, v in rows.items()}
    check("every reading", got == want, str({k: (got.get(k), want[k]) for k in want if got.get(k) != want[k]}))
    check("ranking: five places worse", rows["/ranking"]["position_change"] == 5.0 and "ranking fell" in rows["/ranking"]["reading"], str(rows["/ranking"]))
    check("nothing stored for the page: no share, and it says so", rows["/unknown"]["share"] is None and rows["/unknown"]["all_impressions"] is None)
    check("no year before: no change, and it says so", rows["/new"]["clicks_change"] is None and rows["/new"]["clicks_year_ago"] is None
          and "Mostly seen inside AI answers" in rows["/new"]["reading"], str(rows["/new"]))
    check("a share is never above the whole", rows["/capped"]["share"] == 1.0)

    print("\nall websites")
    both = ai.build_ai(None, today=TODAY)
    check("enabled ones only", both["google"]["impressions"] == 2800 and both["hidden"]["total"] == 28000 + 2800
          and not any("alps" in e["query"] and False for x in both["groups"] for e in x["examples"])
          and all("leather hiking boots" not in e["query"] for x in both["groups"] for e in x["examples"])
          and all(r["site_url"] == A for r in both["pages"]["rows"]), str(both["google"]))
    check("questions across both", {x["id"]: x for x in both["groups"]}["questions"]["searches"] == 5)
    th.reset_database()
    check("an empty install answers without error and says so", ai.build_ai(None) == {"site_url": None, "empty": True, "last_date": None})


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
