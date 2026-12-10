/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscAi — the AI page (v0.12.0), first on the AI & Surfaces tab.
 *
 * Two kinds of number, kept apart on the page: what Google counted (its own
 * AI figures, fetched by the sync since v0.17.0; before that only from a
 * report the user uploads on the Imports tab) and what is guessed from how a
 * search is worded. Four figures, one chart that puts
 * Google's AI answers and all search on the same scale, six groups of
 * searches that read like prompts with examples, the pages Google's AI
 * shows with a reading each, and what the page cannot show.
 *
 * One request (`/ai`) carries the page. Every number is computed on the
 * server (src/google_search_console_ai.py); the only state here is which
 * website and which group is open.
 *
 * Same drawing rules as GscOverview and GscOpportunities: inline SVG lines
 * that scale with the container, every label in HTML, host utility classes
 * only.
 *
 * Dashboard YAML usage: see dashboards/ai.yaml.
 */

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

interface Config {
  endpoint: string;
  sites_endpoint: string;
  imports_path?: string;
}

interface Google {
  imported: boolean;          // "there are figures", however they arrived
  source?: "api" | "import";
  through: string | null;
  from?: string;
  impressions?: number;
  clicks?: number;
  previous_impressions?: number | null;
  impressions_change?: number | null;
  ctr?: number | null;
  all_ctr?: number | null;
}

// Where each website's AI figures come from, counted over the selection.
interface AiSource {
  websites: number;
  api: number;            // the sync has fetched days for these
  upload_only: number;    // only an uploaded report
  none: number;
  from: string | null;
  through: string | null;
}

interface LastImport {
  imported: boolean;
  imported_on?: string | null;
  days_ago?: number | null;
  covers_from?: string | null;
  covers_to?: string | null;
}

interface Week {
  week: string;
  all: number | null;
  ai: number | null;
  all_index: number | null;
  ai_index: number | null;
}

interface Example {
  query: string;
  impressions: number;
  clicks: number;
}

interface Group {
  id: string;
  label: string;
  what: string;
  searches: number;
  impressions: number;
  clicks: number;
  ctr: number | null;
  examples: Example[];
}

interface PageRow {
  site_url: string;
  page: string;
  ai_impressions: number;
  ai_clicks: number;
  all_impressions: number | null;
  share: number | null;
  clicks: number | null;
  clicks_year_ago: number | null;
  clicks_change: number | null;
  position: number | null;
  position_change: number | null;
  reading_kind: "ai" | "part" | "rank" | "other" | "good" | "quiet" | "unknown";
  reading: string;
}

interface Payload {
  site_url: string | null;
  empty: boolean;
  last_date: string | null;
  period_days?: number;
  from?: string;
  to?: string;
  google?: Google;
  last_import?: LastImport;
  ai_source?: AiSource;
  trend?: { base_week: string | null; has_ai: boolean; weeks: Week[] };
  prompts?: { searches: number; previous: number };
  hidden?: { total: number; named: number; share: number | null };
  groups?: Group[];
  pages?: {
    imported: boolean; rows: PageRow[]; source?: "api" | "import" | "mixed";
    from?: string | null; to?: string | null; snapshot?: string | null;
  };
  tracking_rule?: { min_words: number; min_days: number };
}

const ALL = "";

const PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
const HEADING = "text-sm font-semibold text-foreground";
const SMALL = "text-xs text-muted-foreground";
const TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
const TD = "px-3 py-2 text-foreground";
const NUM = "px-3 py-2 text-right text-foreground tabular-nums";
const INPUT =
  "w-full h-9 px-3 rounded-md bg-background border border-border text-sm " +
  "text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";

function day(iso: string | null | undefined, withYear = true): string {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: withYear ? "numeric" : undefined, timeZone: "UTC",
  });
}

const pct = (v: number | null | undefined, digits = 1): string =>
  v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;

/** "+31%" or "−12%", with a real minus sign. */
function signed(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined) return "—";
  const n = (Math.abs(v) * 100).toFixed(digits);
  return `${v < 0 ? "−" : "+"}${n}%`;
}

function niceCeiling(value: number): number {
  if (!(value > 0)) return 100;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
}

/** A page's path, so a long address does not push the table wide. */
function pathOf(url: string): string {
  try {
    const u = new URL(url);
    return (u.pathname + u.search) || "/";
  } catch {
    return url;
  }
}

function Empty({ children }: { children: ReactNode }) {
  return <div className="text-sm text-muted-foreground">{children}</div>;
}

// ── The four figures ────────────────────────────────────────────────────────
// Drawn here, not as host stat tiles: each needs a sentence under its number
// and the four must line up, which a label-and-number tile cannot do.

function Figure({ label, value, sub, muted }: { label: string; value: string; sub: string; muted?: boolean }) {
  return (
    <div className="bg-card border border-border rounded-lg p-4 flex flex-col gap-1" style={{ minWidth: 0 }}>
      <div className="text-xs font-medium uppercase tracking-wider text-muted-foreground" style={{ minHeight: "2.2em" }}>{label}</div>
      <div className={`font-semibold tabular-nums ${muted ? "text-muted-foreground" : "text-foreground"}`}
        style={{ fontSize: 26, lineHeight: 1.2 }}>{value}</div>
      <div className={SMALL}>{sub}</div>
    </div>
  );
}

// ── The chart ───────────────────────────────────────────────────────────────

const CHART_W = 1000;
const CHART_H = 180;

function Trend({ weeks, hasAi, baseWeek }: { weeks: Week[]; hasAi: boolean; baseWeek: string | null }) {
  const [hover, setHover] = useState<number | null>(null);
  const shown = useMemo(() => {
    const first = weeks.findIndex((w) => w.all_index !== null);
    return first < 0 ? [] : weeks.slice(first);
  }, [weeks]);
  const high = useMemo(
    () => niceCeiling(Math.max(100, ...shown.map((w) => Math.max(w.all_index ?? 0, w.ai_index ?? 0)))),
    [shown],
  );
  if (shown.length < 2) return <Empty>Not enough whole weeks stored to draw this yet.</Empty>;

  const n = shown.length;
  const x = (i: number) => (i / (n - 1)) * CHART_W;
  const y = (v: number) => CHART_H - (v / high) * CHART_H;
  // A line breaks where a week has no value, and starts again after it.
  const path = (key: "all_index" | "ai_index") => {
    let out = "";
    let pen = false;
    shown.forEach((w, i) => {
      const v = w[key];
      if (v === null) { pen = false; return; }
      out += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      pen = true;
    });
    return out.trim();
  };
  const hovered = hover !== null ? shown[hover] : null;
  const fmt = window.NousViz.widgets.formatNumber;
  const lastAi = [...shown].reverse().find((w) => w.ai_index !== null);
  const lastAll = shown[n - 1];

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-2">
          <span className="text-primary" style={{ display: "inline-block", width: 16, height: 2, background: "currentColor" }} />
          In AI answers{hasAi && lastAi ? `: ${lastAi.ai_index?.toFixed(0)}` : ": no figures yet"}
        </span>
        <span className="flex items-center gap-2">
          <span className="text-amber-400" style={{ display: "inline-block", width: 16, height: 2, background: "currentColor" }} />
          All search: {lastAll.all_index?.toFixed(0) ?? "—"}
        </span>
      </div>
      <div className="flex gap-3" style={{ paddingTop: 8 }}>
        <div className={`${SMALL} tabular-nums`} style={{ position: "relative", width: 40, height: CHART_H, flex: "none" }}>
          {[high, high / 2, 0].map((t, i) => (
            <span key={i} style={{ position: "absolute", right: 0, top: (i * CHART_H) / 2 - 7 }}>{Math.round(t)}</span>
          ))}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ position: "relative", height: CHART_H }}
            onMouseLeave={() => setHover(null)}
            onMouseMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = (e.clientX - rect.left) / rect.width;
              setHover(Math.max(0, Math.min(n - 1, Math.round(ratio * (n - 1)))));
            }}>
            <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} preserveAspectRatio="none" aria-hidden="true"
              style={{ position: "absolute", left: 0, top: 0, width: "100%", height: "100%", overflow: "visible" }}>
              {[0, CHART_H / 2, CHART_H].map((gy) => (
                <line key={gy} x1={0} y1={gy} x2={CHART_W} y2={gy} className="text-muted-foreground"
                  stroke="currentColor" strokeOpacity={gy === CHART_H ? 0.35 : 0.15} vectorEffect="non-scaling-stroke" />
              ))}
              <line x1={0} y1={y(100)} x2={CHART_W} y2={y(100)} className="text-muted-foreground" stroke="currentColor"
                strokeOpacity={0.35} strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
              <path d={path("all_index")} fill="none" className="text-amber-400" stroke="currentColor" strokeWidth={2}
                vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
              {hasAi && (
                <path d={path("ai_index")} fill="none" className="text-primary" stroke="currentColor" strokeWidth={2}
                  vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
              )}
            </svg>
            {hover !== null && hovered && (
              <>
                <div className="text-foreground"
                  style={{ position: "absolute", top: 0, bottom: 0, left: `${(hover / (n - 1)) * 100}%`, width: 1,
                    background: "currentColor", opacity: 0.35, pointerEvents: "none" }} />
                <div className="bg-card border border-border rounded-md px-3 py-2 text-xs"
                  style={{ position: "absolute", top: 8, pointerEvents: "none", whiteSpace: "nowrap", zIndex: 1,
                    left: `${(hover / (n - 1)) * 100}%`,
                    transform: hover > n * 0.6 ? "translateX(calc(-100% - 10px))" : "translateX(10px)" }}>
                  <div className="text-muted-foreground">Week of {day(hovered.week)}</div>
                  <div className="text-foreground tabular-nums">
                    {hovered.ai === null ? "No AI figures for this week" : `${fmt(hovered.ai)} in AI answers (${hovered.ai_index?.toFixed(0) ?? "—"})`}
                  </div>
                  <div className="text-foreground tabular-nums">
                    {hovered.all === null ? "—" : `${fmt(hovered.all)} all search (${hovered.all_index?.toFixed(0) ?? "—"})`}
                  </div>
                </div>
              </>
            )}
          </div>
          <div className={`flex justify-between ${SMALL} tabular-nums`} style={{ marginTop: 8 }}>
            <span>{day(shown[0].week)}</span>
            <span>{day(shown[n - 1].week)}</span>
          </div>
        </div>
      </div>
      <div className={SMALL}>
        Weekly impressions, whole weeks only, both set to 100 in the week of {day(baseWeek)} so their growth can be
        compared on one scale. {hasAi
          ? "The AI line is Google's own count."
          : "There is no AI line yet: it needs one whole week of Google's AI figures."}
      </div>
    </div>
  );
}

// ── A page's reading ────────────────────────────────────────────────────────

const READING_CLASS: Record<PageRow["reading_kind"], string> = {
  ai: "text-red-400", part: "text-amber-400", rank: "text-muted-foreground", other: "text-muted-foreground",
  good: "text-green-400", quiet: "text-muted-foreground", unknown: "text-muted-foreground",
};

// ── Widget ──────────────────────────────────────────────────────────────────

export default function GscAi(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;

  // All hooks before any early return — React matches hooks by call order.
  const [sites, setSites] = useState<Array<{ site_url: string }>>([]);
  const [site, setSite] = useState<string>(ALL);
  const [data, setData] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);

  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;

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
    const params = new URLSearchParams();
    if (site) params.set("site_url", site);
    const query = params.toString();
    sdk
      .apiFetch(query ? `${config.endpoint}?${query}` : config.endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: Payload) => {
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
  }, [config.endpoint, site, sdk]);

  const all = !site;
  const google = data?.google;
  const li = data?.last_import;
  const groups = data?.groups ?? [];
  // The group whose examples are open: the one clicked, else the first with any searches.
  const open = groups.find((g) => g.id === picked) ?? groups.find((g) => g.searches > 0) ?? groups[0];
  const pages = data?.pages;
  const hidden = data?.hidden;
  const prompts = data?.prompts;
  const period = data?.period_days ?? 28;
  const importsPath = config.imports_path ?? "/plugin/google-search-console/imports";
  const stale = li?.imported && typeof li.days_ago === "number" && li.days_ago > 35;
  const src = data?.ai_source;
  const fed = !!src && src.api > 0;   // the sync has fetched AI figures for the selection

  return (
    <div className="flex flex-col gap-4">
      <div className="bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end">
        <div className="flex flex-col gap-1" style={{ minWidth: 240, flex: "1 1 240px" }}>
          <label htmlFor="gsc-ai-site" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            Website
          </label>
          <select id="gsc-ai-site" className={INPUT} value={site} onChange={(e) => setSite(e.target.value)}>
            <option value={ALL}>All websites</option>
            {sites.map((s) => (
              <option key={s.site_url} value={s.site_url}>{s.site_url}</option>
            ))}
          </select>
        </div>
        <div className={SMALL} style={{ flex: "2 1 320px" }}>
          Two kinds of number on this page: what Google counted in its AI answers,
          and what is guessed from how a search is worded. They are never added together.
          {loading && data ? " Loading…" : ""}
        </div>
      </div>

      {loading && !data && (
        <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">Loading…</div>
      )}

      {error && (
        <div className="bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400">
          Couldn't load the AI page ({error}). Check /system/logs?source=plugin_route.
        </div>
      )}

      {!error && data && data.empty && (
        <div className="bg-card border border-border rounded-lg p-6">
          <div className="text-sm text-foreground">Nothing stored for this selection yet.</div>
          <div className="text-xs text-muted-foreground mt-1">
            Run a sync from Settings, or check the website's Last sync on the Properties tab.
          </div>
        </div>
      )}

      {!error && data && !data.empty && (
        <>
          <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(220px, 100%), 1fr))" }}>
            <Figure
              label="Times shown in Google's AI answers"
              value={google?.imported ? fmt(google.impressions ?? 0) : "—"}
              muted={!google?.imported}
              sub={google?.imported
                ? `${period} days to ${day(google.through)}, Google's own count.${
                    google.impressions_change === null || google.impressions_change === undefined
                      ? "" : ` ${google.impressions_change >= 0 ? "Up" : "Down"} ${pct(Math.abs(google.impressions_change), 0)} on the ${period} days before.`}`
                : "None yet. They arrive with the next sync."}
            />
            <Figure
              label="Clicks from AI answers"
              value={google?.imported ? fmt(google.clicks ?? 0) : "—"}
              muted={!google?.imported}
              sub={google?.imported
                ? `A click rate of ${pct(google.ctr)}, against ${pct(google.all_ctr)} for all search over the same days.`
                : "Comes with the same figures."}
            />
            <Figure
              label="Searches that read like prompts"
              value={fmt(prompts?.searches ?? 0)}
              sub={`Long, follow-up and instruction groups, each search counted once, last ${period} days. ${
                prompts && prompts.previous > 0 ? `${prompts.searches >= prompts.previous ? "Up" : "Down"} from ${fmt(prompts.previous)}.` : "None in the days before."}`}
            />
            <Figure
              label="Impressions Google hides"
              value={pct(hidden?.share, 0)}
              sub="From searches Google will not name. Prompts are over-represented here, so every guessed count is a floor."
            />
          </div>

          <div className={PANEL}>
            <div className={HEADING}>Google's AI answers against all search</div>
            <Trend weeks={data.trend?.weeks ?? []} hasAi={!!data.trend?.has_ai} baseWeek={data.trend?.base_week ?? null} />
            <div className="flex flex-wrap items-center gap-3 text-xs"
              style={{ borderTop: "1px solid hsl(var(--border))", paddingTop: 12 }}>
              {fed ? (
                <span className="text-muted-foreground" style={{ flex: "1 1 320px" }}>
                  Google's AI figures arrive with each sync
                  {src && src.websites > 1 && src.api < src.websites ? ` for ${src.api} of ${src.websites} websites` : ""}
                  {src?.from && src?.through ? `, ${day(src.from)} to ${day(src.through)}` : ""}.
                  {" "}Google offers them from 18 May 2026, with no average position and no list of searches.
                  {src && src.websites > 1 && src.api < src.websites
                    ? " The other websites get theirs on a coming sync."
                    : " For earlier days, import Google's report."}
                </span>
              ) : (
                <span className={stale || !li?.imported ? "text-amber-400" : "text-muted-foreground"} style={{ flex: "1 1 320px" }}>
                  Google's AI figures arrive with the next sync, back to 18 May 2026.{" "}
                  {li?.imported
                    ? `Until then this page shows the report you imported on ${day(li.imported_on)}${li.covers_to ? `, covering up to ${day(li.covers_to)}` : ""}.`
                    : "If a sync has run on this version and this line has not changed, Google refused the request: see the sync's log."}
                </span>
              )}
              <a href={importsPath}
                className="h-9 px-3 rounded-md border border-border bg-background text-sm text-foreground hover:bg-secondary/30 flex items-center">
                {fed ? "Import earlier days" : li?.imported ? "Import the latest" : "Import the report"}
              </a>
            </div>
          </div>

          <div className={PANEL}>
            <div className={HEADING}>Searches that read like prompts</div>
            <div className={SMALL}>
              Google does not say which searches came through AI Mode, so these groups go by wording. One search can
              sit in several groups, so do not add them up. Last {period} days, named searches only
              {all ? ", all websites" : ""}.
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" style={{ minWidth: 560 }}>
                <thead>
                  <tr className="border-b border-border">
                    <th className={TH}>Group</th>
                    <th className={`${TH} text-right`}>Searches</th>
                    <th className={`${TH} text-right`}>Impressions</th>
                    <th className={`${TH} text-right`}>Clicks</th>
                    <th className={`${TH} text-right`}>Click rate</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((g) => {
                    const on = open?.id === g.id;
                    return (
                      <tr key={g.id} tabIndex={0} role="button" aria-pressed={on}
                        className={`border-b border-border cursor-pointer hover:bg-secondary/30 ${on ? "bg-primary/20" : ""}`}
                        onClick={() => setPicked(g.id)}
                        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setPicked(g.id); } }}>
                        <td className={TD}>{g.label}</td>
                        <td className={NUM}>{fmt(g.searches)}</td>
                        <td className={NUM}>{fmt(g.impressions)}</td>
                        <td className={NUM}>{fmt(g.clicks)}</td>
                        <td className={NUM}>{pct(g.ctr)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {open && (
              <div className="border border-border rounded-md p-3 flex flex-col gap-2">
                <div className="text-sm font-semibold text-foreground">{open.label}</div>
                <div className={SMALL}>
                  {open.what}
                  {open.id === "tracking" && data.tracking_rule
                    ? ` Counted here: ${data.tracking_rule.min_words} words or more, seen on at least ${data.tracking_rule.min_days} of the ${period} days.`
                    : ""}
                </div>
                {open.examples.length === 0 ? <Empty>No named search matched in these {period} days.</Empty> : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm" style={{ minWidth: 420 }}>
                      <thead>
                        <tr className="border-b border-border">
                          <th className={TH}>{open.searches > open.examples.length ? `Biggest ${open.examples.length} of ${fmt(open.searches)}` : "Searches"}</th>
                          <th className={`${TH} text-right`}>Impressions</th>
                          <th className={`${TH} text-right`}>Clicks</th>
                        </tr>
                      </thead>
                      <tbody>
                        {open.examples.map((x) => (
                          <tr key={x.query} className="border-b border-border">
                            <td className={TD}><div style={{ maxWidth: "40rem", overflowWrap: "anywhere" }}>{x.query}</div></td>
                            <td className={NUM}>{fmt(x.impressions)}</td>
                            <td className={NUM}>{fmt(x.clicks)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>

          <div className={PANEL}>
            <div className={HEADING}>Pages Google's AI shows</div>
            {!pages?.imported ? (
              <Empty>
                No pages yet. They arrive with the next sync: each page Google shows in its AI answers appears here
                with how much of its visibility is inside one.
              </Empty>
            ) : (
              <>
                <div className={SMALL}>
                  {pages.source === "import" ? "From the report you imported" : "Google's own count"}
                  {pages.from && pages.to ? `, ${day(pages.from)} to ${day(pages.to)}` : ""}
                  {pages.source === "mixed" ? " (each website over its own dates)" : ""}. The share
                  is how much of a page's visibility now happens inside an AI answer. Clicks are set against the same
                  dates a year earlier. A high share with falling clicks is the page being read by the AI instead of
                  visited.
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm" style={{ minWidth: 820 }}>
                    <thead>
                      <tr className="border-b border-border">
                        <th className={TH}>Page</th>
                        <th className={`${TH} text-right`}>In AI answers</th>
                        <th className={`${TH} text-right`}>All impressions</th>
                        <th className={`${TH} text-right`}>Share in AI</th>
                        <th className={`${TH} text-right`}>Clicks, year on year</th>
                        <th className={TH}>Reading</th>
                      </tr>
                    </thead>
                    <tbody>
                      {pages.rows.map((r) => (
                        <tr key={`${r.site_url}|${r.page}`} className="border-b border-border">
                          <td className={TD}>
                            <div style={{ maxWidth: "24rem", overflowWrap: "anywhere" }} title={r.page}>{pathOf(r.page)}</div>
                            {all && <div className={SMALL}>{r.site_url}</div>}
                          </td>
                          <td className={NUM}>{fmt(r.ai_impressions)}</td>
                          <td className={NUM}>{r.all_impressions === null ? "—" : fmt(r.all_impressions)}</td>
                          <td className={NUM}>{pct(r.share, 0)}</td>
                          <td className={`px-3 py-2 text-right tabular-nums ${
                            r.clicks_change === null ? "text-muted-foreground" : r.clicks_change <= -0.1 ? "text-red-400" : r.clicks_change >= 0.1 ? "text-green-400" : "text-foreground"}`}
                            title={r.clicks === null ? undefined : `${fmt(r.clicks)} clicks${r.clicks_year_ago === null ? "" : `, ${fmt(r.clicks_year_ago)} a year earlier`}`}>
                            {signed(r.clicks_change, 1)}
                          </td>
                          <td className={`px-3 py-2 ${READING_CLASS[r.reading_kind]}`}>{r.reading}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>

          <div className={PANEL}>
            <div className={HEADING}>What this page cannot show</div>
            <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))" }}>
              <div className="flex flex-col gap-1">
                <div className="text-sm text-foreground">Which searches were AI</div>
                <div className={SMALL}>
                  Google counts AI Overviews and AI Mode inside the normal totals and does not mark the searches. The
                  groups above are an informed guess.
                </div>
              </div>
              <div className="flex flex-col gap-1">
                <div className="text-sm text-foreground">Searches Google hides</div>
                <div className={SMALL}>
                  {hidden?.share === null || hidden?.share === undefined
                    ? "Google does not name every search."
                    : `${pct(hidden.share, 0)} of your impressions come from searches Google does not name.`}{" "}
                  Long, one-off prompts are exactly the kind it hides, so every count here is a floor.
                </div>
              </div>
              <div className="flex flex-col gap-1">
                <div className="text-sm text-foreground">Other assistants</div>
                <div className={SMALL}>
                  ChatGPT, Perplexity and the Gemini app never appear in Search Console. Visits they send show up as
                  referrals in your analytics, not here.
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
