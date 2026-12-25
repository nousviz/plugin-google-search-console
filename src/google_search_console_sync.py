"""
src/google_search_console_sync.py — nightly Search Console → Postgres sync.

Shape of one run:

    discover properties
    for each enabled property:
        work out which days are missing
        for each missing day:
            fetch 7 breakdowns (totals, query, page, device×country,
                search appearance, Google's branded split, visual search)
            fetch Google's AI figures: the day's totals and its pages (v0.17.0)
            upsert each into its own table
        fetch the hourly window (one request)
        recompute branded flags + segment rollups for the days written
        record the new watermark
    then, once per property (v0.17.0):
        fetch Google's AI figures for the days synced before v0.17.0,
        back to the first day Google holds them for
    then, with time left in the run (Full history, v0.6.0):
        for each enabled property, a slice at a time:
            fetch days older than the first stored day, oldest first

WHY ONE REQUEST PER DAY RATHER THAN ONE PER MONTH
-------------------------------------------------
Search Console accepts a date range and a `date` dimension, so a month of
query data can be fetched in one paginated request. It's tempting. But
`rowLimit` then applies to the whole range, which makes "keep the top 5,000
rows" mean "keep the top 5,000 rows across 30 days" — a busy day starves a
quiet one, and the cap stops being predictable.

Asking day by day makes the cap mean exactly what the setting says, makes the
run resumable at day granularity, and keeps each response small. The cost is
more requests: roughly `properties × days × 9` since v0.17.0. A 90-day backfill
of 7 properties is ~5,700 requests, comfortably inside Google's per-project
quota, and the nightly delta is under a hundred.

Reference: nousviz-plugin-authoring docs/06-sync-and-jobs.md
"""

from __future__ import annotations

import datetime as dt
import sys
import time
from pathlib import Path
from typing import Any, Iterable

# The jobs-worker runs this file as a script (`python src/..._sync.py`, see
# apps/worker/src/run_jobs.py), which puts src/ on sys.path[0] and makes the
# sibling imports below resolve. Tooling that imports it as `src.<module>`
# instead — the guide's smoke-test.sh does — gets no such path entry. Adding it
# explicitly makes the module importable either way.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import logging

# httpx logs one INFO line per request through a StreamHandler to stderr. The
# jobs-worker runs this script with a stderr pipe nothing drains, so after
# ~64KB of that chatter (~350 requests — about 50 backfill days) the OS pipe
# fills and the next emit() blocks the sync FOREVER, mid-day, immune to
# cancellation. Observed live 2026-12-02 via py-spy: StreamHandler.emit under
# Client._send_single_request, run frozen for an hour with a fresh worker
# heartbeat. Everything this script wants recorded goes to the DB via
# log_event; the transport chatter can only hurt.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

from nousviz_sdk import get_pg_conn, log_event
from nousviz_sdk.jobs import check_cancelled, heartbeat
from nousviz_sdk.sync import BaseSyncScript

from google_search_console_client import (
    GENERATIVE_AI_FIRST_DAY,
    LATEST_DATA_LAG_DAYS,
    SCOPE_GENERATIVE_AI,
    GscClient,
    GscCredentialError,
    GscError,
)
from google_search_console_sections import rollup_sections
from google_search_console_segments import rollup_segments
import google_search_console_query_pages as query_pages
from google_search_console_store import (
    PLUGIN_SLUG,
    GscConfig,
    _as_day,
    discover_properties,
    enabled_site_urls,
    first_stored_day,
    get_site_state,
    history_status,
    load_config,
    oldest_available_day,
    reclassify_branded,
    record_site_sync,
    set_site_state,
    text_hash,
)

# Query and page text are stored for display. Truncating protects the row from
# a pathological URL; the hash is computed on the *truncated* value so the key
# and the text can never disagree.
MAX_TEXT_LENGTH = 2000

# Insert batch size. Big enough that per-statement overhead disappears, small
# enough that one day's rows never build a multi-megabyte statement.
BATCH_SIZE = 500

# How many days of hourly data to (re-)fetch each run. Google only serves
# hourly detail for a short rolling window; re-fetching the last few days
# overwrites provisional numbers with revised ones, same idea as lookback_days.
HOURLY_WINDOW_DAYS = 5

# Full history (v0.6.0). Search Console serves 16 months and drops the oldest
# day every night, so once the forward sync is done the run spends what time it
# has left fetching days older than the first stored one — oldest first,
# because those are the days about to disappear.
#
# RUN_BUDGET_SECONDS: no history day starts later than this into the run. The
# worker SIGKILLs at the manifest's timeout_seconds (5400), which records the
# run as failed even though every day is checkpointed; stopping at an hour
# lets the run end normally and leaves the worker's single lane free for other
# plugins. Measured on a live install: between 4 and 17 seconds per day per
# property (395 days in 29 minutes on the first history run), so an hour is
# somewhere between 200 and 800 days.
#
# HISTORY_SLICE_DAYS: days fetched for one property before moving to the next,
# so with several properties each one's oldest days are saved first instead of
# one property taking the whole run.
RUN_BUDGET_SECONDS = 3600
HISTORY_SLICE_DAYS = 14

# Google's AI figures (v0.17.0). GENAI_FIRST_DAY is the first day Google
# holds them for. The catch-up pass fetches them for days that were synced
# before v0.17.0: two requests a day against a full day's nine, so a slice is
# longer than a history slice.
GENAI_FIRST_DAY = dt.date.fromisoformat(GENERATIVE_AI_FIRST_DAY)
GENAI_SLICE_DAYS = 45

# Single-dimension surface tables written by _upsert_surface. An allowlist —
# the table and column names are interpolated into SQL, so they can only ever
# come from here.
SURFACE_TABLES: dict[str, str] = {
    "gsc_appearance_daily": "appearance",
    "gsc_branded_daily": "classification",
}


class GoogleSearchConsoleSync(BaseSyncScript):
    plugin_id = PLUGIN_SLUG

    def run(self, since: Any = None) -> dict[str, Any]:
        # `since` is NOT normally None. The SDK's main() passes the time of
        # the last successful sync on every run that isn't --full or --days,
        # whatever sync.supports_incremental says (sdk/nousviz_sdk/sync.py);
        # with --days N it passes now minus N days. This plugin keeps its own
        # per-property watermarks in gsc_sync_state, which that one timestamp
        # can't express ("property A is caught up, property B was enabled
        # today"), so `since` is only ever allowed to move a property's start
        # EARLIER than its own start date, never later. See _sync_property.
        #
        # Until v0.11.1 it was used as the start date outright. The last
        # successful sync is always later than the newest day Google has
        # finalised, so from the second successful sync onward the day loop
        # never ran: no new days, no lookback, and a property enabled after the
        # first success never synced at all.
        override_start = self._as_date(since)
        deadline = time.monotonic() + RUN_BUDGET_SECONDS
        try:
            config = load_config()
        except GscCredentialError as exc:
            # A missing or malformed key is an operator problem, not a bug.
            # Raising gives the job_runs row a readable error instead of a
            # traceback ending in a JSONDecodeError.
            raise RuntimeError(str(exc)) from None

        totals = {
            "properties_synced": 0,
            "properties_skipped": 0,
            "properties_failed": 0,
            "days_fetched": 0,
            "rows_synced": 0,
        }

        # Surfaces Google has refused this run, so each is logged once per
        # property instead of once per day. See _fetch_surface.
        self._surface_warned: set[tuple[str, str]] = set()

        with config.client() as client:
            heartbeat(progress={"phase": "discovering properties"})
            try:
                discovery = discover_properties(client)
                log_event(
                    "info",
                    f"Discovered {discovery['total']} Search Console properties",
                    detail={"new": discovery["new"], "total": discovery["total"]},
                )
            except Exception as exc:  # noqa: BLE001
                # Discovery failing shouldn't abandon a run that could still
                # sync already-known properties — unless there are none. Any
                # exception, not just Google's: discovery also runs branded
                # classification, which touches the database.
                log_event(
                    "warning",
                    "Property discovery failed; continuing with known properties",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                )

            sites = enabled_site_urls()
            if not sites:
                message = (
                    "No properties are enabled. Open the Properties tab and "
                    "enable at least one, or check that the service account has "
                    "been added as a user in Search Console."
                )
                log_event("warning", message)
                return {**totals, "message": message}

            for index, site_url in enumerate(sites, start=1):
                if check_cancelled():
                    log_event("warning", "Sync cancelled by operator")
                    return {**totals, "cancelled": True}

                heartbeat(
                    progress={
                        "phase": "syncing",
                        "property": site_url,
                        "property_index": index,
                        "properties_total": len(sites),
                        "rows_written": totals["rows_synced"],
                    }
                )

                try:
                    result = self._sync_property(
                        client, config, site_url, override_start=override_start
                    )
                except Exception as exc:  # noqa: BLE001 — per-property isolation
                    # One property's failure must not take down the rest. This
                    # used to catch only GscError, so a database error or an
                    # unexpected response shape on one property escaped the loop
                    # and every property after it went unsynced. Days already
                    # written for this property are kept: the watermark advances
                    # per day, so the next run resumes rather than restarting.
                    totals["properties_failed"] += 1
                    message = (
                        str(exc) if isinstance(exc, GscError)
                        else f"{exc.__class__.__name__}: {exc}"
                    )
                    record_site_sync(site_url, status="error", rows=0, error=message)
                    log_event(
                        "error",
                        f"Search Console sync failed for {site_url}",
                        detail={
                            "error": message,
                            "status": getattr(exc, "status", None),
                            "google_error": isinstance(exc, GscError),
                        },
                    )
                    continue

                if result.get("cancelled"):
                    record_site_sync(
                        site_url, status="cancelled", rows=result["rows"], error=None
                    )
                    totals["rows_synced"] += result["rows"]
                    totals["days_fetched"] += result["days"]
                    return {**totals, "cancelled": True}

                totals["rows_synced"] += result["rows"]
                totals["days_fetched"] += result["days"]
                if result["days"]:
                    totals["properties_synced"] += 1
                else:
                    totals["properties_skipped"] += 1

                record_site_sync(
                    site_url,
                    status="success",
                    rows=result["rows"],
                    error=None,
                )

            catch_up = self._extend_genai(client, config, sites, deadline)
            totals["rows_synced"] += catch_up["rows"]
            if catch_up["days"] or catch_up["left"]:
                totals["ai_days_fetched"] = catch_up["days"]
                totals["ai_days_left"] = catch_up["left"]
            if catch_up["cancelled"]:
                log_event("warning", "Sync cancelled by operator")
                return {**totals, "cancelled": True}

            if config.full_history:
                history = self._extend_history(client, config, sites, deadline)
                totals["rows_synced"] += history["rows"]
                totals["history_days_fetched"] = history["days"]
                totals["history_days_left"] = history["left"]
                if history["cancelled"]:
                    log_event("warning", "Sync cancelled by operator")
                    return {**totals, "cancelled": True}

        self.log_sync_result(
            rows_synced=totals["rows_synced"],
            rows_failed=0,
            details=totals,
        )
        return totals

    # ── Per property ────────────────────────────────────────────────────────

    def _sync_property(
        self,
        client: GscClient,
        config: GscConfig,
        site_url: str,
        *,
        override_start: dt.date | None = None,
    ) -> dict[str, Any]:
        """Fetch every day this property is missing. Returns rows + days done."""
        latest = dt.date.today() - dt.timedelta(days=LATEST_DATA_LAG_DAYS)
        start = self._start_date_for(site_url, config, latest)
        if override_start is not None and override_start < start:
            # A deliberate "re-fetch from here" (--days N). It can widen the
            # window, never narrow it.
            start = override_start

        if start > latest:
            # Daily data is current — but the hourly window still moves every
            # run (it covers today), so fetch it before returning.
            return {"rows": self._sync_hourly(client, site_url) + self._sync_query_pages(client, config, site_url, latest),
                    "days": 0}

        rows_written = 0
        days_done = 0
        day = start
        while day <= latest:
            if check_cancelled():
                # The watermark already covers every completed day (it advances
                # below), so there's nothing extra to persist here.
                self._classify_window(site_url, start)
                self._rollup_window(site_url, start)
                return {"rows": rows_written, "days": days_done, "cancelled": True}

            rows_written += self._sync_day(client, config, site_url, day)
            days_done += 1
            # Checkpoint after every day, not after the whole property. The
            # worker SIGKILLs a run at timeout_seconds — no chance to clean up —
            # so a checkpoint taken only at the end meant a timeout discarded
            # all of this property's progress. Now it costs at most one day.
            # Never moves the watermark backwards: the lookback window re-fetches
            # days *before* an existing watermark, and those mustn't rewind it.
            self._advance_watermark(site_url, day)
            day += dt.timedelta(days=1)

            if days_done % 5 == 0:
                heartbeat(
                    progress={
                        "phase": "syncing",
                        "property": site_url,
                        "day": day.isoformat(),
                        "rows_written": rows_written,
                    }
                )

        rows_written += self._sync_hourly(client, site_url)
        rows_written += self._sync_query_pages(client, config, site_url, latest)
        self._classify_window(site_url, start)
        self._rollup_window(site_url, start)
        return {"rows": rows_written, "days": days_done}

    def _sync_query_pages(self, client: GscClient, config: GscConfig, site_url: str, end: dt.date) -> int:
        """Each search with its page, for the 90 days up to `end` (v0.13.0).

        One window per website, replaced in full; see
        google_search_console_query_pages. Skipped when the stored window
        already ends on `end`, so it costs its two requests once a day however
        often the sync runs. A refusal from Google keeps the window already
        stored and never fails the property's sync.
        """
        try:
            if query_pages.stored_window_end(site_url) == end:
                return 0
            start = end - dt.timedelta(days=query_pages.WINDOW_DAYS - 1)
            rows = query_pages.fetch_window(client, site_url, start, end, config.data_state)
            if not rows:
                return 0          # nothing came back: keep what is stored
            return query_pages.replace_window(site_url, start, end, rows)
        except GscError as exc:
            key = (site_url, "query-with-page")
            if key not in self._surface_warned:
                self._surface_warned.add(key)
                log_event(
                    "warning",
                    f"Google refused the search-with-page data for {site_url}; keeping the last window",
                    detail={"error": str(exc), "status": exc.status},
                )
            return 0

    # ── Older history ───────────────────────────────────────────────────────

    def _extend_history(
        self,
        client: GscClient,
        config: GscConfig,
        sites: list[str],
        deadline: float,
    ) -> dict[str, Any]:
        """Fetch days older than what each property holds, until time runs out.

        Round-robin, HISTORY_SLICE_DAYS per property per round. A property that
        fails is dropped for this run and retried from its cursor next run; it
        never affects the forward sync's result, which is already recorded.
        """
        oldest = oldest_available_day()
        out: dict[str, Any] = {"days": 0, "rows": 0, "left": 0, "cancelled": False}
        pending = list(sites)

        while pending and not out["cancelled"] and time.monotonic() < deadline:
            for site_url in list(pending):
                if time.monotonic() >= deadline:
                    break
                try:
                    piece = self._history_slice(client, config, site_url, oldest, deadline)
                except Exception as exc:  # noqa: BLE001 — per-property isolation
                    pending.remove(site_url)
                    log_event(
                        "warning",
                        f"Could not fetch older history for {site_url}; "
                        "the next run retries from where it stopped",
                        detail={"error": f"{exc.__class__.__name__}: {exc}"},
                    )
                    continue
                out["days"] += piece["days"]
                out["rows"] += piece["rows"]
                if piece["cancelled"]:
                    out["cancelled"] = True
                    break
                if piece["left"] == 0 or piece["days"] == 0:
                    pending.remove(site_url)

        for site_url in sites:
            status = history_status(get_site_state(site_url), first_stored_day(site_url))
            out["left"] += int(status["days_left"])

        if out["days"] or out["left"]:
            log_event(
                "info",
                f"Older history: fetched {out['days']} days, {out['left']} still to fetch",
                detail={"days": out["days"], "left": out["left"], "rows": out["rows"]},
            )
        return out

    def _history_slice(
        self,
        client: GscClient,
        config: GscConfig,
        site_url: str,
        oldest: dt.date,
        deadline: float,
    ) -> dict[str, Any]:
        """Up to HISTORY_SLICE_DAYS older days for one property, oldest first.

        State lives under `history` in the property's gsc_sync_state value
        (see store.history_status for the fields). The cursor is saved after
        every day, so a killed run loses at most the day in flight. The
        forward watermark (`last_date`) is never touched here.
        """
        done = {"days": 0, "rows": 0, "left": 0, "cancelled": False}
        hist = dict(get_site_state(site_url).get("history") or {})
        if hist.get("done"):
            return done

        floor = _as_day(hist.get("floor")) or first_stored_day(site_url)
        if floor is None:
            # Nothing stored: the forward sync has not produced a day yet (new
            # property, or one with no traffic). Nothing to extend from.
            return done

        # Google may have dropped days since the cursor was saved.
        cursor = max(_as_day(hist.get("cursor")) or oldest, oldest)
        hist.setdefault("floor", floor.isoformat())
        hist.setdefault("from", cursor.isoformat())
        if cursor >= floor:
            hist["done"] = True
            self._save_history(site_url, hist)
            return done

        heartbeat(
            progress={
                "phase": "history",
                "property": site_url,
                "day": cursor.isoformat(),
                "history_days_left": (floor - cursor).days,
            }
        )

        first_of_slice = cursor
        days = rows = 0
        cancelled = False
        while cursor < floor and days < HISTORY_SLICE_DAYS:
            if check_cancelled():
                cancelled = True
                break
            if time.monotonic() >= deadline:
                break
            rows += self._sync_day(client, config, site_url, cursor)
            days += 1
            cursor += dt.timedelta(days=1)
            hist["cursor"] = cursor.isoformat()
            self._save_history(site_url, hist)

        if days:
            last_of_slice = cursor - dt.timedelta(days=1)
            self._classify_window(site_url, first_of_slice, until=last_of_slice)
            self._rollup_window(site_url, first_of_slice, until=last_of_slice)
        if cursor >= floor:
            hist["done"] = True
            self._save_history(site_url, hist)

        return {
            "days": days,
            "rows": rows,
            "left": max(0, (floor - cursor).days),
            "cancelled": cancelled,
        }

    @staticmethod
    def _save_history(site_url: str, hist: dict[str, Any]) -> None:
        # Re-read so the forward watermark written earlier in the run is kept.
        state = get_site_state(site_url)
        state["history"] = {**hist, "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        set_site_state(site_url, state)

    def _rollup_window(
        self, site_url: str, since: dt.date, until: dt.date | None = None
    ) -> None:
        """Recompute segment and section rollups for the days this run just wrote.

        Mirrors _classify_window: failing is logged and swallowed, because the
        query rows are already safely stored and the next sync or segment edit
        rebuilds the rollups.
        """
        try:
            rollup_segments(site_url, since=since, until=until)
        except Exception as exc:  # noqa: BLE001
            log_event(
                "warning",
                f"Synced {site_url} but could not roll up query segments",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )
        # Sections are independent of segments: one failing must not cost
        # the other, so each has its own guard.
        try:
            rollup_sections(site_url, since=since, until=until)
        except Exception as exc:  # noqa: BLE001
            log_event(
                "warning",
                f"Synced {site_url} but could not roll up sections",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )

    def _classify_window(
        self, site_url: str, since: dt.date, until: dt.date | None = None
    ) -> None:
        """Set is_branded on the query rows this run just wrote.

        New rows land with is_branded = false; this applies the site's current
        pattern to them. Classification failing is logged and swallowed — the
        traffic data is already safely stored, and the next sync or pattern
        save will classify it.
        """
        try:
            reclassify_branded(site_url, since=since, until=until)
        except Exception as exc:  # noqa: BLE001
            log_event(
                "warning",
                f"Synced {site_url} but could not classify branded queries",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )

    @staticmethod
    def _as_date(since: Any) -> dt.date | None:
        """Normalise BaseSyncScript's `since` into a date, or None.

        Core hands over a datetime; a hand-run with --days does too. Anything
        unparseable is treated as "no override" rather than failing the run —
        a bad CLI argument shouldn't take out the nightly sync.
        """
        if since is None:
            return None
        if isinstance(since, dt.datetime):
            return since.date()
        if isinstance(since, dt.date):
            return since
        try:
            return dt.datetime.fromisoformat(str(since)).date()
        except ValueError:
            log_event(
                "warning",
                "Ignoring unparseable `since` value passed to the sync",
                detail={"value": str(since)[:100]},
            )
            return None

    def _start_date_for(
        self, site_url: str, config: GscConfig, latest: dt.date
    ) -> dt.date:
        """First day to fetch: watermark minus lookback, floored at the backfill.

        The lookback exists because Search Console keeps revising the last
        couple of days after first publishing them. Re-fetching overwrites
        (every write is an upsert), so the only cost is a few extra requests.
        """
        state = get_site_state(site_url)
        watermark_raw = state.get("last_date")

        if not watermark_raw:
            return latest - dt.timedelta(days=config.backfill_days - 1)

        try:
            watermark = dt.date.fromisoformat(str(watermark_raw))
        except ValueError:
            # Corrupt state shouldn't wedge the property forever.
            log_event(
                "warning",
                f"Unreadable watermark for {site_url}; restarting backfill",
                detail={"value": str(watermark_raw)},
            )
            return latest - dt.timedelta(days=config.backfill_days - 1)

        return watermark - dt.timedelta(days=config.lookback_days)

    def _advance_watermark(self, site_url: str, through: dt.date) -> None:
        state = get_site_state(site_url)
        current = state.get("last_date")
        if current:
            try:
                if dt.date.fromisoformat(str(current)) >= through:
                    return  # lookback re-fetch of an already-covered day
            except ValueError:
                pass  # unreadable watermark: overwrite it
        state["last_date"] = through.isoformat()
        state["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        set_site_state(site_url, state)

    # ── Per day ─────────────────────────────────────────────────────────────

    def _sync_day(
        self, client: GscClient, config: GscConfig, site_url: str, day: dt.date
    ) -> int:
        """Nine requests, nine tables, one day (seven before 2026-05-18)."""
        iso = day.isoformat()
        rows_written = 0

        def fetch(
            dimensions: list[str],
            row_limit: int,
            search_type: str | None = None,
        ) -> list[dict[str, Any]]:
            return client.query_search_analytics(
                site_url,
                start_date=iso,
                end_date=iso,
                dimensions=dimensions,
                row_limit=row_limit,
                data_state=config.data_state,
                search_type=search_type,
            )

        # 1. Property totals. Google's own aggregate — never a sum of the
        #    breakdowns below, which exclude anonymised rows.
        #    An empty dimensions list returns a single whole-property row.
        totals = fetch([], 1)
        if totals:
            self._upsert_daily(site_url, day, totals[0])
            rows_written += 1

        # 2. Queries.
        query_rows = fetch(["query"], config.max_rows_per_day)
        rows_written += self._upsert_keyed(
            table="gsc_query_daily",
            text_column="query",
            hash_column="query_hash",
            site_url=site_url,
            day=day,
            api_rows=query_rows,
        )

        # 3. Landing pages.
        page_rows = fetch(["page"], config.max_rows_per_day)
        rows_written += self._upsert_keyed(
            table="gsc_page_daily",
            text_column="page",
            hash_column="page_hash",
            site_url=site_url,
            day=day,
            api_rows=page_rows,
        )

        # 4. Device × country.
        dim_rows = fetch(["device", "country"], config.max_rows_per_day)
        rows_written += self._upsert_dimensions(site_url, day, dim_rows)

        # 5-7 are the v0.4.0 surfaces. Each is wrapped separately: Google may
        # refuse one of them for a given property (brandedClassification only
        # exists for top-level properties with enough volume; webMultimodal is
        # new) and that must cost that surface, not the whole day. The first
        # refusal per property per run is logged; the rest stay quiet.

        # 5. Search appearance (review snippets, product snippets, ...).
        appearance_rows = self._fetch_surface(
            site_url, "searchAppearance", lambda: fetch(["searchAppearance"], 250)
        )
        rows_written += self._upsert_surface(
            "gsc_appearance_daily", site_url, day, appearance_rows
        )

        # 6. Google's own branded / non-branded split.
        branded_rows = self._fetch_surface(
            site_url,
            "brandedClassification",
            lambda: fetch(["brandedClassification"], 10),
        )
        rows_written += self._upsert_surface(
            "gsc_branded_daily", site_url, day, branded_rows
        )

        # 7. Visual search (Google Lens / Circle to Search / image uploads).
        multimodal = self._fetch_surface(
            site_url, "webMultimodal", lambda: fetch([], 1, search_type="webMultimodal")
        )
        if multimodal:
            self._upsert_totals_row(
                "gsc_multimodal_daily", site_url, day, multimodal[0]
            )
            rows_written += 1

        # 8-9. Google's AI figures: the day's totals and its pages.
        rows_written += self._sync_genai_day(client, config, site_url, day)[0]

        return rows_written

    # ── Google's AI figures (v0.17.0) ───────────────────────────────────────

    def _sync_genai_day(
        self, client: GscClient, config: GscConfig, site_url: str, day: dt.date
    ) -> tuple[int, bool]:
        """One day of Google's AI figures. Returns (rows written, answered).

        `answered` is False when Google refused the day's totals, or answered
        as if `scope` had not been sent; nothing is stored then, and the
        catch-up pass leaves its cursor where it is. A day before
        GENAI_FIRST_DAY counts as answered with nothing to store.

        A day Google answers with no row had no AI impressions. It is stored
        as a zero, so "no AI traffic that day" can be told apart from "not
        fetched yet".
        """
        if day < GENAI_FIRST_DAY:
            return 0, True
        iso = day.isoformat()

        def fetch(dimensions: list[str], row_limit: int) -> list[dict[str, Any]]:
            return client.query_search_analytics(
                site_url,
                start_date=iso,
                end_date=iso,
                dimensions=dimensions,
                row_limit=row_limit,
                data_state=config.data_state,
                scope=SCOPE_GENERATIVE_AI,
            )

        try:
            totals = fetch([], 1)
        except GscError as exc:
            self._warn_surface(
                site_url, "generativeAi",
                f"Google refused the generativeAi data for {site_url}; "
                "skipping it for this run",
                {"error": str(exc), "status": exc.status},
            )
            return 0, False

        row = totals[0] if totals else {}
        if float(row.get("position") or 0) > 0:
            # Google documents that AI rows carry no position. One that does
            # is the ordinary total: the scope was ignored. Storing it would
            # report all search as AI.
            self._warn_surface(
                site_url, "generativeAi",
                f"Google answered the generativeAi request for {site_url} with "
                "ordinary totals; nothing stored",
                {"day": iso},
            )
            return 0, False

        self._upsert_genai_daily(site_url, day, row)
        written = 1

        page_rows = self._fetch_surface(
            site_url, "generativeAi pages",
            lambda: fetch(["page"], config.max_rows_per_day),
        )
        written += self._upsert_genai_pages(site_url, day, page_rows)
        return written, True

    def _warn_surface(
        self, site_url: str, surface: str, message: str, detail: dict[str, Any]
    ) -> None:
        """Log once per (property, surface) per run."""
        key = (site_url, surface)
        if key in self._surface_warned:
            return
        self._surface_warned.add(key)
        log_event("warning", message, detail=detail)

    def _upsert_genai_daily(
        self, site_url: str, day: dt.date, api_row: dict[str, Any]
    ) -> None:
        clicks, impressions, ctr, _position = self._metrics(api_row)
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO gsc_genai_daily (
                    site_url, date, clicks, impressions, ctr, source, synced_at
                )
                VALUES (%s, %s, %s, %s, %s, 'api', now())
                ON CONFLICT (site_url, date) DO UPDATE SET
                    clicks      = EXCLUDED.clicks,
                    impressions = EXCLUDED.impressions,
                    ctr         = EXCLUDED.ctr,
                    source      = 'api',
                    synced_at   = EXCLUDED.synced_at
                """,
                (site_url, day, clicks, impressions, ctr),
            )
            conn.commit()

    def _upsert_genai_pages(
        self, site_url: str, day: dt.date, api_rows: list[dict[str, Any]]
    ) -> int:
        if not api_rows:
            return 0
        written = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for batch in self._batches(api_rows, BATCH_SIZE):
                params = []
                for api_row in batch:
                    keys = api_row.get("keys") or []
                    if not keys:
                        continue
                    text = str(keys[0])[:MAX_TEXT_LENGTH]
                    clicks, impressions, ctr, _position = self._metrics(api_row)
                    params.append(
                        (site_url, day, text_hash(text), text, clicks, impressions, ctr)
                    )
                if params:
                    cur.executemany(
                        """
                        INSERT INTO gsc_genai_page_daily (
                            site_url, date, page_hash, page,
                            clicks, impressions, ctr, synced_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, now())
                        ON CONFLICT (site_url, date, page_hash) DO UPDATE SET
                            page        = EXCLUDED.page,
                            clicks      = EXCLUDED.clicks,
                            impressions = EXCLUDED.impressions,
                            ctr         = EXCLUDED.ctr,
                            synced_at   = EXCLUDED.synced_at
                        """,
                        params,
                    )
                    written += len(params)
            conn.commit()
        return written

    def _extend_genai(
        self,
        client: GscClient,
        config: GscConfig,
        sites: list[str],
        deadline: float,
    ) -> dict[str, Any]:
        """Fetch Google's AI figures for days synced before v0.17.0.

        The day loop fetches them for every day it touches, which on an
        install that is already up to date is the last few days only. This
        walks each property once from GENAI_FIRST_DAY (or the oldest day
        Google still serves, if later) to the day the walk began, a slice per
        property in turn. State lives under `genai` in the property's
        gsc_sync_state value:

            cursor  next day to fetch
            until   last day to fetch (the newest final day when it began)
            done    true once cursor passed until

        The cursor is saved after every day. A property Google refuses keeps
        its cursor and is tried again on the next run, at one request.
        """
        out: dict[str, Any] = {"days": 0, "rows": 0, "left": 0, "cancelled": False}
        latest = dt.date.today() - dt.timedelta(days=LATEST_DATA_LAG_DAYS)
        first = max(GENAI_FIRST_DAY, oldest_available_day())
        pending = list(sites)

        while pending and not out["cancelled"] and time.monotonic() < deadline:
            for site_url in list(pending):
                if time.monotonic() >= deadline:
                    break
                try:
                    piece = self._genai_slice(client, config, site_url, first, latest, deadline)
                except Exception as exc:  # noqa: BLE001 — per-property isolation
                    pending.remove(site_url)
                    log_event(
                        "warning",
                        f"Could not fetch earlier AI figures for {site_url}; "
                        "the next run retries from where it stopped",
                        detail={"error": f"{exc.__class__.__name__}: {exc}"},
                    )
                    continue
                out["days"] += piece["days"]
                out["rows"] += piece["rows"]
                if piece["cancelled"]:
                    out["cancelled"] = True
                    break
                if piece["stop"]:
                    pending.remove(site_url)

        for site_url in sites:
            state = get_site_state(site_url).get("genai") or {}
            if state.get("done"):
                continue
            cursor = max(_as_day(state.get("cursor")) or first, first)
            until = _as_day(state.get("until")) or latest
            out["left"] += max(0, (until - cursor).days + 1)

        if out["days"]:
            log_event(
                "info",
                f"Earlier AI figures: fetched {out['days']} days, {out['left']} still to fetch",
                detail={"days": out["days"], "left": out["left"], "rows": out["rows"]},
            )
        return out

    def _genai_slice(
        self,
        client: GscClient,
        config: GscConfig,
        site_url: str,
        first: dt.date,
        latest: dt.date,
        deadline: float,
    ) -> dict[str, Any]:
        """Up to GENAI_SLICE_DAYS days of AI figures for one property.

        `stop` tells the caller this property is finished for the run: done,
        refused, or nothing to do.
        """
        out = {"days": 0, "rows": 0, "cancelled": False, "stop": True}
        state = dict(get_site_state(site_url).get("genai") or {})
        if state.get("done"):
            return out
        until = _as_day(state.get("until")) or latest
        cursor = max(_as_day(state.get("cursor")) or first, first)
        state.setdefault("until", until.isoformat())

        if cursor <= until:
            heartbeat(
                progress={
                    "phase": "earlier AI figures",
                    "property": site_url,
                    "day": cursor.isoformat(),
                    "ai_days_left": (until - cursor).days + 1,
                }
            )
        while cursor <= until and out["days"] < GENAI_SLICE_DAYS:
            if check_cancelled():
                out["cancelled"] = True
                return out
            if time.monotonic() >= deadline:
                return out
            rows, answered = self._sync_genai_day(client, config, site_url, cursor)
            if not answered:
                return out          # cursor stays; one request next run
            out["rows"] += rows
            out["days"] += 1
            cursor += dt.timedelta(days=1)
            state["cursor"] = cursor.isoformat()
            self._save_genai(site_url, state)

        if cursor > until:
            state["done"] = True
            self._save_genai(site_url, state)
        else:
            out["stop"] = False     # slice full: come back after the others
        return out

    @staticmethod
    def _save_genai(site_url: str, genai: dict[str, Any]) -> None:
        # Re-read so the forward watermark and the history cursor are kept.
        state = get_site_state(site_url)
        state["genai"] = {**genai, "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        set_site_state(site_url, state)

    def _fetch_surface(
        self, site_url: str, surface: str, call: Any
    ) -> list[dict[str, Any]]:
        """Run one optional fetch; a Google refusal empties it instead of
        failing the day. Logged once per (property, surface) per run."""
        try:
            return call()
        except GscError as exc:
            key = (site_url, surface)
            if key not in self._surface_warned:
                self._surface_warned.add(key)
                log_event(
                    "warning",
                    f"Google refused the {surface} data for {site_url}; "
                    "skipping it for this run",
                    detail={"error": str(exc), "status": exc.status},
                )
            return []

    # ── Writers ─────────────────────────────────────────────────────────────

    @staticmethod
    def _metrics(api_row: dict[str, Any]) -> tuple[int, int, float, float]:
        return (
            int(api_row.get("clicks") or 0),
            int(api_row.get("impressions") or 0),
            round(float(api_row.get("ctr") or 0.0), 6),
            round(float(api_row.get("position") or 0.0), 3),
        )

    def _upsert_daily(
        self, site_url: str, day: dt.date, api_row: dict[str, Any]
    ) -> None:
        self._upsert_totals_row("gsc_daily", site_url, day, api_row)

    # Tables _upsert_totals_row may write — an allowlist, same rule as
    # _upsert_keyed: identifiers never come from caller strings.
    _TOTALS_TABLES = frozenset({"gsc_daily", "gsc_multimodal_daily"})

    def _upsert_totals_row(
        self, table: str, site_url: str, day: dt.date, api_row: dict[str, Any]
    ) -> None:
        """One whole-property row for one day (gsc_daily / gsc_multimodal_daily)."""
        if table not in self._TOTALS_TABLES:
            raise ValueError(f"not a totals table: {table}")
        clicks, impressions, ctr, position = self._metrics(api_row)
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""
                INSERT INTO {table} (
                    site_url, date, clicks, impressions, ctr, position, synced_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (site_url, date) DO UPDATE SET
                    clicks      = EXCLUDED.clicks,
                    impressions = EXCLUDED.impressions,
                    ctr         = EXCLUDED.ctr,
                    position    = EXCLUDED.position,
                    synced_at   = EXCLUDED.synced_at
                """,
                (site_url, day, clicks, impressions, ctr, position),
            )
            conn.commit()

    def _upsert_surface(
        self, table: str, site_url: str, day: dt.date, api_rows: list[dict[str, Any]]
    ) -> int:
        """Upsert single-key surface rows (search appearance, branded split).

        The key values are short controlled vocabularies from Google
        (REVIEW_SNIPPET, BRANDED, ...), so they key the primary key directly —
        the 32-char truncation is a guard, not an expectation.
        """
        key_column = SURFACE_TABLES[table]  # KeyError = programming error
        if not api_rows:
            return 0
        written = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            params = []
            for api_row in api_rows:
                keys = api_row.get("keys") or []
                if not keys:
                    continue
                clicks, impressions, ctr, position = self._metrics(api_row)
                params.append(
                    (site_url, day, str(keys[0])[:32], clicks, impressions, ctr, position)
                )
            if params:
                cur.executemany(
                    f"""
                    INSERT INTO {table} (
                        site_url, date, {key_column},
                        clicks, impressions, ctr, position, synced_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, now())
                    ON CONFLICT (site_url, date, {key_column}) DO UPDATE SET
                        clicks      = EXCLUDED.clicks,
                        impressions = EXCLUDED.impressions,
                        ctr         = EXCLUDED.ctr,
                        position    = EXCLUDED.position,
                        synced_at   = EXCLUDED.synced_at
                    """,
                    params,
                )
                written = len(params)
            conn.commit()
        return written

    def _sync_hourly(self, client: GscClient, site_url: str) -> int:
        """Pull the hourly window into gsc_hourly. One request per property.

        Always uses dataState=HOURLY_ALL — hourly rows only exist there — and
        asks through today, so the newest (still-provisional) hours arrive and
        are overwritten by later runs. Verified live 2026-12-01: keys come back
        as ISO timestamps with a Pacific offset ("2026-11-29T00:00:00-08:00").

        Hourly data is additive icing: any failure is logged and skipped so it
        can never cost the daily sync.
        """
        today = dt.date.today()
        start = today - dt.timedelta(days=HOURLY_WINDOW_DAYS - 1)
        try:
            api_rows = client.query_search_analytics(
                site_url,
                start_date=start.isoformat(),
                end_date=today.isoformat(),
                dimensions=["HOUR"],
                row_limit=HOURLY_WINDOW_DAYS * 24 + 24,
                data_state="HOURLY_ALL",
            )
        except GscError as exc:
            log_event(
                "warning",
                f"Hourly data unavailable for {site_url}; skipping",
                detail={"error": str(exc), "status": exc.status},
            )
            return 0

        params = []
        for api_row in api_rows:
            keys = api_row.get("keys") or []
            if not keys:
                continue
            try:
                hour_ts = dt.datetime.fromisoformat(str(keys[0]))
            except ValueError:
                continue
            clicks, impressions, ctr, position = self._metrics(api_row)
            params.append((site_url, hour_ts, clicks, impressions, ctr, position))
        if not params:
            return 0

        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.executemany(
                """
                INSERT INTO gsc_hourly (
                    site_url, hour_ts, clicks, impressions, ctr, position, synced_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (site_url, hour_ts) DO UPDATE SET
                    clicks      = EXCLUDED.clicks,
                    impressions = EXCLUDED.impressions,
                    ctr         = EXCLUDED.ctr,
                    position    = EXCLUDED.position,
                    synced_at   = EXCLUDED.synced_at
                """,
                params,
            )
            conn.commit()
        return len(params)

    def _upsert_keyed(
        self,
        *,
        table: str,
        text_column: str,
        hash_column: str,
        site_url: str,
        day: dt.date,
        api_rows: list[dict[str, Any]],
    ) -> int:
        """Upsert query or page rows.

        `table`, `text_column` and `hash_column` are interpolated into the SQL
        because identifiers can't be bound as parameters — they're module
        constants chosen by this file, never operator or API input. Every
        *value* is bound.
        """
        if not api_rows:
            return 0

        statement = f"""
            INSERT INTO {table} (
                site_url, date, {hash_column}, {text_column},
                clicks, impressions, ctr, position, synced_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (site_url, date, {hash_column}) DO UPDATE SET
                {text_column} = EXCLUDED.{text_column},
                clicks        = EXCLUDED.clicks,
                impressions   = EXCLUDED.impressions,
                ctr           = EXCLUDED.ctr,
                position      = EXCLUDED.position,
                synced_at     = EXCLUDED.synced_at
        """

        written = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for batch in self._batches(api_rows, BATCH_SIZE):
                params = []
                for api_row in batch:
                    keys = api_row.get("keys") or []
                    if not keys:
                        continue
                    text = str(keys[0])[:MAX_TEXT_LENGTH]
                    clicks, impressions, ctr, position = self._metrics(api_row)
                    params.append(
                        (
                            site_url,
                            day,
                            text_hash(text),
                            text,
                            clicks,
                            impressions,
                            ctr,
                            position,
                        )
                    )
                if params:
                    cur.executemany(statement, params)
                    written += len(params)
            conn.commit()
        return written

    def _upsert_dimensions(
        self, site_url: str, day: dt.date, api_rows: list[dict[str, Any]]
    ) -> int:
        if not api_rows:
            return 0

        written = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for batch in self._batches(api_rows, BATCH_SIZE):
                params = []
                for api_row in batch:
                    keys = api_row.get("keys") or []
                    if len(keys) < 2:
                        continue
                    clicks, impressions, ctr, position = self._metrics(api_row)
                    params.append(
                        (
                            site_url,
                            day,
                            str(keys[0])[:32],
                            str(keys[1])[:8],
                            clicks,
                            impressions,
                            ctr,
                            position,
                        )
                    )
                if params:
                    cur.executemany(
                        """
                        INSERT INTO gsc_dim_daily (
                            site_url, date, device, country,
                            clicks, impressions, ctr, position, synced_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
                        ON CONFLICT (site_url, date, device, country) DO UPDATE SET
                            clicks      = EXCLUDED.clicks,
                            impressions = EXCLUDED.impressions,
                            ctr         = EXCLUDED.ctr,
                            position    = EXCLUDED.position,
                            synced_at   = EXCLUDED.synced_at
                        """,
                        params,
                    )
                    written += len(params)
            conn.commit()
        return written

    @staticmethod
    def _batches(rows: list[Any], size: int) -> Iterable[list[Any]]:
        for i in range(0, len(rows), size):
            yield rows[i : i + size]


if __name__ == "__main__":
    GoogleSearchConsoleSync().main()
