# PLAN.md

The SOP for this plugin. Every change goes through these gates **before** code is written:

1. **Ticket** — what's broken / what's missing, with specific evidence
2. **Plan** — 3-5 lines of how
3. **Test plan** — what success looks like (operator-visible checks — see `docs/11-verification-spec.md` in the parent guide for the template)
4. **CHANGELOG stub** — draft the user-facing entry

If any gate is missing, you don't have permission to write code. Same applies to Claude Code — it refuses without these gates filled in.

Reference: `docs/08-sop-and-discipline.md` in the parent `nousviz-plugin-authoring` guide.

---

## Intake answers (the eight questions, answered 2026-08-30)

1. **Where is the data coming from?** External API — Google Search Console (Search Analytics API, `searchconsole.googleapis.com/webmasters/v3`).
2. **What credentials?** A Google Cloud **service-account JSON key**. One file, dropped or pasted into a single field. The service account's `client_email` must be added as a user on each Search Console property. No OAuth dance, no refresh tokens, no per-user consent.
3. **What does ONE row look like?** GSC returns `{keys: [...], clicks, impressions, ctr, position}` per dimension combination per day. Verified live against the supplied key on 2026-08-30 — see "Evidence" below.
4. **What does the operator want to SEE?** A consolidated **Overview** (KPI tiles, clicks / impressions / position trends, top queries, top pages, per-property comparison, striking-distance opportunities), plus an interactive **Explorer** (search / sort / filter / paginate queries and pages over a chosen date range and property), plus **Properties** (which GSC properties sync).
5. **What does the operator want to DO?** Test connection; discover properties; toggle which properties sync; run a sync on demand; explore query/page data interactively.
6. **How fresh?** Daily. GSC data lags ~2 days, so a nightly cron with a re-fetch lookback window.
7. **Who can see it?** Anyone logged into NousViz. Every data route carries `Depends(_require_analyst)` as defence in depth.
8. **What does success look like?** Listed as the v0.1.0 test plan below.

### Evidence — live API probe, 2026-08-30

Ran the service-account JWT → OAuth2 flow and real Search Analytics queries against the supplied key (read-only, nothing written):

- Token exchange at `https://oauth2.googleapis.com/token` with a `cryptography`-signed RS256 assertion: **200**, `expires_in: 3599`.
- `GET /webmasters/v3/sites`: **200**, 7 properties (1 × `siteFullUser`, 6 × `siteRestrictedUser`). Both `sc-domain:` and `https://` URL-prefix forms present. Restricted-permission properties return Search Analytics data fine.
- `POST /webmasters/v3/sites/{site}/searchAnalytics/query`: **200** for every property × dimension set tried.
- **Row volumes over a 7-day window** (this is what drove the storage decision):

  | Property | `date` | `date,query` | `date,page` | `date,device,country` |
  |---|---|---|---|---|
  | a domain property | 7 | about 14,000 | about 7,000 | about 2,000 |
  | a URL-prefix property | 7 | about 22,000 | about 5,500 | about 2,000 |
  | a second domain property | 7 | about 9,000 | about 6,500 | about 2,000 |

  ≈ 2–3k query rows/property/day. Across 7 properties that's ~25k rows/day total — fine for Postgres at separate-rollup grain, and the reason the old plugin's `date × query × page × device × country` ClickHouse grain was **not** carried over: that cross-product is 100k–1M+ rows/day/property.

### Evidence — end-to-end run, 2026-08-30

Before any of this shipped, the real sync ran against real Google data into a
throwaway Postgres database (created, used, dropped). Two properties, a 2-day
window, `max_rows_per_day` deliberately lowered to 1,000 to prove the cap binds.

- **8,801 rows** written across the four tables; both properties `success`.
- **Run twice, identical counts** (4,000 / 3,629 / 1,168 / 4 rows) — the
  upserts are idempotent, a retry doesn't double-count.
- **Watermarks** advanced to the correct last-available date for both.
- **Hash integrity**: zero rows where `query_hash <> md5(query)` or
  `page_hash <> md5(page)`. Longest stored page URL 423 chars, longest query
  161 — inside the 2,000-char truncation.
- **Row cap binds as designed**: exactly 1,000 query rows per day at
  `max_rows_per_day = 1000`.
- Every route exercised against that data: `health-check`, `explore` (both
  dimensions × three sort keys × both directions), search filter, pagination
  past the end, a property with no data, `properties`, and the toggle
  round-trip including the 404 path.
- **Injection attempts neutralised**: `dimension="'; DROP TABLE gsc_daily; --"`
  returns HTTP 400; a hostile `sort` falls back to the allowlist default; a
  hostile `search` is bound as a parameter and simply matches nothing.

Two defects were found this way and fixed before the first commit:

1. **Empty-dimension totals row has no `keys` field.** The client's row filter
   required `keys` on every row, which would have silently dropped every
   `gsc_daily` total — the table behind every headline KPI. Only the live call
   revealed it; the API docs don't mention the asymmetry.
2. **Window off-by-one.** `date >= CURRENT_DATE - 28` spans 29 dates, so
   "28d vs prior 28d" compared a 29-day window against a 28-day one. All
   windows now use strictly-greater bounds; verified as 28 dates each.

A third finding changed the documentation rather than the code: the breakdown
tables don't reconcile with `gsc_daily` in *either* direction (queries summed to
27 clicks against a property total of 102; pages summed to 103 against the same
102). The docs had claimed breakdowns simply "undercount".

---

## Implementation phases

### v0.1.0 — Search Console → Postgres, with property discovery

**Ticket.** The existing Google Search Console plugin (`gsc-plugin-reference/`) is a 1Engine-era plugin: it writes to ClickHouse, reads its credential from a `GSC_KEY_FILE` path in `.env`, declares dashboards in a YAML dialect the current renderer doesn't speak, and requires the operator to hand-type `sc-domain:` property URLs. None of that works on NousViz core v0.9.x: credentials moved to the encrypted broker (B134/B136 scrubbed env-as-transport), plugin storage is Postgres via the `nousviz_plugin` role, and dashboards render through `DashboardRenderer`. Rebuild it as an SDK plugin, and make credential entry a single drag-and-drop of the service-account JSON.

**Plan.**
1. **Client** (`src/google_search_console_client.py`) — service-account JWT → OAuth2 token exchange signed with `cryptography` (RS256), Search Analytics + sites calls over `httpx`. No `google-api-python-client`: plugins can't ship runtime deps, and the host env has `httpx` + `cryptography` but not the Google libraries (verified against `apps/api/requirements.txt` on core 0.9.5.1).
2. **Storage** — four rollup tables at separate grains instead of one cross-product table: `gsc_daily` (property × date), `gsc_query_daily`, `gsc_page_daily`, `gsc_dim_daily` (device × country), plus `gsc_sites` (discovered properties + enable toggle) and `gsc_sync_state` (per-property watermarks). Long text keys (`query`, `page`) get an MD5 `*_hash` column so the uniqueness index can't blow the btree size limit.
3. **Sync** (`src/google_search_console_sync.py`) — one API request per property per day per grain with `rowLimit` capping rows (GSC returns clicks-desc, so the cap keeps the most valuable rows). Per-property watermark; re-fetches the last `lookback_days` to absorb GSC's ~2-day lag and late-arriving data. `heartbeat()` / `check_cancelled()` between days.
4. **Property discovery** — `sites.list` on Test connection, on `on_credentials_saved`, and at the head of every sync; upserts into `gsc_sites` preserving the operator's `enabled` flags. New properties arrive enabled.
5. **Surfaces** — Overview dashboard (declarative panels only, so it works before the operator trusts the frontend bundles), Explorer + Properties tabs backed by two custom React widgets over auth-gated routes.

**Test plan.**

#### Install + first launch
- [ ] Install completes without an error toast
- [ ] Sidebar shows "Google Search Console" with three entries (Overview, Explorer, Properties)
- [ ] `/plugin/google-search-console/overview` loads with no "Plugin failed to load" banner
- [ ] `GET /api/plugins/google-search-console` reports `manifest_drift: []` and `routes_registered: true`
- [ ] No browser console errors

#### Settings tab
- [ ] Setup checklist shows 4 items, all unticked
- [ ] Connection form shows: Service account JSON (masked), Backfill days, Lookback days, Max rows per day, Data state
- [ ] The JSON key field renders as ●●●●●●●● — never as readable text
- [ ] Numeric config fields render as plain readable values

#### Configure → test → sync
- [ ] Paste/drop `gsc-connector-*.json` into the key field → Save → "Add your service account key" ticks green
- [ ] Click **Test connection** → toast names the number of properties found (expect 7 for the supplied key) → "Verify connection" ticks green
- [ ] Properties tab lists all 7 properties with permission level, each enabled
- [ ] Toggle one property off → it persists across a page reload
- [ ] Click **Run sync** → job queues, Overview's "Sync running" surfaces progress, run completes `success`
- [ ] `/system/jobs` shows `sync:google-search-console` with a non-zero `rows_synced`
- [ ] Disabled property has **zero** rows in `gsc_daily`
- [ ] "Confirm automatic sync is scheduled" ticks green within 30s of install
- [ ] Setup checklist disappears once all four are green

#### Overview dashboard
- [ ] Every KPI tile shows a number, never `NaN` and never blank-on-error
- [ ] Clicks and impressions trend lines render with one point per day
- [ ] Average-position trend renders (lower = better; label says so)
- [ ] Top queries and top pages tables each show ≥ 1 row
- [ ] Per-property table totals reconcile with Search Console's own UI for one spot-checked property (±1% — GSC's own aggregation rounds)
- [ ] Striking-distance table only lists rows with position between 4 and 20

#### Explorer tab
- [ ] Property dropdown lists only enabled properties
- [ ] Switching Queries ↔ Pages changes the data
- [ ] Date-range presets (7 / 28 / 90 days) change the numbers
- [ ] Search box filters rows server-side
- [ ] Clicking a column header sorts; clicking again reverses
- [ ] Pagination advances and the total count stays stable
- [ ] Empty state (property with no data) says so rather than rendering an empty grid

#### What the operator should NOT see
- [ ] The service-account private key anywhere in the UI, in `/opt/nousviz/.env`, or in any log line
- [ ] A raw stack trace in any toast
- [ ] A stuck-at-0% progress bar when no sync is running

#### Pre-tag verification
- [ ] `scripts/smoke-test.sh` passes
- [ ] `scripts/preflight.sh` passes
- [ ] `scripts/validate-manifest.py` accepts `plugin.yaml`
- [ ] `cd widget && npm run typecheck` passes, then `./build.sh`
- [ ] Bundle hygiene: `grep -c ReactCurrentDispatcher widget/dist/*.js` → 0; `grep -c "/api/widget-runtime/" widget/dist/*.js` → ≥ 2 each; `grep -Eoc 'from\s*"react"' widget/dist/*.js` → 0
- [ ] `widget/dist/*.js` staged in git alongside sources
- [ ] `git ls-remote --tags origin` shows `v0.1.0`
- [ ] `plugin.yaml` `version:` matches the tag exactly

**CHANGELOG stub.** See `CHANGELOG.md` → `[0.1.0]`.

---

## In flight — v0.1.0 install findings (2026-08-30)

First install on a live instance. Two problems, **neither in this plugin's code**;
the plugin's own Python worked first time (router registered, credentials saved,
`on_credentials_saved` authenticated to Google and discovered all 7 properties).

### Blocked on B287 — install returns 500

`POST /api/plugins/google-search-console/install` → 500
`ResponseValidationError: frontend.trusted / frontend.needs_consent Field required`.
Core enriches the `frontend` object with trust state in its three read paths but
not in `install_plugin`, which echoes the raw manifest block. Filed as
`tickets/B287-install-response-omits-frontend-trust-fields.md`.

Install still *completes* — only the response fails to serialise — so this is
cosmetic except that the consent payload never reaches the browser, which may
mean the frontend-trust banner never appears and the two widgets never load.
Workaround documented in the ticket; deliberately **not** applied, because it
requires the plugin to assert core-owned trust state.

### Not a bug — the HTTP 404 on "Run sync"

Core runs gunicorn with `--workers 2` (`ecosystem.config.js:21`). Installing
registers the plugin's router into the single worker that served the install
request; the other worker doesn't know the plugin exists until it restarts. So
roughly half of all calls to `/api/plugins/google-search-console/*` 404 until
the API is restarted. Same family as G-9. Fix is operator-side:
`pm2 restart` the API after installing a plugin that ships routes.

Worth adding to the plugin's README install steps rather than treating as a
one-off.

---

## Verified API + platform surface (probed 2026-08-30, don't re-derive)

### Search Console API — the complete surface

From Google's own discovery document (`searchconsole.googleapis.com/$discovery/rest?version=v1`).
**Eleven methods, total:** `searchanalytics.query`, `sites.{add,list,get,delete}`,
`sitemaps.{submit,delete,get,list}`, `urlInspection.index.inspect`,
`urlTestingTools.mobileFriendlyTest.run`.

There is **no** endpoint for manual actions, security issues, messages, or
removals. That whole surface is UI + email only. Don't go looking again.

| Knob | Values |
|---|---|
| `dimensions` | DATE, QUERY, PAGE, COUNTRY, DEVICE, SEARCH_APPEARANCE, HOUR |
| `type` | WEB, IMAGE, VIDEO, NEWS, DISCOVER, GOOGLE_NEWS |
| `dataState` | FINAL, ALL, HOURLY_ALL |
| `aggregationType` | AUTO, BY_PROPERTY, BY_PAGE, BY_NEWS_SHOWCASE_PANEL |
| filter operators | EQUALS, NOT_EQUALS, CONTAINS, NOT_CONTAINS, INCLUDING_REGEX, EXCLUDING_REGEX |

Tested behaviours worth knowing:

- `SEARCH_APPEARANCE` **cannot be grouped with any other dimension** —
  `400 Cannot group by search appearance dimension together with another
  dimension`. It needs its own fetch and its own table.
- `HOUR` **requires** `dataState=HOURLY_ALL`; with FINAL it 400s. Returns
  timestamps in Google's reporting timezone (observed `-07:00`).
- Portfolio survey, 28 days: WEB dominates; IMAGE is a real 4% of clicks on
  the three largest properties; VIDEO/NEWS/DISCOVER/GOOGLE_NEWS are zero
  across all seven properties. One property earns about 9% of its clicks from
  `TRANSLATED_RESULT`, another has `REVIEW_SNIPPET` / `PRODUCT_SNIPPETS`.

### Social "platform properties" — UI only, not in the API (checked 2026-09-10)

> **Superseded 2026-12-09.** Google added platform properties to the API:
> `sites.list` returns them with a `sc-creator-profile:` address and a
> `platformProperty` object. See "v0.17.0". What follows is the state before.

Search Console now supports **platform properties**: verify an Instagram, TikTok,
X or YouTube account and get Insights + Performance reports for how that
content performs in Google Search and Discover. Google's doc for it
(developers.google.com/search/docs/monitor-debug/analyze-social-video-content)
mentions only UI **Export** — nothing about the API.

The API agrees: discovery revision `20260909` has the same 11 methods and the
same enums as on 2026-08-30, and zero occurrences of social / youtube /
instagram / channel / profile.

**Still open, testable, not tested:** whether a platform property appears in
`sites.list` under some new siteUrl format and accepts `searchanalytics.query`.
The discovery doc wouldn't necessarily reveal that. Testing needs a verified
platform property that the plugin's identity can see — and Google's doc is
silent on whether platform properties support adding users at all, which would
make delegation or OAuth (acting as the owner) the only way in. If it does
work, note that `site_type_for()` currently labels anything that isn't
`sc-domain:` as `url_prefix`, which would mislabel it.

### Restricted permission is sufficient for everything — use it (checked 2026-09-10)

Tested on one property with Restricted permission against one with Full: Search
Analytics, `sitemaps.list` and `urlInspection.index.inspect` all return 200
with equivalent results. Nothing current or planned needs Full. Least
privilege matters more than it looks: the plugin requests the read-only scope,
but **the scope is chosen by whoever holds the key**, so a leaked key could ask
for the writable scope, and Full permission would let it act. Recommend
Restricted everywhere, including downgrading the property that has Full.

### There is no branded/non-branded dimension — but regex filters make it derivable

> **Superseded 2026-11-16.** Google added a `brandedClassification`
> dimension; the plugin has stored it in `gsc_branded_daily` since v0.4.0.
> The plugin's own pattern-based split, described below, is still what the
> reports use, because it works per search and Google's does not.

Measured on a live property over 28 days with
`INCLUDING_REGEX` / `EXCLUDING_REGEX` on QUERY (shares of the property's
total; the figures themselves are not kept here):

| segment | clicks | impressions |
|---|---|---|
| branded | 6% | under 1% |
| non-branded | 21% | 69% |
| **sum of both** | **27%** | 69% |
| **property total** | **100%** | 100% |

**73% of clicks are unattributable** — they come from queries Google anonymises,
and a query filter can't see them. Any branded share computed against the
property total is wrong. The denominator must be attributable clicks, and the
unattributed remainder must be displayed, not hidden.

### Google Transparency Report — no API, and not scrapable in practice

No entry for transparency/copyright in Google's API discovery directory. The
public page (`transparencyreport.google.com/copyright/domains/<domain>`) is a
7.7KB JavaScript shell — the domain name doesn't even appear in the served
HTML; data loads client-side from an undocumented internal endpoint. Scraping
would mean a headless browser against an unstable private API, in ToS-grey
territory, for data that changes rarely.

**Decision: generate the links, don't scrape them.** The plugin already knows
every property; rendering a per-property deep link into the operator's own
review workflow costs nothing, breaks never, and is entirely above board.
(Lumen Database was considered and rejected: API keys are researcher-only.)

### NousViz core already has an alert engine — build for it, not around it

`apps/worker/src/run_alerts.py` + the `alert_rules` table. A rule is:

| field | meaning |
|---|---|
| `dataset` | **table name** (validated as a bare identifier) |
| `metric` | **column name** |
| `aggregation` | sum \| avg \| count \| min \| max |
| `condition_type` | threshold_drop \| threshold_rise \| absolute_above \| absolute_below \| zero_check |
| `check_period` | today \| yesterday \| today_or_yesterday \| this_week \| rolling_7d |
| `compare_to` | `<N>d_avg` baseline |
| `group_by` | one column → per-group alerts, max 100 groups |
| `scope_filters` | equality-only column filters |
| `min_baseline` | ignore groups below this, kills noise from tiny segments |

Delivery is already built: **Telegram and Slack**. Cooldowns and trigger counts
too. The plugin should write **zero** alert-evaluation code.

Two constraints this imposes on our schema:

1. **The dataset table must have a `date` column.** All `gsc_*` tables do.
2. **`check_period` is anchored to `current_date`, but GSC data lags ~2 days.**
   A rule with `check_period: yesterday` against a report-dated table sees zero
   rows every single day and fires a permanent false "drop to zero". And multi-day
   periods are worse: the builder compares a period *sum* against a per-day
   *average*, which only reconciles when the period is a single day.

   **This is the single most important design consequence in this document.**

`alert_rules` is not in the `nousviz_plugin` grant matrix, so the plugin cannot
seed rules. We ship them as documented recipes the operator pastes in.

---

## v0.2.0 — Google Workspace domain-wide delegation

**Ticket.** The service account is a separate Google identity: it sees only the
properties where someone hand-added the service account's address
as a user — 7 today. An operator running an agency with dozens of properties has
to repeat that grant for every one, and any property added later is silently
missing until someone remembers. The owner asked for domain-wide delegation instead,
which lets the service account impersonate a Workspace user and inherit that
user's entire property list.

Verified 2026-08-30 that this genuinely isn't wired up yet: adding a `sub` claim
for a Workspace user's address to the assertion returns
`unauthorized_client — Client is unauthorized to retrieve access tokens using
this method`, i.e. the Workspace side hasn't authorised the client ID + scope.
Once it is, the plugin still needs to *send* the claim, which it currently never
does.

**Plan.**
1. Add an optional non-secret `impersonate_email` connection field. Non-secret on
   purpose: it's an address the operator must be able to read back to confirm
   they typed it right (G-29), and it grants nothing on its own — the key does.
2. `GscClient` takes an optional `subject`; when set, add `sub` to the JWT claims.
   That single claim is the entirety of the delegation mechanism.
3. Turn `unauthorized_client` into an actionable message naming the exact client
   ID and scope to authorise, since that's the error an operator will hit when
   the admin-console step is missing or mistyped.
4. Leave the default path untouched — no `impersonate_email`, no `sub`, identical
   behaviour to v0.1.0.

**Test plan.**
- [ ] With no `impersonate_email`, behaviour is byte-identical to v0.1.0 (7 properties)
- [ ] With `impersonate_email` set but delegation NOT authorised, the operator sees
      the actionable message, not a raw `unauthorized_client`
- [ ] With delegation authorised, `sites.list` returns the impersonated user's full
      property list, and newly-visible properties arrive enabled
- [ ] A malformed address fails at token exchange with a readable message
- [ ] Disabling a property still survives re-discovery under delegation
- [ ] `scripts/smoke-test.sh` and `preflight.sh` pass; version matches the tag

**CHANGELOG stub.** See CHANGELOG.md `[0.2.0]`.

---

## v0.2.1 — make the sync triggerable without server access

**Ticket.** The owner's install 404s on the plugin's action buttons and they have **no
server access** — they can't `pm2 restart`, and nobody is doing it for them. Two
candidate causes were identified but never discriminated (he couldn't run the
diagnostic): core registering plugin routers into only the gunicorn worker that
served the install (`--workers 2`, ecosystem.config.js:21), or G-31 — core's own
`POST /api/plugins/{id}/sync` hardcoding `plugin_dir/"src"/"sync.py"` and
404ing for slug-prefixed scripts on cores before v0.9.5.8.

One change fixes it under **either** cause. Core's `/sync` endpoint is declared
statically in core's own router, so unlike plugin-shipped routes it is present
in *every* worker. Give it the filename it looks for and the page-header
**Run sync** button becomes reliable regardless of which worker serves the
request and regardless of core version.

**Plan.**
1. Add `src/sync.py` — a launcher whose only job is to run
   `GoogleSearchConsoleSync().main()`.
2. Do the work strictly under `if __name__ == "__main__":`, so the module is
   inert if anything ever imports it (see the G-1 note below).
3. Leave `sync.script:` in the manifest pointing at the real slug-prefixed
   module. The scheduler and jobs-worker resolve from the manifest
   (run_jobs.py:458, `cfg["script"]`) and never touch this file.

**Why this bends G-1, and why it's acceptable here.** G-1 says every file under
`src/` must be slug-prefixed, because sibling plugins' `src/` directories share
`sys.path` and Python caches modules by bare name — so another plugin's
`import sync` could resolve to ours. The exposure is real but narrow: this file
is only ever *executed* as a subprocess (`python src/sync.py`), never imported
by us, and it defines nothing but a `__main__` block, so a stray import gets an
empty module rather than wrong behaviour.

Weighed against an operator who otherwise cannot trigger a sync at all, the
trade is worth it. **Remove this file** once the host is on core v0.9.5.8+
(B201) and route registration is confirmed working — tracked here so it doesn't
calcify.

**Test plan.**
- [ ] `python src/sync.py --days 1` runs the real sync (same behaviour as
      invoking the slug-prefixed module directly)
- [ ] `import sync` defines no side effects — module body is inert
- [ ] The scheduler still resolves the manifest script, not this launcher
- [ ] Page-header **Run sync** enqueues a job on the operator's install
- [ ] Nightly cron unaffected
- [ ] preflight + smoke-test pass

**CHANGELOG stub.** See CHANGELOG.md `[0.2.1]`.

---

## v0.3.0 — traffic by website, branded vs non-branded, sync that survives a bad property

**Ticket.** Two gaps the owner hit directly, plus the defect that may explain empty properties.

1. **No per-website view.** Only 2 of the Overview's 19 panels split by property
   (`clicks_by_property`, `property_comparison`), both near the bottom. Every KPI
   tile and trend line sums all sites, and declarative dashboards have no filter
   controls (their SQL is fixed), so the page can't be narrowed to one site.
2. **No branded vs non-branded.** Asked for repeatedly. Measured 2026-09-10 on
   a live property over 14 days: classifying the query rows this plugin already
   stores with the property's brand pattern gives **exactly** Google's own
   `INCLUDING_REGEX` / `EXCLUDING_REGEX` totals for branded and non-branded
   clicks and impressions, both ways, with the 5,000-row cap never hit. So it
   needs no new API calls, covers all stored history, and a changed pattern
   applies retroactively. The same run shows why the denominator matters: the
   classified clicks are about a third of the property's total.
3. **One bad property kills the whole sync.** The per-property `try` catches
   only `GscError`. Anything else (a database error, an unexpected response
   shape) escapes the loop and every property after it goes unsynced — a
   candidate for the six properties the owner saw stuck on "Last sync: never".
   And the watermark only advances when a property finishes, so a run killed
   partway through a backfill throws that property's progress away.

**Plan.**
1. Migration `002_brand.sql`: `gsc_sites.brand_pattern` (the regex),
   `gsc_sites.brand_applied_pattern` (what the stored flags currently reflect),
   `gsc_query_daily.is_branded`. Columns only — no new tables.
2. Classify **in Postgres only** (`query ~* pattern`) so there's one regex engine
   for every path. Validate patterns in Postgres before saving. Reclassify a site
   whenever its pattern changes, touching only rows whose flag actually flips.
3. Default pattern derived from the domain (`example.com` → `example`,
   hyphens matching an optional space). Deliberately **not** split into words:
   splitting `bootrepair` would mark the generic phrase "boot repair" as
   branded. Brand terms are edited per property on the Properties tab.
4. Overview: branded-share tile, a **By website** table (clicks, change vs prior
   period, impressions, CTR, position, branded / non-branded / unattributed),
   daily branded and non-branded trends, and a new `GscSiteView` widget with a
   website picker showing that site's KPIs, split and daily trend.
5. Explorer: All / Branded / Non-branded filter on queries.
6. Sync: catch *any* exception per property and carry on; advance the watermark
   after every day; reclassify the synced window after each property.

**Test plan.**
- [ ] Through the plugin's own code, branded + non-branded clicks match Google's
      regex filter for the same site and window, exactly
- [ ] branded + non-branded + unattributed = the property total
- [ ] Editing a pattern reclassifies history immediately; an invalid regex is
      rejected with a readable message and nothing is saved
- [ ] Clearing the pattern marks nothing branded; a new property gets a default
- [ ] A Google-style pattern pasted from the GSC UI (`(?i)`, `\s`) is accepted
- [ ] By website table lists every enabled property; site picker narrows the
      widget to one site; "All websites" matches the Overview totals
- [ ] A property that raises a non-Google exception is marked `error` and the
      remaining properties still sync
- [ ] A run killed mid-backfill resumes from the last completed day
- [ ] Every Overview panel query runs against real synced data; no NaN tiles
- [ ] Widgets typecheck, build, pass bundle hygiene; preflight and smoke pass

**CHANGELOG stub.** See CHANGELOG.md `[0.3.0]`.

---

## v0.4.0 — resumable backfill, full surface coverage, alertable facts

**Ticket.** (Renumbered twice: delegation took v0.2.0, and the per-website + branded release took v0.3.0. Branded classification and per-day checkpointing moved into v0.3.0; what remains here is breadth-first ordering, extra search types, search appearance and `gsc_alert_facts`.)
Three things block usefulness. (1) A 480-day backfill across seven
properties needs ~76-87 min against a 90-minute timeout and checkpoints only at
property boundaries, so a timeout discards the in-flight property's work — the owner
hit exactly this. (2) We pull only `type=WEB` and no `SEARCH_APPEARANCE`, so ~4%
of clicks (image) and 9% of one property's clicks (translated results) are
invisible. (3) Nothing in the schema is shaped for core's alert engine, so the
alerting the owner wants can't be expressed at all.

**Plan.**
1. **Per-day checkpointing + breadth-first backfill.** Two changes, one cause.

   Advance the watermark after every day, not every property, so a SIGKILL at
   the timeout costs one day rather than one property's entire run.

   And switch the backfill from depth-first to **breadth-first**: walk backwards
   from today across *all* enabled properties together, instead of completing
   one property before starting the next.

   Sizing that forced this (the owner reports 20+ properties once delegation is on,
   at the measured 0.34 s/request):

   | scenario | requests | wall clock |
   |---|---|---|
   | 20 properties, 480-day backfill, v0.2 surfaces | 38,400 | 3.6 h |
   | 20 properties, 480-day backfill, v0.3 surfaces | 86,400 | 8.2 h |
   | 20 properties, steady-state nightly | 720 | 7 min |

   A full backfill is a multi-hour job no single run can finish, while the
   ongoing nightly is trivial. Under the current depth-first order, one 90-minute
   run would fully backfill about five properties and leave fifteen with nothing
   at all — every dashboard empty for most of the portfolio, for days.

   Breadth-first inverts that: after the first run every property has recent
   data and the dashboards are useful; depth fills in over subsequent nights.
   The backfill becomes a background process that converges, rather than a
   monolith that must complete.

   Also: raise `timeout_seconds`, and re-enqueue on timeout so a long backfill
   continues on the next run instead of waiting for tomorrow's cron.
2. **Search types.** Fetch WEB + IMAGE by default (VIDEO/NEWS/DISCOVER/GOOGLE_NEWS
   opt-in, since they are zero across the portfolio). Add `search_type` to the
   existing grain tables rather than new tables.
3. **`gsc_appearance_daily`** — its own table, because SEARCH_APPEARANCE can't
   be combined with any other dimension.
4. **Branded classification.** Per-property brand-term regex, stored as a
   setting. Two extra filtered fetches per property per day (branded /
   non-branded) at property grain. Store all three of branded, non-branded and
   the unattributed remainder so the denominator is always honest.
5. **`gsc_alert_facts`** — the alertable projection, and the piece that makes
   the whole alert catalogue work:

   ```
   gsc_alert_facts(
     date,            -- INGESTION date, not report date  <-- the whole point
     report_date,     -- the GSC day these metrics describe
     site_url,
     segment_type,    -- property|branded|device|country|appearance|search_type|coverage
     segment_value,   -- total|branded|MOBILE|usa|REVIEW_SNIPPET|IMAGE|...
     clicks, impressions, ctr, position,
     pages, queries   -- distinct counts, for indexation-drop alerts
   )
   ```

   Re-dating to ingestion date is what makes core's `check_period: yesterday`
   work despite Google's 2-day lag, and keeps the period-vs-baseline units
   consistent. Every alert below is then one `alert_rules` row over this one
   table, with no plugin code.

**Test plan.**
- [ ] A backfill killed mid-run resumes at the next day, not the property start
- [ ] After ONE run of a fresh 20-property backfill, every property has recent
      data — not five properties complete and fifteen empty
- [ ] A 480-day × 20-property backfill converges across multiple runs
- [ ] Steady-state nightly for 20 properties stays under ~10 minutes
- [ ] `gsc_appearance_daily` shows TRANSLATED_RESULT for the property that has it
- [ ] Image clicks appear and reconcile with the GSC UI's Image tab
- [ ] Branded + non-branded + unattributed = the property total, exactly
- [ ] `gsc_alert_facts` has a row dated today after each sync
- [ ] Each recipe below fires on seeded data and stays quiet on normal data
- [ ] No regression: existing tables and dashboards unchanged

**CHANGELOG stub.** Drafted at release time.

### The alert catalogue — every one is an `alert_rules` row, no plugin code

Ordered by how often it catches something real.

| # | Alert | dataset / metric | condition | group_by | scope_filters | Catches |
|---|---|---|---|---|---|---|
| 1 | Traffic cliff | `gsc_alert_facts` / clicks | threshold_drop 40% vs 7d_avg | site_url | segment_type=property | Penalty, deindexing, site down, tracking broken |
| 2 | Indexation drop | / pages | threshold_drop 20% vs 7d_avg | site_url | segment_type=coverage | Pages falling out of the index — the DMCA/removal signal |
| 3 | Non-branded collapse | / clicks | threshold_drop 30% vs 7d_avg | site_url | segment_type=branded, segment_value=non_branded | Algorithmic hit. Branded holding while non-branded falls is the classic signature |
| 4 | Rank decay | / position | threshold_rise 20% vs 7d_avg | site_url | segment_type=property | Slow slide, the kind you miss by eye |
| 5 | CTR collapse at stable rank | / ctr | threshold_drop 25% vs 7d_avg | site_url | segment_type=property | A SERP feature ate your clicks, or someone changed titles |
| 6 | Rich result lost | / impressions | threshold_drop 50% vs 7d_avg | segment_value | segment_type=appearance | Broken markup, or Google withdrawing a rich result |
| 7 | Mobile divergence | / clicks | threshold_drop 30% vs 7d_avg | segment_value | segment_type=device | Mobile-specific regression |
| 8 | Property went silent | / clicks | zero_check | site_url | segment_type=property | Verification lost, property removed, catastrophic outage |
| 9 | Market shift | / clicks | threshold_drop 40% vs 7d_avg | segment_value | segment_type=country | Geo-specific loss — matters for affiliate targeting |

`min_baseline` on every rule keeps small segments from crying wolf.

---

## v0.5.0 — indexation monitoring + the removal/penalty story

**Ticket.** Alert #2 in v0.4.0 detects pages leaving the index using data we already
have (a page with impressions yesterday and none today). That's free and needs
no quota. What it can't tell you is *why*. `urlInspection.index.inspect` can
add the reason for a watchlist of important URLs.

**Plan.**
1. **Free tier — no extra API calls.** Derive `pages` in `gsc_alert_facts` from
   distinct pages with impressions. Drives alert #2 on day one.
2. **Watchlist tier — URL Inspection.** Operator marks URLs (or the plugin
   auto-picks the top N by clicks). Daily inspection stores `verdict`,
   `coverageState`, `indexingState`, `robotsTxtState`, `pageFetchState`,
   `googleCanonical`, `lastCrawlTime`. A page flipping PASS → FAIL is the alert.
   **Unverified: the quota is roughly 2,000 inspections/day/property — confirm
   before sizing the watchlist.**
3. **Transparency Report links.** Per-property deep links to
   `transparencyreport.google.com/copyright/domains/<domain>` on the Properties
   tab, so a DMCA check is one click during triage. Generated, never scraped.
4. **A triage view** that puts the three together: the cliff, which pages left
   the index, and the copyright link — so "we lost 40% of traffic" becomes
   "these 12 pages left the index on the 3rd, here's the copyright record".

**Test plan.** Drafted with the ticket.

---

## v0.6.0 — keep everything Google still has

**Ticket.** Search Console serves 16 months of data and drops the oldest day
every night. The plugin stores only `Backfill days` (90 by default) and has no
way to reach further back afterwards: `_start_date_for` uses the backfill
window only when a property has no watermark, so once a property has synced,
raising the setting changes nothing. An install that has run on the default
holds 90 days of a roughly 487-day window, and loses one more recoverable day
per night. Nothing in the UI says how much of Google's window is stored, so
the operator cannot tell.

Why now: the loss is daily and permanent. Every other planned report (year on
year, the 16-month keyword lists, decay) needs this history.

**Plan.**
1. After the normal forward sync, a **history phase** fetches days older than
   the first stored day, **oldest first** (the days about to disappear), in
   slices of 14 days per property per round so several properties share a run.
   Progress is a per-property cursor in `gsc_sync_state`, saved after every
   day, so any interruption resumes.
2. The run stops starting history days 60 minutes after it began and ends
   normally, well inside the 90-minute worker timeout. The nightly run (or
   Run sync) carries on from the cursor. Measured on a live install (44 days
   in one run): 17 seconds per day at the median, 34 at the 90th percentile.
   That is about 200 days per run, so a property holding 90 days needs about
   two runs. Oldest first means nothing is lost between them.
3. New setting **Full history** (default on). `Backfill days` keeps its job:
   how much recent data a new property gets first, so dashboards work within
   minutes; the older days follow.
4. `reclassify_branded` and `rollup_segments` gain an `until` bound so a
   history slice reprocesses only its own days, not everything after them.
5. The Properties tab says, per property, whether history is complete, how
   many older days are still to fetch, or that it is switched off. The
   "Stored history per property" table gains the same two columns.

Not in this ticket: the visual history strip per dataset from the dashboard
redesign, and import reminders. Both follow with the redesign.

**Test plan.**

- [ ] `tests/test_history.py` passes: pure checks (16-month arithmetic,
      status wording) and, against a throwaway Postgres with a stand-in for
      Google, that days arrive oldest first, the cursor survives an
      interrupted run, two properties share a run, the time budget ends the
      run cleanly, a property with nothing stored is left alone, and the
      forward watermark is never moved.
- [ ] The changed dashboard SQL runs as written on Postgres.
- [ ] `scripts/smoke-test.sh` and `scripts/preflight.sh` pass; widget
      typecheck, build and bundle hygiene pass.
- [ ] `git ls-remote --tags origin` shows `v0.6.0`; `plugin.yaml` matches.
- [ ] Operator: after Update, Settings shows **Full history**. Properties
      shows "N older days to fetch" for each enabled property.
- [ ] Operator: Run sync. While it runs the property shows "fetching older
      history" with a date that moves forward from about 16 months ago.
- [ ] Operator: when the run ends (about an hour at most), Days stored has
      grown and the first date on the property is about 16 months back, or
      the remaining count has dropped and the next run continues.
- [ ] Operator: Overview and Explorer still load; no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.6.0]`.

---

## v0.7.0 — an Overview that says what you hold and what to trust

**Ticket.** The Overview is eight 28-day tiles, five separate line charts and
a website picker. It answers "how much traffic" and nothing else. Four things
an operator needs are missing, each with evidence:

- **How much history is stored.** After v0.6.0 the Properties tab shows older
  days left per property, but the page people open first says nothing, and
  nothing shows it per dataset.
- **Which reports have to be uploaded by hand.** Generative AI, crawl stats,
  page indexing and latest links are not in Google's API. They arrive only
  through the Imports tab, and the Overview gives no sign that they exist,
  are missing or are stale. Operators have to be told.
- **Which comparisons can be trusted.** Google's own data anomalies page
  records that impressions were under-reported from 13 May 2025 to 27 Apr
  2026 (clicks unaffected, CTR and position affected). The SEO trade press
  reports a second change around 11 Sep 2025, when impressions fell and
  average position improved. A year-on-year impressions figure across either
  is misleading, and the page shows such figures with no warning.
- **What moved.** Google's own guide to a traffic drop starts with the pages
  that changed most between two periods. The Overview has top pages, not
  changed pages.

This is the first of four screens designed on 2026-12-02 (Overview,
Opportunities, Changes, AI and LLM). It uses only data already stored.

**Plan.**
1. `src/google_search_console_overview.py`: one function per block, each a
   single read-only query, plus the list of known measurement changes with
   their sources. No schema change.
2. `GET /overview?site_url=&days=28|90|480`: history per dataset, upload
   status, headline numbers against the period before and the same days last
   year, the trend with last year alongside, the notes that fall in range,
   brand against non-brand for three months year on year, the share of
   clicks from named searches, and the pages that moved most with a likely
   reason.
3. `GscOverview` widget at the top of the Overview tab: website and range
   controls, the history strip, the upload reminders, four tiles that also
   choose what the chart shows, one chart with a hover read-out and numbered
   notes, then the three panels.
4. Remove what it replaces: the eight stat tiles, the five line charts, the
   `GscSiteView` widget and its `/site-summary` route. The declarative
   tables stay (by website, device, country, top searches, top pages,
   striking distance, recent syncs), so the page still shows the numbers
   before the plugin's widgets are trusted.
5. Correct `semantics.yaml`, which still says history stops at the backfill
   window.

Not in this ticket: the context score, logged changes on the chart, and the
other three screens.

**Test plan.**

- [ ] `tests/test_overview.py` passes against a throwaway Postgres: history
      per dataset (complete, partial, empty), upload status (never, current,
      behind), totals against a direct sum, last year only when enough of it
      is stored, weekly grain at 16 months, notes only when in range, the
      caution flag when last year falls inside Google's logging error, brand
      year on year, named share, movers and each reason.
- [ ] `tests/test_history.py` still passes.
- [ ] `scripts/smoke-test.sh` and `scripts/preflight.sh` pass; widget
      typecheck, build and bundle hygiene pass.
- [ ] The widget rendered in a browser against the test database, at desktop
      and phone width, with no console errors.
- [ ] `git ls-remote --tags origin` shows `v0.7.0`; `plugin.yaml` matches.
- [ ] Operator: Overview opens with the history strip and "Reports you have
      to upload" at the top. The upload rows match the Imports tab.
- [ ] Operator: clicking a tile changes the chart; 28 days, 3 months and 16
      months each load; hovering the chart shows the day's figure.
- [ ] Operator: at 16 months the notes list Google's impressions logging
      error. Picking one website changes every block.
- [ ] Operator: the tables below still load; Explorer, AI & Surfaces,
      Properties and Imports are unchanged; no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.7.0]`.

---

## v0.8.0 — Opportunities: where the next clicks are

**Ticket.** The plugin shows what happened; nothing in it says what to do
next. The only actionable list is the Overview's striking-distance table,
which ranks by impressions and gives no idea of what a move up is worth. The
searches where a page already ranks but is clicked less than it should be,
the searches the site has never served well, and the searches asking for
something specific (a PDF, next year's edition) are all in `gsc_query_daily`
and are not surfaced anywhere.

Second of the four screens designed on 2026-12-02. It uses only data already
stored. What is deliberately left for later: supporting topics for a chosen
page (needs each search stored with its page) and page value (needs a value
per click from the operator).

**Plan.**
1. `src/google_search_console_opportunities.py`, one read-only query per
   block, non-brand searches only (brand searches are clicked at a different
   rate and would distort every comparison):
   - the site's own click rate at each position 1 to 10, from 90 days;
   - **clicks you are missing**: searches clicked less than the site's own
     rate for their position, with the clicks that gap costs;
   - **close to the top**: positions 4 to 20, the move over 28 days, and what
     position 3 would bring at the site's own rate;
   - **never ranked well**: searches whose best position in everything
     stored is 30 or worse;
   - **asking for a PDF**: searches containing the word;
   - **the year in the search**: weekly impressions for searches naming this
     year and next year, and the next-year searches themselves.
2. `GET /opportunities?site_url=` returns all of it in one response.
3. New tab **Opportunities** after Overview, one widget `GscOpportunities`.
   The two filters on the missed-clicks list (position 10 or better, click
   rate 1% or lower) work in the browser on rows already loaded.
4. The Overview's striking-distance table stays as the fallback before the
   plugin's widgets are trusted.

**Test plan.**

- [ ] `tests/test_opportunities.py` passes against a throwaway Postgres: the
      click-rate curve (a thin position is left empty, brand searches are
      excluded), missed clicks against a hand calculation, the note on a top
      result that is rarely clicked, close-to-the-top with its move and its
      estimate, never-ranked-well, PDF as a whole word, the year split and
      the week the lines cross, one website against all, an empty install.
- [ ] `tests/test_overview.py` and `tests/test_history.py` still pass.
- [ ] `scripts/smoke-test.sh` and `scripts/preflight.sh` pass; widget
      typecheck, build and bundle hygiene pass.
- [ ] The widget rendered in a browser against the test database at desktop
      and phone width, with no console errors.
- [ ] `git ls-remote --tags origin` shows `v0.8.0`; `plugin.yaml` matches.
- [ ] Operator: an **Opportunities** tab appears after Overview and loads.
- [ ] Operator: the two filter buttons change the missed-clicks list and its
      total; the three topic buttons switch the list below.
- [ ] Operator: picking one website changes every block; the other tabs are
      unchanged; no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.8.0]`.

---

## v0.9.0 — Changes: did it work?

**Ticket.** The plugin can show that a page's clicks moved (Overview, "Pages
that moved most") but not whether something the operator did caused it,
because it has no idea what the operator did or when. The standard check
after rewriting a title or replacing images is to compare the page before
and after the date of the change; today that means remembering the date and
filtering by hand in Search Console. And nothing lists the pages that are
slowly losing clicks against the same season a year ago, which is the list a
content refresh starts from and which v0.6.0's 16 months of history now
makes possible.

Third of the four screens designed on 2026-12-02. Left for later: pages
competing for the same search, which needs each search stored with its page.

**Plan.**
1. Migration 005: `gsc_changes` (property, page, date, kind, note, when logged).
   Declared in `databases:`, described in `datasets:` and `semantics.yaml`.
2. `src/google_search_console_changes.py`:
   - log and delete a change; the page must be one with stored data, given
     as a full address or as a path;
   - **before and after** for each change: clicks a day, click rate and
     position for the 28 days each side, the daily series, a result (better,
     worse, no clear change, too early) and a one-line reading. "No clear
     change" means the difference is smaller than 10% or than the page's own
     week-to-week swing before the change, whichever is larger;
   - **pages losing clicks**: the last 91 days against the same 91 days a
     year earlier, with which of three things happened (ranking fell, fewer
     searches, clicked less) and what to do about each.
3. Routes: `GET /changes`, `POST /changes`, `DELETE /changes/{id}`, all
   behind the analyst check. No route is named after a core-reserved word.
4. New tab **Changes** with widget `GscChanges`: the form, the list, the
   chart for the selected change, and the losing-pages table.
5. The Overview chart shows logged changes as markers beside Google's
   counting changes (the item deferred in v0.7.0).

**Test plan.**

- [ ] `tests/test_changes.py` passes against a throwaway Postgres: the
      migration applies and rolls back; logging by address and by path;
      refusing an unknown page, a bad date, a future date and an unknown
      kind; before and after against a hand calculation; each result
      including "too early"; the swing rule; deleting; pages losing clicks
      with each cause, and the message when last year is not stored; logged
      changes appearing in the Overview's notes.
- [ ] The other three test files still pass.
- [ ] `scripts/smoke-test.sh` and `scripts/preflight.sh` pass (semantic
      score stays at 100); widget typecheck, build and bundle hygiene pass.
- [ ] The widget rendered in a browser against the test database at desktop
      and phone width, with no console errors.
- [ ] `git ls-remote --tags origin` shows `v0.9.0`; `plugin.yaml` matches.
- [ ] Operator: a **Changes** tab appears. Logging a change for a real page
      adds a row; an address that has no data is refused with a message.
- [ ] Operator: selecting a row draws its days with the change date marked;
      a change less than 28 days old reads "too early".
- [ ] Operator: the change appears as a marker on the Overview chart.
      Deleting it removes both.
- [ ] Operator: the other tabs are unchanged; no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.9.0]`.

---

## v0.10.0 — Onboarding: tell the plugin about the website

**Ticket.** Google supplies the numbers. What the website is for, what the
owner wants from search, which pages earn the money, which countries matter,
what happened on which date and who it competes with are known only to the
owner, and the plugin has nowhere to put any of it. An agent reading this
plugin's data cannot tell a 20% drop that matters from one that does not, and
neither can the dashboards: the Overview cannot draw a goal, and the only
markers on its chart are Google's counting changes and changes logged one
page at a time.

Agreed with the owner 2026-12-02: this is the plugin's **onboarding**, it should
be organised so the general part can become an SDK convention later, and
onboarding matters for every plugin's users, not this plugin's alone.

**Plan.**
1. `onboarding.yaml` at the plugin root declares the questions as data: id,
   wording, type, what the answer is used for, its weight in the score, and
   which suggester pre-fills it. This file is the only Search Console-specific
   part of the questions.
2. Migration 006: `gsc_onboarding` (site_url, question_id, value JSONB,
   updated_at). One row per website per question. Generic on purpose.
3. `src/google_search_console_onboarding.py`, in two halves kept apart:
   - **the engine** (candidate for the SDK): load and check the question
     file, validate an answer by type, save, score, assemble the brief;
   - **this plugin's part**: suggesters (money pages from top pages, markets
     from the country mix, events from step changes found in stored history),
     the brand-terms question answered from the Properties tab, and progress
     against the goal.
4. Routes: `GET /onboarding`, `POST /onboarding` (one answer),
   `GET /onboarding/brief` (the text an agent loads first).
5. New tab **Onboarding** with widget `GscOnboarding`, which draws whatever
   the question file declares and knows nothing about Search Console.
6. What the answers change straight away: events become markers on the
   Overview chart; a goal becomes a progress line on the Overview; the
   Overview shows how complete onboarding is; the brief is available to
   agents and described in `semantics.yaml`.

Not in this ticket, and so not asked yet: which alerts the owner wants (next
ticket: ready-made alerts in `alerts.yaml`, scoped by these answers) and what
a click is worth (with page value). A question whose answer changes nothing
is not asked.

**Test plan.**

- [ ] `tests/test_onboarding.py` passes: the question file is well formed and
      its weights add to 100; each answer type accepts good input and refuses
      bad input with a sentence; saving, overwriting and clearing; the score;
      the brief; each suggester against a known data set; the step-change
      detector on hand-made weeks; goal progress for each metric; events and
      the goal on the Overview; the migration both ways.
- [ ] The other four test files still pass.
- [ ] `scripts/smoke-test.sh` and `scripts/preflight.sh` pass (semantic score
      stays at 100); widget typecheck, build and bundle hygiene pass.
- [ ] The widget driven in a browser against the test database at desktop and
      phone width: answer a text question, accept a suggestion, add an event,
      save; no console errors.
- [ ] `git ls-remote --tags origin` shows `v0.10.0`; `plugin.yaml` matches.
- [ ] Operator: an **Onboarding** tab appears. Answering a question and
      saving raises the score; reloading keeps the answer.
- [ ] Operator: suggested money pages and markets match the site's real top
      pages and countries. Adding an event puts a marker on the Overview.
- [ ] Operator: setting a goal shows progress on the Overview for that
      website. The other tabs are unchanged; no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.10.0]`.

---

## v0.11.0 — Alerts and insights that know what matters

**Ticket.** Two gaps left by the last four versions.

- **Nothing tells the owner when something moves.** The alert catalogue
  written for v0.4.0 was never built: it assumed plugin-written rules, and
  core v1.1.0 works the other way round. A plugin ships ready-made alert
  queries in `alerts.yaml`; the user switches one on in core's Alerts page
  and sets the threshold, schedule and channel there (verified against
  `apps/api/src/alert_queries.py` and `alert_engine.py` in v1.1.0). The
  plugin has no `alerts.yaml`.
- **Findings that are mechanical are still found by hand.** On a live install
  one search carried most of position 5's impressions, and searches naming
  next year had overtaken this year's. Both were noticed by reading query
  output. Both are one SQL statement each, and belong on the Insights page of
  every install, every day.

Onboarding (v0.10.0) deliberately did not ask which alerts the owner wants,
because the answer would have changed nothing. The plugin's database role
cannot read core's `alert_rules`, so it still cannot know which alerts are
on. What it can do is list the ready-made alerts on the Onboarding tab, say
which are ready and which need an onboarding answer first, and link to
where they are switched on.

**Plan.**
1. `alerts.yaml`, six ready-made alerts. Each returns `group_name`,
   `current_value` and `baseline_value` as core expects. Every period is
   shifted back two days, because Google finalises data two days late and an
   alert on "yesterday" would otherwise always read zero. The baseline is
   scaled to the length of the period, so "against the 7-day average" and
   "against the previous period" both compare like with like.
   - Clicks, per website. Non-brand clicks, per website. Average position,
     per website.
   - Clicks to each money page, and clicks from each market: scoped by the
     onboarding answers, and empty until those are given.
   - Age of each uploaded report, in days.
2. `insights.yaml`, seven new cards: one search dominates a position; next
   year's searches are ahead; a logged change now has its 28 days; pages
   down on last year; an upload has gone stale; older history still to
   fetch; a website with no onboarding answers.
3. Onboarding tab: a section **Alerts you can switch on**, read from
   `alerts.yaml` by the generic engine, with what each needs
   (`alert_needs` in `onboarding.yaml`) and a link to core's Alerts page.

No percent sign in any of the SQL: core binds alert parameters as
`%(name)s`, so a literal one would be read as a parameter.

4. Reported by the owner 2026-12-02 with a screenshot, fixed here: the eight tiles
   at the top of AI & Surfaces do not line up. Core lays every `stat` panel
   out in one row at equal width, and a tile is a label and a number
   (`KpiWidget.tsx`), so labels such as "LLM-style CTR % (28d — near zero is
   the AI fingerprint)" wrap to between one and four lines. Cut to four tiles
   with short labels; the other four figures and all the explanations move
   into one table panel.

**Test plan.**

- [ ] `tests/test_alerts_insights.py` passes: every alert obeys core's rules
      for `alerts.yaml` (one SELECT, plain ids, every placeholder declared),
      and run on Postgres with parameters bound the way core binds them,
      returns the hand-calculated current and baseline for each period and
      comparison; the two-day shift; scoping by money pages and markets;
      every insight fires on a data set built to trigger it and is quiet on
      an empty install.
- [ ] Core's own loader (`alert_queries.load_plugin_queries` from v1.1.0)
      accepts the file with no errors.
- [ ] The other five test files still pass.
- [ ] `scripts/smoke-test.sh` and `scripts/preflight.sh` pass; widget
      typecheck, build and bundle hygiene pass.
- [ ] `git ls-remote --tags origin` shows `v0.11.0`; `plugin.yaml` matches.
- [ ] Operator: Alerts, New alert lists six Search Console ready-made
      alerts. Creating "Clicks, per website" with the defaults and pressing
      test shows a current and a baseline value per website.
- [ ] Operator: the Insights page lists the new cards; any that fire show
      sensible rows.
- [ ] Operator: the Onboarding tab lists the six alerts, with the two that
      depend on money pages and markets marked until those are answered.
- [ ] Operator: AI & Surfaces shows four tiles with their numbers on one
      line, and a table "The same 28 days, explained" under them.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.11.0]`.

---

## v0.11.1 — the nightly sync fetched no new days

**Ticket.** Found on a live install on 2026-12-03. The 03:40 scheduled run
succeeded, wrote 1.3 million rows of older history, and fetched no new day:
the newest stored day stayed at 30 Nov and the rows for 26 to 30 Nov kept the
previous day's `synced_at`, so the usual re-fetch of the last few days had
not happened either.

Cause: `run()` treats a `since` value as an operator's instruction to start
from that date ("set when an operator runs the script by hand with --days N
or --full"). That is not when it is set. The SDK's `main()` passes
`since = get_last_sync_time()`, the time of the last successful sync, on
every run that is not `--full` or `--days`, whatever `supports_incremental`
says (`sdk/nousviz_sdk/sync.py`, v1.1.0; the run's own log line reads
"Starting incremental sync since 2026-12-02 14:12"). `_sync_property` then
used it as the start date. The last successful sync is always later than
the newest day Google has finalised (today minus two), so `start > latest`
and the day loop never ran. Only the hourly window and, since v0.6.0, the
history phase, which does not use `since`, did any work.

So from the second successful sync onward: no new days, no re-fetch of
provisional days, and a website switched on after the first success never
synced at all. It went unnoticed because no sync had succeeded on that
install before 2 Dec (they timed out on the pipe bug fixed in v0.5.5), and
the first success always runs with `since = None`.

**Plan.**
1. `since` may only move the start EARLIER than the plugin's own start date
   (watermark minus lookback, or the backfill start for a new website),
   never later. `--days 30` still re-fetches 30 days; the automatic value
   can no longer skip anything.
2. Correct the comment that described `since` wrongly.
3. Tests in `tests/test_history.py`: a run handed yesterday's sync time
   fetches the new day and the lookback days; a website with nothing stored
   gets its backfill on such a run; a `since` 30 days back re-fetches 30
   days; `since = None` is unchanged.
4. README: the measured pace of the history phase on the same run (395 days
   in 29 minutes) replaces the earlier estimate.

**Test plan.**

- [ ] `tests/test_history.py` passes with the four new checks; they fail on
      the code before the fix.
- [ ] The other five test files still pass; smoke test and preflight pass.
- [ ] `git ls-remote --tags origin` shows `v0.11.1`; `plugin.yaml` matches.
- [ ] Operator: after Update, Run sync. Properties shows the newest stored
      day move on from 30 Nov, and "Last sync" a moment ago.
- [ ] Operator: the next morning, the newest stored day has moved on again
      without anyone clicking.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.11.1]`.

---

## v0.11.2 — the history headline claimed a day it did not have

**Ticket.** Seen on a live install on 2026-12-03. The Overview's history
strip read "Everything Google still has is stored" and, in the sentence
under it, "its newest finished day is 1 Dec 2026". The newest day actually
stored was 30 Nov (the day skipped by the bug fixed in v0.11.1). The headline
is decided by older days only (`older_days_left == 0`), so a property can be
days behind at the recent end and still read as complete. The owner asked "it
looks like I have all my data, is this true?", which is exactly the question
the strip exists to answer, and it answered it one day too generously.

**Plan.**
1. `history_block` also returns the newest stored day and how many days
   behind Google's newest finished day it is (for several websites, the one
   furthest behind).
2. The headline has four states: older days to fetch; more than two days
   behind at the recent end (amber, with a pointer to check that syncs run);
   complete but one or two days behind (green, "stored up to" the date,
   because that gap is normal between a day finishing and the next sync);
   everything stored.
3. The sentence under it always names the newest day stored.

**Test plan.**

- [ ] `tests/test_overview.py`: the block reports the newest stored day and
      the days behind, for one website and for the one furthest behind of
      several.
- [ ] All six test files pass; smoke test and preflight pass; widget
      typecheck, build and bundle hygiene pass.
- [ ] `git ls-remote --tags origin` shows `v0.11.2`; `plugin.yaml` matches.
- [ ] Operator: before a sync catches up, the strip reads "stored up to 30
      Nov"; after Run sync it reads "Everything Google still has is stored".

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.11.2]`.

---

## v0.12.0 — the AI page, as designed

**Ticket.** The AI & Surfaces tab is the one tab still made of tiles and
tables. v0.11.0 fixed its alignment (four tiles and one explained table) and
left the page itself for later. The owner asked for the rest of the design
(2026-12-04): the board "AI and LLM" in the dashboard mockup.

What the tab cannot answer today:
- **Is Google's AI growing faster than search as a whole for this site?**
  Both series are stored (Google's own AI figures from the imported report,
  and the property totals) but nothing puts them on one scale.
- **Which searches read like prompts, and what do they look like?** One
  "LLM-style" pattern lumps everything together. The design separates long
  spoken-style searches, follow-up replies, instructions, questions,
  comparisons and likely tracking tools, each with examples, because they
  mean different things: a follow-up is a conversation, a tracking tool is
  somebody's software.
- **What is Google's AI doing to each page?** The imported report lists the
  pages shown in AI answers. Set against the same page's ordinary figures and
  its clicks a year earlier, it tells "read inside the AI answer instead of
  visited" apart from "cited and still clicked" and from "ranking fell,
  nothing to do with AI".
- **How stale is the import?** The AI figures exist only in a file the user
  uploads (not in the API). The tab does not say when that last happened.

Limits to state on the page, not hide:
- Google counts AI Overviews and AI Mode inside the normal totals and does
  not mark which searches they were. Every group is a guess from wording.
- Google hides the searches behind a large share of impressions, and long
  one-off prompts are the kind it hides. Every count is a floor.
- One search can sit in several groups, so the groups are never added up.
- Other assistants (ChatGPT, Perplexity, the Gemini app) are not in Search
  Console at all.

**Plan.**
1. `src/google_search_console_ai.py`: one read-only query per block and
   `build_ai` to assemble them, as the Overview and Opportunities modules do.
   - Tiles: times shown in Google's AI answers and clicks from them (28 days
     to the last imported day, against the 28 before, with the click rate
     next to all search's); searches that read like prompts (long, follow-up
     and instruction groups, each search counted once, against the 28 days
     before); the share of impressions Google hides.
   - Trend: weekly impressions for AI answers and for all search, both set
     to 100 in the first full week both have, whole weeks only.
   - Groups: six, each a pattern over named searches in the last 28 days,
     with its five biggest examples. Questions, comparisons and instructions
     use the operator's own pattern for that built-in group when one exists,
     so this page and the group tiles below it agree.
   - "Likely tracking tools" is not a wording pattern: long searches shown on
     at least half the days, about the same number of times each day, and
     never clicked.
   - Pages: the latest imported page list, each page's AI impressions as a
     share of all its impressions over the report's own dates, its clicks
     against the same dates a year earlier, and a one-line reading from
     stated thresholds.
2. Route `GET /ai` (same sign-in check, same short cache as Opportunities).
3. Widget `GscAi`, first on the tab; the declarative panels stay below it,
   as on the Overview, so the tab still works before the widget is trusted.
4. `tests/test_ai.py`: pure checks for the readings and the index, and every
   block against a throwaway Postgres.

No migration: everything reads tables that exist.

**Test plan.**

- [ ] `tests/test_ai.py` passes, both halves: tiles against direct sums and
      the previous period; a search in two prompt groups counted once; the
      trend's base week, whole weeks only, and no AI line without an import;
      each group's pattern on searches that should and should not match; an
      operator's edited pattern is used; a tracking tool found and a popular
      unclicked search not mistaken for one; the page list's shares, year on
      year and every reading; one website and all websites; an empty install.
- [ ] The other test files still pass.
- [ ] The widget driven in a browser against the test database at desktop
      and phone width, with and without an imported report, no console errors.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck, build and bundle hygiene pass.
- [ ] No real site, search or figure in any file.
- [ ] `git ls-remote --tags origin` shows `v0.12.0`; `plugin.yaml` matches.
- [ ] Operator: AI & Surfaces opens with four tiles, the two-line chart and
      the six groups. Clicking a group shows its examples.
- [ ] Operator: with a Generative AI report imported, the chart has both
      lines and "Pages Google's AI shows" lists pages with a reading each.
      The line under the chart says when the report was last imported.
- [ ] Operator: the tables that were on the tab are still below the widget.
      No browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.12.0]`.

## v0.13.0 — each search with its page: supporting topics and competing pages

**Ticket.** Two lists in the dashboard design could not be built because the
plugin stores searches and pages separately and never together: it knows a
search was shown and it knows a page was shown, but not which page Google
showed for which search. The owner asked for the rest of the design (2026-12-04).

- **Supporting topics** (Opportunities): searches Google already ties to one
  of the site's main pages, where that page ranks at 50 or worse because it
  does not answer them. Each is a supporting post waiting to be written and
  linked back.
- **Pages competing for the same search** (Changes): searches where two of
  the site's pages both get clicks. It only matters when both answer the
  same need; then one should be merged into, or pointed at, the other.

When this was first scoped the cost was put as "roughly doubles the stored
rows": one more row per search per page per day, kept for 16 months. Neither
list needs that. Both are about the site as it stands now, so one window is
enough. Google's API can answer "each search with its page over the last 90
days" in one or two requests, already added up. That is what is stored: one
set of rows per website, replaced on every sync. No daily rows, nothing to
backfill, and a ceiling of 50,000 rows per website.

Things to get right:
- Google lists one page under several addresses when a result links to a
  heading inside it (`/guide#sizes`). Both lists add those together under
  the page's own address, or a page would compete with itself.
- Brand searches are left out of both. A search for the brand name is
  rightly answered by several pages (home, pricing, login).
- A website with more than 50,000 search-and-page pairs in 90 days loses the
  ones with the fewest clicks. Supporting topics are low-click by nature, so
  on a very large site that list is a sample, and the page says so.
- The fetch must never cost the day's sync: if Google refuses it, the lists
  keep the last window and the run carries on.

**Plan.**
1. Migration `007`: `gsc_query_page` (website, search, page, clicks,
   impressions, position, the window's two dates). Described in
   `semantics.yaml` and `datasets:` like every other table.
2. Sync: after a website's days are done, fetch the 90 days up to its newest
   stored day with both dimensions (up to two pages of 25,000), and replace
   that website's rows in one transaction.
3. `google_search_console_opportunities.supporting_topics`; the Opportunities
   topic switch gains it as its first entry.
4. `google_search_console_changes.competing_pages`; a panel on Changes.
5. Tests: the writer and both lists against a real Postgres.

**Test plan.**

- [ ] `tests/test_query_pages.py` passes, both halves: a sync writes the
      window and a second sync replaces it; a refusal from Google keeps the
      old rows and does not fail the run; supporting topics on main pages
      only, at 50 or worse, not when another page of the site already ranks
      for the search, brand left out; competing pages when the second page
      takes a real share, addresses with a `#` part added together, brand
      left out; one website and all websites; nothing stored yet.
- [ ] Every other test file still passes, and `semantic-score.py` still
      reports every column described.
- [ ] Both widgets driven in a browser against the test database at desktop
      and phone width, with and without the new data, no console errors.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck, build and bundle hygiene pass.
- [ ] No real site, search or figure in any file.
- [ ] `git ls-remote --tags origin` shows `v0.13.0`; `plugin.yaml` matches.
- [ ] Operator: after Update and one sync, Opportunities shows "Supporting
      topics" first in its topic switch, with searches and the page each
      belongs to.
- [ ] Operator: Changes shows "Pages competing for the same search", or says
      plainly that no search is split between two pages.
- [ ] Operator: the sync takes no noticeably longer than before. No browser
      console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.13.0]`.

## v0.14.0 — your context, and what each page is worth

**Ticket.** The last two pieces of the dashboard design (the owner, 2026-12-04).

- **Your context** (Overview). Google supplies the numbers; only the owner
  knows which pages earn money, what was changed and when. The design shows
  that as one score out of 100 with the five things it is made of, each with
  what is there, what is missing and a link to add it. The Overview today has
  "What you have told us", which scores the onboarding answers alone and says
  nothing about logged changes, the imported AI report or brand terms, all of
  which the plugin leans on just as much. The score was approved as a second
  score next to the semantic one on 2026-12-02.
- **What each page is worth** (Opportunities). Clicks times what a click
  would cost to buy. Google does not supply the cost, so it comes from the
  owner, and nothing in the plugin asks for it.

The five things, twenty points each, and the rule for each:

| Thing | Full score | Part score |
|---|---|---|
| Brand terms | a brand pattern is set | none: it is set or it is not |
| Money pages | five or more named | four points a page |
| Changes logged | five or more in the last 90 days | four points a change |
| Google's AI report | covers up to ten days ago or later | ten points up to 35 days behind |
| Value of a click | a value for every page, or for five pages | four points a page |

For "All websites" each thing is the average over the enabled websites.

One score on the Overview, not two: the panel keeps the goal and how many
onboarding questions are answered, but the number shown is the context
score. The Onboarding tab keeps its own figure for its own questions.

**Plan.**
1. `onboarding.yaml`: a ninth question, "What is a click worth?", rows of
   page and value; `all` as the page gives a value to every page without its
   own. Weights reshuffled to stay at 100.
2. `src/google_search_console_context.py`: the five things and the score,
   for one website or all. `build_overview` carries it.
3. `google_search_console_opportunities.page_value`: the most-clicked pages
   of the last 28 days, each with its value (its own, the one for every
   page, or none) and what those clicks are worth.
4. Widgets: the Overview's panel becomes "Your context"; Opportunities gains
   "What each page is worth".
5. `semantics.yaml` `user_context` gains the value of a click and says how
   the score is made.
6. `tests/test_context.py`; `tests/test_onboarding.py` follows the ninth
   question.

No migration: the new answer is a row in `gsc_onboarding`.

**Test plan.**

- [ ] `tests/test_context.py` passes, both halves: each of the five things
      at none, part and full; the score is their sum; all websites is the
      average and a website that is switched off is left out; page value
      with a page's own value, the value for every page, and none; a path
      or a full address, with or without the last slash; worth is clicks
      times value; one website and all websites.
- [ ] Every other test file still passes (`test_onboarding.py` with nine
      questions and the new weights).
- [ ] Both widgets driven in a browser against the test database at desktop
      and phone width, no console errors.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck, build and bundle hygiene pass.
- [ ] No real site, page or figure in any file.
- [ ] `git ls-remote --tags origin` shows `v0.14.0`; `plugin.yaml` matches.
- [ ] Operator: the Overview shows "Your context" with a score out of 100
      and five rows; each row's link opens the tab where that thing is added.
- [ ] Operator: on the Onboarding tab, "What is a click worth?" takes a page
      and a value; after saving, Opportunities shows that page's worth and
      the Overview's score goes up.
- [ ] Operator: no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.14.0]`.

## v0.15.0 — the Overview's charts: a map, sparklines, and pages you can open

**Ticket.** The owner, 2026-12-04, looking at the Overview below the widget:

- "Clicks by property (28d)" and "Clicks by device (28d)" are "not good":
  remove them. The first repeats the Clicks column of the "By website" table
  directly above it; the second is three bars.
- "Top countries by clicks (28d)": keep the countries, but as something worth
  looking at. Today it is twelve bars with three-letter codes, fixed at 28
  days and at all websites whatever the picker says.
- "Pages that moved most": the page is plain text, so there is no way to open
  it and see what changed. Make each one a link out to the page.
- "Top queries (28d)" "looks a little dull": add sparklines or something
  visual. It is a fixed table of five number columns; nothing in it says
  whether a search is rising or falling.

The three panels being replaced are declarative (`bar_chart`, `table`), which
cannot draw a map or a line inside a row and do not follow the widget's
website and period pickers. So the countries and the top searches move into
the `GscOverview` widget, where they follow both pickers.

**What replaces them.**

- **Where your clicks come from.** A world map shaded by clicks, with the top
  countries listed beside it by name: clicks, share of all clicks and the
  change against the period before. A switch turns the shading from "Clicks"
  to "Change", green where a country grew and red where it fell. Pointing at
  a country (or a row of the list) shows its figures and outlines it.
  Countries too small to see on a world map (Malta, Singapore and the like)
  are drawn as dots, so a market does not vanish for being small.
- **Top searches.** The same 25 searches as before, ten shown until asked for
  the rest, each with a line of its clicks over the period, a bar for its
  clicks against the top search, the change against the period before, and
  its position with the direction it moved. Brand searches are tagged.
- **Pages that moved most.** Each page is a link that opens it in a new tab.

**Decisions.**

- The map's outlines are Natural Earth's 1:110m countries (public domain) by
  way of the `world-atlas` package, drawn in the Natural Earth projection
  without Antarctica. They are turned into SVG paths once, by
  `widget/scripts/make_world_map.mjs`, and committed as `widget/world_map.ts`,
  so the bundle carries the shapes and nothing is fetched at run time. The
  generator's packages are development dependencies only.
- Search Console names countries by three-letter ISO code; the names come from
  the same generated file. A code it does not know is listed by its code.
- Shading uses the square root of clicks, because one country usually holds
  most of them and a straight scale would leave every other country blank.
- Periods follow the page: countries use the period picked, including 16
  months; the change needs the period before to be at least 90% stored, the
  same rule as everywhere else on the page. Top searches use the period
  picked, and the last 28 days when 16 months is picked, the rule "Pages
  that moved most" already follows, so the page never groups the whole
  search table at once.
- The sparkline is one point a day for 28 days and one point a week (seven
  days counted back from the newest day, so no week is cut short) for three
  months. A day stored with no row for a search is zero; a day not stored is
  left out.
- Country figures come from `gsc_dim_daily` and are shares of that table's
  own total, so they add up to 100%; the headline figures stay on
  `gsc_daily`.
- The device chart is not replaced. Device stays available in the Explorer.

**Plan.**
1. `dashboards/overview.yaml`: remove `clicks_by_property`,
   `clicks_by_device`, `clicks_by_country` and `top_queries`.
2. `src/google_search_console_overview.py`: `countries_block` and
   `top_queries_block`; `build_overview` carries both.
3. `widget/scripts/make_world_map.mjs` and the generated
   `widget/world_map.ts`; development dependencies in `widget/package.json`.
4. `widget/GscOverview.tsx`: the two panels, and links in "Pages that moved
   most".
5. `tests/test_overview.py`: both blocks against a known data set.
6. README: the Overview's list of panels.

No migration and no change to the sync.

**Test plan.**

- [ ] `tests/test_overview.py` passes, both halves: countries summed across
      devices and websites, share adding up to one, change against the
      period before and none when that period is not stored, a website
      switched off left out, one website and all websites; top searches in
      order of clicks, the line the right length with zero for a stored day
      without the search, weekly points for three months with no short week,
      brand tagged, change and earlier position, the 28-day rule for 16
      months.
- [ ] Every other test file still passes.
- [ ] The widget driven in a browser against the test database at desktop and
      phone width, both shadings, a country pointed at, the list of searches
      opened to 25: no console errors, no sideways scroll.
- [ ] Every country code Search Console can return has a name; every country
      with a shape or a dot is in the generated file once.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck, build and bundle hygiene pass.
- [ ] No real site, page, search or figure in any file.
- [ ] `git ls-remote --tags origin` shows `v0.15.0`; `plugin.yaml` matches.
- [ ] Operator: below the widget there is no "Clicks by property", "Clicks by
      device", "Top countries by clicks" or "Top queries" panel.
- [ ] Operator: "Where your clicks come from" shows a shaded world map and a
      list of countries by name; "Change" recolours it; picking a website or
      another period changes it.
- [ ] Operator: "Top searches" shows a line in every row; "Show all 25" opens
      the rest.
- [ ] Operator: a page under "Pages that moved most" opens in a new tab.
- [ ] Operator: no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.15.0]`.

---

## v0.16.0 — connect your data: a guide where a new user lands

**Ticket.** The owner, 2026-12-04: "make it easy for users to understand
instructions on how to connect their data if that's not already in the
plugin."

What is already there: the README's Setup section, the same steps in the
manifest's long description, a description on each Settings field, a
four-item setup checklist on the Settings tab, and messages from "Test
connection" that say what is wrong. What is missing:

- The Overview on a new install is a page of empty panels and one sentence
  ("Run a sync from Settings"). Nothing there says how to get from nothing
  to data.
- The step people get stuck on is giving the service account access to each
  website. It needs an address that is inside the key file; nothing in the
  plugin shows that address until a test has already failed.
- The Settings description of the connection is one dense paragraph, and
  nothing says that "service account" is Google's name for a read-only
  login made for the plugin.
- The written steps grant access before the key is saved. Saving first is
  easier: the plugin can then show the address to paste.

**What is added.**

- **Connect your Search Console data** at the top of the Overview until data
  is flowing: five numbered steps, each ticked when the plugin can see it is
  done, with a link to the exact Google or NousViz page.
  1. Create a key in Google Cloud.
  2. Give the key to the plugin (Settings).
  3. Let it read your websites (Search Console), with the address to paste
     and a Copy button once the key is saved.
  4. Choose which websites to sync (Properties).
  5. Run the first sync.
  While no website has been found, the empty panels under it are not shown.
  The guide goes away when every step is done.
- The same five steps, in the same order and words, in the README and the
  manifest; the Settings field descriptions and the checklist in plain words.

**Decisions.**

- What the plugin can see decides each tick: a readable key is saved (2), at
  least one website found (3), at least one switched on (4), at least one day
  stored (5). Step 1 cannot be seen on its own and is ticked with step 2.
- Once a day is stored the guide is done and the key is not read at all, so
  an install that is already running pays nothing for this.
- The service account's address is not a secret (the test's message already
  shows it); the private key never leaves the server.
- Whether a sync is running comes from the route, which already reads
  `job_runs`; the block itself touches only `gsc_` tables.

**Plan.**
1. `src/google_search_console_setup.py`: `setup_block`. `build_overview`
   carries it; the route adds whether a sync is running.
2. `widget/GscOverview.tsx`: the guide.
3. `plugin.yaml`: connection and field descriptions, checklist labels, the
   long description's Setup; README Setup in the same order.
4. `tests/test_setup.py`.

No migration.

**Test plan.**

- [ ] `tests/test_setup.py` passes, both halves: no key; a key that cannot be
      read; key saved and no website; websites found and none switched on;
      switched on and nothing stored; a day stored (done, and the key not
      read); acting as a Workspace user.
- [ ] Every other test file still passes.
- [ ] The guide driven in a browser at desktop and phone width in each of
      those states: no console errors, no sideways scroll; Copy puts the
      address on the clipboard.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck, build and bundle hygiene pass.
- [ ] No real site, page, search, address or figure in any file.
- [ ] `git ls-remote --tags origin` shows `v0.16.0`; `plugin.yaml` matches.
- [ ] Operator, on an install that already has data: the Overview looks as
      it did; no guide.
- [ ] Operator, on a new install: the Overview opens with the five steps;
      after saving a key, step 3 shows the address to paste; after the first
      sync the guide is gone.
- [ ] Operator: no browser console errors.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.16.0]`.

---

## v0.16.1 — the update address moves to the plugin's public home

**Ticket.** The owner, 2026-12-04: the plugin is to be public. The repository's
earlier commits hold details that should not be published, so the public
repository starts fresh from the current files, under the same name, and the
present one is renamed and kept private as the archive.

An install finds its updates at the `repository:` address in its own
installed `plugin.yaml` (core `plugin_update_checker.detect_source_class`),
and that address is the old SSH one, which needs a deploy key and will follow
the present repository to its archive name. So the address has to change in
a release the install can still fetch the old way. This is that release.

**Plan.**
1. `plugin.yaml`: `repository:` becomes
   `https://github.com/nousviz/plugin-google-search-console.git`. Nothing
   else changes.
2. After every install has taken this update: rename the present repository,
   create the public one under the original name, and push the same files
   there as `v0.16.1`.

Between the update and step 2 an install's update check fails (the address
is not public yet). It recovers by itself once the public repository exists.

**Test plan.**

- [ ] `validate-manifest.py`, `scripts/smoke-test.sh` and `preflight.sh` pass.
- [ ] `git ls-remote --tags origin` shows `v0.16.1`; `plugin.yaml` matches.
- [ ] Operator: Update to 0.16.1 goes through as usual; the plugin's pages
      look as they did.
- [ ] Operator, once the public repository exists: "Check for updates" says
      the plugin is up to date at 0.16.1, with no error.

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.16.1]`.

---

## v0.17.0 — Google's AI figures from the API, and social profiles

**Ticket.** Google added two things to the Search Console API on 2026-12-09
(developers.google.com/search/blog/2026/12/search-console-api-ai-platforms).
The owner asked for both in the plugin the same day.

1. **AI performance data.** `searchanalytics.query` takes a new optional
   `scope`: `"overall"` (the default, which includes AI results) or
   `"generativeAi"` (AI Overviews, AI Mode and the AI features in Discover,
   only). It returns clicks, impressions and CTR. It returns no average
   position and no breakdown by search. History starts 2026-05-18. It is
   accepted with `type` web, webMultimodal or discover.

   Until now these figures reached the plugin only as a file the user
   downloads from Search Console and uploads on the Imports tab (v0.5.0).
   Everything built on them says so: the AI tab's amber line, the Overview's
   upload reminders, the "uploaded report has gone stale" alert and insight,
   the "Google's AI report" item of the context score, and the dataset
   descriptions. An install that never uploaded the file has no AI line at
   all. And the page list is one total over the uploaded file's whole date
   range, so "which pages did AI answers show last month" cannot be answered.

2. **Platform properties.** A verified YouTube, Instagram, TikTok or X
   profile is now returned by `sites.list`, with a `siteUrl` that starts
   `sc-creator-profile:` and a `platformProperty` object (`platform`,
   optional `handle`). PLAN.md "Social platform properties" recorded this as
   open on 2026-09-10 and noted that `site_type_for()` would label such a
   property "URL prefix". It would also get a brand pattern derived from the
   wrong part of its address, and on a key that sees three properties or
   fewer it would be switched on by itself and added into every "all
   websites" total.

Already in the plugin, nothing to do: Google's branded split
(`brandedClassification`) and visual search (`webMultimodal`), both since
v0.4.0. Not used: `filterLists` (several countries or devices in one
request). The sync asks for every country and device unfiltered, so there is
nothing for it to shorten.

What is not known, and how the build allows for it:
- **Nothing here has been run against Google.** No install with a key is
  reachable from the build machine. Every new request goes through the same
  wrapper as the v0.4.0 surfaces: a refusal is logged once per property per
  run and costs that surface only, never the day.
- **Letter case of the new value.** Google's reference and blog post use
  `"generativeAi"`; the discovery document lists `GENERATIVE_AI`. The plugin
  sends the documented lowercase form, as it already does for `type`.
- **Whether a service account can be added to a platform property.** Google
  says adding and deleting platform properties through the API is not
  supported and says nothing about users. If it cannot, the profile simply
  never appears in the list.
- **Whether the uploaded report and the API agree to the click.** Both are
  Google's own count of the same thing. Where both exist for a day the API
  figure is kept, and a later upload does not overwrite it.

**Plan.**
1. Migration `008_v0170_genai_api.sql`: `gsc_genai_daily` gains `source`
   (`import` or `api`, existing rows `import`) and `synced_at`; new table
   `gsc_genai_page_daily` (website x day x page: clicks, impressions, CTR;
   no position, Google returns none); `gsc_sites` gains `platform` and
   `handle`.
2. Client: `query_search_analytics(..., scope=None)` sends `scope` only when
   given. `list_sites` already passes each entry through whole.
3. Sync, per day from 2026-05-18: one request for the day's AI totals and one
   for its pages (same row cap as ordinary pages). Then, once per install, a
   catch-up pass over the days from 2026-05-18 that were synced before this
   release: two requests a day, a slice of days per property in turn, inside
   the run's existing time budget, cursor saved after every day under
   `genai` in the property's sync state. It does not depend on the "full
   history" setting: about 400 requests per property in all. A refusal on
   the first day of a slice leaves the cursor where it is for the next run.
4. Importer: an uploaded day never overwrites a day the API filled.
5. AI tab (`google_search_console_ai.py`, `GscAi.tsx`):
   - Tiles and chart read `gsc_genai_daily` as before, so they fill by
     themselves once the sync has run.
   - "Pages Google's AI shows": for a website with API page rows, the 28 days
     up to its last AI day, each page against its ordinary figures for the
     same 28 days and a year earlier. A website with only an uploaded page
     list keeps the old reading.
   - The amber upload line is replaced by one that says where the figures
     come from and how far they reach; it asks for an upload only when a
     website has neither.
6. Everything that nags for the upload stops for a website the API feeds:
   Overview upload reminders, `upload_age_days` alert fact, the stale-upload
   insight. The context score's "Google's AI report" item is full when the
   figures are current, whichever way they arrived, and its action reads
   "Run a sync" instead of "Import the latest" when they come from the API.
7. Platform properties: `site_type` `platform`, `platform` and `handle`
   stored; the Properties tab shows "TikTok profile" and so on; no default
   brand pattern is guessed for one; a newly discovered profile always
   arrives switched off, whatever the number of properties, so it is never
   added into website totals unasked.
8. Words: dataset descriptions in `plugin.yaml` and `semantics.yaml`, the
   declarative panels' "(imported)" labels, README. PLAN.md's "Social
   platform properties" and "no branded dimension" notes get a dated line
   each saying what changed.
9. Tests: `tests/test_genai_api.py` (client body with and without `scope`;
   a sync day against a stand-in client writes both tables and skips days
   before 2026-05-18; a refusal costs nothing else; the catch-up pass and
   its cursor; importer does not overwrite API days; the AI page's source
   line and page list in each state; the upload reminders, alert fact,
   insight and context score for an API-fed website; platform discovery,
   labels and arrives-off rule; migration 008 up, twice, and down).

**Test plan.**

- [ ] `tests/test_genai_api.py` passes, both halves.
- [ ] Every other test file still passes against a throwaway Postgres.
- [ ] Migration 008 applies on a database at 007 with rows in
      `gsc_genai_daily`; its down file reverses it.
- [ ] The AI widget driven in a browser against the test database, desktop
      and phone width, in three states: API-fed, upload only, neither. No
      console errors.
- [ ] The Properties widget shows a profile with its platform name, switched
      off.
- [ ] `scripts/smoke-test.sh`, `validate-manifest.py` and `preflight.sh`
      pass; widget typecheck, build and bundle hygiene pass.
- [ ] No real site, search or figure in any file.
- [ ] `git ls-remote --tags origin` shows `v0.17.0`; `plugin.yaml` matches.
- [ ] Operator, after Update and one sync: the sync's log has no "Google
      refused the generativeAi data" warning. If it has one, the wording of
      Google's error decides the fix (this is the first live run).
- [ ] Operator: AI & Surfaces shows the two AI tiles filled and the AI line
      on the chart without any upload; the line under the tiles says the
      figures come with each sync and names the last day.
- [ ] Operator: after one or two more syncs the chart's AI line reaches back
      to May 2026.
- [ ] Operator: "Pages Google's AI shows" lists pages for the last 28 days.
- [ ] Operator: the Overview no longer asks for the Generative AI upload.
- [ ] Operator with a verified social profile only: Properties lists it with
      its platform name, switched off; switching it on and running a sync
      fills it or logs Google's refusal without failing the other websites.
- [ ] No browser console errors (hard refresh first).

**CHANGELOG stub.** In `CHANGELOG.md` under `[0.17.0]`.

## v0.7.0+ — deliberately not now

- **Email ingestion for GSC notifications.** Agreed with the owner 2026-08-30: not in
  this plugin. If built, it belongs in a **separate Gmail plugin** that captures
  GSC mail and exposes it, which this plugin can then read cross-plugin with the
  usual `linked: false` graceful degradation.
- **Hourly freshness** (`HOUR` + `HOURLY_ALL`) — a "today so far" panel that
  sidesteps the 2-day lag. Cheap; sequence after alerts.
- **query × page pairing** — still deferred, still the row-count risk. Would
  unlock cannibalisation detection.

---

## Deferred — not in v0.1.0

Recorded so they don't get silently dropped or silently added:

- **`query × page` pairing** ("which page ranks for query X"). Needs a fifth table with a per-day row cap; the row count is the risk. Revisit once v0.1.0's real volumes are observed in production.
- **Branded vs non-branded split** (the old plugin's Branded dashboard). Needs a per-property brand-terms setting; belongs with a settings surface that doesn't exist yet.
- **Alerts** (traffic drop, position spike, zero impressions). The old plugin declared these in a 1Engine `alerts:` block that current core doesn't consume. Would need to be built as plugin-side checks.
- **Search appearance / search type dimensions** (`searchAppearance`, `type: image|video|news|discover`). Straightforward to add as another grain once the base is proven.
- **Sitemaps and URL Inspection APIs.** Different endpoints, different quota model.

---

<!--
Template for subsequent versions — copy-paste and fill in:

### vX.Y.Z — <one-line summary>

**Ticket.** What's broken / what's missing. Cite specific evidence (error
message, log entry, file:line). Why this needs fixing now vs later.

**Plan.**
1. First step.
2. Second step.

**Test plan.** Use the template from `docs/11-verification-spec.md`.

- [ ] `git ls-remote --tags origin` shows the new tag (not just local)
- [ ] `plugin.yaml` `version:` matches the tag
- [ ] `scripts/smoke-test.sh` passes
- [ ] `scripts/preflight.sh` passes
- [ ] Operator-visible check 1 (specific to this version's change)
- [ ] No browser console errors

**CHANGELOG stub.**
\```
### Fixed/Added/Changed — vX.Y.Z: <summary>
- Bullet 1
\```
-->

## v0.17.1 — say what v0.17.0 added, where a new reader looks first

**Ticket.** v0.17.0 brought Google's AI figures in with the sync and
recognised social profiles, but the top of the README still opens as it did
before, and the two columns the release added to `gsc_sites` (`platform`,
`handle`) have no description in `semantics.yaml` (the semantic score script
lists both).

**Plan.**

1. README opening: name the AI figures and social profiles, and add
   "Switching a social profile on" under step 4.
2. `semantics.yaml`: describe `gsc_sites.platform` and `gsc_sites.handle`,
   and say that `site_type` can be "platform".
3. `plugin.yaml`: version 0.17.1, and the short description names the AI
   figures. No code, no migration, no widget change.

**Test plan.** Semantic score script reports 166/166 columns described;
smoke test, manifest validation and preflight pass. Nothing to check in a
browser: no page changes.

---

## v0.18.0 — Sections: which part of the site moved, and was it one page or many

**Ticket.** The Overview says clicks or impressions rose or fell, and lists
four pages either way. It cannot say which *part* of a site moved, or whether
a rise was one page spiking or every page of a kind lifting together. Nothing
in the plugin knows what kind of page an address is: `gsc_page_daily` holds
one row per address. An owner updating a site by template (every review,
every listing) needs the answer per kind of page, then per page inside it.
On a site of a few thousand pages a doubling of impressions was traced by
hand to one kind of page, with five pages carrying under half of it and two
other kinds falling at the same time; none of that is visible today.

**Plan.**

1. **Migration `009_v0180_sections`** (and its down file), both tables
   declared in `plugin.yaml`:
   - `gsc_sections`: per website, a name and a pattern (Postgres `~*`,
     checked by Postgres) matched against the page address, an order, and
     on/off.
   - `gsc_section_daily`: website × day × section, with pages, clicks,
     impressions and position weighted by impressions. Rebuilt after every
     sync for the days written, and in full for a website whenever its
     sections change.
2. **First match wins.** A page belongs to the first section, in order, whose
   pattern matches. A built-in "Other" section takes the rest, so sections
   never overlap and always add up to the page total. This is the opposite
   of query segments, which overlap on purpose, and is why sections are their
   own tables.
3. **`src/google_search_console_sections.py`**, same shape as the changes
   module: writes (save, delete, reorder), a preview that saves nothing, and
   `build_sections` for the page. The reading of each section is a pure
   function over per-page figures, so it is tested without a database:
   - this period against the one before, for clicks or impressions;
   - pages now and before; how many rose, fell, are new, are gone;
   - the share of the gain (or loss) carried by the top page and the top
     five, and the typical page's change (the median);
   - one sentence: "One page", "A few pages", "Across the section", "Steady"
     or "New".
4. **Inside a section**: the pages that gained most and lost most, with
   before and after, position, and the likely reason (the Overview's
   `reason_for`). And the same two lists across the whole website, each page
   tagged with its section.
5. **Suggested sections** from the first folder of stored addresses, for a
   website that has none, so the first section is one click.
6. **Routes** under `/sections`; none on a suffix core serves. **Explorer**
   gains a section filter on pages.
7. **Widget `GscSections`** and a **Sections** tab. A plain SQL table under
   it shows the same totals before the widgets are trusted.
8. `semantics.yaml`, the `datasets:` block, one eval question, README,
   CHANGELOG, `tests/test_sections.py`.

**Not in this version.**
- A switch between clicks and impressions on the Overview's Top searches and
  "Pages that moved most". Next.
- Assigning pages to a section from a list of addresses, for kinds of page
  an address cannot tell apart. Later.
- Searches per section. `gsc_query_page` holds one 90-day window, not a
  history, so it cannot be compared period against period.

**Checked against Google, 22 December 2026 (do not re-derive).** Sending a
search pattern to Google as a filter (`dimensionFilterGroups`,
`includingRegex`) returns exactly the rows already stored that match it, on
days under and at Google's 5,000-row ceiling for one day. A filtered fetch
adds nothing to query segments.

**Test plan.** `tests/test_sections.py` with and without `GSC_TEST_DSN`;
every other test file still passes; typecheck, build and the three bundle
checks; smoke test, manifest validation, preflight. Then, on a running
instance, in a browser:

- [ ] Sections tab on a website with none: suggestions listed; adding one
      shows what it matches before saving.
- [ ] With two sections: the rows and "Other" add up to the page total.
- [ ] Switching Clicks / Impressions and 28 days / 3 months changes every
      figure, line and sentence.
- [ ] Opening a section lists its biggest gains and losses; a page link opens
      the page.
- [ ] Moving a section up, turning it off, editing its pattern and deleting
      it each re-assign pages across the whole stored history.
- [ ] A pattern Postgres refuses is refused with its message.
- [ ] After a sync the newest day is in every section.
- [ ] Explorer, pages: the section filter narrows the list.
- [ ] No errors in the browser console.

---

## v0.18.1 — Onboarding: pick countries from a list, not by typing a code

**Ticket.** "Which countries matter?" takes free text and wants ISO 3166-1
alpha-3 codes. An owner typed country names ("canada", "united states"); the
chips were accepted in the browser and the whole answer was refused at Save
with "'canada' is not a country code", after eighteen had been entered. Two
more traps in the same question: a two-letter code ("ca") passes the check
(`^[a-z]{2,3}$`) but never matches stored data, which is alpha-3, so the
markets alert built on this answer stays empty without saying why; and the
limit of 12 is only reported at Save.

**Plan.**

1. `src/google_search_console_countries.py`: the country list (alpha-3,
   name, alpha-2, other names), generated once from the names the Overview
   map already uses (`widget/world_map.ts`) and the ISO 3166-1 table, with
   `find_country(text)` taking a code of either length or a name.
2. Engine: a `code` item is stored as the alpha-3 code `find_country` gives,
   so "Canada", "ca" and "CAN" all become `can`; anything else is refused by
   name. Questions with `item: code` carry the list as `options`. The brief
   and the suggestions say the country's name.
3. Widget: for a `code` list the box searches the list by name or code and
   offers matches to click; Enter takes the first. Nothing typed is added as
   it stands. Chips show the name. The count against the limit is shown and
   adding stops at the limit.
4. `onboarding.yaml`: the limit goes from 12 to 30.

No migration: answers are stored as before. An answer saved earlier with a
two-letter code is shown as typed and becomes alpha-3 the next time the
question is saved.

**Test plan.** `tests/test_onboarding.py`: names, both code lengths and
other names resolve; unknown text is refused; the Python list has the same
codes and names as `widget/world_map.ts`; suggestions and the brief carry
names. In a browser: typing "can" offers Canada; clicking adds a "Canada"
chip; typing "zzzz" offers nothing and Enter adds nothing; a suggested
country adds by click; Save succeeds; the chips survive a reload; the 31st
country cannot be added.

---

## v0.19.0 — Sections: which section turns impressions into clicks

**Ticket.** The Sections tab shows clicks or impressions per section, never
both together. An owner cannot see that one kind of page is shown often and
rarely clicked while another is clicked four times as readily, which is the
first thing a hand-written search report says ("hubs 1.44%, listings 0.33%").
Nor can they tell whether a section's click-through moved because it ranks
differently or for some other reason. Every figure needed is already
returned by `/sections` (`now` and `before` hold clicks, impressions, CTR and
position); nothing new is read or stored.

**Plan.**

1. `google_search_console_sections.py`, pure functions:
   `click_rate_reading(now, before)` gives one sentence on a section's
   click-through against the period before, and says whether position moved
   with it (less than one place counts as the same position). No sentence
   under 500 impressions in either period; "no clear change" when the
   difference is within what chance gives (two-proportion test, 95%).
   `converting(sections)` names the section with the highest and the lowest
   click-through among those with 500 impressions or more.
2. `summarise` carries `click_rate`; `build_sections` carries `converting`;
   a page in a list carries its click-through for both periods.
3. Widget: Click-through and Position columns in "Section by section", each
   with the figure before; the click-through sentence under "What happened";
   the converting sentence under the table's heading; click-through in the
   page lists.

No migration, no new route, no change to what the sync does.

**Not in this version.** Click-through on the same page and search at the
same position (the stricter test), and tying a change to a title edit: both
need the page-and-search table and a record of titles, and come next.

**Test plan.** `tests/test_sections.py`, pure: each of the six readings
(rose or fell; same position, with position, against position), "no clear
change", nothing under the floor, nothing without a period before; the
converting sentence with two or more sections and none with fewer. Database:
`/sections` carries `click_rate` per section and `converting`. In a browser:
the two columns show now and before; the sentence appears under "What
happened"; the converting line names two sections; with one section it is
absent; the page lists show click-through; the table scrolls sideways on a
narrow window without breaking.

