# Changelog

All notable changes to this plugin are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.19.0] — Sections: which section turns impressions into clicks

### Added

- **Click-through and position for every section**, beside the figure for
  the period before, whichever of clicks or impressions is being shown.
- **Which section converts.** One line names the section that turns the
  largest share of impressions into clicks, and the one that turns the
  smallest.
- **Did click-through move, and did ranking explain it.** Each section says
  whether its click-through rose or fell, and whether position moved with
  it: "at about the same position, so ranking does not explain it", "as
  position improved", or "although position improved". A difference chance
  could produce is called no clear change, and sections under 500
  impressions say nothing.
- **Click-through in the page lists**, before and now.

## [0.18.1] — Onboarding: pick countries from a list

### Changed

- **"Which countries matter?" is a search box over a list of countries.**
  Type part of a name or a code and click a match; nothing can be added that
  is not a country. Chips, suggestions and the brief show the country's name.
- **Names and two-letter codes are understood.** "Canada", "ca" and "CAN"
  are all stored as `can`, including through the API.
- **Up to 30 countries**, not 12, and the count is shown as you add.

### Fixed

- A two-letter code was accepted and then never matched any data, which left
  the markets alert empty. An answer saved that way is corrected the next
  time the question is saved.

## [0.18.0] — Sections: which part of the site moved, and was it one page or many

After updating, restart the API so the new routes are in every worker, and
trust the plugin's widgets again if asked. Nothing is fetched from Google
for this: it reads the pages already stored.

### Added

- **A Sections tab.** Group a website's pages by a piece of their address
  (blog, reviews, listings) and see, for clicks or impressions over 28 days
  or 3 months against the period before, what each section did: the total,
  the change, a line per day, the number of pages, and how many rose, fell,
  are new or are gone. A page goes to the first section that matches it and
  the rest are "Other", so sections add up to the website's page total.
- **One page or many.** Each section carries one sentence: one page is half
  the gain or more, a few pages are, or the change is across the section,
  with the typical page's change. A steady total with pages going both ways
  inside it is called out.
- **Inside a section.** Select one for the pages that gained most and lost
  most, with before, now, position and the likely reason. The same two lists
  are given across the whole website, each page with its section.
- **Suggested sections.** The folders your addresses start with are offered
  as ready-made sections; the form shows what a pattern matches before
  anything is saved.
- **A Section filter in the Explorer**, for pages of a website that has
  sections.
- Two tables, `gsc_sections` and `gsc_section_daily` (migration 009), kept
  up to date by the sync, for the Data Explorer, alerts and agents.

## [0.17.1] — What 0.17.0 added, said up front

No change to what the plugin does. Nothing to do after updating.

### Changed

- The README now opens with what v0.17.0 added, and says how to switch a
  social profile on (Properties tab, the profile's Off button).
- `semantics.yaml` describes the two columns v0.17.0 added to `gsc_sites`
  (`platform`, `handle`), so an agent reading the data knows a social profile
  is not a website.

## [0.17.0] — Google's AI figures arrive with the sync

Google opened two things in its Search Console API on 9 December 2026. This
release uses both. Neither has been run against Google yet: the first sync
after the update is the first live run, and a refusal from Google is logged
without costing the rest of the sync.

### Added

- **Google's AI figures without an upload.** Times shown in AI Overviews, AI
  Mode and Discover's AI features, and the clicks from them, now come with
  each sync. The first syncs after the update also fetch the days back to
  18 May 2026, the earliest Google offers. Google gives no average position
  and no list of searches for these figures.
- **Pages Google's AI shows, by day.** The list on AI & Surfaces now covers
  the last 28 days and is refreshed by every sync. Before, it was one total
  over whatever dates your last uploaded file covered.
- **Social profiles.** A YouTube, Instagram, TikTok or X profile verified in
  Search Console is now recognised and named as such on the Properties tab.
  It arrives switched off, so its figures are never added into your website
  totals unless you switch it on.

### Changed

- The reminders to upload the Generative AI report (Overview, AI & Surfaces,
  the stale-upload alert and insight, the context score) stop for a website
  whose AI figures arrive with the sync. Uploading still works and is still
  the only way to hold days before 18 May 2026.
- An uploaded day no longer replaces a day already fetched from Google.

## [0.16.1] — A new update address

### Changed

- The plugin now looks for its updates at
  `https://github.com/nousviz/plugin-google-search-console`, its public home.
  Nothing else changes. Take this update before any later one: installs still
  on 0.16.0 or earlier look at the old address.

## [0.16.0] — Connect your data

### Added

- **Connect your Search Console data**: a guide at the top of the Overview on
  a new install. Five numbered steps, from creating a key in Google Cloud to
  the first sync, each ticked as the plugin sees it done and each with a link
  to the page where it is done. Once your key is saved, step 3 shows the
  address to add in Search Console, with a Copy button. The guide goes away
  when data is flowing; an install that already has data never sees it.

### Changed

- The setup steps in the README, on the plugin's About page and on the
  Settings tab now use the same five steps in the same order and plainer
  words. The key is saved before access is granted, so the plugin can show
  you the address to paste.

## [0.15.0] — A map, sparklines, and pages you can open

The Overview's country chart and its table of top searches are redrawn inside
the page's own widget, so both now follow the website and the period you pick.

### Added

- **Where your clicks come from.** A world map shaded by clicks, with the top
  countries listed beside it by name: clicks, share of all clicks and the
  change against the period before. Switch the shading to "Change" to see
  where you grew (green) and where you fell (red). Point at a country for its
  figures. Countries too small to see on a world map are drawn as dots.
- **Top searches** now shows, for each search, a line of its clicks over the
  period, a bar against your biggest search, the change against the period
  before, and whether its position moved up or down. Brand searches are
  tagged. Ten are shown; "Show all 25" opens the rest.
- **Pages that moved most**: each page is now a link that opens it in a new
  tab.

### Removed

- "Clicks by property (28d)": the "By website" table above it already carries
  the same figures.
- "Clicks by device (28d)". Device is still a filter in the Explorer.
- "Top countries by clicks (28d)" and "Top queries (28d)" as separate panels:
  the map and "Top searches" replace them.

## [0.14.0] — Your context, and what each page is worth

### Added

- **Your context** on the Overview: one score out of 100 for what only you
  can add, and the five things it is made of, twenty points each: brand
  terms, money pages, changes logged, Google's AI report, and the value of a
  click. Each row says what is there, what is missing and links to where it
  is added. It replaces the "What you have told us" figure; the goal and the
  count of onboarding questions answered stay in the same panel.
- **What is a click worth?**, a ninth onboarding question: a page and what a
  click on it would cost to buy, in your own currency. Write `all` as the
  page for a value that applies to every page without its own.
- **What each page is worth** on the Opportunities tab: your most-clicked
  pages of the last 28 days, each with its value of a click and what those
  clicks are worth. Pages with no value say so and link to where to add one.

### Changed

- The onboarding weights were reshuffled to make room for the ninth
  question ("What is this website for?" and "What happened" are now worth 10
  each). A website's onboarding figure can move by a few points.

## [0.13.0] — Each search with its page

### Added

- **Supporting topics** on the Opportunities tab: searches Google already
  ties to one of your main pages, where that page ranks at 50 or worse
  because it does not answer them. Each is a supporting post waiting to be
  written and linked back to the page.
- **Pages competing for the same search** on the Changes tab: searches where
  two of your pages both get clicks, with each page's share. It only matters
  when both pages answer the same need; if they do, merge them or point one
  at the other.
- Both come from one new thing the sync fetches: each search together with
  the page Google showed for it, over the last 90 days. It is one set of
  rows per website, replaced on every sync, so it adds two requests to a
  sync and does not grow over time. The lists fill in after the first sync
  on this version.

## [0.12.0] — The AI page

The AI & Surfaces tab now opens with a page of its own, as the Overview,
Opportunities and Changes tabs do. The tables that were there stay below it.

### Added

- **Google's AI answers against all search.** One chart, weekly, both lines
  set to 100 in the same week so their growth can be compared. The AI line is
  Google's own count from the report you import; the line under the chart
  says when that was last done and what it covers.
- **Four figures that line up**: times shown in Google's AI answers, clicks
  from them (with the click rate next to all search's), searches that read
  like prompts, and the share of impressions Google hides.
- **Searches that read like prompts, in six groups**, each with its biggest
  examples: long spoken-style searches, follow-up replies, instructions to an
  assistant, questions, comparisons, and likely tracking tools (long searches
  repeated about the same number of times every day and never clicked:
  software checking AI answers, not people).
- **Pages Google's AI shows.** For each page in the imported report: how much
  of its visibility now happens inside an AI answer, its clicks against a
  year earlier, and a one-line reading such as "read inside the AI answer
  instead of visited" or "not an AI effect: ranking fell".
- **What this page cannot show**, said on the page: which searches were AI,
  the searches Google hides, and other assistants.

## [0.11.2] — Fix: the history strip said "everything" one day early

### Fixed

- **"Everything Google still has is stored" could be shown while the newest
  day was missing.** The headline only checked older days. It now also
  checks the recent end: it names the newest day stored, says "stored up to"
  that day when the plugin is a day or two behind (normal between a day
  finishing at Google and the next sync), and turns amber when it is further
  behind than that, which means syncs are not running.

## [0.11.1] — Fix: the nightly sync fetched no new days

### Fixed

- **After its first successful sync, the plugin stopped fetching new days.**
  Every later run, scheduled or manual, skipped the daily fetch: no new day,
  and no refresh of the last few days that Google is still revising. A
  website switched on after that first success never synced at all. NousViz
  hands each run the time of the last successful sync, and the plugin took
  that as the date to start from, which is always later than the newest day
  Google has finished. That value can now only make a run fetch more, never
  less. Nothing is lost: the next sync after updating picks up from the last
  stored day.

### Changed

- The README's pace for fetching older history is now the measured one: 395
  days in 29 minutes on a live install, so 16 months usually fits in a single
  run.

## [0.11.0] — Alerts and insights that know what matters

### Added

- **Six ready-made alerts.** In Alerts, New alert, pick one and set how big
  a move you want to hear about, how often to check and where to send it:
  clicks per website, non-brand clicks per website, average position per
  website, clicks to each of your money pages, clicks from each of your
  markets, and the age of each uploaded report. The money-page and market
  alerts use your onboarding answers.
- **They allow for Google's two-day delay.** Every period is shifted back two
  days, so "yesterday" means the newest day Google has finished, not a day
  with no data yet.
- **Seven new insight cards**: one search dominates a position, next year's
  searches are ahead of this year's, a logged change now has its 28 days,
  pages are down on last year, an upload has gone stale, older history is
  still to fetch, and a website has no onboarding answers.
- **Alerts you can switch on**, listed on the Onboarding tab with what each
  one needs and a link to where they are switched on.

### Fixed

- **AI & Surfaces: the numbers in the tiles did not line up.** The tab had
  eight tiles whose labels were whole sentences. A tile is only a label and a
  number, so each label wrapped to a different number of lines and pushed its
  number to a different height. There are now four tiles with short labels
  (Google AI impressions and clicks, LLM-style impressions and clicks). The
  other four figures, and the explanations that were squeezed into labels,
  are in a table underneath: "The same 28 days, explained".

## [0.10.0] — Onboarding: tell the plugin about the website

### Added

- **A new Onboarding tab.** Eight short questions per website, all optional,
  that only you can answer: what the site is for, how it earns, what you want
  from search, which pages earn the money, which countries matter, your brand
  terms, what happened and when, and who you compete with.
- **Pre-filled where the data allows.** Money pages are suggested from your
  top pages, markets from your traffic by country, and events from the weeks
  where clicks jumped or fell: "clicks fell 34% in the week of 9 March: do
  you know why?"
- **Each answer changes something.** Events become markers on the Overview
  chart. A goal becomes a progress line on the Overview. Every question says
  what its answer is used for.
- **A brief for agents.** The answers are assembled into one short text per
  website that an agent can read before it looks at the numbers, so it knows
  what matters to you.
- **A score out of 100** for how much of this you have filled in, shown on
  the Onboarding tab and the Overview.

## [0.9.0] — Changes: did it work?

### Added

- **A new Changes tab.** Note what you changed on a page and when (title and
  description, content, images, internal links, structured data, something
  else). The plugin compares the 28 days before with the 28 days after:
  clicks a day, click rate and position, the days drawn with the date
  marked, a result and a one-line reading of the likely cause.
- **An honest "no clear change".** A difference smaller than 10%, or smaller
  than that page's own week-to-week swing, is reported as no clear change
  rather than as a win or a loss. A change less than 28 days old reads "too
  early" and says how many days are in.
- **Pages losing clicks.** The last three months against the same three
  months a year earlier, which takes the season out, with which of three
  things happened (ranking fell, fewer people searching, seen as often but
  clicked less) and what to do about each.
- **Your changes on the Overview chart**, as markers beside Google's counting
  changes.

## [0.8.0] — Opportunities: where the next clicks are

### Added

- **A new Opportunities tab**, after Overview. Everything on it uses data you
  already have, and non-brand searches only.
- **Clicks you are missing.** Searches where you already rank but are clicked
  less than your own site's usual rate for that position, with the clicks
  that costs each month. A better title or description is the usual fix, and
  it needs no change in ranking. Two filters narrow it: position 10 or
  better, and click rate 1% or lower.
- **Your click rate at each position**, 1 to 10, worked out from your own
  searches rather than an industry average.
- **Close to the top.** Searches at positions 4 to 20, how far each moved in
  28 days, and what position 3 would bring at your own click rate.
- **Topics you do not cover yet.** Searches whose best position in everything
  stored is 30 or worse, and searches asking for a PDF.
- **The year in the search.** Weekly impressions for searches naming this
  year and next year, the week next year overtakes, and the next-year
  searches to update pages for.

## [0.7.0] — An Overview that says what you hold and what to trust

### Added

- **History strip.** The top of the Overview shows, for each kind of data,
  how much of Google's 16 months is stored and how many older days are still
  to fetch.
- **Reports you have to upload.** Google does not offer four reports through
  its API: Generative AI, crawl stats, page indexing and latest links. The
  Overview now lists them with what each one feeds, how far the last upload
  reaches, whether it is behind, and where in Search Console to download it.
- **One chart, four numbers.** Clicks, impressions, CTR and average position
  are tiles that also choose what the chart shows, for 28 days, 3 months or
  16 months, with the same days last year alongside and a read-out on hover.
- **Notes on what not to compare.** Where the period, or last year's, runs
  across a change in how Google counts, the chart marks it and a note says
  what was affected and where that is documented. A caution appears beside
  year-on-year impressions, CTR and position when last year falls inside
  Google's impressions logging error (13 May 2025 to 27 Apr 2026).
- **Brand against non-brand, year on year.** Three months against the same
  three months last year, once a year of history is stored.
- **How much Google lets you see.** The share of clicks that come from
  searches Google names.
- **Pages that moved most.** The biggest gains and losses in clicks against
  the previous period, each with the likely reason: position, demand or
  click rate.

### Changed

- The eight tiles, five line charts and the website picker at the top of the
  Overview are replaced by the above. The tables below them are unchanged.

### Fixed

- The plugin's description of its own data said history stops at the
  first-sync window. Since v0.6.0 it reaches back 16 months.

## [0.6.0] — Keep everything Google still has

Search Console serves 16 months and drops the oldest day every night. Until
now the plugin stored the first-sync window (90 days by default) and could
never reach further back. It now fetches the rest and tells you how far it
has got.

### Added

- **Full history.** After each normal sync the plugin fetches the days older
  than what it holds, oldest first, because those are the days about to
  disappear. It works for up to an hour per run and shares that hour between
  properties; the next run carries on where it stopped. An hour is about 200
  days for one property, so a property that holds 90 days needs about two
  runs. Switch it off with the new **Full history** setting if you only want
  the recent window.
- **Properties tab shows how complete your history is.** Each property says
  "all of Google's history stored", "N older days to fetch" or "history
  off", and shows the live date while older days are being fetched. The
  "Stored history per property" table gains History and Older days left.

### Changed

- **Backfill days** now means how much recent data a newly enabled property
  gets first, so dashboards fill within minutes. The older days follow.
- A sync run now ends normally when its hour of history work is used up,
  instead of running until the worker stops it.

## [0.5.5] — Fix: sync froze mid-backfill once httpx had logged ~64KB

### Fixed

- **Backfills froze after ~350 Google requests (~50 days), permanently.**
  httpx logs one INFO line per request to stderr; the jobs-worker runs sync
  subprocesses with a stderr pipe nothing drains, so once the OS pipe buffer
  (~64KB) filled, the next log write blocked forever — mid-day, immune to
  Cancel (the cancellation check never runs), holding the worker's single
  lane so every other plugin's run queued behind it. Diagnosed live with
  py-spy: `StreamHandler.emit` under `Client._send_single_request`, heartbeat
  fresh (the worker's liveness probe, not the plugin's), zero DB activity.
  This was the actual cause of every "Sync timed out" / "Worker died
  mid-run" on long backfills. The sync script now silences the `httpx` and
  `httpcore` loggers to WARNING — everything worth keeping already goes to
  the database via `log_event`. The underlying worker bug (undrained
  subprocess pipes) is filed against core; this fix makes the plugin immune
  regardless.

## [0.5.4] — First-sync visibility: live backfill progress, named identity, saner defaults

A first backfill is ~10–15 minutes per property (Google's rate limit ×
90 days × 7 report types), and until now the UI spent those minutes looking
broken: "Last sync: never" while data was landing, a success toast that never
said *which* service account connected, and every discovered property enabled
at once. All three fixed; no schema changes.

### Added

- **Live sync state on the Properties tab.** `GET /properties` now returns
  `active_run` (the in-flight `job_runs` row with its heartbeat progress).
  While a run is in flight the table refreshes itself every 10s: the property
  being fetched shows "syncing now · backfilling \<date\>", enabled-but-
  unstamped properties show "backfill in progress · data to \<date\>" or
  "queued", and the header names the run and sets the ~10–15 min/property
  expectation.
- **README: "First sync: what to expect"** — timings, the
  "never-with-growing-Days-stored means working" explanation, interruption
  safety, and the advice to enable large portfolios a few properties at a
  time.

### Changed

- **Test connection success toast names the identity**: "Connected as
  \<client_email\> — N properties found." The wrong-service-account mistake
  (key from robot A, Search Console grant given to robot B) previously
  produced a success toast that hid exactly the fact needed to spot it. When
  zero properties are enabled, the toast also points at the Properties tab.
- **Discovery no longer auto-enables large portfolios.** New properties
  arrive enabled only when the key sees ≤ 3 properties in total
  (`MAX_AUTO_ENABLED`); beyond that they arrive switched off and the operator
  opts in. Existing rows are never touched — discovery still never re-enables
  what an operator disabled.

## [0.5.3] — Fix: log_event called with the wrong signature after imports

### Fixed

- **POST /import could return 500 after a fully successful import** —
  `run_import` called `log_event("gsc_import", {...})`, violating the SDK
  signature `log_event(level, message, detail)`. The import itself committed
  (the data was fine); only the success response was poisoned. Found by a
  full SDK-conformance audit of every `nousviz_sdk` call site against
  `sdk-surface.md` — which now reports the plugin clean: db, logging,
  credentials, settings, hooks, jobs and sync all match the documented
  contracts.

### Operator notes

- No schema changes. Update the plugin and restart the API process.

## [0.5.2] — Fix: DictCursor is a wrapper, not a cursor factory

### Fixed

- **GET /imports still 500ed after 0.5.1** (`TypeError: DictCursor.__init__()
  takes 2 positional arguments but 3 were given`, routes.py:911). Second half
  of the same lesson: the host SDK's `DictCursor` wraps a plain cursor
  (`DictCursor(conn.cursor())`) — it is not a psycopg2 `cursor_factory`.
  All three import call sites now use the exact pattern every proven module
  uses, and the test stub's DictCursor is a one-argument wrapper, so
  factory-style misuse now fails in tests the same way it fails in
  production.

### Operator notes

- No schema changes. Update the plugin, then restart the API process.

## [0.5.1] — Fix: Imports endpoints crashed on the real host SDK

### Fixed

- **GET /imports and POST /import returned 500** (`AttributeError:
  '_GeneratorContextManager' object has no attribute 'cursor'`). The host
  SDK's `get_pg_conn()` is a context manager — every other module in this
  plugin uses `with get_pg_conn() as conn:` — but the three 0.5.0 import
  functions called it bare. The 0.5.0 test stub returned a raw connection,
  which is why tests passed and production didn't; the stub now mirrors the
  SDK's context-manager contract so this class of bug fails in tests.

### Operator notes

- No schema changes. Upgrade the plugin and restart the API process
  (`pm2 restart api`) so the fixed route module loads.

## [0.5.0] — Import the reports the API doesn't have

### Added

- **Drag-and-drop import** (new *Imports* tab): drop Search Console's UI
  exports — zip files exactly as Google hands them out, or bare CSVs — and the
  plugin detects the report, parses the dates out of the rows, and upserts.
  Re-importing an overlapping export deduplicates instead of duplicating, so
  "Last 3 months, monthly" is a safe habit. Four reports supported:
  - **Generative AI features** (the AI Overviews / AI Mode report that is
    *not in the API*): daily clicks/impressions/CTR → `gsc_genai_daily`,
    plus the export's top-pages aggregate as dated snapshots →
    `gsc_genai_pages`.
  - **Crawl stats**: daily crawl requests, download bytes and average
    response time → `gsc_crawl_daily`.
  - **Page indexing (Coverage)**: daily indexed / not-indexed counts →
    `gsc_coverage_daily` (early rows Google leaves blank stay NULL).
  - **Latest links**: linking page + last-crawled date → `gsc_links_latest`.
- **Google-attributed AI on the AI & Surfaces tab**: imported Generative AI
  numbers rendered next to the regex segments — Google's own attribution
  beside the heuristic, finally comparable.
- **Import log** (`gsc_imports`): every import records the report kind, file,
  row count and date range; shown on the Imports tab.
- The report kind is detected from the file's own headers and zip members —
  the filename only pre-selects the property, which the operator confirms in
  a dropdown before anything is written.
- Uploads are bounded: zip members must be CSVs, with caps on member count
  and uncompressed size; files are parsed in memory and never written to disk.

### Changed

- `frontend:` declares `trusted: false` / `needs_consent: true`, matching the
  authoring-kit skeleton (B96).
- `semantics.yaml` / `datasets:` extended to the six new tables; the
  `not_in_this_data` entry for the Generative AI report now says "unless
  imported" instead of a flat no.

### Operator notes

- Run migrations after upgrading (adds 6 tables; no changes to existing ones).
- Export cadence that works: Generative AI monthly (1st of the month, "Last
  3 months"), Crawl stats and Page indexing monthly, Links quarterly.
- The Generative AI export's Pages/Countries/Devices sheets carry no dates —
  they are stored as snapshots keyed by import date (Pages) or skipped
  (Countries/Devices, low value).

## [0.4.1] — Semantic layer: the data explains itself

### Added

- **`datasets:` block in `plugin.yaml`** — every one of the 12 tables now
  carries a label, a `semantic_type` (fact / dimension / internal) and a
  description; the nine fact tables add agent notes (grain, what to sum, what
  never to average, which joins apply). Core merges this onto the catalog, so
  agents and the catalog UI read the same meaning.
- **`semantics.yaml`** — the single source of meaning: every created column
  described (shared metric columns once, table-specific columns per table),
  metric definitions with sources and formulas (CTR and average position are
  ratios of sums / impression-weighted — never averages of averages), and the
  five context sections: `entities`, `rules`, `glossary`, `sensitive`,
  `not_in_this_data` (the last names what this data cannot answer, including
  Google's UI-only Generative AI report).
- **`insights.yaml`** — six scored insight cards (LLM-style CTR gap,
  zero-click queries, striking-distance movers, branded-share shifts, visual
  search growth, appearance swings), all `fallback_empty: true`, written to
  the `queries:` schema core v1.0.x reads.
- **`evals/questions.yaml`** — eight evaluation questions with key points, the
  test an agent on this data should pass.

### Changed

- Version bumped to 0.4.1. No schema changes, no migration to run, no sync
  behaviour changes — this release is entirely prose, YAML and read-only SQL.

### Operator notes

- Semantic score (scripts/semantic-score.py from the authoring kit, D17
  rubric) rises from 0/100 to the high nineties.
- The segments Settings UI remains planned; segments stay editable via the
  `/segments` API routes.

## [0.4.0] — AI search surfaces, query segments, Google's branded split, hourly history

### Added

- **Query Segments — find your AI traffic.** Named regular expressions classify
  every stored query into segments, with daily totals you can trend over time.
  Six presets ship built in, tuned to the signals the SEO community uses to
  spot AI-originated searches (AI Mode, ChatGPT search, Gemini):
  - *LLM-style (high confidence)* — strong artifacts: trailing question marks,
    "i'm looking for…", "my location is…", "can you recommend…", 8+ word queries.
  - *Questions*, *Long-tail (8+ words)*, *First-person*, *Prompt verbs*
    (compare/list/explain…), and *Comparisons* (vs, difference between, …).
  - Segments are editable and you can add your own (`GET/POST/DELETE
    /segments`); patterns are validated by Postgres — the engine that runs
    them — just like brand patterns. Editing a pattern reclassifies all stored
    history immediately, no re-download.
  - Classic AI fingerprint to watch: high impressions, near-zero clicks — the
    AI reads your page, answers the user, and the user never arrives.
- **New "AI & Surfaces" dashboard tab**: segment tiles and trends, the
  zero-click AI fingerprint, visual search, search appearance types, Google's
  branded split alongside yours, and hour-of-day activity.
- **Visual search (web multimodal).** Daily totals for Google Lens, Circle to
  Search, and image uploads in Google Search — the `webMultimodal` search type
  Google added to the API on 2026-11-16. Stored in `gsc_multimodal_daily`.
- **Google's own branded split.** Daily `BRANDED` / `NON_BRANDED` totals from
  the API's `brandedClassification` dimension (data from 2026-02-21, top-level
  properties with sufficient volume only), stored in `gsc_branded_daily` next
  to this plugin's regex-based split so the two can be compared. Properties
  Google excludes simply store no rows; the regex split still covers them.
- **Search appearance breakdown.** Daily rows per appearance type (review
  snippets, product snippets, translated results, video, …) in
  `gsc_appearance_daily` — previously discarded.
- **Hourly history that outlives Google's.** Each sync now also pulls the
  API's hourly data (`HOURLY_ALL`) for the last few days into `gsc_hourly`.
  Google only keeps hourly detail for a short rolling window; this plugin
  accumulates it permanently, enabling hour-of-day and day-of-week views.
- **Regex search in the Explorer.** Prefix the search box with `re:` to search
  queries or pages with a case-insensitive regular expression (e.g.
  `re:^(what|how|why)\y`). Invalid patterns return a clear error. The segment
  filter also accepts any saved segment (`segment=seg:<id>`).

### Changed

- The nightly sync now makes 7 requests per property per day (was 4): totals,
  query, page, device×country, search appearance, Google branded split, and
  visual search — plus one hourly request per property per run. A 90-day
  backfill of 7 properties is ~4,500 requests, still comfortably inside
  Google's quota.
- The plugin version shown by `/health-check` is now read from `plugin.yaml`
  at startup — one place to bump instead of two.

### Operator notes

- Run **Setup / migrations** after upgrading: this release adds six tables
  (`gsc_hourly`, `gsc_appearance_daily`, `gsc_multimodal_daily`,
  `gsc_branded_daily`, `gsc_segments`, `gsc_segment_daily`).
- Segment presets appear on the first Test connection, Refresh properties, or
  sync after upgrading. New data (appearance, multimodal, branded, hourly)
  accumulates from the first sync after upgrading; it is not backfilled for
  days already synced unless you re-run with `--days N`.
- Editing segments currently happens via the API; a Settings UI is planned
  for a follow-up release.

---

## [0.3.0] — Traffic by website, and branded vs non-branded

### Added

- **Branded vs non-branded search traffic.** Every search query is classified
  against a per-website brand pattern, so you can separate people looking for
  you by name from people finding you through search. Non-branded traffic is
  usually the number that tells you whether your SEO is working.
  - Each website starts with a pattern built from its domain — `acmeboots.com`
    starts as `acmeboots`. Edit it on the **Properties** tab to add variants
    (`acmeboots|acme boots`). Regular expressions work, including ones copied
    from Search Console's own query filter.
  - Changing a pattern re-classifies all stored history straight away. No
    re-download from Google.
  - **About the third number.** Search Console hides many individual queries to
    protect searchers' privacy, so branded + non-branded never adds up to your
    total clicks. The rest is shown as **unattributed** rather than quietly
    left out, and the branded share is a share of the clicks Google *does*
    attribute. On one real website that was 32% of its clicks.
- **By website table** on the Overview: clicks, change against the previous
  period, impressions, CTR, average position, and the branded / non-branded /
  unattributed split for every website you sync.
- **Website picker** on the Overview: choose one website — or all of them — and
  see its headline numbers, branded split and daily trend.
- **Branded and non-branded daily trends**, and a branded-share tile.
- **Explorer filter** for All / Branded / Non-branded queries.

### Fixed

- **One website's error no longer stops the others syncing.** Previously only
  errors from Google were handled per website; any other error ended the whole
  sync and every website after it was skipped. Now the failing website is marked
  as failed on the Properties tab and the sync moves on.
- **An interrupted sync keeps its progress.** History is now checkpointed after
  every day instead of after every website, so a sync stopped partway through a
  long backfill picks up where it left off.

---

## [0.2.1] — "Run sync" works without shell access to the server

### Fixed

- **The Run sync button in the page header now works.** On some NousViz
  versions it returned `HTTP 404 — Plugin has no sync script`, because core
  looked for a file literally named `src/sync.py` while this plugin's script
  carries the plugin's name (a requirement, to stop plugins colliding with each
  other). A small launcher at that filename fixes it.

  This matters most if you **can't restart NousViz yourself**. Plugin-shipped
  buttons are registered into whichever server process handled the install, so
  on a multi-process host they can fail intermittently until an administrator
  restarts the API. The page-header Run sync button is part of core itself, is
  present in every process, and now has something to run — so it works whether
  or not anyone can get to a terminal.

  Nothing else changes: the nightly schedule and the Settings-tab buttons are
  unaffected, and the real sync script is unchanged.

---

## [0.2.0] — Sync every property at once with domain-wide delegation

### Added

- **Google Workspace domain-wide delegation.** A new optional *Impersonate user*
  setting lets the service account act as one of your Workspace users and
  inherit **every** Search Console property that user can see — instead of you
  hand-adding the service account as a user on each property, one at a time, and
  remembering to do it again for every new site.

  Set it up once, in Google Workspace Admin → Security → Access and data control
  → API controls → Domain-wide delegation → Add new:

  | Field | Value |
  |---|---|
  | Client ID | the `client_id` from your service account JSON (a long number) |
  | OAuth scopes | `https://www.googleapis.com/auth/webmasters.readonly` |

  Then enter the Workspace user's email in the plugin's *Impersonate user*
  field. From then on, properties added in Search Console appear in the plugin
  by themselves.

  Leave the field empty and nothing changes — the plugin behaves exactly as
  before, seeing only properties the service account was explicitly granted.
  That remains the right choice when the properties belong to clients rather
  than to your own Workspace domain.

- A specific, actionable error when delegation is configured in the plugin but
  not authorised in Workspace. Google's own message for this is
  `unauthorized_client`, which tells you nothing; the plugin now names the exact
  Client ID and scope to authorise, and where to paste them.

### Notes

- Delegation requires **Google Workspace**. It does not work with consumer
  Gmail accounts, and the impersonated user must be in the same Workspace.
- Only the properties that user can see in Search Console become visible. The
  plugin can't grant access it doesn't have.
- Your per-property on/off choices survive — a property you switched off stays
  off even as delegation discovers more.

---

## [0.1.0] — Google Search Console for NousViz

First release. Pulls Search Console performance data into Postgres on a nightly schedule and renders it as an Overview dashboard, an interactive Explorer, and a Properties manager.

### Added

- **One-file credential setup.** Drag in (or paste) the Google service-account JSON key and click Save — that's the whole connection. No `sc-domain:` URLs to type, no OAuth consent screen, no key file to place on the server. The key is stored in NousViz's encrypted credentials table and never written to `.env` or shown in the UI.
- **Automatic property discovery.** The plugin asks Search Console which properties your service account can see and lists them on the **Properties** tab with their permission level. Toggle a property off and it stops syncing; toggle it on and it starts. Newly granted properties appear on the next sync, already enabled.
- **Nightly sync** (03:40 UTC by default) covering four grains per property:
  - daily totals — clicks, impressions, CTR, average position
  - per search query per day
  - per landing page per day
  - per device × country per day

  Each run re-fetches a lookback window (3 days by default) because Search Console back-fills data for roughly two days after the fact. Re-runs are idempotent, so a retry never double-counts.
- **Overview dashboard** — clicks / impressions / CTR / average-position tiles for the last 28 days with prior-period comparisons, daily trend charts, top queries and top pages, a per-property comparison table, and a **striking distance** table (queries ranking 4–20 with real impressions — the ones where a small ranking gain buys the most traffic).
- **Explorer tab** — search, sort, filter and page through queries or landing pages for any enabled property over a chosen date range, with server-side search and CSV-friendly totals.
- **Properties tab** — per-property enable/disable, permission level, row counts, date coverage, last sync result, and a Refresh button that re-reads the property list from Google.
- **Volume controls.** `Backfill days` (default 90) bounds the first sync; `Max rows per day` (default 5,000 per grain) bounds every sync. Search Console returns rows in clicks-descending order, so the cap keeps the rows that matter. Both are editable on the Settings tab.
- **Fresh vs final data.** A `Data state` setting chooses between Google's finalised numbers (default) and its fresher-but-provisional ones.
- Actions: **Test connection**, **Refresh properties**, **Run sync**; a four-step setup checklist; and lifecycle hooks that discover properties as soon as credentials are saved.

### Notes for anyone coming from the 1Engine version of this plugin

- **Storage is Postgres, not ClickHouse**, so the data is stored as four separate rollups rather than one `date × query × page × device × country` table. Every dashboard in the old plugin is still expressible; what's lost is the ability to ask "which page ranked for which query", which is tracked as a follow-up in `PLAN.md`.
- **The credential is no longer a file path in `.env`.** Upload the JSON itself; NousViz encrypts it.
- **Properties are discovered, not configured.** `GSC_SITE_URLS` has no equivalent — the Properties tab replaces it.

### Requirements

- NousViz core **v0.9.5.3+** (manifest-drift reporting, manifest-driven sync script resolution).
- A Google Cloud service account with the Search Console API enabled, added as a user on each property you want to sync. Restricted (read-only) permission is enough.

### Plugin author release checklist (every release)

1. Bump `version:` in `plugin.yaml` to match this CHANGELOG entry's heading.
2. Commit code: `git commit -m "feat/fix: ..."`.
3. Push code: `git push origin main`.
4. **Tag the release**: `git tag -a v0.1.0 -m "v0.1.0 — ..."`.
5. **Push the tag**: `git push origin v0.1.0`. (`git push` alone doesn't push tags.)
6. Only then tell operators to install / Update.

NousViz pulls the latest semver tag — without steps 4+5, install fails with `Plugin not found at tag vX.Y.Z`.

### Operator workflow on first install

- Install plugin → click **Trust this plugin** when the consent banner appears → hard-refresh once.
- Settings tab → drop in the service-account JSON → **Save** → **Test connection** → **Run sync**.
- The setup checklist walks you through all four steps and disappears when they're done.
