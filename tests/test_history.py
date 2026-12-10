#!/usr/bin/env python3
"""Full history (v0.6.0): older days are fetched oldest first and never lost.

Runs without NousViz and without Google. The SDK is replaced by small
stand-ins and Google by a client that answers from memory and records every
day it is asked for.

1. Pure checks, no database: the 16-month arithmetic and the status shown on
   the Properties tab.
2. Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set): the
   history phase itself, the bounded reprocessing, and the dashboard SQL.

USAGE
-----
    python tests/test_history.py
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_history.py

The database named in GSC_TEST_DSN is wiped: every gsc_ table is dropped and
recreated from storage/migrations. Never point it at a real install.
Needs psycopg2 and httpx (and PyYAML for the dashboard SQL check).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DSN = os.environ.get("GSC_TEST_DSN", "")
SETTINGS: dict[str, object] = {}
EVENTS: list[tuple[str, str]] = []
BEATS: list[dict] = []
CANCEL = {"on": False}

failures = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global failures
    print(f"  {'ok  ' if ok else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")
    if not ok:
        failures += 1


# ── SDK stand-ins ───────────────────────────────────────────────────────────


class DictCursor:
    """Same contract as the SDK's: wraps a cursor, rows come back as dicts."""

    def __init__(self, cursor) -> None:
        self._c = cursor

    def execute(self, *a, **kw):
        return self._c.execute(*a, **kw)

    def _names(self):
        return [d[0] for d in self._c.description]

    def fetchall(self):
        names = self._names()
        return [dict(zip(names, r)) for r in self._c.fetchall()]

    def fetchone(self):
        row = self._c.fetchone()
        return dict(zip(self._names(), row)) if row is not None else None


@contextlib.contextmanager
def get_pg_conn():
    import psycopg2

    conn = psycopg2.connect(DSN)
    try:
        yield conn
    finally:
        conn.close()


class BaseSyncScript:
    def log_sync_result(self, **kw) -> None:
        self.logged = kw


sdk = types.ModuleType("nousviz_sdk")
sdk.get_pg_conn = get_pg_conn
sdk.DictCursor = DictCursor
sdk.log_event = lambda level, message, detail=None, **_: EVENTS.append((level, message))
sdk.get_credential = lambda *_a, **_k: None
sdk_settings = types.ModuleType("nousviz_sdk.settings")
sdk_settings.get_connection_field = lambda _slug, name: SETTINGS.get(name)
sdk_jobs = types.ModuleType("nousviz_sdk.jobs")
sdk_jobs.check_cancelled = lambda: CANCEL["on"]
sdk_jobs.heartbeat = lambda progress=None, **_: BEATS.append(dict(progress or {}))
sdk_sync = types.ModuleType("nousviz_sdk.sync")
sdk_sync.BaseSyncScript = BaseSyncScript
sys.modules.update({
    "nousviz_sdk": sdk, "nousviz_sdk.settings": sdk_settings,
    "nousviz_sdk.jobs": sdk_jobs, "nousviz_sdk.sync": sdk_sync,
})
sys.path.insert(0, str(ROOT / "src"))

import google_search_console_store as store  # noqa: E402
import google_search_console_sync as sync  # noqa: E402
from google_search_console_segments import rollup_segments  # noqa: E402


# ── Google stand-in ─────────────────────────────────────────────────────────


class Clock:
    """Stands in for the `time` module inside the sync: one tick per day asked."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now


class FakeGoogle:
    """Answers every day with one row per breakdown and records the order."""

    def __init__(self, clock: Clock | None = None, die_after: int | None = None) -> None:
        self.days: list[tuple[str, str]] = []  # (site, day) per totals request
        self.clock = clock
        self.die_after = die_after
        self.windows: list[tuple[str, str, str, int]] = []   # every search-with-page request
        self.pairs: list[dict] = [{"keys": ["how to lace boots", "https://example.test/boots"],
                                   "clicks": 3, "impressions": 40, "ctr": 0.075, "position": 6.5}]
        self.refuse_pairs = False

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def query_search_analytics(self, site_url, *, start_date, end_date, dimensions,
                               row_limit=1, start_row=0, data_state="final", search_type=None, scope=None):
        metrics = {"clicks": 3, "impressions": 40, "ctr": 0.075, "position": 6.5}
        if scope:
            # Google's AI figures (v0.17.0): tests/test_genai_api.py has its
            # own stand-in. Here they are refused, so these tests' row counts
            # stay what they were.
            raise sync.GscError("not in this stand-in", status=400)
        if dimensions == ["HOUR"] or search_type:
            return []
        if dimensions == []:
            if self.die_after is not None and len(self.days) >= self.die_after:
                raise SystemExit("killed")  # the worker's SIGKILL, in effect
            self.days.append((site_url, start_date))
            if self.clock:
                self.clock.now += 1
            return [metrics]
        if dimensions == ["query"]:
            return [{"keys": ["acme boots"], **metrics}, {"keys": ["how to lace boots"], **metrics}]
        if dimensions == ["page"]:
            return [{"keys": ["https://example.test/boots"], **metrics}]
        if dimensions == ["device", "country"]:
            return [{"keys": ["MOBILE", "can"], **metrics}]
        if dimensions == ["query", "page"]:
            self.windows.append((site_url, start_date, end_date, start_row))
            if self.refuse_pairs:
                raise sync.GscError("refused", status=403)
            return list(self.pairs)[start_row:start_row + row_limit]
        return []


class FakeConfig:
    backfill_days = 90
    lookback_days = 3
    max_rows_per_day = 5000
    data_state = "final"
    full_history = True

    def __init__(self, google: FakeGoogle) -> None:
        self._google = google

    def client(self) -> FakeGoogle:
        return self._google


# ── Database helpers ────────────────────────────────────────────────────────

A, B, C = "sc-domain:alpha.test", "sc-domain:beta.test", "sc-domain:gamma.test"
TODAY = dt.date.today()
LATEST = TODAY - dt.timedelta(days=2)
OLDEST = store.oldest_available_day(TODAY)


def sql(statement: str, params: tuple = (), fetch: bool = False):
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(statement, params or None)
        rows = cur.fetchall() if fetch else None
        conn.commit()
    return rows


def reset_database() -> None:
    names = [r[0] for r in sql(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE 'gsc\\_%'",
        fetch=True)]
    for name in names:
        sql(f'DROP TABLE IF EXISTS "{name}" CASCADE')
    for path in sorted((ROOT / "storage" / "migrations").glob("*.sql")):
        if not path.name.endswith("_down.sql"):
            sql(path.read_text())


def seed_recent(site: str, days: int, brand: str = "acme") -> dt.date:
    """A property whose last `days` days are stored, as a first sync leaves it."""
    first = LATEST - dt.timedelta(days=days - 1)
    sql("INSERT INTO gsc_sites (site_url, site_type, enabled, brand_pattern) VALUES (%s, 'domain', true, %s)",
        (site, brand))
    sql("""INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position)
           SELECT %s, d::date, 5, 50, 0.1, 4.0 FROM generate_series(%s::date, %s::date, '1 day') d""",
        (site, first, LATEST))
    store.set_site_state(site, {"last_date": LATEST.isoformat()})
    return first


def stored_days(site: str) -> list[dt.date]:
    return [r[0] for r in sql("SELECT date FROM gsc_daily WHERE site_url = %s ORDER BY date", (site,), fetch=True)]


def far_deadline() -> float:
    return sync.time.monotonic() + 10 ** 9


# ── 1. Pure checks ──────────────────────────────────────────────────────────


def pure_checks() -> None:
    print("16-month window")
    d = dt.date
    for today, want in [
        (d(2026, 12, 2), d(2025, 8, 2)),
        (d(2026, 7, 31), d(2025, 3, 31)),
        (d(2026, 6, 30), d(2025, 2, 28)),   # February has no 30th
        (d(2028, 6, 30), d(2027, 2, 28)),
        (d(2027, 1, 15), d(2025, 9, 15)),   # crosses two year ends
        (d(2026, 4, 1), d(2024, 12, 1)),
    ]:
        got = store.oldest_available_day(today)
        check(f"{today} reaches back to {want}", got == want, f"got {got}")

    print("\nstatus on the Properties tab")
    today = d(2026, 12, 2)
    floor = d(2026, 9, 2)

    def status(state, first, full=True):
        return store.history_status(state, first, full_history=full, today=today)

    s = status({}, None)
    check("nothing stored: empty", s["status"] == "empty" and s["days_left"] == 0)
    s = status({"last_date": "2026-11-30"}, floor)
    check("90 days stored, phase not started: waiting, 396 days left",
          s["status"] == "waiting" and s["days_left"] == 396 and s["available_from"] == "2025-08-02", str(s))
    s = status({"last_date": "2026-11-30"}, floor, full=False)
    check("the same with Full history off: off, still 396", s["status"] == "off" and s["days_left"] == 396)
    s = status({"history": {"floor": "2026-09-02", "cursor": "2026-01-01", "from": "2025-08-02"}}, d(2025, 8, 2))
    check("part-way: fetching, counts from the cursor to the floor",
          s["status"] == "fetching" and s["days_left"] == 244 and s["asked_from"] == "2025-08-02", str(s))
    s = status({"history": {"floor": "2026-09-02", "cursor": "2025-07-01"}}, floor)
    check("a cursor Google has moved past is counted from Google's oldest day",
          s["days_left"] == 396, str(s))
    s = status({"history": {"floor": "2026-09-02", "cursor": "2026-09-02", "done": True}}, d(2025, 8, 2))
    check("finished: complete", s["status"] == "complete" and s["days_left"] == 0)
    s = status({}, d(2025, 6, 1))
    check("already holds more than 16 months: complete", s["status"] == "complete")
    s = status({"history": "nonsense"}, floor)
    check("unreadable state is treated as not started", s["status"] == "waiting")


# ── 2. Database checks ──────────────────────────────────────────────────────


def database_checks() -> None:
    script = sync.GoogleSearchConsoleSync()
    script._surface_warned = set()
    real_time = sync.time

    print("\none property, one run")
    reset_database()
    floor = seed_recent(A, 90)
    want = (floor - OLDEST).days
    google = FakeGoogle()
    out = script._extend_history(google, FakeConfig(google), [A], far_deadline())
    asked = [day for _site, day in google.days]
    check("first day asked for is the oldest one Google holds", asked[0] == OLDEST.isoformat(), asked[0])
    check("days are asked for oldest first, none skipped, none repeated",
          asked == [(OLDEST + dt.timedelta(days=i)).isoformat() for i in range(want)], f"{len(asked)} of {want}")
    check("it stops at the day before the first stored day",
          asked[-1] == (floor - dt.timedelta(days=1)).isoformat())
    days = stored_days(A)
    check("every day from Google's oldest to the newest is now stored",
          days[0] == OLDEST and days[-1] == LATEST and len(days) == (LATEST - OLDEST).days + 1, f"{len(days)} days")
    state = store.get_site_state(A)
    check("the property is marked complete and nothing is left",
          state["history"].get("done") is True and out["left"] == 0 and out["days"] == want)
    check("the forward watermark was not moved", state["last_date"] == LATEST.isoformat())
    check("rows already stored were not overwritten",
          sql("SELECT clicks FROM gsc_daily WHERE site_url = %s AND date = %s", (A, floor), fetch=True)[0][0] == 5)
    check("progress was reported as the history phase",
          any(b.get("phase") == "history" and b.get("property") == A for b in BEATS))
    branded = sql("""SELECT count(*) FILTER (WHERE is_branded), count(*) FROM gsc_query_daily
                     WHERE site_url = %s AND query = 'acme boots'""", (A,), fetch=True)[0]
    check("brand terms were applied to the older days", branded[0] == branded[1] == want, str(branded))
    google2 = FakeGoogle()
    again = script._extend_history(google2, FakeConfig(google2), [A], far_deadline())
    check("a second run asks Google for nothing", google2.days == [] and again["days"] == 0)

    print("\na run killed part-way")
    reset_database()
    floor = seed_recent(A, 90)
    google = FakeGoogle(die_after=20)
    try:
        script._extend_history(google, FakeConfig(google), [A], far_deadline())
        check("the stand-in kill happened", False)
    except SystemExit:
        pass
    cursor = store.get_site_state(A)["history"]["cursor"]
    check("20 days were saved before the kill",
          cursor == (OLDEST + dt.timedelta(days=20)).isoformat() and len(stored_days(A)) == 110, cursor)
    google = FakeGoogle()
    script._extend_history(google, FakeConfig(google), [A], far_deadline())
    check("the next run starts at the day that was in flight, not at the beginning",
          google.days[0][1] == cursor and len(google.days) == (floor - OLDEST).days - 20)
    check("and finishes the job", len(stored_days(A)) == (LATEST - OLDEST).days + 1)

    print("\ntwo properties and a time budget")
    reset_database()
    floor_a, floor_b = seed_recent(A, 90), seed_recent(B, 30)
    sql("INSERT INTO gsc_sites (site_url, site_type, enabled) VALUES (%s, 'domain', true)", (C,))
    clock = Clock()
    sync.time = clock
    try:
        google = FakeGoogle(clock=clock)
        out = script._extend_history(google, FakeConfig(google), [A, B, C], clock.monotonic() + 35)
    finally:
        sync.time = real_time
    order = [site for site, _day in google.days]
    check("the two take turns, 14 days each",
          order == [A] * 14 + [B] * 14 + [A] * 7, f"{len(order)} days")
    check("each one's oldest days come first",
          google.days[0][1] == google.days[14][1] == OLDEST.isoformat())
    check("the run ends by itself when the budget is used, with the rest counted",
          out["days"] == 35 and out["cancelled"] is False
          and out["left"] == (floor_a - OLDEST).days - 21 + (floor_b - OLDEST).days - 14, str(out))
    check("a property with nothing stored is left alone",
          C not in order and "history" not in store.get_site_state(C))

    print("\nGoogle has dropped days since the last run")
    reset_database()
    floor = seed_recent(A, 90)
    stale = OLDEST - dt.timedelta(days=9)
    store.set_site_state(A, {"last_date": LATEST.isoformat(),
                             "history": {"floor": floor.isoformat(), "cursor": stale.isoformat(), "from": stale.isoformat()}})
    google = FakeGoogle()
    script._history_slice(google, FakeConfig(google), A, OLDEST, far_deadline())
    check("it starts at Google's oldest day, not at the stale cursor",
          google.days[0][1] == OLDEST.isoformat())

    print("\ncancel and failure")
    reset_database()
    seed_recent(A, 90)
    CANCEL["on"] = True
    try:
        google = FakeGoogle()
        out = script._extend_history(google, FakeConfig(google), [A], far_deadline())
    finally:
        CANCEL["on"] = False
    check("Cancel stops it before the next day", out["cancelled"] is True and google.days == [])

    class Refusing(FakeGoogle):
        def query_search_analytics(self, site_url, **kw):
            if site_url == A:
                raise RuntimeError("stand-in failure")
            return super().query_search_analytics(site_url, **kw)

    seed_recent(B, 400)
    google = Refusing()
    before = len(EVENTS)
    out = script._extend_history(google, FakeConfig(google), [A, B], far_deadline())
    check("one property failing does not stop the other",
          {s for s, _ in google.days} == {B} and store.get_site_state(B)["history"].get("done") is True)
    check("the failure is logged as a warning, and its days stay counted as left",
          any(level == "warning" and A in msg for level, msg in EVENTS[before:]) and out["left"] > 0)

    print("\nreprocessing stays inside the days just fetched")
    reset_database()
    seed_recent(A, 5)
    d1, d2, d3 = (LATEST - dt.timedelta(days=i) for i in (4, 3, 2))
    for day in (d1, d2, d3):
        sql("""INSERT INTO gsc_query_daily (site_url, date, query_hash, query, clicks, impressions, ctr, position, is_branded)
               VALUES (%s, %s, %s, 'acme boots', 1, 10, 0.1, 3.0, false)""", (A, day, store.text_hash("acme boots")))
    store.reclassify_branded(A, since=d2, until=d2)
    flags = dict(sql("SELECT date, is_branded FROM gsc_query_daily WHERE site_url = %s", (A,), fetch=True))
    check("brand terms: only the bounded day changes", flags == {d1: False, d2: True, d3: False}, str(flags))
    sql("INSERT INTO gsc_segments (slug, label, pattern) VALUES ('boots', 'Boots', 'boots')")
    rollup_segments(A, since=d2, until=d2)
    rolled = [r[0] for r in sql("""SELECT sd.date FROM gsc_segment_daily sd JOIN gsc_segments s ON s.id = sd.segment_id
                                   WHERE s.slug = 'boots' AND sd.site_url = %s""", (A,), fetch=True)]
    check("segments: only the bounded day is rolled up", rolled == [d2], str(rolled))

    print("\nthe whole sync")
    reset_database()
    floor = seed_recent(A, 90)
    for full in (False, True):
        google = FakeGoogle()
        config = FakeConfig(google)
        config.full_history = full
        sync.load_config = lambda config=config: config
        sync.discover_properties = lambda _client: {"new": 0, "total": 1}
        totals = sync.GoogleSearchConsoleSync().run()
        older = [day for _s, day in google.days if day < floor.isoformat()]
        if not full:
            check("Full history off: only the usual recent days are fetched",
                  older == [] and "history_days_fetched" not in totals, f"{len(google.days)} days")
        else:
            check("Full history on: the same run then fetches every older day",
                  len(older) == (floor - OLDEST).days and totals["history_days_fetched"] == len(older)
                  and totals["history_days_left"] == 0, str(totals))
    print("\na run handed the time of the last successful sync (what NousViz does every night)")
    reset_database()
    seed_recent(A, 90)
    store.set_site_state(A, {"last_date": (LATEST - dt.timedelta(days=1)).isoformat(), "history": {"done": True}})
    sql("INSERT INTO gsc_sites (site_url, site_type, enabled) VALUES (%s, 'domain', true)", (B,))
    config = FakeConfig(FakeGoogle())
    config.full_history = False
    sync.load_config = lambda config=config: config
    sync.discover_properties = lambda _client: {"new": 0, "total": 2}
    last_success = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=13)
    sync.GoogleSearchConsoleSync().run(since=last_success)
    got = {site: sorted(d for s, d in config._google.days if s == site) for site in (A, B)}
    want_a = [(LATEST - dt.timedelta(days=n)).isoformat() for n in range(4, -1, -1)]
    check("the new day and the lookback days are fetched, not skipped", got[A] == want_a, f"{len(got[A])} days")
    check("the forward watermark moves on", store.get_site_state(A)["last_date"] == LATEST.isoformat())
    check("a website with nothing stored gets its backfill on such a run",
          len(got[B]) == 90 and got[B][0] == (LATEST - dt.timedelta(days=89)).isoformat() and got[B][-1] == LATEST.isoformat(), f"{len(got[B])} days")
    config._google.days.clear()
    sync.GoogleSearchConsoleSync().run(since=dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30))
    again = sorted(d for s, d in config._google.days if s == A)
    check("a deliberate re-fetch (--days 30) still reaches 30 days back",
          again[0] == (TODAY - dt.timedelta(days=30)).isoformat() and again[-1] == LATEST.isoformat() and len(again) == 29, f"{len(again)} days from {again[0]}")
    config._google.days.clear()
    sync.GoogleSearchConsoleSync().run(since=None)
    check("with no value at all nothing changes: the last stored day and the lookback",
          sorted(d for s, d in config._google.days if s == A) == want_a[1:], str(len(config._google.days)))

    readings = []
    for value in ("no", "yes", None):
        SETTINGS["full_history"] = value
        readings.append(store.full_history_enabled())
    SETTINGS.pop("full_history")
    check('the setting "no" switches it off; "yes" or never saved leaves it on',
          readings == [False, True, True], str(readings))

    print("\nProperties tab")
    reset_database()
    floor = seed_recent(A, 90)
    seed_recent(B, 30)
    google = FakeGoogle()
    script._history_slice(google, FakeConfig(google), B, OLDEST, far_deadline())
    rows = {r["site_url"]: r["history"] for r in store.list_properties()}
    check("the route's rows carry the status",
          rows[A]["status"] == "waiting" and rows[A]["days_left"] == (floor - OLDEST).days
          and rows[B]["status"] == "fetching", str(rows))
    try:
        import yaml
    except ImportError:
        print("  skip  dashboard SQL (PyYAML not installed)")
        return
    panels = yaml.safe_load((ROOT / "dashboards" / "properties.yaml").read_text())["panels"]
    query = next(p["query"] for p in panels if p["id"] == "property_coverage")
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(query)
        table = {r["property"]: r for r in cur.fetchall()}
    check("the table's SQL runs as written and agrees with the route",
          table[A]["history"] == "Not started" and abs(table[A]["older_days_left"] - rows[A]["days_left"]) <= 1
          and table[B]["history"] == "Fetching older days"
          and abs(table[B]["older_days_left"] - rows[B]["days_left"]) <= 1,
          f"{table[A]['history']} {table[A]['older_days_left']}, {table[B]['history']} {table[B]['older_days_left']}")
    store.set_site_state(A, {"history": {"floor": floor.isoformat(), "cursor": floor.isoformat(), "done": True}})
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(query)
        table = {r["property"]: r for r in cur.fetchall()}
    check("a finished property reads Complete with 0 left",
          table[A]["history"] == "Complete" and table[A]["older_days_left"] == 0)


def main() -> int:
    pure_checks()
    if DSN:
        database_checks()
    else:
        print("\nGSC_TEST_DSN not set: database checks skipped")
    print()
    if failures:
        print(f"{failures} problem(s)")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
