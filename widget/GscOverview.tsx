/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscOverview — the top of the Overview tab (v0.7.0).
 *
 * On a new install it opens with a five-step guide to connecting the data
 * (v0.16.0), which goes away once a day is stored.
 *
 * Answers four things before any chart: how much of Google's 16 months is
 * stored, which reports have to be uploaded by hand and how stale they are,
 * how the headline numbers moved, and which comparisons Google's own counting
 * changes make unsafe. Then: brand against non-brand, how much Google hides,
 * where the clicks come from (a world map, v0.15.0), the top searches each
 * with a line of its clicks (v0.15.0), and the pages that moved most.
 *
 * One request (`/overview`) carries the whole page; picking another website
 * or range fetches it again. Every number is computed on the server (see
 * src/google_search_console_overview.py); this file only draws.
 *
 * Charts are inline SVG for the same reason as the other widgets here: the
 * host SDK ships no chart library. Lines scale with the container
 * (`preserveAspectRatio="none"` plus non-scaling strokes); every label is
 * HTML so text is never stretched. Styling uses the host's stable utility
 * classes; anything else is inline style.
 *
 * The map's outlines are in world_map.ts, which is generated: see
 * scripts/make_world_map.mjs.
 *
 * Dashboard YAML usage: see dashboards/overview.yaml (`overview`).
 */

import { useEffect, useMemo, useState } from "react";
import type { MouseEvent as ReactMouseEvent, ReactNode } from "react";

import { DOTS, LAND, MAP_H, MAP_W, NAMES, SHAPES } from "./world_map";

interface Config {
  endpoint: string;
  sites_endpoint: string;
  imports_href?: string;
  properties_href?: string;
  onboarding_href?: string;
  settings_href?: string;
}

type SetupStep = "key" | "saved" | "access" | "chosen" | "synced";

interface Setup {
  done: boolean;
  steps: Record<SetupStep, boolean>;
  key_saved: boolean | null;
  key_problem: string | null;
  account: string | null;
  acting_as: string | null;
  websites_found: number;
  websites_chosen: number;
  data_stored: boolean;
  sync_running?: boolean;
}

interface ContextItem {
  id: string;
  label: string;
  action: string;
  tab: string;
  points: number;
  of: number;
  detail: string;
}

interface ContextBlock {
  site_url: string | null;
  websites?: number;
  score: number;
  items: ContextItem[];
}

interface OnboardingBlock {
  site_url: string | null;
  score: number;
  answered?: number;
  questions?: number;
  websites?: number;
  started?: number;
  goal: {
    metric_label?: string;
    target: number;
    by?: string | null;
    now: number | null;
    share: number | null;
    note?: string;
  } | null;
}

type Metric = "clicks" | "impressions" | "ctr" | "position";

interface Figures {
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
}

interface Point extends Figures {
  date: string;
  last_year: Figures | null;
}

interface Dataset {
  id: string;
  label: string;
  first: string | null;
  last: string | null;
  days: number;
  expected: number;
  left_pct: number;
  width_pct: number;
}

interface History {
  available_from: string;
  newest_expected: string;
  window_days: number;
  properties: number;
  properties_complete: number;
  properties_empty: number;
  older_days_left: number;
  newest_stored?: string | null;
  days_behind?: number | null;
  full_history: boolean;
  datasets: Dataset[];
}

interface Upload {
  kind: string;
  label: string;
  feeds: string;
  where: string;
  through: string | null;
  last_imported: string | null;
  days_old: number | null;
  status: "never" | "behind" | "current";
}

interface Note {
  id: string;
  title: string;
  text: string;
  source: string;
  url: string;
  confirmed: boolean;
  start: string;
  end: string | null;
  mark: string | null;
  applies_to: string;
}

interface BrandWindow {
  branded: number;
  non_branded: number;
  non_branded_share: number | null;
  from: string;
  to: string;
}

interface Mover {
  page: string;
  clicks: number;
  change: number;
  ctr: number | null;
  position: number | null;
  previous_position: number | null;
  reason: string;
}

interface Country extends Figures {
  code: string;
  share: number | null;
  previous_clicks: number | null;
  change: number | null;
}

interface Countries {
  days: number;
  from: string;
  to: string;
  enough: boolean;
  previous_days_stored: number;
  total_clicks: number;
  with_clicks: number;
  rows: Country[];
}

interface TopQuery extends Figures {
  query: string;
  branded: boolean;
  previous_clicks: number | null;
  previous_position: number | null;
  change: number | null;
  series: number[];
}

interface TopQueries {
  days: number;
  from: string;
  to: string;
  grain: "day" | "week";
  dates: string[];
  enough: boolean;
  previous_days_stored: number;
  rows: TopQuery[];
}

interface Overview {
  site_url: string | null;
  days: number;
  empty: boolean;
  last_date: string | null;
  history: History;
  uploads: Upload[];
  uploads_current: number;
  setup?: Setup;
  onboarding?: OnboardingBlock;
  context?: ContextBlock;
  from?: string;
  to?: string;
  grain?: "day" | "week";
  totals?: Figures;
  previous?: Figures | null;
  last_year?: Figures | null;
  series?: Point[];
  notes?: Note[];
  caution?: string[];
  brand?: { now: BrandWindow; then: BrandWindow | null; then_days_stored: number; google_branded_share: number | null };
  named?: { named_clicks: number; total_clicks: number; hidden_clicks: number; searches: number; named_share: number | null };
  movers?: { days: number; enough: boolean; previous_days_stored: number; gains: Mover[]; losses: Mover[] };
  countries?: Countries;
  top_queries?: TopQueries;
}

const ALL = "";
const RANGES: Array<{ days: number; label: string }> = [
  { days: 28, label: "28 days" },
  { days: 90, label: "3 months" },
  { days: 480, label: "16 months" },
];
const METRICS: Array<{ key: Metric; label: string }> = [
  { key: "clicks", label: "Clicks" },
  { key: "impressions", label: "Impressions" },
  { key: "ctr", label: "CTR" },
  { key: "position", label: "Average position" },
];

const PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
const HEADING = "text-sm font-semibold text-foreground";
const SMALL = "text-xs text-muted-foreground";
const TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
const INPUT =
  "w-full h-9 px-3 rounded-md bg-background border border-border text-sm " +
  "text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";

function buttonClass(active: boolean): string {
  const base =
    "h-9 px-3 rounded-md border text-sm transition-colors " +
    "focus:outline-none focus:ring-2 focus:ring-primary/50";
  return active
    ? `${base} bg-primary/20 border-primary/40 text-foreground`
    : `${base} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}

// ── Formatting ──────────────────────────────────────────────────────────────

function day(iso: string | null | undefined, withYear = true): string {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: withYear ? "numeric" : undefined, timeZone: "UTC",
  });
}

function show(metric: Metric, value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (metric === "ctr") return `${(value * 100).toFixed(2)}%`;
  if (metric === "position") return value.toFixed(1);
  return window.NousViz.widgets.formatNumber(Math.round(value));
}

function axis(metric: Metric, value: number): string {
  if (metric === "ctr") return `${(value * 100).toFixed(1)}%`;
  if (metric === "position") return value.toFixed(0);
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1).replace(".0", "")}M`;
  if (value >= 10_000) return `${Math.round(value / 1000)}K`;
  return window.NousViz.widgets.formatNumber(Math.round(value));
}

/** A round number at or above `value`, for the top of an axis. */
function niceCeiling(value: number): number {
  if (!(value > 0)) return 1;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
}

/** Change against another period: text, and whether it is good news. */
function delta(metric: Metric, now: Figures, then: Figures | null | undefined): { text: string; tone: string } | null {
  if (!then) return null;
  const a = now[metric];
  const b = then[metric];
  if (a === null || b === null || a === undefined || b === undefined) return null;
  let diff: number;
  let text: string;
  if (metric === "ctr") {
    diff = (a - b) * 100;
    text = `${diff >= 0 ? "+" : "−"}${Math.abs(diff).toFixed(2)} pts`;
  } else if (metric === "position") {
    diff = a - b;
    text = `${Math.abs(diff).toFixed(1)} ${diff < 0 ? "better" : diff > 0 ? "worse" : "no change"}`;
  } else {
    if (!b) return null;
    diff = ((a - b) / b) * 100;
    text = `${diff >= 0 ? "+" : "−"}${Math.abs(diff).toFixed(1)}%`;
  }
  const good = metric === "position" ? diff < 0 : diff > 0;
  const flat = Math.abs(diff) < 0.005;
  return { text, tone: flat ? "text-muted-foreground" : good ? "text-green-400" : "text-red-400" };
}

// ── History strip ───────────────────────────────────────────────────────────

function HistoryStrip({ history, single, propertiesHref }: {
  history: History;
  single: boolean;
  propertiesHref: string;
}) {
  const fmt = window.NousViz.widgets.formatNumber;
  const left = history.older_days_left;
  const behind = history.days_behind ?? 0;
  const nothing = history.properties === 0 || history.properties_empty === history.properties;

  let headline: ReactNode;
  if (nothing) {
    headline = <span className="text-muted-foreground">Nothing stored yet</span>;
  } else if (left === 0 && behind > 2) {
    // More than the normal lag: a day finishes at Google about two days late
    // and the next sync picks it up, so one or two days behind is routine.
    headline = (
      <span className="text-amber-400">
        {fmt(behind)} newest days not fetched yet. Check that syncs are running.
      </span>
    );
  } else if (left === 0 && behind > 0) {
    headline = <span className="text-green-400">All 16 months stored, up to {day(history.newest_stored)}</span>;
  } else if (left === 0) {
    headline = <span className="text-green-400">Everything Google still has is stored</span>;
  } else {
    headline = (
      <span className="text-amber-400">
        {fmt(left)} older {left === 1 ? "day" : "days"} still to fetch
      </span>
    );
  }

  return (
    <div className={PANEL}>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className={HEADING}>History you hold</div>
        <div className="text-sm font-semibold">{headline}</div>
      </div>
      <div className={SMALL}>
        Google keeps 16 months and drops the oldest day every night; days stored here are kept.
        Its oldest day today is {day(history.available_from)} and its newest finished day is{" "}
        {day(history.newest_expected)}.
        {history.newest_stored ? ` The newest day stored here is ${day(history.newest_stored)}.` : ""}
        {left > 0 && history.full_history && " Older days arrive oldest first, for up to an hour per sync run."}
        {left > 0 && !history.full_history && " Full history is switched off in Settings, so they are not being fetched."}
        {!single && history.properties > 1 &&
          ` ${history.properties_complete} of ${history.properties} websites hold everything.`}{" "}
        <a className="text-primary" href={propertiesHref}>Per website</a>
      </div>
      <div className="flex flex-col gap-2">
        {history.datasets.map((d) => (
          <div key={d.id} className="grid items-center gap-3"
            style={{ gridTemplateColumns: "minmax(110px, 170px) minmax(80px, 1fr) minmax(120px, 230px)" }}>
            <div className="text-sm text-foreground">{d.label}</div>
            <div style={{ position: "relative", height: 10 }}>
              <div className="text-muted-foreground rounded-md"
                style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, background: "currentColor", opacity: 0.18 }} />
              {d.width_pct > 0 && (
                <div className="text-primary rounded-md"
                  style={{ position: "absolute", top: 0, bottom: 0, left: `${d.left_pct}%`,
                    width: `${Math.max(d.width_pct, 0.8)}%`, background: "currentColor" }} />
              )}
            </div>
            <div className={`${SMALL} tabular-nums`}>
              {d.days === 0
                ? "nothing stored"
                : `${fmt(d.days)} ${single ? "days" : "website-days"} · from ${day(d.first)}`}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Onboarding ──────────────────────────────────────────────────────────────

function Bar({ share }: { share: number }) {
  return (
    <div style={{ position: "relative", height: 8, flex: "1 1 120px", minWidth: 80, maxWidth: 320 }}>
      <div className="text-muted-foreground rounded-md"
        style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, background: "currentColor", opacity: 0.18 }} />
      <div className="text-primary rounded-md"
        style={{ position: "absolute", top: 0, bottom: 0, left: 0, width: `${Math.max(0, Math.min(1, share)) * 100}%`,
          background: "currentColor" }} />
    </div>
  );
}

/**
 * Your context (v0.14.0): one score for what only the owner can add, the five
 * things it is made of, and the goal if one is set. The score and every
 * sentence come from the server (src/google_search_console_context.py).
 */
function About({ block, context, href, tabHref }: {
  block?: OnboardingBlock;
  context?: ContextBlock;
  href: string;
  tabHref: (tab: string) => string;
}) {
  const fmt = window.NousViz.widgets.formatNumber;
  const goal = block?.goal ?? null;
  return (
    <div className={PANEL}>
      <div className="flex flex-wrap items-center gap-3">
        <div className={HEADING}>Your context</div>
        {context && (
          <>
            <span className="text-sm text-foreground tabular-nums">
              <span className="font-semibold">{context.score}</span>
              <span className="text-muted-foreground"> of 100</span>
            </span>
            <Bar share={context.score / 100} />
          </>
        )}
        {block && (
          <a className="text-sm text-primary" href={href} style={{ marginLeft: "auto" }}>
            {block.site_url
              ? `Onboarding: ${block.answered ?? 0} of ${block.questions ?? 0} questions answered`
              : `Onboarding: started on ${block.started ?? 0} of ${block.websites ?? 0} websites`}
          </a>
        )}
      </div>
      <div className={SMALL}>
        Google supplies the numbers. Only you know which pages earn money, what you changed and when. The more of
        this you add, the more these reports and any agent reading them can answer.
        {context && !context.site_url ? " For all websites, each line is the average." : ""}
      </div>
      {context && (
        <div className="flex flex-col">
          {context.items.map((item) => (
            <div key={item.id} className="grid items-center gap-3 border-t border-border"
              style={{ gridTemplateColumns: "minmax(120px, 170px) minmax(60px, 110px) minmax(0, 1fr) auto", padding: "8px 0" }}>
              <span className="text-sm text-foreground">{item.label}</span>
              <span className="flex items-center gap-2">
                <Bar share={item.of ? item.points / item.of : 0} />
              </span>
              <span className={SMALL}>
                <span className="text-foreground tabular-nums">{item.points} of {item.of}</span> · {item.detail}
              </span>
              <a className="text-sm text-primary" href={tabHref(item.tab)} style={{ whiteSpace: "nowrap" }}>{item.action}</a>
            </div>
          ))}
        </div>
      )}
      {goal ? (
        <div className="flex flex-wrap items-center gap-3 border-t border-border" style={{ paddingTop: 10 }}>
          <span className="text-sm text-foreground">
            Goal: {fmt(goal.target)} {goal.metric_label ?? ""} per 30 days{goal.by ? ` by ${day(goal.by)}` : ""}.
            {goal.now !== null ? ` Now ${fmt(goal.now)}${goal.share !== null ? `, ${(goal.share * 100).toFixed(0)}% there` : ""}.` : ""}
          </span>
          {goal.share !== null && <Bar share={goal.share} />}
          {goal.note && <span className={SMALL}>{goal.note}</span>}
        </div>
      ) : block?.site_url ? (
        <div className={SMALL}>No goal is set for this website yet.</div>
      ) : null}
    </div>
  );
}

// ── Connect your data ───────────────────────────────────────────────────────

const GOOGLE = {
  cloud: "https://console.cloud.google.com/",
  api: "https://console.cloud.google.com/apis/library/searchconsole.googleapis.com",
  accounts: "https://console.cloud.google.com/iam-admin/serviceaccounts",
  searchConsole: "https://search.google.com/search-console",
};

function Out({ href, children }: { href: string; children: ReactNode }) {
  return <a className="text-primary hover:underline" href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
}

/**
 * The five steps from nothing to data (v0.16.0), shown until a day is
 * stored. Which steps are ticked comes from the server
 * (src/google_search_console_setup.py); the words are here. The step being
 * worked on is written out in full; the others are one line each.
 */
function Connect({ setup, settingsHref, propertiesHref }: {
  setup: Setup;
  settingsHref: string;
  propertiesHref: string;
}) {
  const [copied, setCopied] = useState(false);
  const order: SetupStep[] = ["key", "saved", "access", "chosen", "synced"];
  const done = order.filter((step) => setup.steps[step]).length;
  // The first step not yet done is the one written out. Creating the key and
  // saving it are ticked together, so both are written out until then.
  const open = (step: SetupStep): boolean => {
    if (setup.steps[step]) return false;
    const i = order.indexOf(step);
    return i <= 1 || setup.steps[order[i - 1]];
  };
  const copy = () => {
    if (!setup.account || !navigator.clipboard) return;
    navigator.clipboard.writeText(setup.account).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    }).catch(() => undefined);
  };
  const sites = (n: number) => `${n} ${n === 1 ? "website" : "websites"}`;
  const settings = <a className="text-primary hover:underline" href={settingsHref}>Settings</a>;

  const steps: Array<{ id: SetupStep; title: string; short: string; result: string; body: ReactNode }> = [
    {
      id: "key",
      title: "Create a key in Google Cloud",
      short: "A read-only login for this plugin, made in your own Google account.",
      result: "Key created.",
      body: (
        <>
          <div>
            Google calls this a service account: a login made for this plugin alone. It can only read, and only the
            websites you add it to in step 3. It costs nothing.
          </div>
          <ol className="flex flex-col gap-1" style={{ listStyle: "decimal", paddingLeft: 20 }}>
            <li>Open <Out href={GOOGLE.cloud}>Google Cloud Console</Out> and pick a project, or create one.</li>
            <li>Switch on the <Out href={GOOGLE.api}>Google Search Console API</Out> for that project (press Enable).</li>
            <li>On <Out href={GOOGLE.accounts}>Service accounts</Out>, press Create service account. Any name will do, and the optional steps can be skipped.</li>
            <li>Open the account you made, then Keys, Add key, Create new key, JSON. A file ending in .json downloads. Keep it like a password.</li>
          </ol>
        </>
      ),
    },
    {
      id: "saved",
      title: "Give the key to the plugin",
      short: "Drop the file on the Settings tab and save.",
      result: setup.account ? `Saved. The plugin signs in as ${setup.account}.` : "Key saved.",
      body: (
        <>
          <div>
            Open {settings}, drop the .json file on <span className="text-foreground">Service account JSON key</span> and
            press Save. It is stored encrypted and never shown again.
          </div>
          {setup.key_problem && (
            <div className="text-red-400">The key that is saved cannot be used. {setup.key_problem}</div>
          )}
        </>
      ),
    },
    {
      id: "access",
      title: "Let it read your websites",
      short: "Add the key's address as a user on each website in Search Console.",
      result: `${sites(setup.websites_found)} found.`,
      body: (
        <>
          <div>
            In <Out href={GOOGLE.searchConsole}>Search Console</Out>, for each website you want here: Settings, Users and
            permissions, Add user. Paste this address and choose <span className="text-foreground">Restricted</span>,
            which is read only. You need to be an owner of the website to add a user.
          </div>
          {setup.account ? (
            <div className="flex flex-wrap items-center gap-2">
              <code className="bg-background border border-border rounded-md text-foreground"
                style={{ padding: "6px 10px", overflowWrap: "anywhere", userSelect: "all" }}>{setup.account}</code>
              <button type="button" className={buttonClass(false)} onClick={copy}>{copied ? "Copied" : "Copy"}</button>
            </div>
          ) : (
            <div>The address to paste appears here once the key is saved in step 2.</div>
          )}
          <div>
            Then open {settings} and press <span className="text-foreground">Test connection</span>. It says how many
            websites it can see; none means no website has the address yet.
          </div>
          <div>
            {setup.acting_as
              ? `This install is set to act as ${setup.acting_as} ("Impersonate user" in Settings), so it sees every website that person can see once a Google Workspace admin has authorised the key.`
              : "Many websites on one Google Workspace? A Workspace admin can authorise the key once for all of them: see \"Impersonate user\" on the Settings tab."}
          </div>
        </>
      ),
    },
    {
      id: "chosen",
      title: "Choose which websites to sync",
      short: "Switch on the ones you want on the Properties tab.",
      result: `${setup.websites_chosen} of ${sites(setup.websites_found)} switched on.`,
      body: (
        <div>
          Open <a className="text-primary hover:underline" href={propertiesHref}>Properties</a> and switch on the
          websites you want. {sites(setup.websites_found)} found, {setup.websites_chosen} switched on. Start with a
          few: the first sync takes 10 to 15 minutes for each.
        </div>
      ),
    },
    {
      id: "synced",
      title: "Run the first sync",
      short: "Fetch the first three months. After that it runs every night.",
      result: "Data is stored.",
      body: (
        <>
          <div>
            Open {settings} and press <span className="text-foreground">Run sync</span>, or leave it: a sync runs every
            night. The first one fetches three months and takes 10 to 15 minutes for each website, then goes on to
            the rest of the 16 months Google keeps. This page fills in as the days arrive.
          </div>
          {setup.sync_running && <div className="text-green-400">A sync is running now. This page checks again every half minute.</div>}
        </>
      ),
    },
  ];

  return (
    <div className={PANEL}>
      <div className="flex flex-wrap items-center gap-3">
        <div className={HEADING}>Connect your Search Console data</div>
        <span className="text-sm text-foreground tabular-nums">
          <span className="font-semibold">{done}</span><span className="text-muted-foreground"> of {order.length} steps done</span>
        </span>
        <Bar share={done / order.length} />
      </div>
      <div className={SMALL}>
        Five steps, about ten minutes, done once. Each is ticked when the plugin can see it is done.
      </div>
      <div className="flex flex-col">
        {steps.map((step, i) => {
          const ticked = setup.steps[step.id];
          const current = open(step.id);
          return (
            <div key={step.id} className="grid gap-3 border-t border-border"
              style={{ gridTemplateColumns: "28px minmax(0, 1fr)", padding: "12px 0" }}>
              <span className={`border tabular-nums ${ticked ? "text-green-400 border-border" : current ? "text-foreground border-primary/40 bg-primary/20" : "text-muted-foreground border-border"}`}
                aria-label={ticked ? "Done" : `Step ${i + 1}`}
                style={{ width: 28, height: 28, borderRadius: 14, textAlign: "center", lineHeight: "26px", fontSize: 13 }}>
                {ticked ? "✓" : i + 1}
              </span>
              <div className="flex flex-col gap-2" style={{ minWidth: 0 }}>
                <div className={`text-sm ${ticked ? "text-muted-foreground" : "text-foreground"} ${current ? "font-semibold" : ""}`}>
                  {step.title}
                </div>
                {current ? (
                  <div className="flex flex-col gap-2 text-sm text-muted-foreground" style={{ lineHeight: 1.55, maxWidth: "46rem" }}>
                    {step.body}
                  </div>
                ) : (
                  <div className={SMALL} style={{ overflowWrap: "anywhere" }}>{ticked ? step.result : step.short}</div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── Uploads ─────────────────────────────────────────────────────────────────

function Uploads({ uploads, current, importsHref }: {
  uploads: Upload[];
  current: number;
  importsHref: string;
}) {
  const state = (u: Upload): { dot: string; text: string } => {
    if (u.status === "never") return { dot: "text-red-400", text: "Never uploaded" };
    if (u.status === "behind") return { dot: "text-amber-400", text: `${u.days_old} days old, upload again` };
    return { dot: "text-green-400", text: "Up to date" };
  };
  return (
    <div className={PANEL}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className={HEADING}>Reports you have to upload</div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-foreground tabular-nums">
            {current} of {uploads.length} up to date
          </span>
          <a href={importsHref}
            className="h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground flex items-center">
            Open Imports
          </a>
        </div>
      </div>
      <div className={SMALL}>
        Google does not offer these through its API, so the nightly sync cannot fetch them.
        Download each from Search Console and drop the file on the Imports tab. The panels
        they feed stay empty or go stale until you do.
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm" style={{ minWidth: 720 }}>
          <thead>
            <tr className="border-b border-border">
              <th className={TH}>Report</th>
              <th className={TH}>What it feeds</th>
              <th className={TH}>Reaches</th>
              <th className={TH}>Status</th>
              <th className={TH}>In Search Console</th>
            </tr>
          </thead>
          <tbody>
            {uploads.map((u) => {
              const s = state(u);
              return (
                <tr key={u.kind} className="border-b border-border">
                  <td className="px-3 py-2 text-foreground" style={{ whiteSpace: "nowrap" }}>{u.label}</td>
                  <td className="px-3 py-2 text-muted-foreground">{u.feeds}</td>
                  <td className="px-3 py-2 text-foreground tabular-nums" style={{ whiteSpace: "nowrap" }}>
                    {u.kind === "links" ? (u.last_imported ? `uploaded ${day(u.last_imported)}` : "—") : day(u.through)}
                  </td>
                  <td className="px-3 py-2" style={{ whiteSpace: "nowrap" }}>
                    <span className={s.dot} aria-hidden="true"
                      style={{ display: "inline-block", width: 8, height: 8, borderRadius: 4,
                        background: "currentColor", marginRight: 8 }} />
                    <span className="text-foreground">{s.text}</span>
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">{u.where}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── Trend chart ─────────────────────────────────────────────────────────────

const CHART_W = 1000;
const CHART_H = 220;

function Trend({ points, metric, grain, notes }: {
  points: Point[];
  metric: Metric;
  grain: "day" | "week";
  notes: Note[];
}) {
  const [hover, setHover] = useState<number | null>(null);
  const hasLastYear = points.some((p) => p.last_year !== null);

  const scale = useMemo(() => {
    const values: number[] = [];
    for (const p of points) {
      const v = p[metric];
      if (v !== null) values.push(v);
      const ly = p.last_year ? p.last_year[metric] : null;
      if (ly !== null && ly !== undefined) values.push(ly);
    }
    if (!values.length) return { low: 0, high: 1 };
    if (metric === "position") {
      return { low: Math.max(1, Math.floor(Math.min(...values) - 1)), high: Math.ceil(Math.max(...values) + 1) };
    }
    return { low: 0, high: niceCeiling(Math.max(...values)) };
  }, [points, metric]);

  if (points.length < 2) {
    return <div className="text-sm text-muted-foreground py-8 text-center">Not enough days stored to draw a trend yet.</div>;
  }

  const inverted = metric === "position"; // lower is better, so it is drawn upwards
  const n = points.length;
  const x = (i: number) => (i / (n - 1)) * CHART_W;
  const y = (v: number) => {
    const share = (v - scale.low) / (scale.high - scale.low || 1);
    return inverted ? share * CHART_H : CHART_H - share * CHART_H;
  };
  // A missing value (a day with no impressions has no CTR or position) breaks
  // the line instead of being drawn as zero.
  const path = (pick: (p: Point) => number | null | undefined) => {
    let d = "";
    let pen = false;
    points.forEach((p, i) => {
      const v = pick(p);
      if (v === null || v === undefined) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      pen = true;
    });
    return d.trim();
  };

  const t0 = Date.parse(points[0].date);
  const t1 = Date.parse(points[n - 1].date);
  const marks = notes
    .filter((note) => note.mark !== null)
    .map((note, i) => ({ note, n: i + 1, at: (Date.parse(note.mark as string) - t0) / (t1 - t0 || 1) }))
    .filter((m) => m.at >= 0 && m.at <= 1);

  const hovered = hover !== null ? points[hover] : null;
  const ticks = inverted ? [scale.low, (scale.low + scale.high) / 2, scale.high] : [scale.high, scale.high / 2, 0];

  return (
    <div className="flex flex-col gap-2">
      {hasLastYear && (
        <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-2">
            <span className="text-primary" style={{ display: "inline-block", width: 16, height: 2, background: "currentColor" }} />
            This period
          </span>
          <span className="flex items-center gap-2">
            <span style={{ display: "inline-block", width: 16, height: 2, background: "currentColor", opacity: 0.6 }} />
            Same days last year
          </span>
        </div>
      )}
      <div className="flex gap-3" style={{ paddingTop: 12 }}>
        <div className={`${SMALL} tabular-nums`} style={{ position: "relative", width: 44, height: CHART_H, flex: "none" }}>
          {ticks.map((t, i) => (
            <span key={i} style={{ position: "absolute", right: 0, top: (i * CHART_H) / 2 - 7 }}>{axis(metric, t)}</span>
          ))}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            style={{ position: "relative", height: CHART_H }}
            onMouseLeave={() => setHover(null)}
            onMouseMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = (e.clientX - rect.left) / rect.width;
              setHover(Math.max(0, Math.min(n - 1, Math.round(ratio * (n - 1)))));
            }}
          >
            <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} preserveAspectRatio="none" aria-hidden="true"
              style={{ position: "absolute", left: 0, top: 0, width: "100%", height: "100%", overflow: "visible" }}>
              {[0, CHART_H / 2, CHART_H].map((gy) => (
                <line key={gy} x1={0} y1={gy} x2={CHART_W} y2={gy} className="text-muted-foreground"
                  stroke="currentColor" strokeOpacity={gy === CHART_H ? 0.35 : 0.15} vectorEffect="non-scaling-stroke" />
              ))}
              {hasLastYear && (
                <path d={path((p) => (p.last_year ? p.last_year[metric] : null))} fill="none"
                  className="text-muted-foreground" stroke="currentColor" strokeOpacity={0.6} strokeWidth={2}
                  vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
              )}
              <path d={path((p) => p[metric])} fill="none" className="text-primary" stroke="currentColor"
                strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
            </svg>
            {marks.map((m) => (
              <div key={m.note.id}>
                <div className="text-amber-400"
                  style={{ position: "absolute", top: 0, bottom: 0, left: `${m.at * 100}%`, width: 1,
                    background: "currentColor", opacity: 0.7 }} />
                <span className="bg-card border border-border text-foreground tabular-nums"
                  title={m.note.title}
                  style={{ position: "absolute", top: -12, left: `${m.at * 100}%`, transform: "translateX(-50%)",
                    minWidth: 20, height: 20, padding: "0 5px", borderRadius: 10, fontSize: 11, lineHeight: "18px",
                    textAlign: "center" }}>
                  {m.n}
                </span>
              </div>
            ))}
            {hover !== null && hovered && (
              <>
                <div className="text-foreground"
                  style={{ position: "absolute", top: 0, bottom: 0, left: `${(hover / (n - 1)) * 100}%`, width: 1,
                    background: "currentColor", opacity: 0.35, pointerEvents: "none" }} />
                <div className="bg-card border border-border rounded-md px-3 py-2 text-xs"
                  style={{ position: "absolute", top: 20, pointerEvents: "none", whiteSpace: "nowrap", zIndex: 1,
                    left: `${(hover / (n - 1)) * 100}%`,
                    transform: hover > n * 0.6 ? "translateX(calc(-100% - 10px))" : "translateX(10px)" }}>
                  <div className="text-muted-foreground">
                    {grain === "week" ? "Week of " : ""}{day(hovered.date)}
                  </div>
                  <div className="text-foreground tabular-nums font-semibold">{show(metric, hovered[metric])}</div>
                  {hovered.last_year && (
                    <div className="text-muted-foreground tabular-nums">
                      {show(metric, hovered.last_year[metric])} last year
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
          <div className={`flex justify-between ${SMALL} tabular-nums`} style={{ marginTop: 8 }}>
            <span>{day(points[0].date)}</span>
            <span>{day(points[Math.floor(n / 2)].date)}</span>
            <span>{day(points[n - 1].date)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function Notes({ notes }: { notes: Note[] }) {
  if (!notes.length) return null;
  let marked = 0;
  return (
    <div className="flex flex-col gap-2 border-t border-border" style={{ paddingTop: 12 }}>
      <div className="text-xs font-semibold text-foreground">Read these before comparing across them</div>
      {notes.map((note) => {
        const label = note.mark !== null ? String(++marked) : "·";
        return (
          <div key={note.id} className="grid gap-3 text-xs" style={{ gridTemplateColumns: "24px minmax(0, 1fr)" }}>
            <span className="bg-background border border-border text-foreground tabular-nums"
              style={{ height: 20, borderRadius: 10, textAlign: "center", lineHeight: "18px" }}>{label}</span>
            <div className="text-muted-foreground" style={{ lineHeight: 1.5 }}>
              <span className="text-foreground font-semibold">{note.title}.</span>{" "}
              {note.text} <span>Applies to {note.applies_to}.</span>{" "}
              <a className="text-primary" href={note.url} target="_blank" rel="noreferrer">{note.source}</a>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Lower panels ────────────────────────────────────────────────────────────

function Split({ parts }: { parts: Array<{ label: string; value: number; tone: string; faded?: boolean }> }) {
  const total = parts.reduce((sum, p) => sum + p.value, 0);
  return (
    <div className="flex" style={{ height: 12, gap: 2 }}>
      {parts.map((p) => (p.value > 0 ? (
        <div key={p.label} className={`${p.tone} rounded-md`} title={p.label}
          style={{ width: `${(p.value / (total || 1)) * 100}%`, background: "currentColor", opacity: p.faded ? 0.35 : 1 }} />
      ) : null))}
    </div>
  );
}

function Brand({ brand }: { brand: NonNullable<Overview["brand"]> }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const change = (now: number, then: number) => {
    if (!then) return <span className="text-muted-foreground">—</span>;
    const pct = ((now - then) / then) * 100;
    return (
      <span className={pct > 0 ? "text-green-400" : pct < 0 ? "text-red-400" : "text-muted-foreground"}>
        {pct >= 0 ? "+" : "−"}{Math.abs(pct).toFixed(1)}%
      </span>
    );
  };
  const share = (w: BrandWindow) => (w.non_branded_share === null ? "—" : `${(w.non_branded_share * 100).toFixed(1)}%`);
  const rows: Array<{ label: string; tone: string; then: ReactNode; now: ReactNode; delta: ReactNode }> = [
    { label: "Non-brand", tone: "text-primary", then: brand.then ? fmt(brand.then.non_branded) : "—",
      now: fmt(brand.now.non_branded), delta: brand.then ? change(brand.now.non_branded, brand.then.non_branded) : "—" },
    { label: "Brand", tone: "text-amber-400", then: brand.then ? fmt(brand.then.branded) : "—",
      now: fmt(brand.now.branded), delta: brand.then ? change(brand.now.branded, brand.then.branded) : "—" },
  ];
  return (
    <div className={PANEL}>
      <div className={HEADING}>Brand and non-brand clicks</div>
      <div className={SMALL}>
        {day(brand.now.from)} to {day(brand.now.to)}
        {brand.then ? `, against the same three months a year earlier.` : "."} Named searches only.
      </div>
      <Split parts={[
        { label: "Non-brand", value: brand.now.non_branded, tone: "text-primary" },
        { label: "Brand", value: brand.now.branded, tone: "text-amber-400" },
      ]} />
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            <th className={TH} />
            <th className={`${TH} text-right`}>Last year</th>
            <th className={`${TH} text-right`}>This year</th>
            <th className={`${TH} text-right`}>Change</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-border">
              <td className="px-3 py-2 text-foreground">
                <span className={r.tone} aria-hidden="true"
                  style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: "currentColor", marginRight: 8 }} />
                {r.label}
              </td>
              <td className="px-3 py-2 text-right text-muted-foreground tabular-nums">{r.then}</td>
              <td className="px-3 py-2 text-right text-foreground tabular-nums">{r.now}</td>
              <td className="px-3 py-2 text-right tabular-nums">{r.delta}</td>
            </tr>
          ))}
          <tr>
            <td className="px-3 py-2 text-foreground">Non-brand share</td>
            <td className="px-3 py-2 text-right text-muted-foreground tabular-nums">{brand.then ? share(brand.then) : "—"}</td>
            <td className="px-3 py-2 text-right text-foreground tabular-nums">{share(brand.now)}</td>
            <td />
          </tr>
        </tbody>
      </table>
      <div className={SMALL}>
        {!brand.then &&
          `Last year appears once those three months are stored (${brand.then_days_stored} of 91 days so far). `}
        {brand.google_branded_share !== null &&
          `Google's own split puts brand at ${(brand.google_branded_share * 100).toFixed(1)}% for this period. `}
        Non-brand shows whether SEO work is paying; brand follows your marketing.
      </div>
    </div>
  );
}

function Named({ named }: { named: NonNullable<Overview["named"]> }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const pct = named.named_share === null ? null : named.named_share * 100;
  return (
    <div className={PANEL}>
      <div className={HEADING}>How much Google lets you see</div>
      <div className={SMALL}>Clicks in the last 28 days, by whether Google names the search.</div>
      <Split parts={[
        { label: "Search named", value: named.named_clicks, tone: "text-primary" },
        { label: "Search hidden", value: named.hidden_clicks, tone: "text-muted-foreground", faded: true },
      ]} />
      <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(2, minmax(0, 1fr))" }}>
        <div className="flex flex-col gap-1">
          <span className={SMALL}>Search named</span>
          <span className="text-2xl font-semibold tabular-nums text-foreground">{pct === null ? "—" : `${pct.toFixed(0)}%`}</span>
          <span className={SMALL}>{fmt(named.named_clicks)} clicks across {fmt(named.searches)} searches</span>
        </div>
        <div className="flex flex-col gap-1">
          <span className={SMALL}>Search hidden by Google</span>
          <span className="text-2xl font-semibold tabular-nums text-foreground">{pct === null ? "—" : `${(100 - pct).toFixed(0)}%`}</span>
          <span className={SMALL}>{fmt(named.hidden_clicks)} clicks from rare searches</span>
        </div>
      </div>
      <div className={SMALL}>
        Every list of searches in this plugin covers the named part only. The totals above include
        both, which is why lists never add up to them.
      </div>
    </div>
  );
}

function Movers({ movers }: { movers: NonNullable<Overview["movers"]> }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const rows = [...movers.gains, ...movers.losses];
  return (
    <div className={PANEL}>
      <div className={HEADING}>Pages that moved most</div>
      <div className={SMALL}>
        Clicks in the last {movers.days} days against the {movers.days} days before, largest change first.
        Each page opens in a new tab.
      </div>
      {!movers.enough ? (
        <div className="text-sm text-muted-foreground">
          This needs the {movers.days} days before as well, and only {movers.previous_days_stored} of them are stored so far.
        </div>
      ) : rows.length === 0 ? (
        <div className="text-sm text-muted-foreground">No page gained or lost clicks between the two periods.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" style={{ minWidth: 720 }}>
            <thead>
              <tr className="border-b border-border">
                <th className={TH}>Page</th>
                <th className={`${TH} text-right`}>Clicks</th>
                <th className={`${TH} text-right`}>Change</th>
                <th className={`${TH} text-right`}>CTR</th>
                <th className={`${TH} text-right`}>Position</th>
                <th className={TH}>Likely reason</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.page} className="border-b border-border">
                  <td className="px-3 py-2 text-foreground">
                    <div title={m.page}
                      style={{ maxWidth: "30rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {/^https?:\/\//i.test(m.page) ? (
                        <a className="text-primary hover:underline" href={m.page} target="_blank" rel="noopener noreferrer">
                          {m.page.replace(/^https?:\/\/[^/]+/, "") || "/"}
                          <span aria-hidden="true"> ↗</span>
                        </a>
                      ) : (m.page || "/")}
                    </div>
                  </td>
                  <td className="px-3 py-2 text-right text-foreground tabular-nums">{fmt(m.clicks)}</td>
                  <td className={`px-3 py-2 text-right tabular-nums ${m.change > 0 ? "text-green-400" : "text-red-400"}`}>
                    {m.change > 0 ? "+" : "−"}{fmt(Math.abs(m.change))}
                  </td>
                  <td className="px-3 py-2 text-right text-foreground tabular-nums">{show("ctr", m.ctr)}</td>
                  <td className="px-3 py-2 text-right text-foreground tabular-nums">{show("position", m.position)}</td>
                  <td className="px-3 py-2 text-muted-foreground">{m.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ── Where the clicks come from ──────────────────────────────────────────────

const NO_DATA = { tone: "text-muted-foreground", opacity: 0.18 };
const LIST_ROWS = 8;

function countryName(code: string): string {
  if (code === "ZZZ") return "Unknown region";
  return NAMES[code] ?? code;
}

/** Change in clicks as text: a percentage, or "new" when there was nothing before. */
function changeText(now: number, before: number | null): { text: string; tone: string } | null {
  if (before === null) return null;
  if (!before) return now > 0 ? { text: "new", tone: "text-green-400" } : null;
  const pct = ((now - before) / before) * 100;
  if (Math.abs(pct) < 0.05) return { text: "no change", tone: "text-muted-foreground" };
  return {
    text: `${pct > 0 ? "+" : "−"}${Math.abs(pct).toFixed(Math.abs(pct) >= 100 ? 0 : 1)}%`,
    tone: pct > 0 ? "text-green-400" : "text-red-400",
  };
}

/**
 * A world map shaded by clicks (or by the change in clicks), with the top
 * countries listed beside it. The outlines are static (world_map.ts); the
 * figures are one row per country from the server. Shading follows the
 * square root of the value: one country usually holds most of the clicks,
 * and a straight scale would leave every other country blank.
 */
function Places({ countries, whole }: { countries: Countries; whole: boolean }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const [mode, setMode] = useState<"clicks" | "change">("clicks");
  const [focus, setFocus] = useState<string | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; width: number } | null>(null);

  const by = useMemo(() => new Map(countries.rows.map((r) => [r.code, r])), [countries]);
  const top = useMemo(() => Math.max(1, ...countries.rows.map((r) => r.clicks)), [countries]);
  const swing = useMemo(() => Math.max(1, ...countries.rows.map((r) => Math.abs(r.change ?? 0))), [countries]);
  const shading = mode === "change" && countries.enough ? "change" : "clicks";

  const shade = (code: string): { tone: string; opacity: number } => {
    const r = by.get(code);
    if (!r) return NO_DATA;
    if (shading === "clicks") {
      return r.clicks > 0 ? { tone: "text-primary", opacity: 0.22 + 0.78 * Math.sqrt(r.clicks / top) } : NO_DATA;
    }
    if (!r.change) return NO_DATA;
    return {
      tone: r.change > 0 ? "text-green-400" : "text-red-400",
      opacity: 0.28 + 0.72 * Math.sqrt(Math.abs(r.change) / swing),
    };
  };

  const listed = useMemo(() => {
    const rows = shading === "change"
      ? countries.rows.filter((r) => r.change).sort((a, b) => Math.abs(b.change ?? 0) - Math.abs(a.change ?? 0))
      : countries.rows.filter((r) => r.clicks > 0);
    return rows.slice(0, LIST_ROWS);
  }, [countries, shading]);
  const longest = Math.max(1, ...listed.map((r) => (shading === "change" ? Math.abs(r.change ?? 0) : r.clicks)));
  const topThree = countries.rows.slice(0, 3).reduce((sum, r) => sum + (r.share ?? 0), 0);
  const more = (shading === "change" ? countries.rows.filter((r) => r.change).length : countries.with_clicks) - listed.length;

  const point = (e: ReactMouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    setTip({ x: e.clientX - rect.left, y: e.clientY - rect.top, width: rect.width });
  };
  const over = (code: string) => () => setFocus(code);
  const focused = focus ? by.get(focus) : undefined;
  const focusedChange = focused ? changeText(focused.clicks, focused.previous_clicks) : null;
  // Only countries with something to show get a dot; sixty grey dots for
  // islands with no clicks would be noise.
  const dots = Object.keys(DOTS).filter((code) => shade(code) !== NO_DATA);
  const outline = { stroke: "hsl(var(--card))", strokeWidth: 0.6, vectorEffect: "non-scaling-stroke" as const };

  return (
    <div className={PANEL}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className={HEADING}>Where your clicks come from</div>
        <div className="flex gap-2">
          <button type="button" aria-pressed={mode === "clicks"} className={buttonClass(mode === "clicks")}
            onClick={() => setMode("clicks")}>Clicks</button>
          <button type="button" aria-pressed={mode === "change"} className={buttonClass(mode === "change")}
            onClick={() => setMode("change")}>Change</button>
        </div>
      </div>
      <div className={SMALL}>
        {day(countries.from)} to {day(countries.to)}.{" "}
        {countries.with_clicks === 0
          ? "No country sent a click in this period."
          : `${fmt(countries.with_clicks)} ${countries.with_clicks === 1 ? "country" : "countries"} sent clicks` +
            (countries.with_clicks > 3 ? `; the top three sent ${(topThree * 100).toFixed(0)}% of them.` : ".")}
        {mode === "change" && countries.enough &&
          ` Green grew and red fell against the ${countries.days} days before; the stronger the colour, the bigger the change in clicks.`}
        {mode === "change" && !countries.enough && (whole
          ? " 16 months is everything stored, so there is no period before to compare with. Pick 28 days or 3 months to see the change."
          : ` Change needs the ${countries.days} days before as well, and only ${countries.previous_days_stored} of them are stored so far, so the map still shows clicks.`)}
      </div>

      <div className="flex flex-wrap gap-4" style={{ alignItems: "flex-start" }}>
        <div style={{ flex: "3 1 420px", minWidth: 0 }}>
          <div style={{ position: "relative" }} onMouseMove={point}
            onMouseLeave={() => { setFocus(null); setTip(null); }}>
            <svg viewBox={`0 0 ${MAP_W} ${MAP_H}`} role="img"
              aria-label={`World map shaded by ${shading === "change" ? "change in clicks" : "clicks"} per country`}
              style={{ display: "block", width: "100%", height: "auto" }}>
              {LAND && <path d={LAND} className={NO_DATA.tone} fill="currentColor" fillOpacity={NO_DATA.opacity} style={outline} />}
              {Object.keys(SHAPES).map((code) => {
                const s = shade(code);
                return (
                  <path key={code} d={SHAPES[code]} className={s.tone} fill="currentColor" fillOpacity={s.opacity}
                    style={outline} onMouseEnter={over(code)} onClick={over(code)} />
                );
              })}
              {dots.map((code) => {
                const s = shade(code);
                return (
                  <circle key={code} cx={DOTS[code][0]} cy={DOTS[code][1]} r={5} className={s.tone} fill="currentColor"
                    fillOpacity={Math.max(s.opacity, 0.6)} style={outline} onMouseEnter={over(code)} onClick={over(code)} />
                );
              })}
              {focus && SHAPES[focus] && (
                <path d={SHAPES[focus]} fill="none" style={{ stroke: "hsl(var(--foreground))", strokeWidth: 1.5,
                  vectorEffect: "non-scaling-stroke", pointerEvents: "none" }} />
              )}
              {focus && DOTS[focus] && (
                <circle cx={DOTS[focus][0]} cy={DOTS[focus][1]} r={8} fill="none"
                  style={{ stroke: "hsl(var(--foreground))", strokeWidth: 1.5, vectorEffect: "non-scaling-stroke", pointerEvents: "none" }} />
              )}
            </svg>
            {focus && tip && (
              <div className="bg-card border border-border rounded-md px-3 py-2 text-xs"
                style={{ position: "absolute", pointerEvents: "none", whiteSpace: "nowrap", zIndex: 1, top: Math.max(0, tip.y - 12),
                  left: tip.x, transform: tip.x > tip.width * 0.6 ? "translateX(calc(-100% - 14px))" : "translateX(14px)" }}>
                <div className="text-foreground font-semibold">{countryName(focus)}</div>
                {focused && focused.impressions + focused.clicks + (focused.previous_clicks ?? 0) > 0 ? (
                  <>
                    <div className="text-foreground tabular-nums">
                      {fmt(focused.clicks)} {focused.clicks === 1 ? "click" : "clicks"}
                      {focused.share !== null && focused.clicks > 0 ? ` · ${(focused.share * 100).toFixed(1)}% of all` : ""}
                    </div>
                    {focused.previous_clicks !== null && (
                      <div className="tabular-nums">
                        <span className="text-muted-foreground">{fmt(focused.previous_clicks)} before</span>
                        {focusedChange && <span className={focusedChange.tone}> · {focusedChange.text}</span>}
                      </div>
                    )}
                    <div className="text-muted-foreground tabular-nums">
                      {fmt(focused.impressions)} impressions · CTR {show("ctr", focused.ctr)} · position {show("position", focused.position)}
                    </div>
                  </>
                ) : (
                  <div className="text-muted-foreground">No clicks in this period</div>
                )}
              </div>
            )}
          </div>
          <div className={`flex flex-wrap items-center gap-3 ${SMALL}`} style={{ marginTop: 8 }}>
            {shading === "clicks" ? (
              <span className="flex items-center gap-2">
                Fewer
                <span className="flex" style={{ gap: 2 }}>
                  {[0.25, 0.45, 0.65, 0.85, 1].map((o) => (
                    <span key={o} className="text-primary" style={{ width: 18, height: 8, borderRadius: 2, background: "currentColor", opacity: o }} />
                  ))}
                </span>
                More clicks
              </span>
            ) : (
              <span className="flex items-center gap-2">
                Fell
                <span className="flex" style={{ gap: 2 }}>
                  {[1, 0.6, 0.3].map((o) => (
                    <span key={`d${o}`} className="text-red-400" style={{ width: 18, height: 8, borderRadius: 2, background: "currentColor", opacity: o }} />
                  ))}
                  {[0.3, 0.6, 1].map((o) => (
                    <span key={`u${o}`} className="text-green-400" style={{ width: 18, height: 8, borderRadius: 2, background: "currentColor", opacity: o }} />
                  ))}
                </span>
                Grew
              </span>
            )}
            <span>A dot is a country too small to draw. Point at a country for its figures.</span>
          </div>
        </div>

        <div className="flex flex-col" style={{ flex: "2 1 280px", minWidth: 0 }}>
          {listed.length === 0 ? (
            <div className="text-sm text-muted-foreground">
              {shading === "change" ? "No country gained or lost clicks between the two periods." : "Nothing to list yet."}
            </div>
          ) : listed.map((r, i) => {
            const pct = changeText(r.clicks, r.previous_clicks);
            const length = (shading === "change" ? Math.abs(r.change ?? 0) : r.clicks) / longest;
            const tone = shading === "change" ? ((r.change ?? 0) > 0 ? "text-green-400" : "text-red-400") : "text-primary";
            return (
              <div key={r.code} onMouseEnter={() => { setFocus(r.code); setTip(null); }} onMouseLeave={() => setFocus(null)}
                className={`flex flex-col gap-1 ${i ? "border-t border-border" : ""}`} style={{ padding: "7px 0" }}>
                <div className="flex items-baseline gap-3 text-sm">
                  <span className={`${SMALL} tabular-nums`} style={{ width: 14, flex: "none" }}>{i + 1}</span>
                  <span className="text-foreground" title={countryName(r.code)}
                    style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                      fontWeight: focus === r.code ? 600 : undefined }}>
                    {countryName(r.code)}
                  </span>
                  {shading === "change" ? (
                    <span className={`${tone} tabular-nums`}>
                      {(r.change ?? 0) > 0 ? "+" : "−"}{fmt(Math.abs(r.change ?? 0))}
                    </span>
                  ) : (
                    <span className="text-foreground tabular-nums">{fmt(r.clicks)}</span>
                  )}
                  <span className={`${SMALL} tabular-nums text-right`} style={{ width: 58, flex: "none" }}>
                    {shading === "change"
                      ? `${fmt(r.clicks)} now`
                      : r.share === null ? "—" : `${(r.share * 100).toFixed(1)}%`}
                  </span>
                  {shading === "clicks" && countries.enough && (
                    <span className={`text-xs tabular-nums text-right ${pct ? pct.tone : "text-muted-foreground"}`}
                      style={{ width: 62, flex: "none" }}>
                      {pct ? pct.text : "—"}
                    </span>
                  )}
                </div>
                <div style={{ position: "relative", height: 4, marginLeft: 26 }}>
                  <div className={`${tone} rounded-md`}
                    style={{ position: "absolute", top: 0, bottom: 0, left: 0, width: `${Math.max(length * 100, 1.5)}%`, background: "currentColor" }} />
                </div>
              </div>
            );
          })}
          {more > 0 && (
            <div className={`${SMALL} border-t border-border`} style={{ paddingTop: 8 }}>
              and {fmt(more)} more {more === 1 ? "country" : "countries"} on the map
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Top searches ────────────────────────────────────────────────────────────

const SPARK_W = 160;
const SPARK_H = 30;
// A line is coloured as rising or falling only past this change in clicks;
// a search that moved by a percent or two is steady, not falling.
const STEADY = 0.05;
const SHOWN = 10;

/** A search's clicks over the period, scaled to its own peak. */
function Spark({ values, tone, label }: { values: number[]; tone: string; label: string }) {
  if (values.length < 2) return <span className={SMALL}>—</span>;
  const pad = 3;
  const peak = Math.max(1, ...values);
  const x = (i: number) => (i / (values.length - 1)) * (SPARK_W - 2 * pad) + pad;
  const y = (v: number) => SPARK_H - pad - (v / peak) * (SPARK_H - 2 * pad);
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values.length - 1;
  return (
    <svg className={tone} viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} width={SPARK_W} height={SPARK_H} role="img" aria-label={label}
      style={{ display: "block" }}>
      <title>{label}</title>
      <path d={`${line} L${x(last).toFixed(1)},${SPARK_H} L${x(0).toFixed(1)},${SPARK_H} Z`} fill="currentColor" fillOpacity={0.15} />
      <path d={line} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(last)} cy={y(values[last])} r={2.2} fill="currentColor" />
    </svg>
  );
}

function TopSearches({ top }: { top: TopQueries }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const [all, setAll] = useState(false);
  const rows = all ? top.rows : top.rows.slice(0, SHOWN);
  const most = Math.max(1, ...top.rows.map((r) => r.clicks));
  const per = top.grain === "week" ? "week" : "day";
  return (
    <div className={PANEL}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className={HEADING}>Top searches</div>
        {top.rows.length > SHOWN && (
          <button type="button" className={buttonClass(false)} aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? `Show the top ${SHOWN}` : `Show all ${top.rows.length}`}
          </button>
        )}
      </div>
      <div className={SMALL}>
        Clicks in the last {top.days} days, {day(top.from)} to {day(top.to)}. Each line is clicks per {per}, drawn to its
        own peak, so it shows the shape and not the size; green rose and red fell by more than 5%.
        {top.enough
          ? ` Change is against the ${top.days} days before.`
          : ` Change appears once the ${top.days} days before are stored (${top.previous_days_stored} so far).`}{" "}
        Named searches only.
      </div>
      {top.rows.length === 0 ? (
        <div className="text-sm text-muted-foreground">Google named no search for this period.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm" style={{ minWidth: 820 }}>
            <thead>
              <tr className="border-b border-border">
                <th className={TH} style={{ width: 28 }} />
                <th className={TH}>Search</th>
                <th className={TH}>Clicks per {per}</th>
                <th className={`${TH} text-right`}>Clicks</th>
                <th className={`${TH} text-right`}>Change</th>
                <th className={`${TH} text-right`}>Impressions</th>
                <th className={`${TH} text-right`}>CTR</th>
                <th className={`${TH} text-right`}>Position</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => {
                const pct = changeText(r.clicks, r.previous_clicks);
                const rate = r.change !== null && r.previous_clicks ? r.change / r.previous_clicks : null;
                const tone = !r.change || (rate !== null && Math.abs(rate) < STEADY)
                  ? "text-primary" : r.change > 0 ? "text-green-400" : "text-red-400";
                const moved = r.position !== null && r.previous_position !== null ? r.previous_position - r.position : null;
                const low = Math.min(...r.series);
                const high = Math.max(...r.series);
                return (
                  <tr key={r.query} className="border-b border-border">
                    <td className={`px-3 py-2 ${SMALL} tabular-nums`}>{i + 1}</td>
                    <td className="px-3 py-2 text-foreground">
                      <div style={{ maxWidth: "24rem", overflowWrap: "anywhere" }}>
                        {r.query}
                        {r.branded && (
                          <span className="text-amber-400 border border-border rounded-md text-xs"
                            style={{ marginLeft: 8, padding: "1px 6px", whiteSpace: "nowrap" }}>brand</span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      <Spark values={r.series} tone={tone}
                        label={r.series.length < 2
                          ? "Not enough days stored for a line"
                          : `Clicks per ${per} from ${day(top.dates[0], false)}: between ${fmt(low)} and ${fmt(high)}, ${fmt(r.series[r.series.length - 1])} in the newest ${per}`} />
                    </td>
                    <td className="px-3 py-2 text-right">
                      <div className="text-foreground tabular-nums">{fmt(r.clicks)}</div>
                      <div style={{ position: "relative", height: 3, marginTop: 4 }}>
                        <div className="text-primary rounded-md"
                          style={{ position: "absolute", top: 0, bottom: 0, right: 0, width: `${Math.max((r.clicks / most) * 100, r.clicks ? 2 : 0)}%`,
                            background: "currentColor" }} />
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums" style={{ whiteSpace: "nowrap" }}>
                      {r.change === null ? <span className="text-muted-foreground">—</span> : (
                        <>
                          <div className={r.change > 0 ? "text-green-400" : r.change < 0 ? "text-red-400" : "text-muted-foreground"}>
                            {r.change > 0 ? "+" : r.change < 0 ? "−" : ""}{fmt(Math.abs(r.change))}
                          </div>
                          {pct && r.change !== 0 && <div className={`text-xs ${pct.tone}`}>{pct.text}</div>}
                        </>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right text-foreground tabular-nums">{fmt(r.impressions)}</td>
                    <td className="px-3 py-2 text-right text-foreground tabular-nums">{show("ctr", r.ctr)}</td>
                    <td className="px-3 py-2 text-right tabular-nums" style={{ whiteSpace: "nowrap" }}>
                      <div className="text-foreground">{show("position", r.position)}</div>
                      {moved !== null && Math.abs(moved) >= 0.05 && (
                        <div className={`text-xs ${moved > 0 ? "text-green-400" : "text-red-400"}`}
                          title={`Position ${show("position", r.previous_position)} in the ${top.days} days before`}>
                          {moved > 0 ? "▲" : "▼"} {Math.abs(moved).toFixed(1)}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ── Widget ──────────────────────────────────────────────────────────────────

export default function GscOverview(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;
  const importsHref = config.imports_href ?? "/plugin/google-search-console/imports";
  const propertiesHref = config.properties_href ?? "/plugin/google-search-console/properties";
  const onboardingHref = config.onboarding_href ?? "/plugin/google-search-console/onboarding";
  const settingsHref = config.settings_href ?? "/plugin/google-search-console/settings";

  // All hooks before any early return — React matches hooks by call order.
  const [sites, setSites] = useState<Array<{ site_url: string }>>([]);
  const [site, setSite] = useState<string>(ALL);
  const [days, setDays] = useState<number>(28);
  const [metric, setMetric] = useState<Metric>("clicks");
  const [data, setData] = useState<Overview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // While the connect guide is showing, the page asks again every half
  // minute, so a step ticks (and the first sync's days appear) without a
  // reload. `tick` only exists to make the request run again.
  const [tick, setTick] = useState(0);
  const connecting = !!data?.setup && !data.setup.done;
  // Before any website has been found there is nothing for the panels below
  // the guide to say, so the guide stands alone.
  const nothingFound = connecting && data?.setup?.websites_found === 0;

  const sdk = window.NousViz.widgets;

  useEffect(() => {
    if (!connecting) return undefined;
    const timer = window.setInterval(() => setTick((t) => t + 1), 30000);
    return () => window.clearInterval(timer);
  }, [connecting]);

  useEffect(() => {
    let cancelled = false;
    sdk
      .apiFetch(config.sites_endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: { sites?: Array<{ site_url: string }> }) => {
        if (!cancelled) setSites(payload.sites ?? []);
      })
      .catch(() => {
        // The picker is a convenience; "All websites" still works without it.
      });
    return () => {
      cancelled = true;
    };
  }, [config.sites_endpoint, sdk]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ days: String(days) });
    if (site) params.set("site_url", site);
    sdk
      .apiFetch(`${config.endpoint}?${params.toString()}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: Overview) => {
        if (cancelled) return;
        setData(payload);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [config.endpoint, site, days, sdk, tick]);

  const totals = data?.totals;
  const caution = data?.caution ?? [];
  const rangeLabel = RANGES.find((r) => r.days === days)?.label ?? `${days} days`;
  const metricLabel = METRICS.find((m) => m.key === metric)?.label ?? "";

  return (
    <div className="flex flex-col gap-4">
      {connecting && data?.setup && (
        <Connect setup={data.setup} settingsHref={settingsHref} propertiesHref={propertiesHref} />
      )}

      {!nothingFound && <div className="bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end">
        <div className="flex flex-col gap-1" style={{ minWidth: 240, flex: "1 1 240px" }}>
          <label htmlFor="gsc-overview-site" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            Website
          </label>
          <select id="gsc-overview-site" className={INPUT} value={site} onChange={(e) => setSite(e.target.value)}>
            <option value={ALL}>All websites</option>
            {sites.map((s) => (
              <option key={s.site_url} value={s.site_url}>{s.site_url}</option>
            ))}
          </select>
        </div>
        <div className="flex gap-2 flex-wrap">
          {RANGES.map((r) => (
            <button key={r.days} type="button" aria-pressed={r.days === days}
              className={buttonClass(r.days === days)} onClick={() => setDays(r.days)}>
              {r.label}
            </button>
          ))}
        </div>
        {loading && data && <span className={SMALL}>Loading…</span>}
      </div>}

      {loading && !data && (
        <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">Loading…</div>
      )}

      {error && (
        <div className="bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400">
          Couldn't load the overview ({error}). Check /system/logs?source=plugin_route.
        </div>
      )}

      {!error && data && !nothingFound && (
        <>
          <HistoryStrip history={data.history} single={!!site} propertiesHref={propertiesHref} />
          <Uploads uploads={data.uploads} current={data.uploads_current} importsHref={importsHref} />
          {(data.onboarding || data.context) && (
            <About block={data.onboarding} context={data.context} href={onboardingHref}
              tabHref={(tab) => `${onboardingHref.replace(/\/[^/]*$/, "")}/${tab}`} />
          )}

          {data.empty || !totals ? (
            <div className="bg-card border border-border rounded-lg p-6">
              <div className="text-sm text-foreground">No search data stored for this selection yet.</div>
              <div className="text-xs text-muted-foreground mt-1">
                Run a sync from Settings, or check the website's Last sync on the Properties tab.
              </div>
            </div>
          ) : (
            <>
              <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))" }}>
                {METRICS.map((m) => {
                  const before = delta(m.key, totals, data.previous);
                  const year = delta(m.key, totals, data.last_year);
                  const active = metric === m.key;
                  return (
                    <button key={m.key} type="button" aria-pressed={active} onClick={() => setMetric(m.key)}
                      className={
                        "text-left rounded-lg p-4 flex flex-col gap-1 border transition-colors " +
                        "focus:outline-none focus:ring-2 focus:ring-primary/50 " +
                        (active ? "bg-primary/20 border-primary/40" : "bg-card border-border hover:bg-secondary/30")
                      }>
                      <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">{m.label}</span>
                      <span className="text-2xl font-semibold tabular-nums text-foreground">{show(m.key, totals[m.key])}</span>
                      <span className="text-xs tabular-nums">
                        {before
                          ? <><span className={before.tone}>{before.text}</span><span className="text-muted-foreground"> vs the period before</span></>
                          : <span className="text-muted-foreground">{days === 480 ? "whole stored window" : "no earlier period stored"}</span>}
                      </span>
                      {days !== 480 && (
                        <span className="text-xs tabular-nums">
                          {year
                            ? <><span className={year.tone}>{year.text}</span><span className="text-muted-foreground"> vs last year{caution.includes(m.key) ? " *" : ""}</span></>
                            : <span className="text-muted-foreground">last year not stored</span>}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
              {caution.length > 0 && data.last_year && (
                <div className={SMALL}>
                  * Google counted {caution.map((c) => (c === "ctr" ? "CTR" : c)).join(", ")} differently last year
                  (see the notes under the chart). Year on year, clicks are the figure to trust.
                </div>
              )}

              <div className={PANEL}>
                <div className="flex flex-wrap items-baseline justify-between gap-3">
                  <div className={HEADING}>
                    {metricLabel} per {data.grain === "week" ? "week" : "day"}
                  </div>
                  <div className={SMALL}>
                    Last {rangeLabel}, {day(data.from)} to {day(data.to)}.
                    {metric === "position" ? " Lower is better, so the axis is turned upside down." : " Pick another number above to chart it."}
                  </div>
                </div>
                <Trend points={data.series ?? []} metric={metric} grain={data.grain ?? "day"} notes={data.notes ?? []} />
                <Notes notes={data.notes ?? []} />
              </div>

              <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(360px, 100%), 1fr))" }}>
                {data.brand && <Brand brand={data.brand} />}
                {data.named && <Named named={data.named} />}
              </div>

              {data.countries && <Places countries={data.countries} whole={days === 480} />}
              {data.top_queries && <TopSearches top={data.top_queries} />}
              {data.movers && <Movers movers={data.movers} />}
            </>
          )}
        </>
      )}
    </div>
  );
}
