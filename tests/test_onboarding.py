#!/usr/bin/env python3
"""Onboarding (v0.10.0): the question file, the engine, and this plugin's part.

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: the question file is well formed, each answer
   type accepts good input and refuses bad input with a sentence, the score,
   the brief, and the step-change detector on hand-made weeks.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): the
   migration both ways, saving and clearing, the suggesters, goal progress,
   and what the Overview shows.

USAGE
-----
    python tests/test_onboarding.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_onboarding.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_onboarding as ob  # noqa: E402
import google_search_console_overview as ov  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B, C = th.A, th.B, th.C
TODAY, LATEST = th.TODAY, th.LATEST
day = dt.timedelta(days=1)


def refused(question, value, words):
    try:
        ob.validate_answer(question, value)
        return False, "accepted"
    except ob.OnboardingError as exc:
        return words in str(exc), str(exc)


def pure_checks() -> None:
    print("the question file")
    d = ob.load_definition()
    q = {x["id"]: x for x in d["questions"]}
    check("nine questions, weights adding to 100", len(q) == 9 and sum(x["weight"] for x in d["questions"]) == 100)
    check("each says what its answer is used for", all(x["used_for"].strip() and x["label"].strip() and x["section"] for x in d["questions"]))
    check("every suggester it names exists", all(x["suggest"] in ob.SUGGESTERS for x in d["questions"] if x.get("suggest")))
    check("every linked question has a resolver", {x["id"] for x in d["questions"] if x["type"] == "linked"} == set(ob.LINKED))
    for name, text, words in [
        ("weights that do not add to 100", "questions:\n  - {id: a, section: S, label: L, used_for: U, type: text, weight: 40}\n", "weights add to 40"),
        ("an unknown type", "questions:\n  - {id: a, section: S, label: L, used_for: U, type: slider, weight: 100}\n", "unknown type"),
        ("a repeated id", "questions:\n  - {id: a, section: S, label: L, used_for: U, type: text, weight: 50}\n  - {id: a, section: S, label: L, used_for: U, type: text, weight: 50}\n", "repeated id"),
        ("a question that says nothing about its use", "questions:\n  - {id: a, section: S, label: L, type: text, weight: 100}\n", "needs used_for"),
        ("a choice with no options", "questions:\n  - {id: a, section: S, label: L, used_for: U, type: choice, weight: 100}\n", "needs options"),
    ]:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
            fh.write(text)
        try:
            ob.load_definition(Path(fh.name))
            check(f"a file with {name} is rejected", False, "accepted")
        except ValueError as exc:
            check(f"a file with {name} is rejected", words in str(exc), str(exc))
    ob._definition_cache.clear()

    print("\nanswers, by type")
    v = ob.validate_answer
    check("text: spaces tidied, cut at its limit", v(q["purpose"], "  Guides   for\n trail runners ") == "Guides for trail runners" and len(v(q["purpose"], "x" * 900)) == 600)
    check("text: empty clears the answer", v(q["purpose"], "   ") is None)
    check("multi: kept in the file's order, no repeats", v(q["earns"], ["sales", "affiliate", "sales"]) == ["affiliate", "sales"])
    check("multi: nothing ticked clears it", v(q["earns"], []) is None)
    check("multi: refused", all(refused(q["earns"], bad, "Pick from the list")[0] for bad in (["lottery"], "affiliate")))
    goal = {"metric": "non_brand_clicks", "target": "12000", "by": "2027-06-30"}
    check("group: numbers and dates normalised", v(q["goal"], goal) == {"metric": "non_brand_clicks", "target": 12000, "by": "2027-06-30"})
    check("group: all empty clears it", v(q["goal"], {"metric": "", "target": None, "by": ""}) is None)
    for name, bad, words in [("a missing field", {**goal, "by": ""}, "Reach it by is needed"), ("not a number", {**goal, "target": "lots"}, "has to be a number"),
                             ("below the minimum", {**goal, "target": 0}, "at least 1"), ("not a date", {**goal, "by": "next June"}, "YYYY-MM-DD"),
                             ("an unknown choice", {**goal, "metric": "vibes"}, "pick one from the list")]:
        ok, said = refused(q["goal"], bad, words)
        check(f"group: refused, {name}", ok, said)
    check("list of pages: paths and addresses, no repeats", v(q["money_pages"], ["/guides/boots", " /guides/boots ", "https://alpha.test/x", ""]) == ["/guides/boots", "https://alpha.test/x"])
    check("list of pages: refused", refused(q["money_pages"], ["guides/boots"], "path starting with /")[0])
    check("list of pages: too many refused", refused(q["money_pages"], [f"/p{i}" for i in range(31)], "At most 30")[0])
    check("countries: lower-cased codes", v(q["markets"], ["CAN", "usa"]) == ["can", "usa"])
    check("countries: a name, a two-letter code and another name all become the three-letter code, once",
          v(q["markets"], ["Canada", "ca", " united states ", "UK", "The Netherlands", "netherlands", "Turkey", "Côte d'Ivoire"])
          == ["can", "usa", "gbr", "nld", "tur", "civ"])
    check("countries: refused by name when it is not one", all(refused(q["markets"], [bad], "is not a country we know")[0] for bad in ("Atlantis", "zzz", "c", "12")))
    check("countries: the brief names the country and keeps the code an agent filters by",
          "Canada (can), United Kingdom (gbr)" in ob.brief("sc-domain:alpha.test", {"markets": ["can", "gbr"]}))
    check("countries: at most 30", v(q["markets"], [c["value"] for c in q["markets"]["options"][:30]]) is not None
          and refused(q["markets"], [c["value"] for c in q["markets"]["options"][:31]], "At most 30")[0])
    import json as _json, re as _re
    from pathlib import Path as _Path
    import google_search_console_countries as countries
    drawn = _json.loads(_re.search(r"export const NAMES: Record<string, string> = (\{.*?\});",
                                   (_Path(__file__).resolve().parent.parent / "widget" / "world_map.ts").read_text()).group(1))
    check("countries: the same codes and names as the Overview map", {k.lower(): n for k, n in drawn.items()} == countries.NAMES)
    check("countries: the question carries the list to pick from, by name",
          len(q["markets"]["options"]) == len(countries.NAMES) and {"value": "gbr", "label": "United Kingdom", "also": ["gb", "uk", "great britain", "britain"]} in q["markets"]["options"]
          and [o["label"] for o in q["markets"]["options"]][:2] == ["Afghanistan", "Aland Islands"])
    check("countries: every code finds itself, and so does every two-letter code and name",
          all(countries.find_country(c) == c and countries.find_country(two) == c and countries.find_country(name) == c
              for c, name, two, _ in countries.COUNTRIES))
    check("domains: scheme, www and path removed", v(q["competitors"], ["https://www.Rival.com/pricing", "other.co.uk"]) == ["rival.com", "other.co.uk"])
    check("domains: refused", all(refused(q["competitors"], [bad], "is not a domain")[0] for bad in ("rival", "a b.com", "-bad.com")))
    events = [{"date": "2026-03-09", "title": "Moved to the new domain", "note": ""}, {"date": "", "title": "", "note": ""},
              {"date": "2025-11-02", "title": "Redesign", "note": "new templates"}]
    check("records: empty rows dropped, sorted by date, blanks stored as nothing",
          v(q["events"], events) == [{"date": "2025-11-02", "title": "Redesign", "note": "new templates"},
                                     {"date": "2026-03-09", "title": "Moved to the new domain", "note": None}])
    ok, said = refused(q["events"], [{"date": "2026-03-09", "title": "", "note": "x"}], "Row 1: What happened is needed")
    check("records: refused with the row named", ok, said)
    check("linked: cannot be answered here", refused(q["brand_terms"], "acme", "answered on another tab")[0])

    print("\nthe score and the brief")
    answers = {"purpose": "Guides for trail runners", "goal": v(q["goal"], goal), "events": v(q["events"], events), "earns": ["affiliate"]}
    s = ob.score(answers)
    check("score: the weights of what is answered", (s["score"], s["answered"], s["questions"]) == (45, 4, 9) and "competitors" in s["missing"])
    text = ob.brief("sc-domain:alpha.test", answers, ["- Progress on the goal: 8,400."])
    check("brief: answers in the file's order, in words",
          text.index("What is this website for? Guides for trail runners") < text.index("How does it earn? Affiliate commissions")
          < text.index("Measured by: Clicks from non-brand searches; Target, per 30 days: 12000; Reach it by: 2027-06-30"))
    check("brief: events one per line, extra lines kept, the gaps named",
          "2025-11-02 · Redesign · new templates" in text and "- Progress on the goal: 8,400." in text
          and "Not answered yet:" in text and "Who do you compete with in search?" in text)
    check("brief: nothing answered says so", "Nothing has been answered yet" in ob.brief("x", {}))

    print("\nstep changes in weekly clicks")
    monday = dt.date(2026, 1, 5)
    weeks = lambda values: [(monday + dt.timedelta(weeks=i), c) for i, c in enumerate(values)]  # noqa: E731
    steps = ob.find_steps(weeks([700] * 6 + [420] * 5))
    check("a fall of 40% is found once, in its first week",
          [(s["date"], s["change"], s["usual"]) for s in steps] == [(monday + dt.timedelta(weeks=6), -0.4, 700)], str(steps))
    check("a rise is found too", [s["change"] for s in ob.find_steps(weeks([500] * 5 + [900, 900]))] == [0.8])
    check("an ordinary wobble is not a step", ob.find_steps(weeks([700, 720, 690, 760, 640, 800, 610, 705])) == [])
    check("a thin site is not called", ob.find_steps(weeks([20] * 5 + [5, 5])) == [])
    check("too few weeks gives nothing", ob.find_steps(weeks([700, 100, 700])) == [])


def seed() -> dt.date:
    """Returns the Monday of the week in which A's clicks step down."""
    th.reset_database()
    sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', true, 'acme|ac me')", (A,))
    sql("INSERT INTO gsc_sites (site_url, site_type, enabled) VALUES (%s, 'domain', true), (%s, 'domain', false)", (B, C))
    sunday = LATEST - ((LATEST.weekday() + 1) % 7) * day
    first = sunday - (20 * 7 - 1) * day
    step = first + 12 * 7 * day
    sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
           SELECT %s, g::date, CASE WHEN g::date < %s THEN 100 ELSE 60 END, 2000, 0, 8
           FROM generate_series(%s::date, %s::date, '1 day') g""", (A, step, first, LATEST))
    sql("INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position) SELECT %s, g::date, 9, 100, 0, 5 FROM generate_series(%s::date, %s::date, '1 day') g",
        (B, LATEST - 40 * day, LATEST))
    for path, clicks in (("/a", 30), ("/b", 10), ("/c", 0), ("/", 5)):
        url = "https://alpha.test" + path
        sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
               SELECT %s, g::date, %s, %s, %s, 300, 0, 4 FROM generate_series(%s::date, %s::date, '1 day') g""",
            (A, store.text_hash(url), url, clicks, LATEST - 89 * day, LATEST))
    for country, clicks in (("can", 800), ("usa", 150), ("gbr", 60), ("deu", 4)):
        sql("""INSERT INTO gsc_dim_daily (site_url, date, device, country, clicks, impressions, ctr, position)
               SELECT %s, g::date, 'MOBILE', %s, %s, 9000, 0, 6 FROM generate_series(%s::date, %s::date, '1 day') g""",
            (A, country, clicks, LATEST - 9 * day, LATEST))
    sql("""INSERT INTO gsc_branded_daily (site_url, date, classification, clicks, impressions, ctr, position)
           SELECT %s, g::date, 'NON_BRANDED', 40, 900, 0, 7 FROM generate_series(%s::date, %s::date, '1 day') g""",
        (A, LATEST - 29 * day, LATEST))
    sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
           SELECT %s, g::date, %s, 'plain search', 5, 100, 0, 4, false FROM generate_series(%s::date, %s::date, '1 day') g""",
        (B, store.text_hash("plain search"), LATEST - 29 * day, LATEST))
    return step


def database_checks() -> None:
    print("\nthe migration")
    th.reset_database()
    names = lambda: {r[0] for r in sql("SELECT tablename FROM pg_tables WHERE tablename = 'gsc_onboarding'", fetch=True)}  # noqa: E731
    check("006 creates the table", names() == {"gsc_onboarding"})
    sql((th.ROOT / "storage" / "migrations" / "006_v0100_onboarding_down.sql").read_text())
    check("its down file removes it", names() == set())
    sql((th.ROOT / "storage" / "migrations" / "006_v0100_onboarding.sql").read_text())
    sql((th.ROOT / "storage" / "migrations" / "006_v0100_onboarding.sql").read_text())
    check("and applying it twice is harmless", names() == {"gsc_onboarding"})

    step = seed()
    print("\nsaving")
    saved = ob.save_answer(A, "purpose", "  Guides for   trail runners ")
    check("an answer is stored tidied", saved == {"question_id": "purpose", "value": "Guides for trail runners", "answered": True})
    ob.save_answer(A, "purpose", "Guides and reviews for trail runners")
    check("saving again overwrites, one row", sql("SELECT value #>> '{}' FROM gsc_onboarding WHERE site_url = %s", (A,), fetch=True) == [("Guides and reviews for trail runners",)])
    check("an empty answer removes the row", ob.save_answer(A, "purpose", "")["answered"] is False
          and sql("SELECT count(*) FROM gsc_onboarding", fetch=True)[0][0] == 0)
    for name, args, words in [("an unknown question", (A, "shoe_size", "9"), "not part of onboarding"),
                              ("a bad answer", (A, "markets", ["Atlantis"]), "not a country we know"),
                              ("the linked question", (A, "brand_terms", "acme"), "another tab")]:
        try:
            ob.save_answer(*args)
            check(f"refused: {name}", False, "accepted")
        except ob.OnboardingError as exc:
            check(f"refused: {name}", words in str(exc), str(exc))
    check("nothing refused was written", sql("SELECT count(*) FROM gsc_onboarding", fetch=True)[0][0] == 0)

    print("\nwhat is suggested")
    out = ob.build_onboarding(A)
    sug = out["suggestions"]
    check("money pages: the top pages by clicks, as paths, pages with no clicks left out",
          [(s["value"], s["why"]) for s in sug["money_pages"]] == [("/a", "2,700 clicks in 90 days"), ("/b", "900 clicks in 90 days"), ("/", "450 clicks in 90 days")], str(sug["money_pages"]))
    check("markets: countries with 5% or more of clicks, most first",
          [(s["value"], s["label"], s["why"]) for s in sug["markets"]] == [("can", "Canada", "79% of clicks"), ("usa", "United States", "15% of clicks"), ("gbr", "United Kingdom", "6% of clicks")], str(sug["markets"]))
    events = sug["events"]
    check("events: the week clicks fell 40%, with the question",
          len(events) == 1 and events[0]["value"]["date"] == step.isoformat() and events[0]["label"].startswith("Clicks fell 40% in the week of")
          and "420 clicks against a usual 700. Do you know why?" == events[0]["why"], str(events))
    check("a suggestion carries nothing that cannot be sent to the browser", all(set(s) == {"value", "label", "why"} for s in events + sug["markets"]))
    ob.save_answer(A, "money_pages", ["/a"])
    ob.save_answer(A, "events", [{"date": (step + 3 * day).isoformat(), "title": "Moved to the new domain", "note": ""}])
    again = ob.build_onboarding(A)["suggestions"]
    check("what is already answered is not suggested again", [s["value"] for s in again["money_pages"]] == ["/b", "/"])
    check("an event logged within a week of a step answers it", again["events"] == [])
    check("a website with little history gets no guesses", ob.build_onboarding(B)["suggestions"] == {"money_pages": [], "markets": [], "events": []})

    print("\nthe page")
    out = ob.build_onboarding(A)
    check("brand terms come from the Properties tab and count", out["answers"]["brand_terms"] == "acme|ac me")
    ob.save_answer(B, "purpose", "A plain sentence")
    check("a text answer reads back as text", ob.build_onboarding(B)["answers"] == {"purpose": "A plain sentence"})
    ob.save_answer(B, "purpose", "")
    check("score: money pages, events and brand terms", out["score"]["score"] == 35 and out["score"]["answered"] == 3, str(out["score"]))
    check("the other website has its own, empty, answers", ob.build_onboarding(B)["answers"] == {} and ob.build_onboarding(B)["score"]["score"] == 0)
    check("an unknown or switched-off website falls back to the first enabled one",
          ob.build_onboarding(C)["site_url"] == A and ob.build_onboarding("sc-domain:nope.test")["site_url"] == A)
    sql("INSERT INTO gsc_onboarding (site_url, question_id, value) VALUES (%s, 'retired_question', '\"old\"')", (A,))
    check("an answer to a question no longer in the file is ignored", "retired_question" not in ob.build_onboarding(A)["answers"])
    check("the brief is built from the answers", "Which pages earn the money? /a" in out["brief"] and "Moved to the new domain" in out["brief"])

    print("\nthe goal")
    total = sql("SELECT SUM(clicks) FROM gsc_daily WHERE site_url = %s AND date > %s", (A, LATEST - 30 * day), fetch=True)[0][0]
    ob.save_answer(A, "goal", {"metric": "clicks", "target": 3600, "by": "2027-06-30"})
    g = ob.build_onboarding(A)["goal"]
    check("all clicks: the last 30 stored days against the target", g["now"] == total == 1800 and g["share"] == 0.5 and g["note"] == "", str(g))
    ob.save_answer(A, "goal", {"metric": "non_brand_clicks", "target": 2400, "by": "2027-06-30"})
    g = ob.build_onboarding(A)["goal"]
    check("non-brand: Google's own split when it exists", g["now"] == 1200 and g["share"] == 0.5 and g["note"] == "")
    ob.save_answer(B, "goal", {"metric": "non_brand_clicks", "target": 300, "by": "2027-06-30"})
    g = ob.build_onboarding(B)["goal"]
    check("non-brand: named searches otherwise, and it says the figure reads low", g["now"] == 150 and "real figure is higher" in g["note"], str(g))
    ob.save_answer(A, "goal", {"metric": "money_page_clicks", "target": 1800, "by": "2027-06-30"})
    g = ob.build_onboarding(A)["goal"]
    check("money pages: clicks to the pages named", g["now"] == 900 and g["share"] == 0.5, str(g))
    ob.save_answer(B, "goal", {"metric": "money_page_clicks", "target": 100, "by": "2027-06-30"})
    g = ob.build_onboarding(B)["goal"]
    check("money pages: none named yet, said not guessed", g["now"] is None and "Name your money pages" in g["note"])
    check("the brief carries the progress", "Progress on the goal: 900 clicks to money pages in the last 30 days, 50% of the target." in ob.build_onboarding(A)["brief"])

    print("\non the Overview")
    one = ov.build_overview(A, 90, today=TODAY)
    check("one website: its score and its goal", one["onboarding"]["score"] == 50 and one["onboarding"]["goal"]["now"] == 900, str(one["onboarding"]))
    mine = [n for n in one["notes"] if n["source"] == "Onboarding"]
    check("its events are markers on the chart", len(mine) == 1 and mine[0]["title"] == "Moved to the new domain" and mine[0]["mark"] == (step + 3 * day).isoformat())
    both = ov.build_overview(None, 90, today=TODAY)
    check("all websites: how many have started, and no markers that could be anyone's",
          (both["onboarding"]["websites"], both["onboarding"]["started"]) == (2, 2) and not [n for n in both["notes"] if n["source"] == "Onboarding"], str(both["onboarding"]))

    print("\nthe answered-so-far table")
    try:
        import yaml
        panels = yaml.safe_load((th.ROOT / "dashboards" / "onboarding.yaml").read_text())["panels"]
        query = next(p["query"] for p in panels if p["id"] == "onboarding_answered")
        rows = sql(query, fetch=True)
        check("its SQL runs as written", [r[0] for r in rows] == [A, B] and rows[1][1] == 1, str(rows))
    except ImportError:
        print("  skip  dashboard SQL (PyYAML not installed)")

    th.reset_database()
    empty = ob.build_onboarding(None)
    check("no websites: the questions are still returned, with nothing else", empty["site_url"] is None and len(empty["questions"]) == 9 and empty["brief"] == "")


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
