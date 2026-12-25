#!/usr/bin/env python3
"""Google's AI figures from the API, and social profiles (v0.17.0).

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).

1. Pure checks, no database: the request body with and without `scope`, and
   how a property's type, platform and default brand pattern are read.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): a sync
   day, a refusal, the catch-up pass, the importer, and everything that reads
   the figures. Every site, page and figure is invented.

USAGE
-----
    python tests/test_genai_api.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_genai_api.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_ai as ai  # noqa: E402
import google_search_console_client as client_mod  # noqa: E402
import google_search_console_context as context  # noqa: E402
import google_search_console_import as importer  # noqa: E402
import google_search_console_overview as overview  # noqa: E402
import google_search_console_store as store  # noqa: E402
import google_search_console_sync as sync  # noqa: E402

check, sql = th.check, th.sql
A, B = th.A, th.B
LATEST, TODAY = th.LATEST, th.TODAY
ROOT = Path(__file__).resolve().parent.parent
day = dt.timedelta(days=1)
FIRST = sync.GENAI_FIRST_DAY
PROFILE = "sc-creator-profile:tiktok.com/user/example"


class AiGoogle(th.FakeGoogle):
    """FakeGoogle that also answers the AI scope, and records what was asked."""

    def __init__(self, mode: str = "ok") -> None:
        super().__init__()
        self.mode = mode                  # ok | refuse | ignored | refuse_pages | quiet
        self.ai: list[tuple[str, str, tuple]] = []

    def query_search_analytics(self, site_url, *, scope=None, **kw):
        if not scope:
            return super().query_search_analytics(site_url, **kw)
        dims = tuple(kw["dimensions"])
        self.ai.append((site_url, kw["start_date"], dims))
        if self.mode == "refuse":
            raise sync.GscError("Invalid value at 'scope'", status=400)
        if self.mode == "ignored":
            return [{"clicks": 3, "impressions": 40, "ctr": 0.075, "position": 6.5}]
        if self.mode == "quiet":
            return []
        if dims == ():
            return [{"clicks": 2, "impressions": 50, "ctr": 0.04}]          # no position, as Google documents
        if self.mode == "refuse_pages":
            raise sync.GscError("refused", status=400)
        return [{"keys": ["https://alpha.test/guide"], "clicks": 2, "impressions": 30, "ctr": 0.0667},
                {"keys": ["https://alpha.test/sizes"], "clicks": 0, "impressions": 20, "ctr": 0.0}]


def script() -> sync.GoogleSearchConsoleSync:
    s = sync.GoogleSearchConsoleSync()
    s._surface_warned = set()
    return s


def pure_checks() -> None:
    print("the request Google is sent")
    sent: list[dict] = []
    c = client_mod.GscClient.__new__(client_mod.GscClient)
    c._request = lambda method, url, json_body=None: sent.append(json_body) or {"rows": [{"clicks": 1}]}
    c.query_search_analytics("sc-domain:alpha.test", start_date="2026-06-01", end_date="2026-06-01", dimensions=[])
    c.query_search_analytics("sc-domain:alpha.test", start_date="2026-06-01", end_date="2026-06-01", dimensions=["page"],
                             scope=client_mod.SCOPE_GENERATIVE_AI)
    check("no scope is sent unless asked for", "scope" not in sent[0], str(sent[0]))
    check("the AI request carries scope generativeAi and nothing else new",
          sent[1].get("scope") == "generativeAi" and set(sent[1]) - set(sent[0]) == {"scope"}, str(sent[1]))
    check("Google's first day is 18 May 2026", FIRST == dt.date(2026, 5, 18))

    print("\nwhat kind of property an address is")
    check("a domain, a URL prefix and a profile",
          [store.site_type_for(u) for u in ("sc-domain:alpha.test", "https://alpha.test/", PROFILE)] == ["domain", "url_prefix", "platform"])
    check("a website has no platform", store.platform_for({"siteUrl": "sc-domain:alpha.test"}) == (None, None))
    check("platform and handle as Google sends them",
          store.platform_for({"siteUrl": PROFILE, "platformProperty": {"platform": "tiktok", "handle": "@example"}}) == ("tiktok", "@example"))
    check("the discovery document's capitals are stored lowercase",
          store.platform_for({"siteUrl": PROFILE, "platformProperty": {"platform": "TIKTOK"}}) == ("tiktok", None))
    check("without the object, the platform is read from the address", store.platform_for({"siteUrl": PROFILE}) == ("tiktok", None))
    check("an address naming no known platform is still a profile, platform unknown",
          store.platform_for({"siteUrl": "sc-creator-profile:elsewhere.test/u/x"}) == (None, None)
          and store.site_type_for("sc-creator-profile:elsewhere.test/u/x") == "platform")
    check("no brand pattern is guessed for a profile", store.default_brand_pattern(PROFILE) == "")
    check("a website still gets one", store.default_brand_pattern("sc-domain:acme-boots.test") == "acme[- ]?boots")


def ai_rows(site: str = A):
    return sql("SELECT date, clicks, impressions, source FROM gsc_genai_daily WHERE site_url = %s ORDER BY date", (site,), fetch=True)


def database_checks() -> None:
    print("\none sync day")
    th.reset_database()
    th.seed_recent(A, 5)
    google, s = AiGoogle(), script()
    config = th.FakeConfig(google)
    written = s._sync_day(google, config, A, LATEST)
    check("the day's AI totals are stored as fetched", ai_rows() == [(LATEST, 2, 50, "api")], str(ai_rows()))
    pages = sql("SELECT page, clicks, impressions FROM gsc_genai_page_daily WHERE site_url = %s AND date = %s ORDER BY page", (A, LATEST), fetch=True)
    check("and its pages", pages == [("https://alpha.test/guide", 2, 30), ("https://alpha.test/sizes", 0, 20)], str(pages))
    check("two AI requests: totals, then pages", [d for _, _, d in google.ai] == [(), ("page",)], str(google.ai))
    check("the rows are counted", written >= 3, str(written))
    s._sync_day(google, config, A, LATEST)
    check("fetching the day again changes nothing", len(ai_rows()) == 1 and
          sql("SELECT COUNT(*) FROM gsc_genai_page_daily", fetch=True)[0][0] == 2)

    google.ai.clear()
    s._sync_day(google, config, A, FIRST - day)
    check("a day before 18 May 2026 is not asked for", google.ai == [] and len(ai_rows()) == 1)

    print("\nwhen Google does not answer as documented")
    th.reset_database()
    th.seed_recent(A, 5)
    th.EVENTS.clear()
    google, s = AiGoogle("refuse"), script()
    config = th.FakeConfig(google)
    w1 = s._sync_day(google, config, A, LATEST)
    s._sync_day(google, config, A, LATEST - day)
    warned = [m for level, m in th.EVENTS if level == "warning" and "generativeAi" in m]
    check("a refusal stores nothing and costs nothing else", ai_rows() == [] and w1 >= 4, str(w1))
    check("it is logged once for the run, not once a day", len(warned) == 1, str(warned))
    check("pages are not asked for after refused totals", all(d == () for _, _, d in google.ai), str(google.ai))

    google, s = AiGoogle("ignored"), script()
    th.EVENTS.clear()
    rows, answered = s._sync_genai_day(google, th.FakeConfig(google), A, LATEST)
    check("an answer carrying a position is the ordinary total: nothing stored",
          (rows, answered) == (0, False) and ai_rows() == []
          and any("ordinary totals" in m for _, m in th.EVENTS), str(th.EVENTS))

    google, s = AiGoogle("refuse_pages"), script()
    rows, answered = s._sync_genai_day(google, th.FakeConfig(google), A, LATEST)
    check("refused pages keep the totals", (rows, answered) == (1, True) and ai_rows() == [(LATEST, 2, 50, "api")])

    google, s = AiGoogle("quiet"), script()
    rows, answered = s._sync_genai_day(google, th.FakeConfig(google), A, LATEST - day)
    check("a day Google answers with no row is stored as zero, not left missing",
          answered and ai_rows()[0] == (LATEST - day, 0, 0, "api"), str(ai_rows()))

    print("\nthe catch-up pass")
    th.reset_database()
    th.seed_recent(A, 5)
    th.seed_recent(B, 5, brand="beta")
    google, s = AiGoogle(), script()
    config = th.FakeConfig(google)
    start = max(FIRST, store.oldest_available_day(TODAY))
    span = (LATEST - start).days + 1
    out = s._extend_genai(google, config, [A, B], th.far_deadline())
    check("every day from 18 May 2026 to the newest final day, for each website",
          out["days"] == 2 * span and out["left"] == 0 and not out["cancelled"], f"{out} span {span}")
    got = ai_rows()
    check("stored in full", len(got) == span and got[0][0] == start and got[-1][0] == LATEST, f"{len(got)}")
    asked = [d for site, d, dims in google.ai if site == A and dims == ()]
    check("oldest first, a slice per website in turn",
          asked == sorted(asked) and [site for site, _, dims in google.ai if dims == ()][:sync.GENAI_SLICE_DAYS + 1]
          == [A] * sync.GENAI_SLICE_DAYS + [B], str(len(asked)))
    state = store.get_site_state(A)["genai"]
    check("marked done, with the day it ran to", state.get("done") is True and state.get("until") == LATEST.isoformat(), str(state))
    google.ai.clear()
    again = s._extend_genai(google, config, [A, B], th.far_deadline())
    check("a later run asks for nothing", google.ai == [] and again["days"] == 0 and again["left"] == 0, str(again))

    th.reset_database()
    th.seed_recent(A, 5)
    clock = th.Clock()
    real_time, sync.time = sync.time, clock
    try:
        google, s = AiGoogle(), script()
        orig = google.query_search_analytics

        def ticking(site_url, **kw):
            if kw.get("scope") and kw["dimensions"] == []:
                clock.now += 1
            return orig(site_url, **kw)
        google.query_search_analytics = ticking
        out = s._extend_genai(google, th.FakeConfig(google), [A], 10.0)
        cursor = store.get_site_state(A)["genai"]["cursor"]
        check("out of time: it stops, keeps its place and says how many days are left",
              out["days"] == 10 and out["left"] == span - 10 and cursor == (start + 10 * day).isoformat()
              and not store.get_site_state(A)["genai"].get("done"), f"{out} {cursor}")
        clock.now = 0
        out = s._extend_genai(google, th.FakeConfig(google), [A], 10.0 ** 9)
        check("the next run carries on from there to the end", out["days"] == span - 10 and out["left"] == 0 and len(ai_rows()) == span, str(out))
    finally:
        sync.time = real_time

    th.reset_database()
    th.seed_recent(A, 5)
    store.set_site_state(A, {"last_date": LATEST.isoformat(), "history": {"done": True}})
    google, s = AiGoogle("refuse"), script()
    out = s._extend_genai(google, th.FakeConfig(google), [A], th.far_deadline())
    state = store.get_site_state(A)
    check("refused: one request, nothing fetched, nothing marked done",
          len(google.ai) == 1 and out["days"] == 0 and out["left"] == span
          and not (state.get("genai") or {}).get("done"), f"{out} {state}")
    check("the forward watermark and history cursor are kept",
          state["last_date"] == LATEST.isoformat() and state["history"].get("done") is True, str(state))

    print("\nan uploaded report next to fetched days")
    th.reset_database()
    th.seed_recent(A, 40)
    sql("INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr, source, synced_at) VALUES (%s, %s, 2, 50, 0.04, 'api', now())", (A, LATEST))
    chart = "Date,Clicks,Impressions,CTR\n" + "\n".join(
        f"{d.isoformat()},9,900,1%" for d in (LATEST, LATEST - day))
    with th.get_pg_conn() as conn:
        importer._import_genai(conn.cursor(), A, {"Chart.csv": chart})
        conn.commit()
    check("the fetched day is kept; the day only the file has is added",
          ai_rows() == [(LATEST - day, 9, 900, "import"), (LATEST, 2, 50, "api")], str(ai_rows()))
    google, s = AiGoogle(), script()
    s._sync_genai_day(google, th.FakeConfig(google), A, LATEST - day)
    check("the sync replaces an uploaded day with what it fetched", ai_rows()[0] == (LATEST - day, 2, 50, "api"), str(ai_rows()))

    print("\nthe AI page")
    th.reset_database()
    th.seed_recent(A, 400)
    th.seed_recent(B, 40, brand="beta")
    sql("""INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr, source, synced_at)
           SELECT %s, g::date, 1, 100, 0.01, 'api', now() FROM generate_series(%s::date, %s::date, '1 day') g""", (A, LATEST - 59 * day, LATEST))
    # A: fetched page rows. /guide on 30 days (two outside the 28), /sizes on the last 5.
    for n in range(30):
        sql("""INSERT INTO gsc_genai_page_daily (site_url, date, page_hash, page, clicks, impressions)
               VALUES (%s, %s, md5(%s), %s, 1, 10)""", (A, LATEST - n * day, "https://alpha.test/guide", "https://alpha.test/guide"))
    for n in range(5):
        sql("""INSERT INTO gsc_genai_page_daily (site_url, date, page_hash, page, clicks, impressions)
               VALUES (%s, %s, md5(%s), %s, 0, 4)""", (A, LATEST - n * day, "https://alpha.test/sizes", "https://alpha.test/sizes"))
    sql("""INSERT INTO gsc_page_daily (site_url, date, page_hash, page, clicks, impressions, ctr, position)
           SELECT %s, g::date, md5(%s), %s, 2, 40, 0.05, 4 FROM generate_series(%s::date, %s::date, '1 day') g""",
        (A, "https://alpha.test/guide", "https://alpha.test/guide", LATEST - 27 * day, LATEST))
    # An older uploaded list for A must be ignored now; B has only an upload.
    sql("INSERT INTO gsc_genai_pages (site_url, snapshot_date, page, clicks, impressions) VALUES (%s, %s, 'https://alpha.test/old', 5, 99999)", (A, TODAY - 50 * day))
    sql("INSERT INTO gsc_genai_pages (site_url, snapshot_date, page, clicks, impressions) VALUES (%s, %s, 'https://beta.test/pegs', 3, 60)", (B, TODAY - 5 * day))
    sql("""INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr)
           SELECT %s, g::date, 1, 10, 0.1 FROM generate_series(%s::date, %s::date, '1 day') g""", (B, LATEST - 30 * day, LATEST - 10 * day))
    sql("""INSERT INTO gsc_imports (site_url, kind, filename, rows_imported, date_min, date_max, imported_at)
           VALUES (%s, 'genai', 'report.zip', 1, %s, %s, now() - interval '5 days')""", (B, LATEST - 30 * day, LATEST - 10 * day))

    page = ai.build_ai(A, today=TODAY)
    check("the tiles say the figures were fetched", page["google"]["imported"] and page["google"]["source"] == "api"
          and page["google"]["impressions"] == 2800, str(page["google"]))
    check("where they come from, and how far they reach",
          page["ai_source"] == {"websites": 1, "api": 1, "upload_only": 0, "none": 0,
                                "from": (LATEST - 59 * day).isoformat(), "through": LATEST.isoformat()}, str(page["ai_source"]))
    p = page["pages"]
    rows = {r["page"]: r for r in p["rows"]}
    check("the page list is the last 28 days of fetched rows, not the old upload",
          p["source"] == "api" and set(rows) == {"https://alpha.test/guide", "https://alpha.test/sizes"}
          and (p["from"], p["to"]) == ((LATEST - 27 * day).isoformat(), LATEST.isoformat()) and p["snapshot"] is None, str(p))
    g = rows["https://alpha.test/guide"]
    check("28 days added up, against the page's ordinary figures for the same days",
          (g["ai_impressions"], g["ai_clicks"], g["all_impressions"], g["share"]) == (280, 28, 1120, 0.25), str(g))
    check("a page with no ordinary figures still appears", rows["https://alpha.test/sizes"]["ai_impressions"] == 20
          and rows["https://alpha.test/sizes"]["share"] is None)

    page = ai.build_ai(B, today=TODAY)
    check("a website with only an upload keeps the old reading",
          page["google"]["source"] == "import" and page["pages"]["source"] == "import"
          and page["pages"]["rows"][0]["page"] == "https://beta.test/pegs"
          and page["ai_source"]["api"] == 0 and page["ai_source"]["upload_only"] == 1, str(page["ai_source"]))
    page = ai.build_ai(None, today=TODAY)
    check("all websites: counted by source, and the list says it is mixed",
          (page["ai_source"]["websites"], page["ai_source"]["api"], page["ai_source"]["upload_only"]) == (2, 1, 1)
          and page["pages"]["source"] == "mixed" and len(page["pages"]["rows"]) == 3, str(page["ai_source"]))
    panel = next(x for x in yaml.safe_load((ROOT / "dashboards" / "ai.yaml").read_text())["panels"] if x["id"] == "genai_top_pages")
    top = sql(panel["query"], fetch=True)
    check("the table under the widget shows fetched pages once there are any",
          [r[0] for r in top] == ["https://alpha.test/guide", "https://alpha.test/sizes"], str(top))

    print("\nwhat used to ask for the upload")
    with th.get_pg_conn() as conn:
        cur = th.DictCursor(conn.cursor())
        ups_a = [u["kind"] for u in overview.uploads_block(cur, A, TODAY)]
        ups_b = [u["kind"] for u in overview.uploads_block(cur, B, TODAY)]
        ctx_a = context.context_block(cur, A, TODAY)
        ctx_b = context.context_block(cur, B, TODAY)
    check("the Overview no longer lists Generative AI for a website the sync feeds", ups_a == ["crawl", "coverage", "links"], str(ups_a))
    check("and still lists it for one with only an upload", ups_b == ["genai", "crawl", "coverage", "links"], str(ups_b))
    item_a = next(i for i in ctx_a["items"] if i["id"] == "ai_report")
    item_b = next(i for i in ctx_b["items"] if i["id"] == "ai_report")
    check("context score: full, and it points at syncs instead of imports",
          item_a["points"] == 20 and item_a["tab"] == "properties" and "Arrives with each sync" in item_a["detail"], str(item_a))
    check("context score: an upload-only website still points at imports", item_b["tab"] == "imports", str(item_b))

    # Make both stale: A's fetched days and B's upload both end 60 days ago.
    sql("UPDATE gsc_genai_daily SET date = date - 60")
    fact = next(f for f in yaml.safe_load((ROOT / "alerts.yaml").read_text())["queries"] if f["id"] == "upload_age_days")
    groups = [r[0] for r in sql(fact["sql"], fetch=True)]
    check("the stale-upload alert names the upload-only website, not the fetched one",
          groups == [f"{B} Generative AI"], str(groups))
    insights = yaml.safe_load((ROOT / "insights.yaml").read_text())
    stale = next(i for i in insights["queries"] if i["id"] == "upload_stale")
    got = [(r[0], r[1]) for r in sql(stale["sql"], fetch=True)]
    check("and so does the insight", got == [(B, "Generative AI")], str(got))

    print("\nsocial profiles")
    th.reset_database()

    class Sites:
        def __init__(self, entries):
            self.entries = entries

        def list_sites(self):
            return self.entries

    found = store.discover_properties(Sites([
        {"siteUrl": A, "permissionLevel": "siteOwner"},
        {"siteUrl": PROFILE, "permissionLevel": "siteOwner", "platformProperty": {"platform": "tiktok", "handle": "@example"}},
    ]))
    rows = {r["site_url"]: r for r in store.list_properties()}
    check("two properties found", found["total"] == 2 and found["new"] == 2)
    check("the website is switched on (two properties, under the limit)", rows[A]["enabled"] and rows[A]["site_type"] == "domain"
          and rows[A]["platform"] is None)
    check("the profile is stored as one and arrives switched off",
          (rows[PROFILE]["site_type"], rows[PROFILE]["platform"], rows[PROFILE]["handle"], rows[PROFILE]["enabled"])
          == ("platform", "tiktok", "@example", False), str(rows[PROFILE]))
    check("it gets no guessed brand pattern", rows[PROFILE]["brand_pattern"] == "" and rows[A]["brand_pattern"] == "alpha", rows[A]["brand_pattern"])
    th.reset_database()
    store.discover_properties(Sites([{"siteUrl": u} for u in (A, B, th.C)] + [{"siteUrl": PROFILE}]))
    on = sorted(r["site_url"] for r in store.list_properties() if r["enabled"])
    check("a profile does not count towards the three-website limit", on == sorted([A, B, th.C]), str(on))
    store.set_property_enabled(PROFILE, True)
    store.discover_properties(Sites([{"siteUrl": PROFILE, "permissionLevel": "siteOwner",
                                      "platformProperty": {"platform": "tiktok", "handle": "@renamed"}}]))
    rows = {r["site_url"]: r for r in store.list_properties()}
    check("once the owner switches it on, discovery leaves it on and refreshes the handle",
          rows[PROFILE]["enabled"] and rows[PROFILE]["handle"] == "@renamed", str(rows[PROFILE]))

    print("\nupgrading a database that already holds imported days")
    names = [r[0] for r in sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE 'gsc\\_%'", fetch=True)]
    for name in names:
        sql(f'DROP TABLE IF EXISTS "{name}" CASCADE')
    paths = sorted(p for p in (ROOT / "storage" / "migrations").glob("*.sql") if not p.name.endswith("_down.sql"))
    # Everything before 008, a day as an import left it, then 008 itself.
    # Later migrations follow, so the rest of the file runs on the full schema.
    at = next((n for n, path in enumerate(paths) if path.name == "008_v0170_genai_api.sql"), None)
    check("migration 008 is there", at is not None, str([path.name for path in paths]))
    for path in paths[:at]:
        sql(path.read_text())
    sql("INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr) VALUES (%s, %s, 1, 10, 0.1)", (A, LATEST))
    sql(paths[at].read_text())
    check("existing days are marked as imported", ai_rows() == [(LATEST, 1, 10, "import")], str(ai_rows()))
    sql(paths[at].read_text())
    check("applying it twice is harmless", ai_rows() == [(LATEST, 1, 10, "import")])
    for path in paths[at + 1:]:
        sql(path.read_text())
    sql((ROOT / "storage" / "migrations" / "008_v0170_genai_api_down.sql").read_text())
    cols = [r[0] for r in sql("SELECT column_name FROM information_schema.columns WHERE table_name IN ('gsc_genai_daily', 'gsc_sites') "
                              "AND column_name IN ('source', 'synced_at', 'platform', 'handle')", fetch=True)]
    gone = sql("SELECT to_regclass('gsc_genai_page_daily')", fetch=True)[0][0]
    check("its down file removes what it added and keeps the rows", cols == [] and gone is None
          and sql("SELECT COUNT(*) FROM gsc_genai_daily", fetch=True)[0][0] == 1, f"{cols} {gone}")


def main() -> int:
    pure_checks()
    if th.DSN:
        database_checks()
    else:
        print("\n(GSC_TEST_DSN not set: database checks skipped)")
    print(f"\n{'all checks passed' if not th.failures else str(th.failures) + ' problem(s)'}")
    return 1 if th.failures else 0


if __name__ == "__main__":
    sys.exit(main())
