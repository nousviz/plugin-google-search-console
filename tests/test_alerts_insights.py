#!/usr/bin/env python3
"""Ready-made alerts, insight cards and every declarative dashboard query (v0.11.0).

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: alerts.yaml obeys core's rules for it, no SQL
   in alerts.yaml, insights.yaml or dashboards/ contains a percent sign, and
   the Onboarding tab's list of alerts.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): every
   alert with its parameters bound the way core binds them, against hand
   calculations; every insight on data built to trigger it; every dashboard
   query as written; and all of them on an empty install.

The two date helpers below mirror core v1.1.0 (apps/api/src/alert_engine.py,
period_bounds and baseline_bounds). If core changes them, change these.

USAGE
-----
    python tests/test_alerts_insights.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_alerts_insights.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_onboarding as ob  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B, C = th.A, th.B, th.C
TODAY, LATEST = th.TODAY, th.LATEST
day = dt.timedelta(days=1)
ROOT = th.ROOT

ALERTS = {q["id"]: q for q in yaml.safe_load((ROOT / "alerts.yaml").read_text())["queries"]}
INSIGHTS = {q["id"]: q for q in yaml.safe_load((ROOT / "insights.yaml").read_text())["queries"]}
BUILTINS = ("period_start", "period_end", "baseline_start", "baseline_end")
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def period_bounds(period: str, today: dt.date) -> tuple[dt.date, dt.date]:
    if period == "rolling_7d":
        return today - 7 * day, today + day
    if period == "rolling_30d":
        return today - 30 * day, today + day
    return today - day, today            # yesterday


def baseline_bounds(compare_to: str, start: dt.date, end: dt.date) -> tuple[dt.date, dt.date]:
    m = re.fullmatch(r"(\d{1,3})d_avg", compare_to)
    if m:
        return start - int(m.group(1)) * day, start
    length = (end - start).days or 1     # previous_period
    return start - length * day, start


def run_alert(alert_id: str, period: str = "rolling_7d", compare_to: str = "previous_period", **values):
    """Bind and run one alert the way core does: {name} becomes %(name)s."""
    q = ALERTS[alert_id]
    p0, p1 = period_bounds(period, TODAY)
    b0, b1 = baseline_bounds(compare_to, p0, p1)
    bounds = {"period_start": p0, "period_end": p1, "baseline_start": b0, "baseline_end": b1}
    params = {}

    def sub(m):
        name = m.group(1)
        params[name] = bounds[name] if name in BUILTINS else float(values.get(name, q["params"][name]["default"]))
        return f"%({name})s"

    text = PLACEHOLDER.sub(sub, q["sql"].strip().rstrip(";"))
    with th.get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute(text, params or None)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def run_plain(text: str):
    with th.get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute(text)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def dashboard_queries() -> dict[str, str]:
    out = {}
    for path in sorted((ROOT / "dashboards").glob("*.yaml")):
        for panel in yaml.safe_load(path.read_text()).get("panels") or []:
            if panel.get("query"):
                out[f"{path.stem}.{panel['id']}"] = panel["query"]
    return out


def pure_checks() -> None:
    print("alerts.yaml against core's rules")
    check("six ready-made alerts", list(ALERTS) == ["clicks_by_website", "non_brand_clicks_by_website", "position_by_website",
                                                   "money_page_clicks", "clicks_by_market", "upload_age_days"])
    for alert_id, q in ALERTS.items():
        body = q["sql"].strip().rstrip(";").strip()
        used = set(PLACEHOLDER.findall(body))
        problems = []
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", alert_id): problems.append("id")
        if not re.match(r"(?is)^(select|with)\b", body) or ";" in body: problems.append("not one SELECT")
        if used - set(BUILTINS) - set(q.get("params") or {}): problems.append("undeclared placeholder")
        if set(q.get("params") or {}) - used: problems.append("declared but unused param")
        if any(p.get("type") not in ("number", "text", "enum") or p.get("default") is None for p in (q.get("params") or {}).values()): problems.append("param type or default")
        if "%" in body: problems.append("percent sign")
        if not all(col in body for col in ("group_name", "current_value", "baseline_value")): problems.append("columns")
        if not q.get("label") or not q.get("description") or not q.get("default_condition", {}).get("type"): problems.append("label, description or default")
        check(alert_id, not problems, ", ".join(problems))
    check("a drop alert defaults to a negative threshold, a rise to a positive one",
          all((q["default_condition"]["threshold"] < 0) == (q["default_condition"]["type"] == "threshold_drop")
              for q in ALERTS.values() if q["default_condition"]["type"] in ("threshold_drop", "threshold_rise")))

    print("\nno percent sign in SQL that core may run with bound parameters")
    check("insights.yaml", not [i for i, q in INSIGHTS.items() if "%" in q["sql"]], str([i for i, q in INSIGHTS.items() if "%" in q["sql"]]))
    check("every insight is safe on an empty install and reads only", all(q.get("fallback_empty") is True and re.match(r"(?is)^\s*(select|with)\b", q["sql"]) for q in INSIGHTS.values()))
    dash = dashboard_queries()
    check(f"dashboards ({len(dash)} queries)", not [k for k, v in dash.items() if "%" in v], str([k for k, v in dash.items() if "%" in v]))

    print("\nalerts listed on the Onboarding tab")
    listed = {a["id"]: a for a in ob.available_alerts({})}
    check("all six, in the file's order", list(listed) == list(ALERTS))
    check("two wait for an onboarding answer, and say which",
          {k for k, a in listed.items() if not a["ready"]} == {"money_page_clicks", "clicks_by_market"}
          and listed["money_page_clicks"]["waiting_for"] == ["Which pages earn the money?"])
    ready = {a["id"]: a["ready"] for a in ob.available_alerts({"money_pages": ["/a"], "markets": ["can"]})}
    check("answered, they are ready", all(ready.values()))
    check("alert_needs names real alerts and real questions",
          set(ob.load_definition()["alert_needs"]) <= set(ALERTS))


def core_stand_ins() -> None:
    """job_runs is core's table; one dashboard panel reads it. An empty copy
    with the columns core v1.1.0 gives it lets that query run here too."""
    sql("""CREATE TABLE IF NOT EXISTS job_runs (
             id BIGSERIAL PRIMARY KEY, job_id TEXT NOT NULL, started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
             completed_at TIMESTAMPTZ, status TEXT NOT NULL DEFAULT 'running', duration_ms INTEGER, exit_code INTEGER,
             rows_written INTEGER, details JSONB DEFAULT '{}'::jsonb, error TEXT, source TEXT NOT NULL DEFAULT 'manual',
             progress JSONB NOT NULL DEFAULT '{}'::jsonb)""")


def seed() -> None:
    th.reset_database()
    core_stand_ins()
    sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', true, 'acme'), (%s, 'domain', true, NULL), (%s, 'domain', false, NULL)", (A, B, C))
    turn = TODAY - 9 * day          # from this day on, A's numbers halve
    first = TODAY - 40 * day

    def daily(site, before, after):
        sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
               SELECT %s, g::date, CASE WHEN g::date < %s THEN %s ELSE %s END, 1000, 0, CASE WHEN g::date < %s THEN %s ELSE %s END
               FROM generate_series(%s::date, %s::date, '1 day') g""",
            (site, turn, before[0], after[0], turn, before[1], after[1], first, LATEST))

    daily(A, (100, 10), (50, 13))
    daily(B, (5, 4), (5, 4))            # 40 baseline clicks in 8 days: under the minimum
    daily(C, (900, 2), (1, 2))          # switched off

    def rows(table, key_col, hash_col, site, text, first_ago, last_ago, clicks, impressions, position, extra_cols="", extra_vals=()):
        sql(f"""INSERT INTO {table} (site_url, date, {hash_col}, {key_col}, clicks, impressions, ctr, position{extra_cols})
                SELECT %s, g::date, %s, %s, %s, %s, 0, %s{', %s' * len(extra_vals)} FROM generate_series(%s::date, %s::date, '1 day') g
                ON CONFLICT (site_url, date, {hash_col}) DO UPDATE SET clicks = EXCLUDED.clicks, impressions = EXCLUDED.impressions""",
            (site, store.text_hash(text), text, clicks, impressions, position, *extra_vals, TODAY - first_ago * day, TODAY - last_ago * day))

    def query(site, text, first_ago, last_ago, clicks, impressions, position, branded=False):
        rows("gsc_query_daily", "query", "query_hash", site, text, first_ago, last_ago, clicks, impressions, position, ", is_branded", (branded,))

    def page(site, path, first_ago, last_ago, clicks):
        rows("gsc_page_daily", "page", "page_hash", site, "https://alpha.test" + path, first_ago, last_ago, clicks, 300, 4)

    query(A, "plain search", 40, 10, 20, 50, 7)
    query(A, "plain search", 9, 2, 10, 50, 7)
    query(A, "acme boots", 40, 2, 100, 200, 1, branded=True)
    query(A, "big one", 31, 2, 1, 100, 5)        # 3,000 impressions at position 5
    query(A, "small one", 31, 2, 0, 10, 5)       # 300 beside it
    y = (TODAY - 2 * day).year
    week_end = TODAY - 2 * day - (TODAY - 2 * day).weekday() * day   # the Monday of the current week
    for text, impressions in ((f"best boots {y + 1}", 20), (f"best boots {y}", 5)):
        sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
               SELECT %s, g::date, %s, %s, 0, %s, 0, 30, false FROM generate_series(%s::date, %s::date, '1 day') g""",
            (A, store.text_hash(text), text, impressions, week_end - 7 * day, week_end - day))
    for path, before, after in (("/a", 30, 15), ("/b", 10, 10), ("/c", 80, 1)):
        page(A, path, 40, 10, before)
        page(A, path, 9, 2, after)
    page(A, "/old", 2 + 454, 2 + 364, 2)          # the same 91 days a year ago
    page(A, "/old", 2 + 90, 2, 1)
    for country, before, after in (("can", 40, 20), ("usa", 100, 100)):
        sql("""INSERT INTO gsc_dim_daily (site_url, date, device, country, clicks, impressions, ctr, position)
               SELECT %s, g::date, 'MOBILE', %s, CASE WHEN g::date < %s THEN %s ELSE %s END, 900, 0, 6
               FROM generate_series(%s::date, %s::date, '1 day') g""", (A, country, turn, before, after, first, LATEST))
    ob.save_answer(A, "money_pages", ["/a", "https://alpha.test/b/"])
    ob.save_answer(A, "markets", ["CAN"])
    sql("INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions) VALUES (%s, %s, 3, 300)", (A, TODAY - 40 * day))
    sql("INSERT INTO gsc_crawl_daily (site_url, date, requests) VALUES (%s, %s, 10)", (A, TODAY - 5 * day))
    sql("INSERT INTO gsc_multimodal_daily (site_url, date, clicks, impressions, ctr, position) VALUES (%s, %s, 1, 50, 0, 1.4)", (A, LATEST))
    sql("INSERT INTO gsc_imports (site_url, kind, filename, rows_imported, imported_at) VALUES (%s, 'links', 'links.csv', 4, now() - interval '120 days')", (A,))
    for ago, kind in ((27, "title"), (60, "content"), (5, "images")):
        sql("INSERT INTO gsc_changes (site_url, page, page_hash, changed_on, kind) VALUES (%s, %s, %s, %s, %s)",
            (A, "https://alpha.test/a", store.text_hash("https://alpha.test/a"), LATEST - ago * day, kind))


def database_checks() -> None:
    seed()
    by = lambda rows: {r["group_name"]: (float(r["current_value"]), float(r["baseline_value"])) for r in rows}  # noqa: E731

    print("\nalerts, bound as core binds them")
    got = by(run_alert("clicks_by_website"))
    check("clicks, last 7 days against the previous period: both shifted two days, eight days each",
          got == {A: (400.0, 800.0)}, str(got))
    check("the website under the minimum and the switched-off one are left out", B not in got and C not in got)
    check("with the minimum lowered the small website appears", by(run_alert("clicks_by_website", min_clicks=10))[B] == (40.0, 40.0))
    got = by(run_alert("clicks_by_website", period="yesterday", compare_to="7d_avg"))
    check("yesterday against the 7-day average: one day against a week scaled to one day",
          got == {A: (50.0, round(400 / 7, 2))}, str(got))
    check("a period with no data yet would have been zero without the shift",
          sql("SELECT COALESCE(SUM(clicks), 0) FROM gsc_daily WHERE site_url = %s AND date >= %s", (A, TODAY - day), fetch=True)[0][0] == 0)
    got = by(run_alert("non_brand_clicks_by_website"))
    # "plain search" 10 a day against 20, plus "big one" at 1 a day in both.
    check("non-brand clicks: brand searches left out", got == {A: (88.0, 168.0)}, str(got))
    got = by(run_alert("position_by_website"))
    check("average position: a rise is worse", got[A] == (13.0, 10.0) and C not in got, str(got))
    got = by(run_alert("money_page_clicks"))
    check("money pages: only the pages named in onboarding, by path, one group each",
          got == {f"{A} /a": (120.0, 240.0), f"{A} /b": (80.0, 80.0)}, str(got))
    got = by(run_alert("clicks_by_market"))
    check("markets: only the countries named in onboarding", got == {f"{A} CAN": (160.0, 320.0)}, str(got))
    got = by(run_alert("upload_age_days", period="yesterday"))
    check("upload age: days since each uploaded report reached; one never uploaded is not listed",
          got == {f"{A} Generative AI": (40.0, 0.0), f"{A} Crawl stats": (5.0, 0.0), f"{A} Latest links": (120.0, 0.0)}, str(got))
    sql("DELETE FROM gsc_onboarding")
    check("with no onboarding answers the two scoped alerts return nothing", run_alert("money_page_clicks") == [] and run_alert("clicks_by_market") == [])
    ob.save_answer(A, "money_pages", ["/a"])

    print("\ninsight cards, each on data built to trigger it")
    r = run_plain(INSIGHTS["dominant_search"]["sql"])
    check("one search is most of a position: 91 per cent of position 5, and one alone at position 7",
          [(x["position"], x["search"], int(x["share_of_position"])) for x in r] == [(5, "big one", 91), (7, "plain search", 100)], str(r))
    check("a brand search and a thin position are not reported", all(x["search"] not in ("acme boots", f"best boots {(TODAY - 2 * day).year}") for x in r))
    r = run_plain(INSIGHTS["next_year_ahead"]["sql"])
    y = (TODAY - 2 * day).year
    check("next year ahead in the last full week", [(x["property"], x["next_year"], int(x["next_year_impressions"]), int(x["this_year_impressions"])) for x in r] == [(A, y + 1, 140, 35)], str(r))
    r = run_plain(INSIGHTS["change_has_result"]["sql"])
    check("only the change that reached 28 days this week", [x["what_changed"] for x in r] == ["title"], str(r))
    r = run_plain(INSIGHTS["pages_down_on_last_year"]["sql"])
    check("pages down on last year, counted per website", [(x["property"], x["pages_down"], int(x["clicks_lost"])) for x in r] == [(A, 1, 91)], str(r))
    r = run_plain(INSIGHTS["upload_stale"]["sql"])
    check("stale uploads: past 35 days, or 100 for links", [(x["report"], x["days_old"]) for x in r] == [("Latest links", 120), ("Generative AI", 40)], str(r))
    r = run_plain(INSIGHTS["history_to_fetch"]["sql"])
    check("older history to fetch, per enabled website", {x["property"] for x in r} == {A, B} and all(x["older_days_to_fetch"] > 0 for x in r), str(r))
    store.set_site_state(B, {"history": {"done": True}})
    check("a finished website drops off that card", {x["property"] for x in run_plain(INSIGHTS["history_to_fetch"]["sql"])} == {A})
    r = run_plain(INSIGHTS["onboarding_not_started"]["sql"])
    check("the website with data and no onboarding answers", [x["property"] for x in r] == [B], str(r))

    print("\nevery query the host runs as written")
    failed = []
    for name, text in {**{f"insight.{k}": v["sql"] for k, v in INSIGHTS.items()}, **dashboard_queries()}.items():
        try:
            run_plain(text)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name}: {str(exc).splitlines()[0]}")
    check(f"{len(INSIGHTS)} insights and {len(dashboard_queries())} dashboard queries run on data", not failed, "; ".join(failed)[:400])
    glance = {r["measure"]: r["value"] for r in run_plain(dashboard_queries()["ai.ai_at_a_glance"])}
    check("the AI tab's explained table: five rows, the click rate recomputed",
          len(glance) == 5 and float(glance["Google AI click rate, per cent"] or 0) == 0 and float(glance["Visual search average position"]) == 1.4, str(glance))

    th.reset_database()
    core_stand_ins()
    failed, noisy = [], []
    for name, text in {**{f"insight.{k}": v["sql"] for k, v in INSIGHTS.items()}, **dashboard_queries()}.items():
        try:
            rows = run_plain(text)
            if name.startswith("insight.") and rows:
                noisy.append(name)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name}: {str(exc).splitlines()[0]}")
    check("and on an empty install", not failed, "; ".join(failed)[:400])
    check("no insight fires on an empty install", not noisy, str(noisy))
    check("no alert returns a row on an empty install",
          all(run_alert(a, period="yesterday" if a == "upload_age_days" else "rolling_7d") == [] for a in ALERTS))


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
