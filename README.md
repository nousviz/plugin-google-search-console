# Google Search Console — NousViz plugin

Search Console performance data in NousViz. Drop in a Google service-account
key; the plugin finds every property that account can read and syncs clicks,
impressions, CTR and average position nightly — as daily totals and broken down
by query, landing page, device and country.

Since v0.17.0 the sync also brings in **Google's own AI figures**: how often
your pages were shown in AI Overviews, AI Mode and Discover's AI features, and
the clicks from them, per day and per page, back to 18 May 2026. No upload is
needed. Alongside them: Google's branded split, visual search (Lens, Circle to
Search), hourly history Google discards, and **social profiles** (YouTube,
Instagram, TikTok, X) verified in Search Console.

| | |
|---|---|
| **Slug** | `google-search-console` |
| **Storage** | Postgres (24 tables, `gsc_` prefix) |
| **Schedule** | Nightly, 03:40 UTC |
| **Minimum core** | NousViz v0.9.5.3 |
| **Runtime deps** | none beyond the host's `httpx` + `cryptography` |

---

## Connect your data

Five steps, about ten minutes, done once. On a new install the **Overview**
tab shows the same five steps, ticks each one as the plugin sees it done, and
links to the page where it is done.

You need to be an owner of the websites in Search Console, or have an owner
do step 3 for you.

### Before you start: install the plugin

1. Install the plugin from its repository URL.
2. **Restart the API on the host** — `pm2 restart` whichever process runs
   gunicorn (`nousviz-api`). Core runs two gunicorn workers; installing
   registers this plugin's routes into only the worker that served the install
   request, so until you restart, roughly half of all calls to
   `/api/plugins/google-search-console/*` return **404** — including the
   Test connection and Run sync buttons. Same family as gotcha G-9.
3. Click **Trust this plugin** when the banner appears, then hard-refresh once
   — plugin-shipped React components only load after trust. If no banner
   appears, see "Known issues" below.

### 1. Create a key in Google Cloud

Google calls this a **service account**: a login made for this plugin alone.
It can only read, and only the websites you add it to in step 3. It costs
nothing.

In [Google Cloud Console](https://console.cloud.google.com/):

1. Pick a project, or create one.
2. **APIs & Services → Library** → enable the
   [Google Search Console API](https://console.cloud.google.com/apis/library/searchconsole.googleapis.com).
3. **IAM & Admin → [Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts)
   → Create service account**. Name it something you'll recognise later
   (`nousviz-gsc`); no project roles are needed, and the optional steps can be
   skipped.
4. Open the account → **Keys → Add key → Create new key → JSON**. A `.json`
   file downloads. That file is the key; treat it like a password.

### 2. Give the key to the plugin

**Settings** tab → drag the `.json` file onto **Service account JSON key** (or
paste its contents) → **Save**. It is stored encrypted and never shown again.

### 3. Let it read your websites

The service account is a **separate Google identity**. It inherits nothing
from your own Google account; it sees only what it is given. Two ways to do
that:

#### Option A — add it to each website

Best for a handful of websites, for client websites, or when you are not on
Google Workspace.

1. Open [Search Console](https://search.google.com/search-console).
2. Pick a website → **Settings → Users and permissions → Add user**.
3. Paste the key's address. Once the key is saved, the Overview shows it with
   a Copy button. It is also inside the file, as `client_email`, and looks
   like `something@your-project.iam.gserviceaccount.com`.
4. Permission: **Restricted** is enough — this plugin only reads.
5. Repeat for every website you want in NousViz.

#### Option B — domain-wide delegation (Google Workspace)

Best when you manage many websites on your own Workspace domain. Authorise
once and the service account inherits a user's **entire** list of websites —
new ones included, automatically.

1. In [Google Workspace Admin](https://admin.google.com) (needs super-admin):
   **Security → Access and data control → API controls → Domain-wide
   delegation → Manage → Add new**.
2. **Client ID**: the `client_id` from your JSON key — a long number. *Not* the
   service account's email address; that mismatch is the most common mistake.
3. **OAuth scopes**: `https://www.googleapis.com/auth/webmasters.readonly`
4. Authorise, then put the Workspace user's email in the plugin's **Impersonate
   user** field on the Settings tab.

Delegation is Workspace-only — it doesn't work with consumer Gmail accounts, and
the impersonated user must be in the same Workspace. If the plugin reports that
delegation isn't authorised, it prints the exact Client ID and scope to paste.

Either way, finish by clicking **Test connection** on the Settings tab. It
says how many websites it can see. Zero means no website has the address yet.

### 4. Choose which websites to sync

**Properties** tab → switch on what you want synced. When the key sees 3 or
fewer websites they all start switched on; when it sees more, nothing is on
until you choose — a first backfill is minutes per website, and switching on
a large portfolio at once queues all of it.

A YouTube, Instagram, TikTok or X profile verified in Search Console is
listed too, named as a profile. It always arrives switched off, so its
figures are never added into your website totals unasked.

**Switching a social profile on.** On the Properties tab, find the row whose
type reads like "TikTok profile (@handle)" and click its **Off** button; it
turns to **On** and the next sync fetches it. A profile only appears if the
key from step 1 can read it in Search Console. Google has not said whether a
service account can be added to a profile, so an empty list here can mean
Google does not allow it yet.

### 5. Run the first sync

Click **Run sync** on the Settings tab, or wait for the nightly one. The first
run fetches `Backfill days` of recent history, then starts on the older days
Google still holds (see Full history below).

The setup checklist on the Settings tab and the guide on the Overview both
track this and disappear when you're done.

### First sync: what to expect

The first sync backfills history and is the slowest thing this plugin will
ever do. Google rate-limits the Search Analytics API, and a 90-day backfill is
roughly 630 requests per property — expect **10–15 minutes per property**.
Every sync after that fetches only the newest days and finishes in well under
a minute. (There is nothing to pay and nothing to upgrade: the Search Console
API is free; the wait is Google's rate limit, paid once.)

While it runs:

- The **Properties** tab updates itself. The property being fetched shows
  **"syncing now · backfilling \<date\>"**, and **Days stored** climbs as data
  lands. **"Last sync" is only stamped when a property finishes** — "never"
  beside a growing Days stored means it's working, not broken.
- Data is queryable immediately. Dashboards fill oldest-first as the backfill
  advances; 28-day tiles come alive when it reaches recent weeks.
- Interruptions are harmless. Progress checkpoints after every day, so a
  cancelled, timed-out or rebooted run resumes where it stopped — the nightly
  scheduled sync finishes the job on its own.
- Backfilling many properties can exceed one run's time budget. Either let the
  nightly runs work through the queue, or enable a few properties at a time.

---

### The Overview tab

On a new install the Overview opens with **Connect your Search Console
data**, the five steps above with a tick beside each one done; it goes away
once the first day of data is stored.

After that, the top of the Overview is one widget that answers, in order:

- **History you hold** — per kind of data, how much of Google's 16 months is
  stored, and how many older days are still to fetch.
- **Reports you have to upload** — crawl stats, page indexing and latest
  links are not in Google's API. (Generative AI was the fourth until Google
  added it to the API in December 2026; it is listed here only until the
  first sync has fetched it.) Each row says what the report
  feeds, how far the last upload reaches, whether it is behind (a month for
  the first three, about three months for links) and where in Search Console
  to download it.
- **Clicks, impressions, CTR, average position** — for 28 days, 3 months or
  16 months, against the period before and the same days last year. Click a
  tile to chart it.
- **Notes on Google's counting changes** — where the period shown, or last
  year's, runs across a change in how Google counts, the chart marks it and a
  note gives the source. An asterisk beside a year-on-year figure means last
  year was counted differently; clicks are never affected.
- **Brand and non-brand**, three months against the same three months last
  year, and **how much Google lets you see** (the share of clicks from
  searches it names).
- **Where your clicks come from** — a world map shaded by clicks, with the top
  countries listed beside it: clicks, share and the change against the period
  before. "Change" recolours the map, green where a country grew and red
  where it fell. Countries too small to draw are dots.
- **Top searches** — the 25 searches with the most clicks, each with a line
  of its clicks over the period, the change against the period before and
  which way its position moved. Brand searches are tagged.
- **Pages that moved most**, each with the likely reason and a link that
  opens the page.

Pick one website or all of them at the top; everything in the widget follows
that and the period. The tables underneath (by website, top pages, striking
distance, recent syncs) are plain SQL and show before the plugin's widgets
are trusted.

The map's outlines are Natural Earth's 1:110m countries (public domain),
packaged by [world-atlas](https://github.com/topojson/world-atlas) (ISC,
Mike Bostock). They are turned into `widget/world_map.ts` by
`widget/scripts/make_world_map.mjs`; nothing is fetched at run time.

The known counting changes are a short list in
`src/google_search_console_overview.py` (`KNOWN_CHANGES`), each with its
source. Add to it when Google logs a new one.

### Your context

The Overview carries one score out of 100 for what only you can add, made of
five things worth twenty points each. Each row says what is there, what is
missing and links to where it is added.

| Thing | Full score | Part score |
|---|---|---|
| Brand terms | a brand pattern is set (Properties tab) | none: set or not |
| Money pages | five or more named (Onboarding tab) | four points a page |
| Changes logged | five or more in the last 90 days (Changes tab) | four points a change |
| Google's AI report | covers up to ten days ago or later (Imports tab) | ten points up to 35 days behind |
| Value of a click | a value for every page, or for five pages (Onboarding tab) | four points a page |

For "All websites" each row is the average over the websites that are
switched on. It is a different thing from the semantic score, which measures
how well the plugin explains its data: this one measures what you have told
it. The same panel shows your goal and how many onboarding questions are
answered.

### The Opportunities tab

Where the next clicks are, from data already stored. Non-brand searches that
Google names, with at least 100 impressions in 28 days.

- **Clicks you are missing** — searches clicked less than your other searches
  at the same position, with the clicks that gap costs. The yardstick is your
  own click rate per position over 90 days, shown beside the list, and each
  search is measured against the others, never against itself. A position
  with fewer than 200 impressions has no rate and nothing is compared with
  it. Filters: position 10 or better, click rate 1% or lower.
- **Close to the top** — positions 4 to 20, the move over 28 days, and what
  position 3 would bring at your own rate.
- **Topics you do not cover yet** — three lists. **Supporting topics**:
  searches Google already ties to one of your main pages, where that page
  ranks at 50 or worse and no other page of yours ranks better than 30. Main
  pages are the money pages named on the Onboarding tab, or your twenty
  most-clicked pages when none are named. Then searches whose best position
  in everything stored is 30 or worse, and searches containing the word PDF.
- **The year in the search** — weekly impressions for searches naming this
  year and next year, and the week from which next year stays ahead.
- **What each page is worth** — your most-clicked pages of the last 28 days,
  each with its value of a click and what those clicks are worth (clicks
  times value). The value comes from you: answer "What is a click worth?" on
  the Onboarding tab with a page and what a click on it would cost to buy,
  in your own currency; write `all` as the page for a value that applies to
  every page without its own. Pages with no value say so.

The page reads every stored search, so its answer is kept for ten minutes
per website.

### The Changes tab

Google supplies the numbers; only you know what you changed and when.

- **Log a change** — the page (its address, or just its path), the date it
  went live, what changed (title and description, content, images, internal
  links, structured data, something else) and a note. Only a page with stored
  search data can be logged.
- **Before and after** — for each change, the 28 days before against the 28
  days after: clicks a day, click rate, position, the days drawn with the date
  marked, a result and a one-line reading. A difference smaller than 10%, or
  than that page's own week-to-week swing, is "no clear change". Less than 28
  days after the date reads "too early". Nothing is stored except the log
  itself: every result is worked out again each time the page opens.
- **Pages losing clicks** — the last three months against the same three
  months a year earlier, for pages down a fifth or more, with which of three
  things happened and what to do about each. It needs a year of page history,
  so it fills in as Full history catches up.
- **Pages competing for the same search** — non-brand searches with ten
  clicks or more in 90 days where a second page of yours takes at least a
  fifth of them, with each page's share and position. It only matters when
  both pages answer the same need.

Logged changes also appear as markers on the Overview chart. The log lives in
`gsc_changes`; removing a change removes its marker.

### The Sections tab

The Overview says clicks or impressions moved. This tab says which part of
the website moved, and whether it was one page or many.

- **Sections** — a section is a name and a piece of the page address:
  `/blog/`, `/reviews/`. A page goes to the first section in your list that
  matches it; whatever is left is **Other**, so the rows always add up to the
  website's page total. "Manage sections" adds, edits, reorders, switches off
  and deletes them, and shows what a pattern matches before you save. The
  first folder of your addresses is offered as a ready-made section. A
  pattern is looked for anywhere in the address, ignoring case; plain text
  works, and so does a regular expression. Any change re-sorts every stored
  day, not only new ones.
- **Section by section** — clicks or impressions for 28 days or 3 months
  against the period before: the total, the change, a line per day, how many
  pages were shown, and how many rose, fell, are new or are gone.
- **Click-through and position** for each section, beside the period
  before, and one line naming the section that turns the largest share of
  its impressions into clicks and the one that turns the smallest.
- **Did click-through move**, and did ranking explain it: "rose at about
  the same position, so ranking does not explain it", "as position
  improved", or "fell although position improved: the added impressions are
  clicked less". Position within one place counts as the same. A section
  needs 500 impressions in each period, and a difference chance could give
  is called no clear change.
- **What happened**, in one sentence per section: **one page** (a single
  page is half the gain or more), **a few pages** (the top five are), or
  **across the section**, with the typical page's change, for example
  "112 pages rose and 28 fell; the typical page moved by +43%", adding the
  top five's share when a few pages did a good part of it. A total that
  moved less than 5% is steady, and the sentence says so when pages inside
  it went both ways.
- **Inside a section** — select one to list the pages that gained most and
  lost most, with before, now, position and the likely reason. Each opens in
  a new tab.
- **Single pages that moved most, across the website**, each with its
  section.

Sections are per website. The typical change is the median over pages shown
in both periods that average at least 5 clicks, or 50 impressions, a period;
with fewer than five such pages none is given. The same totals are in
`gsc_section_daily` for the Data Explorer, alerts and agents.

To run the checks for this: `python tests/test_sections.py`.

### The AI & Surfaces tab

It opens with a page of its own (v0.12.0), then the tables it always had.
Two kinds of number are kept apart on it: what Google counted in its AI
answers, and what is guessed from how a search is worded.

- **Four figures**: times shown in Google's AI answers and clicks from them
  (with the click rate next to all search's), searches that read like
  prompts, and the share of impressions Google hides.
- **Google's AI answers against all search**: one weekly chart, both lines
  set to 100 in the same week so their growth can be compared. The line under
  it says when the report was last imported and what it covers.
- **Searches that read like prompts**, in six groups with their biggest
  examples: long spoken-style searches (10 words or more), follow-up replies,
  instructions to an assistant, questions, comparisons, and likely tracking
  tools. Questions, comparisons and instructions use your own pattern for
  that built-in group if you have edited it. One search can sit in several
  groups, so they are never added up.
- **Likely tracking tools** is not a wording pattern: a search of 8 words or
  more, seen on at least 14 of the 28 days, about the same number of times
  each day, and never clicked. Software checking AI answers, not people.
- **Pages Google's AI shows**: each page in the imported report, with the
  share of its impressions that were inside an AI answer, its clicks against
  the same dates a year earlier, and a reading. "Read inside the AI answer
  instead of visited" needs 40% or more of the page's impressions in AI
  answers and clicks down 10% or more; "not an AI effect: ranking fell"
  needs under 15% and an average position at least one place worse.

Google's own AI figures come with each sync, from 18 May 2026, the first day
Google offers them through its API: clicks, impressions and click rate, by
day and by page. Google gives no average position and no list of searches
for them. The first syncs after updating to 0.17.0 fetch the days back to
18 May. For anything earlier, download the Generative AI report from Search
Console and upload it on the Imports tab; a day the sync has fetched is
never replaced by an upload. Google also does not mark which searches were AI, and hides the searches
behind a large share of impressions, so every guessed count is a floor.
ChatGPT, Perplexity and the Gemini app are not in Search Console at all.

### The Onboarding tab

Google supplies the numbers. What the website is for, what you want from
search and what happened when are known only to you. Onboarding is eight
optional questions per website:

| Question | What the answer is used for |
|---|---|
| What is this website for? | The first thing an agent reads |
| How does it earn? | Which visits are worth money |
| What do you want from search? (a number and a date) | A progress line on the Overview |
| Which pages earn the money? | The goal "clicks to your money pages"; the brief |
| Which countries matter? | Which country splits to look at first |
| Brand terms | Set on the Properties tab; read here |
| What happened that the numbers will not explain? | Markers on the Overview chart |
| Who do you compete with in search? | Stored for agents; this plugin cannot measure them |

Countries are picked from a list: type part of a name or a code and click a
match. Through the API a name ("Canada") or a two-letter code ("ca") is
accepted too, and stored as the three-letter code the data uses ("can").

Money pages are suggested from your top pages, countries from your traffic,
and events from the weeks where clicks jumped or fell by 30% or more against
the four weeks before. The answers are assembled into a short brief, shown at
the foot of the tab and served at
`GET /api/plugins/google-search-console/onboarding/brief?site_url=…`, for an
agent to load before it reads any number.

**How it is built, and why.** The questions are data, in `onboarding.yaml`.
The engine that validates, stores, scores and assembles them (the first half
of `src/google_search_console_onboarding.py`) and the widget that draws them
(`widget/GscOnboarding.tsx`) contain nothing about Search Console. Only the
question file, the suggesters and the goal arithmetic are this plugin's. The
split is deliberate: onboarding matters for every plugin's users, and this is
the shape in which it could become an SDK convention.

Not asked yet: which alerts you want and what a click is worth. Each arrives
with the feature that uses it.

### Alerts and insight cards

**Ready-made alerts** (`alerts.yaml`). In NousViz open Alerts, choose New
alert and pick one. You set how big a move you want to hear about, how often
to check and where to send it; the plugin supplies the query.

| Alert | One group per | Default |
|---|---|---|
| Clicks | website | falls 30% |
| Non-brand clicks | website | falls 30% |
| Average position | website | rises 20% (a higher position is worse) |
| Clicks to each money page | page named in Onboarding | falls 30% |
| Clicks from each of your markets | country named in Onboarding | falls 30% |
| Age of each uploaded report | report | above 35 days |

Every period is shifted back two days, because Google finalises a day about
two days late: "yesterday" means the newest finished day. The baseline is
scaled to the length of the period, so "against the 7-day average" compares
one day with one average day. The Onboarding tab lists these and says which
are waiting for an answer. It cannot see which ones you have switched on;
that lives in core.

**Insight cards** (`insights.yaml`, shown on the Insights page). Added in
v0.11.0: one search is most of a position, next year's searches are ahead, a
logged change can now be judged, pages are down on last year, an upload has
gone stale, older history is still to fetch, and a website has no onboarding
answers.

Rule for anyone adding to either file: no percent sign in the SQL. Core binds
alert parameters as `%(name)s`, so a literal one is read as a parameter.
`tests/test_alerts_insights.py` checks this for alerts, insights and every
dashboard query, and runs all of them on Postgres.

### Full history: the 16 months Google keeps

Search Console serves 16 months of data and drops the oldest day every night.
With **Full history** on (the default), every sync does its normal work and
then fetches the days older than what is stored:

- **Oldest day first**, because those are the days about to disappear.
- **Up to an hour per run.** A run stops starting older days 60 minutes after
  it began and ends normally; the next nightly run, or **Run sync**, carries
  on from where it stopped. On a live install the first history run fetched
  395 days in 29 minutes, so one website's 16 months usually fits in a single
  run; slower days (up to 17 seconds each have been measured) spread it over
  two. Nothing is lost between runs, because the oldest days go first.
- **Several properties share the hour**, 14 days at a time each, so every
  property's oldest days are saved first.
- **The Properties tab shows where it stands**: under Days stored each
  property reads "all of Google's history stored" or "N older days to fetch".
  While older days are arriving the property shows "fetching older history"
  with the date it has reached.
- **A switched-off property is not fetched.** It still loses a day a night on
  Google's side. Enable it if you want its history kept.

`Backfill days` still decides how much recent data a new property gets first.

To run the checks for this: `python tests/test_history.py` (see the top of
that file for the optional database part).

## Settings

| Setting | Default | What it does |
|---|---|---|
| Service account JSON key | — | The whole key file. Stored encrypted; never written to `.env`, never rendered in the UI. |
| Impersonate user | — | Google Workspace only. Act as this user and inherit every property they can see (see Option B above). Empty = only directly-granted properties. |
| Backfill days | 90 | History pulled for a newly enabled property. Search Console retains ~16 months (480 days). |
| Lookback days | 3 | Days re-fetched on every sync. Search Console finalises data ~2 days late, so 3 is the safe minimum. |
| Max rows per property per day | 5,000 | Cap per breakdown, per day. Google returns rows clicks-first, so the cap keeps your best performers. Google's own ceiling is 25,000. |
| Data state | Finalised only | "Finalised only" matches what Search Console shows by default. "Include fresh" adds the most recent day or two, which Google may still revise. |

---

## The tabs

**Overview** — the widget described under "The Overview tab" above (history
held, uploads, headline figures and chart, brand split, a map of where clicks
come from, top searches with their lines, pages that moved), then a **By
website** table (every property's clicks, change, impressions, CTR, position
and branded split), top landing pages, and a **striking distance** table:
queries ranking 4–20 with real impressions, where a small ranking gain buys
the most traffic. The tables render from SQL, so they work before you trust
the plugin's frontend code.

**AI & Surfaces** — the AI-visibility lens. **Query segments** (named regular
expressions, six presets built in) spot LLM-style searches — full-sentence
questions, "can you recommend…", 8+ word conversational queries — and trend
them daily, with tiles for the tell-tale pattern of being read by AI
assistants: high impressions, near-zero CTR. Alongside: **visual search**
totals (Google Lens / Circle to Search, the API's `webMultimodal` type),
**search appearance** types (review snippets, product snippets, …),
**Google's own branded split** next to this plugin's regex split, and
**hour-of-day activity** from accumulated hourly history that Google itself
discards after a few days. Renders entirely from SQL.

**Imports** — drag-and-drop for the reports Google keeps out of the API,
exactly as the Search Console UI exports them (zip files included — no need
to unzip): **Generative AI features** (Google's own AI Overviews / AI Mode
numbers; since 0.17.0 the sync fetches these itself from 18 May 2026, so the
upload is only for earlier days), **Crawl stats**, **Page indexing** and **Latest
links**. The report kind is detected from the file's contents; the filename
pre-selects the property, which you confirm in a dropdown. Dates are read
from the rows, so any export range works and overlapping re-imports
de-duplicate. A cadence that works: Crawl stats and Page
indexing monthly (1st of the month, "Last 3 months" where offered), Latest
links quarterly.

Two honest caveats, also printed on the tab: segment numbers cover only the
queries Google names (most are withheld for privacy), and "LLM-style" is a
phrasing heuristic — Google's own AI figures (in the API since
2026-12-09) carry no search text, so wording is still the only way to guess
which searches were prompts. Segments are editable via
`GET/POST/DELETE /api/plugins/google-search-console/segments`; a Settings UI
is planned.

**Explorer** — pick a property, a window and queries-or-pages, then search,
sort and page through the results, optionally narrowed to branded or
non-branded queries. Search and sort happen server-side. Prefix the search
with `re:` for a case-insensitive regex (e.g. `re:^(what|how|why)\y`), and
filter by any saved segment with `segment=seg:<id>`. Looking at pages of a
website that has sections, a **Section** filter narrows the list to one.

**Sections** — described under "The Sections tab" above.

**Properties** — every property the service account can read, its permission
level, its brand terms, how much history is stored, its last sync result, and
an on/off toggle.

---

## Branded vs non-branded

Every stored search query is matched against its website's **brand terms** — a
regular expression edited on the Properties tab. Each website starts with its
domain name (`acmeboots.com` → `acmeboots`); add your variants, e.g.
`acmeboots|acme boots`. Patterns copied from Search Console's own query
filter work, including `(?i)` and `\s`. Saving re-classifies all stored
history at once; nothing is re-downloaded.

The default deliberately doesn't split joined words: `bootrepair` could be
split into "boot repair", but that's a generic search phrase, and treating it
as branded would move real SEO traffic into the brand bucket.

**Why branded + non-branded doesn't equal total clicks.** Search Console
withholds many individual queries to protect searchers' privacy. Those clicks
can't be classified either way, so the plugin shows them as **unattributed**
instead of dropping them, and the branded share is a share of the clicks Google
*does* attribute. A typical two weeks on one website: 110 branded, 330
non-branded, 1,000 unattributed — 1,440 total.

Verified against Google: classifying stored queries this way gives exactly the
numbers Search Console's own regex filter gives for the same site and dates.

---

## What gets stored

Twenty-two tables, all prefixed `gsc_` (the crawl, indexing and links
tables fill only from the Imports tab; the last two hold what you
add yourself):

| Table | One row per | Typical volume |
|---|---|---|
| `gsc_sites` | property | one per property |
| `gsc_daily` | property × day | 1/day/property |
| `gsc_query_daily` | property × day × search query | 1–3k/day/property |
| `gsc_page_daily` | property × day × landing page | 0.5–1k/day/property |
| `gsc_dim_daily` | property × day × device × country | ~300/day/property |
| `gsc_appearance_daily` | property × day × search appearance | ~5/day/property |
| `gsc_branded_daily` | property × day × Google's branded split | 2/day/property |
| `gsc_multimodal_daily` | property × day (visual search totals) | 1/day/property |
| `gsc_hourly` | property × hour, kept permanently | 24/day/property |
| `gsc_segments` | query segment definition | ~6 + your own |
| `gsc_segment_daily` | property × day × segment | ~6/day/property |
| `gsc_query_page` | property × search × page, one 90-day window, replaced each sync | up to 50,000/property in all |
| `gsc_sections` | property × section | a handful/property |
| `gsc_section_daily` | property × day × section | 1 per section/day |
| `gsc_sync_state` | per-property sync watermark | one per property |
| `gsc_genai_daily` | property × day, Google's AI figures (synced from 18 May 2026; earlier days imported) | 1/day/property |
| `gsc_genai_page_daily` | property × day × page shown in Google's AI answers | up to the page cap/day/property |
| `gsc_genai_pages` | property × import day × page (imported snapshot) | per import |
| `gsc_crawl_daily` | property × day of crawl stats (imported) | per import |
| `gsc_coverage_daily` | property × day of indexing counts (imported) | per import |
| `gsc_links_latest` | property × external linking page (imported) | per import |
| `gsc_imports` | one imported file (audit log) | per import |
| `gsc_changes` | one change you logged on the Changes tab | a handful |
| `gsc_onboarding` | website × onboarding question answered | up to 9/property |

All are browsable in NousViz's data explorer at
`/datasets/google-search-console/<table>`.

**Headline numbers come from `gsc_daily`**, which stores Google's own
property-level totals. The breakdown tables will not add up to them, in either
direction, and that's expected. On a real property over two days:

| | clicks |
|---|---|
| `gsc_daily` (Google's property total) | 102 |
| sum of `gsc_query_daily` | 27 |
| sum of `gsc_page_daily` | 103 |

Queries fall short because Search Console withholds rare ones to protect user
privacy — often most of your clicks. Pages can land either side because Google
aggregates page rows by page rather than by property. Nothing plugin-side can
reconcile them, so the plugin doesn't pretend to: `gsc_daily` answers *how
much*, the breakdowns answer *which query, which page*.

Volume, if you're sizing a disk: about 25k rows/day across seven mid-size
properties, so a 90-day backfill lands around 2M rows.

---

## Operating notes

- **Data is ~2 days behind.** That's Google, not the sync. The Overview's "Data
  lags by (days)" tile should sit at 2–3; a number that keeps climbing means
  syncing has stopped.
- **Disabling a property** stops future syncs and hides it from the Overview but
  keeps its stored history. Re-enable and it reappears without re-downloading.
- **Newly granted properties** appear automatically on the next sync —
  enabled when the key sees 3 or fewer properties in total, switched off
  otherwise (enable them on the Properties tab). **Refresh properties** picks
  them up immediately.
- **One property failing** (permissions revoked, quota) doesn't stop the others;
  the failure is recorded against that property on the Properties tab.
- **Re-running a sync is safe.** Every write is an upsert keyed on
  property + date + dimension, so a retry overwrites rather than double-counts.
- **Cancelling a long backfill** keeps the days already fetched — it resumes
  where it stopped rather than starting over.

### Where to look when something's wrong

| Symptom | Where to look |
|---|---|
| Buttons fail with **HTTP 404** | Routes registered into only one gunicorn worker — `pm2 restart` the API (install step 2) |
| Plugin page won't load | `/system/logs?source=plugin_loader` |
| A route 500s | `/system/logs?source=plugin_route` |
| Sync failed | `/system/jobs` → expand the `sync:google-search-console` run |
| Anything else | `/system/logs?source=plugin&plugin_id=google-search-console` |
| Deployed version | `GET /api/plugins/google-search-console/health-check` |

If a fix appears not to have worked, check the deployed version first — it's
almost always that the tag wasn't pushed or the plugin wasn't updated.

---

## Known issues

**Install returns HTTP 500 (`ResponseValidationError: frontend.trusted ... Field
required`).** A core bug, not a plugin one — filed as
[B287](tickets/B287-install-response-omits-frontend-trust-fields.md). Core fills
in frontend trust state on its read endpoints but not on the install response,
so any plugin shipping widgets triggers it.

The install itself **completes** — files land, migrations run, routes register,
credentials and syncs work. What you lose is the consent payload, so the
"Trust this plugin" banner may never appear. If it doesn't, grant trust from the
Plugins list instead; the Explorer and Properties tabs stay blank until you do.

---

## Development

```bash
# Widgets (needed only if you change widget/*.tsx)
cd widget && npm install
npm run typecheck && ./build.sh          # commit widget/dist/*.js

# Checks, from the plugin root
NOUSVIZ_CORE_PATH=/path/to/nousviz ~/devhub/nousviz-plugin-authoring/scripts/smoke-test.sh
NOUSVIZ_CORE_PATH=/path/to/nousviz python3 ~/devhub/nousviz-plugin-authoring/scripts/validate-manifest.py
NOUSVIZ_CORE_PATH=/path/to/nousviz ~/devhub/nousviz-plugin-authoring/scripts/preflight.sh
```

`PLAN.md` holds the SOP gates and the test plan; `CHANGELOG.md` is the
user-facing record. Both are filled in before code changes, not after.

Releasing means bumping `plugin.yaml` `version:`, committing, pushing, **and
tagging** — NousViz installs from the latest semver tag, so `git push` alone
isn't enough.

## Licence

MIT.
