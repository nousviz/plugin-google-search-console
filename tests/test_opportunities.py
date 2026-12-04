#!/usr/bin/env python3
"""The Opportunities tab's numbers (v0.8.0), block by block.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: which click-rate bucket a position falls in,
   missed clicks and close-to-the-top from hand-made rows.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): every
   block against a small known data set.

USAGE
-----
    python tests/test_opportunities.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_opportunities.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_opportunities as op  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B, C = th.A, th.B, th.C
LATEST = th.LATEST
day = dt.timedelta(days=1)


def pure_checks() -> None:
    print("which yardstick a position is measured against")
    for position, want in [(1.0, 1), (1.49, 1), (1.5, 2), (0.4, 1), (10.49, 10), (10.5, 11), (20.4, 11), (20.5, None), (57.0, None)]:
        check(f"position {position}", op._bucket(position) == want, str(op._bucket(position)))

    print("\nmissed clicks and close to the top, from hand-made rows")
    curve = [{"position": p, "ctr": c} for p, c in [(1, 0.20), (2, 0.10), (3, 0.08), (4, None), (5, 0.04), (11, 0.005)]]

    def s(query, position, impressions, clicks, previous=None):
        return {"site_url": A, "query": query, "position": position, "impressions": impressions, "clicks": clicks,
                "ctr": clicks / impressions, "previous_position": previous}

    rows = [s("top but ignored", 1.2, 1000, 40), s("fine", 1.0, 1000, 250), s("no yardstick", 4.1, 1000, 0),
            s("page two", 14.0, 2000, 0, 18.0), s("fifth", 5.2, 1000, 10, 5.0), s("off the map", 33.0, 5000, 0)]
    missed = op.missed_clicks(rows, curve)
    got = [(m["query"], m["missed"]) for m in missed]
    check("largest gap first; at or above the usual rate is not listed",
          got == [("top but ignored", 160), ("fifth", 30), ("page two", 10)], str(got))
    check("a position with no trusted rate is left out, not guessed", all(m["query"] != "no yardstick" for m in missed))
    check("near the top and rarely clicked gets a note; others do not",
          bool(missed[0]["note"]) and not missed[1]["note"])
    close = op.close_to_top(rows, curve)
    got = [(c["query"], c["clicks_at_three"], c["gain"], c["moved"]) for c in close]
    check("positions 4 to 20, by what position 3 would add, with the move",
          got == [("page two", 160, 160, -4.0), ("no yardstick", 80, 80, None), ("fifth", 80, 70, 0.2)], str(got))
    bare = op.close_to_top(rows, [c for c in curve if c["position"] != 3])
    check("with no rate for position 3 the estimate is left empty", all(c["clicks_at_three"] is None for c in bare))


def seed() -> None:
    th.reset_database()
    for site, enabled in ((A, True), (B, True), (C, False)):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', %s, 'acme')",
            (site, enabled))
        sql("INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position) VALUES (%s, %s, 1, 10, 0, 5)",
            (site, LATEST))

    def q(site, query, first_ago, last_ago, impressions, clicks, position, branded=False):
        sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
               SELECT %s, g::date, %s, %s, %s, %s, 0, %s, %s FROM generate_series(%s::date, %s::date, '1 day') g
               ON CONFLICT (site_url, date, query_hash) DO UPDATE SET position = EXCLUDED.position""",
            (site, store.text_hash(query), query, clicks, impressions, position, branded,
             LATEST - first_ago * day, LATEST - last_ago * day))

    # Site A: the yardstick. 90 days each, a steady position.
    q(A, "alpha one", 89, 0, 100, 20, 1.0)
    q(A, "alpha three", 89, 0, 100, 8, 3.0)
    q(A, "alpha five", 89, 0, 100, 4, 5.0)
    q(A, "acme boots", 89, 0, 100, 60, 1.0, branded=True)   # brand: must not lift the yardstick
    q(A, "alpha eight", 89, 0, 1, 0, 8.0)                    # 90 impressions: too thin to trust
    # Site A: searches that fall short of it.
    q(A, "low one", 89, 0, 50, 2, 1.2)
    q(A, "low five", 89, 0, 50, 0, 5.4)
    q(A, "mover", 55, 28, 20, 0, 16.0)                       # the 28 days before
    q(A, "mover", 27, 0, 20, 0, 12.0)                        # the last 28 days
    # Site A: topics.
    q(A, "deep topic", 89, 0, 5, 0, 40.0)
    q(A, "deep topic", 10, 10, 5, 0, 35.0)                   # its best day
    q(A, "was good once", 89, 0, 5, 0, 45.0)
    q(A, "was good once", 30, 30, 5, 0, 8.0)                 # ranked 8th one day: not "never"
    q(A, "acme deep", 89, 0, 5, 0, 50.0, branded=True)
    q(A, "boots guide pdf", 89, 0, 3, 1, 9.0)
    q(A, "pdfs galore", 89, 0, 3, 0, 9.0)                    # not the word "pdf"
    # Site B: the year in the search. Next year overtakes 20 days ago.
    y = LATEST.year
    q(B, f"best boots {y}", 111, 21, 50, 1, 6.0)
    q(B, f"best boots {y}", 20, 0, 10, 1, 6.0)
    q(B, f"best boots {y + 1}", 111, 21, 5, 0, 6.0)
    q(B, f"best boots {y + 1}", 20, 0, 40, 2, 6.0)
    q(B, f"model {y}1 review", 111, 0, 30, 0, 6.0)           # a longer number, not the year
    q(C, "switched off", 89, 0, 500, 0, 2.0)


def database_checks() -> None:
    seed()
    out = op.build_opportunities(A)
    curve = {c["position"]: c for c in out["curve"]}

    print("\nyour click rate at each position")
    check("eleven yardsticks: positions 1 to 10 and one for 11 to 20",
          [c["position"] for c in out["curve"]] == list(range(1, 12)) and curve[11]["label"] == "11 to 20")
    check("position 1: 1,980 clicks on 13,500 impressions, the brand search left out",
          (curve[1]["clicks"], curve[1]["impressions"], curve[1]["searches"]) == (1980, 13500, 2) and curve[1]["ctr"] == round(1980 / 13500, 6), str(curve[1]))
    check("position 3 and position 5", curve[3]["ctr"] == 0.08 and curve[5]["ctr"] == round(360 / 13500, 6), str(curve[5]))
    check("a position with 90 impressions has no rate", curve[8]["impressions"] == 90 and curve[8]["ctr"] is None)
    check("a position with nothing has no rate", curve[2]["impressions"] == 0 and curve[2]["ctr"] is None)

    print("\nclicks you are missing")
    missed = [(m["query"], m["missed"], m["impressions"], m["position"]) for m in out["missed"]]
    check("two searches, each measured against the OTHER searches at its position",
          missed == [("low one", round(1400 * (1800 / 9000 - 0.04)), 1400, 1.2), ("low five", round(1400 * 360 / 9000), 1400, 5.4)], str(missed))
    check("the usual rate shown is the one used", [m["usual_ctr"] for m in out["missed"]] == [0.2, 0.04])
    check("a search alone at its position has nothing to be measured against",
          not any(m["query"] == "alpha three" for m in out["missed"]))
    check("the rows carry no internal fields", not any(k.startswith("curve_") for r in out["missed"] + out["close"] for k in r))
    check("the one near the top carries the note", bool(out["missed"][0]["note"]) and not out["missed"][1]["note"])
    check("searches at their position's usual rate are not listed",
          not any(m["query"].startswith("alpha") for m in out["missed"]))
    check("brand searches never appear", not any("acme" in r["query"] for key in ("missed", "close", "never_ranked", "pdf") for r in out[key]))

    print("\nclose to the top")
    close = [(c["query"], c["position"], c["moved"], c["clicks"], c["clicks_at_three"]) for c in out["close"]]
    check("positions 4 to 20, with the move and what position 3 would bring",
          close == [("alpha five", 5.0, 0.0, 112, 224), ("low five", 5.4, 0.0, 0, 112), ("mover", 12.0, -4.0, 0, 45)], str(close))
    check("the period shown is the last 28 stored days",
          out["to"] == LATEST.isoformat() and out["from"] == (LATEST - 27 * day).isoformat())

    print("\ntopics you do not cover yet")
    never = [(n["query"], n["best_position"], n["impressions"]) for n in out["never_ranked"]]
    check("never ranked well: best position 30 or worse in everything stored",
          never == [("deep topic", 35.0, 450)], str(never))
    pdf = [(p["query"], p["impressions"], p["clicks"], p["position"]) for p in out["pdf"]]
    check("PDF as a whole word only", pdf == [("boots guide pdf", 270, 90, 9.0)], str(pdf))

    print("\nthe year in the search")
    y = LATEST.year
    year = op.build_opportunities(B)["year"]
    weeks = year["weeks"]
    turn = LATEST - 20 * day
    check("this year and next year named", (year["this_year"], year["next_year"]) == (y, y + 1) and year["any"])
    check("whole weeks only", 14 <= len(weeks) <= 16 and all(dt.date.fromisoformat(w["week"]).weekday() == 0 for w in weeks), str(len(weeks)))
    check("a longer number containing the year is not counted", weeks[0]["this_year"] == 350 and weeks[0]["next_year"] == 35, str(weeks[0]))
    crossed = dt.date.fromisoformat(year["crossed_week"]) if year["crossed_week"] else None
    check("the week next year overtakes for good",
          crossed is not None and turn - 6 * day <= crossed <= turn + 6 * day
          and all((w["next_year"] > w["this_year"]) == (dt.date.fromisoformat(w["week"]) >= crossed) for w in weeks),
          str(year["crossed_week"]))
    check("the next-year searches are listed",
          [(s["query"], s["impressions"]) for s in year["next_year_searches"]] == [(f"best boots {y + 1}", 40 * 21 + 5 * 7)],
          str(year["next_year_searches"]))
    check("no crossing when next year never leads", op.build_opportunities(A)["year"]["crossed_week"] is None
          and op.build_opportunities(A)["year"]["any"] is False)

    print("\nscope")
    both = op.build_opportunities(None)
    sites = {r["site_url"] for key in ("missed", "close", "never_ranked", "pdf") for r in both[key]}
    check("all websites: enabled ones only, each row says which", sites <= {A, B} and A in sites and C not in sites, str(sites))
    th.reset_database()
    check("an empty install answers without error and says so", op.build_opportunities(None) == {"site_url": None, "empty": True, "last_date": None})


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
