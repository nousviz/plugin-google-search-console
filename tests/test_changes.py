#!/usr/bin/env python3
"""The Changes tab (v0.9.0): logging a change, before and after, pages losing clicks.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: the result and reading for a change, the
   week-to-week swing, and the cause given for a page losing clicks.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): the
   migration both ways, the writes and their refusals, and every block
   against a small known data set.

USAGE
-----
    python tests/test_changes.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_changes.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_changes as ch  # noqa: E402
import google_search_console_overview as ov  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B = th.A, th.B
TODAY, LATEST = th.TODAY, th.LATEST
day = dt.timedelta(days=1)
HOST = "https://alpha.test"


def pure_checks() -> None:
    print("the result and the reading")

    def w(per_day, impressions, position, days=28):
        clicks = per_day * days
        return {"clicks": clicks, "impressions": impressions * days, "position": position, "days": days,
                "ctr": clicks / (impressions * days) if impressions else None, "clicks_per_day": per_day}

    for name, before, after, swing, result, words in [
        ("click rate up, position held", w(10, 500, 4.0), w(15, 500, 4.0), 0.0, "better", "Click rate went from 2.0% to 3.0% while position held"),
        ("position fell", w(20, 500, 3.0), w(10, 500, 6.0), 0.0, "worse", "Position went from 3.0 to 6.0"),
        ("demand doubled", w(10, 500, 5.0), w(20, 1000, 5.0), 0.0, "better", "Impressions moved by +100%"),
        ("a 5% move is not a result", w(20, 500, 3.0), w(21, 500, 3.0), 0.0, "flat", "smaller than 10%"),
        ("a 40% move inside a 50% swing is not a result", w(20, 500, 3.0), w(28, 500, 3.0), 0.5, "flat", "week-to-week swing of 50%"),
        ("the same 40% move with a steady page is", w(20, 500, 3.0), w(28, 500, 3.0), 0.05, "better", "Click rate went from"),
        ("11 days in", w(10, 500, 4.0), w(30, 500, 4.0, days=11), 0.0, "early", "17 more days are needed"),
        ("27 days in", w(10, 500, 4.0), w(30, 500, 4.0, days=27), 0.0, "early", "1 more day is needed"),
        ("no clicks either side", w(0, 100, 30.0), w(0, 100, 30.0), 0.0, "flat", "no clicks in either period"),
        ("from nothing to something", w(0, 100, 30.0), w(5, 100, 12.0), 0.0, "better", "Position went from 30.0 to 12.0"),
    ]:
        got = ch.judge(before, after, swing)
        check(name, got["result"] == result and words in got["reading"], f"{got['result']}: {got['reading']}")
    check("an early change carries its day count in the label", ch.judge(w(1, 1, 1), w(1, 1, 1, days=11), 0)["label"] == "Too early, 11 of 28 days")

    print("\nthe week-to-week swing")
    days = lambda weeks: [{"clicks": c} for c in weeks for _ in range(7)]  # noqa: E731
    check("a steady page has none", ch.weekly_swing(days([10, 10, 10, 10])) == 0.0)
    check("weeks of 70, 210, 70, 210 clicks swing by half", ch.weekly_swing(days([10, 30, 10, 30])) == 0.5)
    check("fewer than two whole weeks gives no swing", ch.weekly_swing(days([10])) == 0.0 and ch.weekly_swing([]) == 0.0)

    print("\nwhy a page is losing clicks")

    def m(clicks, impressions, position):
        return {"clicks": clicks, "impressions": impressions, "position": position, "ctr": clicks / impressions if impressions else None}

    for name, now, then, want in [
        ("position worse by one or more", m(180, 18000, 6.0), m(450, 18000, 3.0), "Ranking fell"),
        ("impressions down, position held", m(270, 21600, 5.0), m(450, 36000, 5.0), "Fewer people searching"),
        ("click rate down, the rest held", m(270, 18000, 2.0), m(450, 18000, 2.0), "Seen as often, clicked less"),
        ("ranking is checked before demand", m(100, 9000, 6.0), m(450, 18000, 3.0), "Ranking fell"),
        ("a bit of everything", m(360, 16000, 3.4), m(450, 18000, 3.0), "No single cause"),
    ]:
        check(name, ch.losing_cause(now, then) == want, ch.losing_cause(now, then))
    check("every cause has a next step", set(ch._NEXT_STEP) == {"Ranking fell", "Fewer people searching", "Seen as often, clicked less", "No single cause"})


def page_rows(site, path, first_ago, last_ago, clicks, impressions, position, host=HOST):
    url = host + path
    sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
           SELECT %s, g::date, %s, %s, %s, %s, 0, %s FROM generate_series(%s::date, %s::date, '1 day') g
           ON CONFLICT (site_url, date, page_hash) DO UPDATE SET clicks = EXCLUDED.clicks""",
        (site, store.text_hash(url), url, clicks, impressions, position, LATEST - first_ago * day, LATEST - last_ago * day))


def seed() -> dict[str, int]:
    th.reset_database()
    for site in (A, B):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled) VALUES (%s, 'domain', true)", (site,))
        sql("INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position) VALUES (%s, %s, 1, 10, 0, 5)", (site, LATEST))
    # Changed 40 days ago: 28 days before (68 to 41 days ago), 28 after (40 to 13).
    for path, before, after in (
        ("/guides/boots", (10, 500, 4), (15, 500, 4)),
        ("/training/plan", (20, 500, 3), (10, 500, 6)),
        ("/reviews/vest", (20, 500, 3), (21, 500, 3)),
        ("/demand", (10, 500, 5), (20, 1000, 5)),
    ):
        page_rows(A, path, 68, 41, *before)
        page_rows(A, path, 40, 0, *after)
    # A page whose weeks swing between 10 and 30 clicks a day, then 28 a day.
    for week, clicks in enumerate((10, 30, 10, 30)):
        page_rows(A, "/noisy", 68 - 7 * week, 62 - 7 * week, clicks, 500, 3)
    page_rows(A, "/noisy", 40, 0, 28, 500, 3)
    page_rows(A, "/gear/lamp", 60, 0, 10, 500, 4)            # changed 10 days ago
    page_rows(A, "/guides/boots/", 5, 0, 1, 10, 9)           # same path with a slash, fewer clicks
    page_rows(B, "/only-recent", 30, 0, 5, 100, 3, host="https://beta.test")
    # Year on year for A: (then, now) clicks, impressions, position a day.
    for path, then, now in (
        ("/old-guide", (5, 200, 3), (2, 200, 6)),
        ("/seasonal", (5, 400, 5), (3, 240, 5)),
        ("/stale-title", (5, 200, 2), (3, 200, 2)),
        ("/fine", (5, 200, 2), (5, 200, 2)),
    ):
        page_rows(A, path, 90 + ov.YEAR, ov.YEAR, *then)
        page_rows(A, path, 90, 0, *now)
    page_rows(A, "/tiny", 20 + ov.YEAR, ov.YEAR, 1, 50, 9)   # 21 clicks then: too few to call
    when = (LATEST - 40 * day).isoformat()
    ids = {}
    for key, page, kind in (("boots", HOST + "/guides/boots", "title"), ("plan", "/training/plan", "content"),
                            ("vest", "/reviews/vest", "images"), ("demand", "/demand", "links"), ("noisy", "/noisy", "schema")):
        ids[key] = ch.add_change(A, page, when, kind, "  a   note ", today=TODAY)["id"]
    ids["lamp"] = ch.add_change(A, "/gear/lamp/", (LATEST - 10 * day).isoformat(), "other", today=TODAY)["id"]
    return ids


def database_checks() -> None:
    print("\nthe migration")
    th.reset_database()
    names = lambda: {r[0] for r in sql("SELECT tablename FROM pg_tables WHERE tablename = 'gsc_changes'", fetch=True)}  # noqa: E731
    check("005 creates the table", names() == {"gsc_changes"})
    sql((th.ROOT / "storage" / "migrations" / "005_v090_changes_down.sql").read_text())
    check("its down file removes it", names() == set())
    sql((th.ROOT / "storage" / "migrations" / "005_v090_changes.sql").read_text())
    sql((th.ROOT / "storage" / "migrations" / "005_v090_changes.sql").read_text())
    check("and applying it twice is harmless", names() == {"gsc_changes"})

    ids = seed()
    print("\nlogging a change")
    stored = {r[0]: (r[1], r[2], r[3]) for r in sql("SELECT id, page, kind, note FROM gsc_changes", fetch=True)}
    check("by full address", stored[ids["boots"]] == (HOST + "/guides/boots", "title", "a note"), str(stored[ids["boots"]]))
    check("by path: the stored address is found", stored[ids["plan"]][0] == HOST + "/training/plan")
    check("a trailing slash on the typed path does not matter", stored[ids["lamp"]][0] == HOST + "/gear/lamp")
    check("two stored addresses for one path: the one with the most clicks",
          ch.add_change(A, "/guides/boots/", LATEST.isoformat(), "other", today=TODAY)["page"] == HOST + "/guides/boots")
    sql("DELETE FROM gsc_changes WHERE kind = 'other' AND changed_on = %s", (LATEST,))
    for name, args, words in [
        ("an address with no data", (A, HOST + "/nowhere", LATEST.isoformat(), "title"), "No search data is stored for that address"),
        ("a path with no data", (A, "/nowhere", LATEST.isoformat(), "title"), "No search data is stored for a page with that path"),
        ("neither an address nor a path", (A, "guides/boots", LATEST.isoformat(), "title"), "starting with https:// or a path starting with /"),
        ("nothing typed", (A, "   ", LATEST.isoformat(), "title"), "Give the page's address"),
        ("another website's page", (B, HOST + "/guides/boots", LATEST.isoformat(), "title"), "No search data is stored for that address"),
        ("an unknown website", ("sc-domain:nope.test", "/guides/boots", LATEST.isoformat(), "title"), "Pick a website"),
        ("an unknown kind", (A, "/guides/boots", LATEST.isoformat(), "magic"), "Pick what changed"),
        ("not a date", (A, "/guides/boots", "soon", "title"), "YYYY-MM-DD"),
        ("a date in the future", (A, "/guides/boots", (TODAY + day).isoformat(), "title"), "in the future"),
    ]:
        try:
            ch.add_change(*args, today=TODAY)
            check(f"refused: {name}", False, "it was accepted")
        except ch.ChangeError as exc:
            check(f"refused: {name}", words in str(exc), str(exc))
    check("nothing refused was written", sql("SELECT count(*) FROM gsc_changes", fetch=True)[0][0] == 6)
    long = ch.add_change(A, "/demand", LATEST.isoformat(), "other", "x" * 900, today=TODAY)
    check("a long note is cut to 500 characters", len(long["note"]) == 500)
    check("deleting: once yes, twice no", ch.delete_change(long["id"]) is True and ch.delete_change(long["id"]) is False)

    print("\nbefore and after")
    out = ch.build_changes(A)
    by = {c["id"]: c for c in out["changes"]}
    boots = by[ids["boots"]]
    check("newest first", [c["id"] for c in out["changes"]][0] == ids["lamp"])
    check("28 days each side, as daily averages",
          (boots["before"]["days"], boots["after"]["days"], boots["before"]["clicks_per_day"], boots["after"]["clicks_per_day"]) == (28, 28, 10.0, 15.0), str(boots["before"]))
    check("click rate and position recomputed for each side",
          (boots["before"]["ctr"], boots["after"]["ctr"], boots["before"]["position"]) == (0.02, 0.03, 4.0))
    check("the title change: better, because click rate rose while position held",
          boots["result"] == "better" and boots["change"] == 0.5 and "Click rate went from 2.0% to 3.0%" in boots["reading"], boots["reading"])
    check("the rewrite: worse, because position fell", by[ids["plan"]]["result"] == "worse" and "Position went from 3.0 to 6.0" in by[ids["plan"]]["reading"])
    check("the photos: 5% is no clear change", by[ids["vest"]]["result"] == "flat" and by[ids["vest"]]["label"] == "No clear change")
    check("the links: better, and it was demand", by[ids["demand"]]["result"] == "better" and "demand changed, not the page" in by[ids["demand"]]["reading"])
    noisy = by[ids["noisy"]]
    check("the noisy page: +40% is inside its own 50% swing",
          noisy["swing"] == 0.5 and noisy["result"] == "flat" and "swing of 50%" in noisy["reading"], noisy["reading"])
    lamp = by[ids["lamp"]]
    check("10 days ago: too early, 11 of 28 days", lamp["result"] == "early" and lamp["after"]["days"] == 11 and lamp["label"] == "Too early, 11 of 28 days")
    series = boots["series"]
    check("the days are returned in order with the change date as the first 'after' day",
          len(series) == 56 and [s["after"] for s in series].index(True) == 28 and series[28]["date"] == boots["changed_on"]
          and series[0]["clicks"] == 10 and series[-1]["clicks"] == 15)
    check("a change still in progress returns only the days that exist", len(lamp["series"]) == 28 + 11)
    check("each change names its kind in words", boots["kind_label"] == "Title and description" and len(out["kinds"]) == 6)

    print("\npages losing clicks")
    losing = out["losing"]
    rows = [(p["page"].replace(HOST, ""), p["clicks_then"], p["clicks"], p["cause"]) for p in losing["pages"]]
    check("down a fifth or more on the same 91 days a year ago, biggest loss first, each with a cause",
          rows == [("/old-guide", 455, 182, "Ranking fell"), ("/seasonal", 455, 273, "Fewer people searching"),
                   ("/stale-title", 455, 273, "Seen as often, clicked less")], str(rows))
    check("each row says what to do next", all(p["next"] for p in losing["pages"]) and losing["pages"][0]["change"] == -0.6)
    check("a steady page and a page with too few clicks are not listed",
          not any(p["page"].endswith(("/fine", "/tiny")) for p in losing["pages"]))
    check("the caution about last year's counting is passed on",
          losing["caution"] == ov.notes_for(LATEST - 90 * day, LATEST, (LATEST - 90 * day - ov.YEAR * day, LATEST - ov.YEAR * day))["caution"])
    small = ch.build_changes(B)
    check("no last year stored: said, not guessed", small["losing"]["enough"] is False and small["losing"]["pages"] == [] and small["changes"] == [])

    print("\non the Overview chart")
    notes = ov.build_overview(A, 90, today=TODAY)["notes"]
    mine = [n for n in notes if n.get("yours")]
    check("logged changes inside the period are notes with a marker",
          len(mine) == 6 and all(n["mark"] and n["source"] == "Your change log" for n in mine), str(len(mine)))
    check("the note says what changed and where", any(n["title"] == "Title and description changed on /guides/boots" and n["text"] == "a note" for n in mine))
    check("all notes are in date order", [n["mark"] for n in notes if n["mark"]] == sorted(n["mark"] for n in notes if n["mark"]))
    check("a change outside the period is not shown",
          [n["start"] for n in ov.build_overview(A, 28, today=TODAY)["notes"] if n.get("yours")] == [(LATEST - 10 * day).isoformat()])

    print("\nthe change log table")
    try:
        import yaml
        panels = yaml.safe_load((th.ROOT / "dashboards" / "changes.yaml").read_text())["panels"]
        query = next(p["query"] for p in panels if p["id"] == "change_log")
        check("its SQL runs as written", len(sql(query, fetch=True)) == 6)
    except ImportError:
        print("  skip  dashboard SQL (PyYAML not installed)")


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
