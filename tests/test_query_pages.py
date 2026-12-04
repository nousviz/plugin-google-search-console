#!/usr/bin/env python3
"""Each search with its page (v0.13.0): the sync step and the two lists.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).
Everything here needs a database, so without GSC_TEST_DSN it is skipped.
Every site, search and page is invented.

USAGE
-----
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_query_pages.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_changes as changes  # noqa: E402
import google_search_console_opportunities as opportunities  # noqa: E402
import google_search_console_query_pages as qp  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql, sync = th.check, th.sql, th.sync
A, B, C = th.A, th.B, th.C
LATEST = th.LATEST
day = dt.timedelta(days=1)
START = LATEST - (qp.WINDOW_DAYS - 1) * day


def stored(site):
    return sql("SELECT query, page, clicks, window_start, window_end FROM gsc_query_page WHERE site_url = %s ORDER BY clicks DESC, query", (site,), fetch=True)


def pair(query, page, clicks, impressions, position):
    return {"keys": [query, page], "clicks": clicks, "impressions": impressions, "ctr": 0, "position": position}


def writing_checks() -> None:
    print("the sync step")
    th.reset_database()
    th.seed_recent(A, 5)
    script = sync.GoogleSearchConsoleSync()
    script._surface_warned = set()
    google = th.FakeGoogle()
    config = th.FakeConfig(google)
    google.pairs = [pair("boots", "https://alpha.test/boots", 9, 90, 2.0), pair("boots", "https://alpha.test/boots#sizes", 1, 10, 3.0),
                    pair("laces", "https://alpha.test/laces", 4, 40, 5.0)]
    wrote = script._sync_query_pages(google, config, A, LATEST)
    rows = stored(A)
    check("one request for the 90 days up to the newest day", google.windows == [(A, START.isoformat(), LATEST.isoformat(), 0)], str(google.windows))
    check("every pair is stored, with the days it covers", wrote == 3 and len(rows) == 3 and all(r[3] == START and r[4] == LATEST for r in rows), str(rows))

    google.windows.clear()
    check("the same day again asks Google for nothing", script._sync_query_pages(google, config, A, LATEST) == 0 and google.windows == [])

    google.pairs = [pair("soles", "https://alpha.test/soles", 2, 20, 4.0)]
    script._sync_query_pages(google, config, A, LATEST + day)
    rows = stored(A)
    check("a new day replaces the window, it does not add to it", [(r[0], r[4]) for r in rows] == [("soles", LATEST + day)], str(rows))

    google.refuse_pairs = True
    th.EVENTS.clear()
    out = script._sync_query_pages(google, config, A, LATEST + 2 * day)
    check("a refusal from Google keeps the window already stored and does not raise",
          out == 0 and [(r[0], r[4]) for r in stored(A)] == [("soles", LATEST + day)], str(stored(A)))
    check("and is logged once as a warning", [e for e in th.EVENTS if "search-with-page" in e[1]] == [("warning", f"Google refused the search-with-page data for {A}; keeping the last window")], str(th.EVENTS))
    script._sync_query_pages(google, config, A, LATEST + 2 * day)
    check("not again in the same run", len([e for e in th.EVENTS if "search-with-page" in e[1]]) == 1)
    google.refuse_pairs = False

    google.pairs = []
    check("an empty answer keeps the window too", script._sync_query_pages(google, config, A, LATEST + 3 * day) == 0 and len(stored(A)) == 1)

    print("\nmore pairs than one request holds")
    google.windows.clear()
    google.pairs = [pair(f"search {n}", f"https://alpha.test/p{n % 7}", 60_000 - n, 100, 5.0) for n in range(qp.PAGE_SIZE * 2 + 500)]
    wrote = script._sync_query_pages(google, config, A, LATEST + 4 * day)
    check("it asks for a second page and stops at the ceiling", [w[3] for w in google.windows] == [0, qp.PAGE_SIZE] and wrote == qp.MAX_ROWS,
          str(([w[3] for w in google.windows], wrote)))
    check("the pairs kept are the most clicked", sql("SELECT MIN(clicks) FROM gsc_query_page WHERE site_url = %s", (A,), fetch=True)[0][0] == 60_000 - (qp.MAX_ROWS - 1))
    with th.get_pg_conn() as conn:
        check("and the page says the list is a sample", qp.window_block(th.DictCursor(conn.cursor()), A)["capped"] is True)

    print("\nthe same pair twice, and text too long to key on")
    long_query = "x" * (qp.MAX_TEXT_LENGTH + 50)
    google.pairs = [pair("dup", "https://alpha.test/d", 5, 50, 1.0), pair("dup", "https://alpha.test/d", 1, 10, 9.0),
                    pair(long_query, "https://alpha.test/long", 2, 20, 3.0), pair(long_query + "tail", "https://alpha.test/long", 1, 10, 3.0),
                    {"keys": ["only one key"], "clicks": 1, "impressions": 1, "position": 1}]
    wrote = script._sync_query_pages(google, config, A, LATEST + 5 * day)
    rows = stored(A)
    check("the first, most clicked, stands; a row without both keys is skipped", wrote == 2 and [r[2] for r in rows] == [5, 2]
          and len(rows[1][0]) == qp.MAX_TEXT_LENGTH, str([(r[0][:12], r[2]) for r in rows]))

    print("\na whole sync")
    th.reset_database()
    th.seed_recent(A, 3)
    google = th.FakeGoogle()
    config = th.FakeConfig(google)
    config.full_history = False
    sync.load_config = lambda config=config: config
    original, sync.enabled_site_urls = sync.enabled_site_urls, lambda: [A]
    try:
        sync.GoogleSearchConsoleSync().run()
    finally:
        sync.enabled_site_urls = original
    check("fetches the window once, after the days", len(google.windows) == 1 and len(stored(A)) == 1, str(google.windows))


def seed_lists() -> None:
    th.reset_database()
    for site, enabled in ((A, True), (B, True), (C, False)):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', %s, 'acme')", (site, enabled))

    def put(site, rows):
        qp.replace_window(site, START, LATEST, [pair(*r) for r in rows])

    a = "https://alpha.test"
    put(A, [
        # The main pages, by clicks: /shoes 500, /poles 200, then /old-shoes 80, /blog 40, /tiny 0.
        ("trail shoes", f"{a}/shoes", 500, 5000, 2.0),
        ("running poles", f"{a}/poles", 200, 3000, 3.0),
        ("trail shoes for flat feet", f"{a}/shoes", 0, 400, 58.0),              # a supporting topic
        ("zero drop shoes pros and cons", f"{a}/shoes", 0, 300, 63.0),          # and another
        ("zero drop shoes pros and cons", f"{a}/shoes#zero-drop", 0, 100, 67.0),  # the same page under a heading's address
        ("how long do shoes last", f"{a}/shoes", 0, 250, 71.0),                 # ... but /blog already ranks 12th for it
        ("how long do shoes last", f"{a}/blog", 40, 600, 12.0),
        ("shoes for muddy races", f"{a}/shoes", 0, 20, 55.0),                   # too few impressions
        ("waterproof socks", f"{a}/shoes", 0, 500, 42.0),                       # 42nd: within reach, not a gap
        ("acme shoe sizes", f"{a}/shoes", 0, 900, 60.0),                        # brand
        ("gaiters for scree", f"{a}/tiny", 0, 700, 66.0),                       # a page with no clicks is not a main page
        # Two pages sharing a search.
        ("best trail shoes", f"{a}/shoes", 60, 900, 3.0),
        ("best trail shoes", f"{a}/old-shoes", 30, 500, 6.0),
        ("best trail shoes", f"{a}/old-shoes#2024", 10, 100, 8.0),              # /old-shoes has 40 of 100
        ("pole length", f"{a}/poles", 95, 800, 2.0),
        ("pole length", f"{a}/blog", 5, 100, 9.0),                              # 5%: not competing
        ("carbon poles", f"{a}/poles", 6, 90, 4.0),
        ("carbon poles", f"{a}/blog", 2, 40, 7.0),                              # 8 clicks in all: too few to say
        ("acme login", f"{a}/login", 50, 60, 1.0),
        ("acme login", f"{a}/", 50, 60, 1.0),                                   # brand: several pages is right
        ("shoe care", f"{a}/shoes", 20, 200, 4.0),
        ("shoe care", f"{a}/blog", 20, 200, 5.0),
        ("shoe care", f"{a}/old-shoes", 10, 100, 9.0),                          # three pages, 40/40/20
    ])
    put(B, [("tent pegs", "https://beta.test/pegs", 30, 300, 2.0), ("tent pegs", "https://beta.test/guide", 20, 300, 4.0),
            ("ultralight pegs", "https://beta.test/pegs", 0, 80, 75.0)])
    put(C, [("stoves", "https://gamma.test/a", 30, 300, 2.0), ("stoves", "https://gamma.test/b", 30, 300, 2.0),
            ("gas stoves", "https://gamma.test/a", 0, 900, 80.0)])


def reading_checks() -> None:
    seed_lists()
    a = "https://alpha.test"

    def read(fn, site):
        with th.get_pg_conn() as conn:
            return fn(th.DictCursor(conn.cursor()), site)

    print("\nsupporting topics")
    s = read(qp.supporting_topics, A)
    got = [(r["query"], r["page"], r["position"], r["impressions"]) for r in s["rows"]]
    check("searches a main page ranks 50th or worse for, most seen first; a heading's address counts as its page",
          got == [("trail shoes for flat feet", f"{a}/shoes", 58.0, 400), ("zero drop shoes pros and cons", f"{a}/shoes", 64.0, 400)], str(got))
    names = {r["query"] for r in s["rows"]}
    check("not one another page already ranks for, a thin one, one within reach, a brand search, or one on a page with no clicks",
          not ({"how long do shoes last", "shoes for muddy races", "waterproof socks", "acme shoe sizes", "gaiters for scree"} & names))
    check("says what it covers", s["stored"] and (s["from"], s["to"]) == (START.isoformat(), LATEST.isoformat()) and s["days"] == 90
          and s["capped"] is False and s["main_pages"] == "top", str({k: v for k, v in s.items() if k != "rows"}))

    print("\nmoney pages named on the Onboarding tab")
    sql("INSERT INTO gsc_onboarding (site_url, question_id, value) VALUES (%s, 'money_pages', %s::jsonb)", (A, json.dumps(["/tiny/", f"{a}/poles"])))
    s = read(qp.supporting_topics, A)
    check("are the main pages when there are any: a path or a full address, with or without the last slash",
          [(r["query"], r["page"]) for r in s["rows"]] == [("gaiters for scree", f"{a}/tiny")] and s["main_pages"] == "named", str(s["rows"]))
    both = read(qp.supporting_topics, None)
    check("all websites: each uses its own, the others their most clicked; a website that is switched off is left out",
          {(r["site_url"], r["query"]) for r in both["rows"]} == {(A, "gaiters for scree"), (B, "ultralight pegs")} and both["main_pages"] == "mixed",
          str([(r["site_url"], r["query"]) for r in both["rows"]]))
    sql("DELETE FROM gsc_onboarding")

    print("\npages competing for the same search")
    c = read(qp.competing_pages, A)
    got = [(r["query"], r["clicks"], [(p["page"], p["clicks"], p["share"]) for p in r["pages"]]) for r in c["rows"]]
    check("searches whose second page takes a real share, most clicked first, each page's share of the clicks",
          got == [("best trail shoes", 100, [(f"{a}/shoes", 60, 0.6), (f"{a}/old-shoes", 40, 0.4)]),
                  ("shoe care", 50, [(f"{a}/blog", 20, 0.4), (f"{a}/shoes", 20, 0.4), (f"{a}/old-shoes", 10, 0.2)])], str(got))
    check("a heading's address is the same page: its position is weighted by impressions",
          c["rows"][0]["pages"][1]["position"] == round((6.0 * 500 + 8.0 * 100) / 600, 1) and c["rows"][0]["pages"][1]["impressions"] == 600, str(c["rows"][0]["pages"][1]))
    names = {r["query"] for r in c["rows"]}
    check("not a 95/5 split, a search with eight clicks, or a brand search", not ({"pole length", "carbon poles", "acme login"} & names), str(names))
    both = read(qp.competing_pages, None)
    check("all websites: enabled ones, each row says which", [(r["site_url"], r["query"]) for r in both["rows"]] ==
          [(A, "best trail shoes"), (A, "shoe care"), (B, "tent pegs")], str([(r["site_url"], r["query"]) for r in both["rows"]]))

    print("\non the pages")
    sql("INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded) VALUES (%s, %s, %s, 'trail shoes', 1, 10, 0, 2, false)",
        (A, LATEST, store.text_hash("trail shoes")))
    sql("INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position) VALUES (%s, %s, %s, %s, 1, 10, 0, 2)",
        (A, LATEST, store.text_hash(f"{a}/shoes"), f"{a}/shoes"))
    o = opportunities.build_opportunities(A)
    check("Opportunities carries supporting topics", [r["query"] for r in o["supporting"]["rows"]] == ["trail shoes for flat feet", "zero drop shoes pros and cons"], str(o.get("supporting")))
    ch = changes.build_changes(A)
    check("Changes carries competing pages", [r["query"] for r in ch["competing"]["rows"]] == ["best trail shoes", "shoe care"], str(ch.get("competing")))

    print("\nnothing stored yet")
    sql("DELETE FROM gsc_query_page")
    s, c = read(qp.supporting_topics, A), read(qp.competing_pages, None)
    check("both lists are empty and say nothing is stored", s["rows"] == [] and c["rows"] == [] and s["stored"] is False and c["stored"] is False
          and s["from"] is None, str((s, c)))


def main() -> int:
    if th.DSN:
        writing_checks()
        reading_checks()
    else:
        print("GSC_TEST_DSN not set: every check here needs a database, skipped")
    print()
    if th.failures:
        print(f"{th.failures} problem(s)")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
