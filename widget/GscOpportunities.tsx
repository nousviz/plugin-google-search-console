/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscOpportunities — the Opportunities tab (v0.8.0).
 *
 * Where the next clicks are, from data already stored: searches clicked less
 * than the site's own rate for their position, searches within reach of the
 * top three, searches the site has never served well, searches asking for a
 * PDF, and searches naming this year against next year.
 *
 * One request (`/opportunities`) carries the page. Every number is computed
 * on the server (src/google_search_console_opportunities.py); the two
 * filters on the missed-clicks list work here on the rows already loaded.
 *
 * Same drawing rules as GscOverview: inline SVG lines that scale with the
 * container, every label in HTML, host utility classes only.
 *
 * Dashboard YAML usage: see dashboards/opportunities.yaml.
 */

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

interface Config {
  endpoint: string;
  sites_endpoint: string;
  onboarding_href?: string;
}

interface CurvePoint {
  position: number;
  label: string;
  clicks: number;
  impressions: number;
  searches: number;
  ctr: number | null;
}

interface Search {
  site_url: string;
  query: string;
  clicks: number;
  impressions: number;
  ctr: number;
  position: number;
  previous_position: number | null;
}

interface Missed extends Search {
  usual_ctr: number;
  missed: number;
  note: string;
}

interface Close extends Search {
  moved: number | null;
  clicks_at_three: number | null;
  gain: number | null;
}

interface Never {
  site_url: string;
  query: string;
  best_position: number;
  impressions: number;
  clicks: number;
  days_seen: number;
  last_seen: string | null;
}

interface Matching {
  site_url: string;
  query: string;
  impressions: number;
  clicks: number;
  position: number;
}

interface Week {
  week: string;
  this_year: number;
  next_year: number;
}

interface PairWindow {
  stored: boolean;
  from: string | null;
  to: string | null;
  pairs: number;
  days: number;
  capped: boolean;
}

interface Supporting extends PairWindow {
  rows: Array<{ site_url: string; query: string; page: string; position: number; impressions: number; clicks: number }>;
  main_pages: "named" | "mixed" | "top";
  main_count: number;
  min_position: number;
  min_impressions: number;
}

interface Payload {
  site_url: string | null;
  empty: boolean;
  last_date: string | null;
  period_days?: number;
  curve_days?: number;
  from?: string;
  to?: string;
  min_impressions?: number;
  curve?: CurvePoint[];
  missed?: Missed[];
  close?: Close[];
  supporting?: Supporting;
  value?: {
    from: string;
    to: string;
    rows: Array<{ site_url: string; page: string; clicks: number; value: number | null; source: "own" | "all" | null; worth: number | null }>;
    any_value: boolean;
    valued: number;
    worth: number;
  };
  never_ranked?: Never[];
  pdf?: Matching[];
  year?: {
    this_year: number;
    next_year: number;
    weeks: Week[];
    crossed_week: string | null;
    any: boolean;
    next_year_searches: Matching[];
  };
}

const ALL = "";
const SHOWN = 12;

const PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
const HEADING = "text-sm font-semibold text-foreground";
const SMALL = "text-xs text-muted-foreground";
const TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
const TD = "px-3 py-2 text-foreground";
const NUM = "px-3 py-2 text-right text-foreground tabular-nums";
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

function day(iso: string | null | undefined, withYear = true): string {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: withYear ? "numeric" : undefined, timeZone: "UTC",
  });
}

const pct = (v: number | null | undefined, digits = 1): string =>
  v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;

function niceCeiling(value: number): number {
  if (!(value > 0)) return 1;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
}

function compact(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1).replace(".0", "")}M`;
  if (value >= 10_000) return `${Math.round(value / 1000)}K`;
  return window.NousViz.widgets.formatNumber(Math.round(value));
}

/** The search text, with the website underneath when several are shown. */
function Query({ row, all, note }: { row: { query: string; site_url: string }; all: boolean; note?: string }) {
  return (
    <td className={TD}>
      <div style={{ maxWidth: "28rem", overflowWrap: "anywhere" }}>{row.query}</div>
      {all && <div className={SMALL}>{row.site_url}</div>}
      {note ? <div className={SMALL}>{note}</div> : null}
    </td>
  );
}

function More({ total, open, onToggle }: { total: number; open: boolean; onToggle: () => void }) {
  if (total <= SHOWN) return null;
  return (
    <div>
      <button type="button" className={buttonClass(false)} onClick={onToggle}>
        {open ? "Show fewer" : `Show all ${total}`}
      </button>
    </div>
  );
}

/** A page's path, so a long address does not push a table wide. */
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

// ── Click rate by position ──────────────────────────────────────────────────

function Curve({ curve, days }: { curve: CurvePoint[]; days: number }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const top = curve.filter((c) => c.position <= 10);
  const max = Math.max(0.0001, ...top.map((c) => c.ctr ?? 0));
  const known = top.filter((c) => c.ctr !== null).length;
  return (
    <div className="flex flex-col gap-2" style={{ flex: "1 1 300px", minWidth: 0 }}>
      <div className="text-xs font-semibold text-foreground">Your click rate at each position</div>
      <div className="flex items-end border-b border-border" style={{ height: 170, gap: 2 }}>
        {top.map((c) => (
          <div key={c.position} className="flex flex-col items-center"
            title={c.ctr === null
              ? `Position ${c.position}: too few impressions to say (${fmt(c.impressions)})`
              : `Position ${c.position}: ${pct(c.ctr)} of ${fmt(c.impressions)} impressions clicked`}
            style={{ flex: 1, height: "100%", justifyContent: "flex-end", gap: 4 }}>
            <span className={`${SMALL} tabular-nums`} style={{ fontSize: 11 }}>
              {c.ctr === null ? "—" : (c.ctr * 100).toFixed(1)}
            </span>
            <div className="text-primary"
              style={{ width: "100%", maxWidth: 24, height: c.ctr === null ? 0 : Math.max(2, (c.ctr / max) * 130),
                background: "currentColor", borderRadius: "4px 4px 0 0" }} />
          </div>
        ))}
      </div>
      <div className={`flex ${SMALL} tabular-nums`} style={{ gap: 2 }}>
        {top.map((c) => (
          <span key={c.position} style={{ flex: 1, textAlign: "center" }}>{c.position}</span>
        ))}
      </div>
      <div className={SMALL}>
        Per cent of impressions clicked, by position in Google, from your own non-brand searches
        over {days} days.
        {known < 10 && " A dash means too few impressions at that position to trust a rate; searches there are not compared."}
      </div>
    </div>
  );
}

// ── The year chart ──────────────────────────────────────────────────────────

const CHART_W = 1000;
const CHART_H = 160;

function YearChart({ weeks, thisYear, nextYear }: { weeks: Week[]; thisYear: number; nextYear: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const high = useMemo(
    () => niceCeiling(Math.max(1, ...weeks.map((w) => Math.max(w.this_year, w.next_year)))),
    [weeks],
  );
  if (weeks.length < 2) return <Empty>Not enough whole weeks stored to draw this yet.</Empty>;

  const n = weeks.length;
  const x = (i: number) => (i / (n - 1)) * CHART_W;
  const y = (v: number) => CHART_H - (v / high) * CHART_H;
  const path = (key: "this_year" | "next_year") =>
    weeks.map((w, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(w[key]).toFixed(1)}`).join(" ");
  const hovered = hover !== null ? weeks[hover] : null;
  const fmt = window.NousViz.widgets.formatNumber;

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-2">
          <span className="text-primary" style={{ display: "inline-block", width: 16, height: 2, background: "currentColor" }} />
          Searches with {nextYear}
        </span>
        <span className="flex items-center gap-2">
          <span className="text-amber-400" style={{ display: "inline-block", width: 16, height: 2, background: "currentColor" }} />
          Searches with {thisYear}
        </span>
      </div>
      <div className="flex gap-3" style={{ paddingTop: 8 }}>
        <div className={`${SMALL} tabular-nums`} style={{ position: "relative", width: 40, height: CHART_H, flex: "none" }}>
          {[high, high / 2, 0].map((t, i) => (
            <span key={i} style={{ position: "absolute", right: 0, top: (i * CHART_H) / 2 - 7 }}>{compact(t)}</span>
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
              <path d={path("this_year")} fill="none" className="text-amber-400" stroke="currentColor" strokeWidth={2}
                vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
              <path d={path("next_year")} fill="none" className="text-primary" stroke="currentColor" strokeWidth={2}
                vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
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
                  <div className="text-foreground tabular-nums">{fmt(hovered.next_year)} with {nextYear}</div>
                  <div className="text-foreground tabular-nums">{fmt(hovered.this_year)} with {thisYear}</div>
                </div>
              </>
            )}
          </div>
          <div className={`flex justify-between ${SMALL} tabular-nums`} style={{ marginTop: 8 }}>
            <span>{day(weeks[0].week)}</span>
            <span>{day(weeks[n - 1].week)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Widget ──────────────────────────────────────────────────────────────────

export default function GscOpportunities(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;

  // All hooks before any early return — React matches hooks by call order.
  const [sites, setSites] = useState<Array<{ site_url: string }>>([]);
  const [site, setSite] = useState<string>(ALL);
  const [data, setData] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [topTen, setTopTen] = useState(true);
  const [lowRate, setLowRate] = useState(false);
  const [topic, setTopic] = useState<"support" | "never" | "pdf">("support");
  const [open, setOpen] = useState<Record<string, boolean>>({});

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
        setOpen({});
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
  const missed = useMemo(
    () => (data?.missed ?? []).filter((m) => (!topTen || m.position < 10.5) && (!lowRate || m.ctr <= 0.01)),
    [data, topTen, lowRate],
  );
  const missedTotal = missed.reduce((sum, m) => sum + m.missed, 0);
  const cut = <T,>(rows: T[], key: string): T[] => (open[key] ? rows : rows.slice(0, SHOWN));
  const toggle = (key: string) => setOpen((o) => ({ ...o, [key]: !o[key] }));

  const close = data?.close ?? [];
  const worth = data?.value;
  const onboardingHref = config.onboarding_href ?? "/plugin/google-search-console/onboarding";
  const money = (v: number): string => v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const supporting = data?.supporting;
  const support = supporting?.rows ?? [];
  const never = data?.never_ranked ?? [];
  const pdf = data?.pdf ?? [];
  const year = data?.year;
  const period = data?.period_days ?? 28;
  const latest = year && year.weeks.length ? year.weeks[year.weeks.length - 1] : null;

  return (
    <div className="flex flex-col gap-4">
      <div className="bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end">
        <div className="flex flex-col gap-1" style={{ minWidth: 240, flex: "1 1 240px" }}>
          <label htmlFor="gsc-opps-site" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            Website
          </label>
          <select id="gsc-opps-site" className={INPUT} value={site} onChange={(e) => setSite(e.target.value)}>
            <option value={ALL}>All websites</option>
            {sites.map((s) => (
              <option key={s.site_url} value={s.site_url}>{s.site_url}</option>
            ))}
          </select>
        </div>
        <div className={SMALL} style={{ flex: "2 1 320px" }}>
          Non-brand searches that Google names, with at least {data?.min_impressions ?? 100} impressions
          in {period} days. Google hides the rest, so every list here is a floor.
          {loading && data ? " Loading…" : ""}
        </div>
      </div>

      {loading && !data && (
        <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">Loading…</div>
      )}

      {error && (
        <div className="bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400">
          Couldn't load the opportunities ({error}). Check /system/logs?source=plugin_route.
        </div>
      )}

      {!error && data && data.empty && (
        <div className="bg-card border border-border rounded-lg p-6">
          <div className="text-sm text-foreground">No searches stored for this selection yet.</div>
          <div className="text-xs text-muted-foreground mt-1">
            Run a sync from Settings, or check the website's Last sync on the Properties tab.
          </div>
        </div>
      )}

      {!error && data && !data.empty && (
        <>
          <div className={PANEL}>
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <div className={HEADING}>Clicks you are missing</div>
              <div className="text-sm text-foreground tabular-nums">
                <span className="font-semibold">{fmt(missedTotal)}</span>
                <span className="text-muted-foreground"> clicks in {period} days, {missed.length} {missed.length === 1 ? "search" : "searches"}</span>
              </div>
            </div>
            <div className={SMALL}>
              Searches where you already rank but fewer people click than your other searches at that
              position. A better title or description is the usual fix, and it needs no change in ranking.
            </div>
            <div className="flex flex-wrap" style={{ gap: 24 }}>
              <Curve curve={data.curve ?? []} days={data.curve_days ?? 90} />
              <div className="flex flex-col gap-3" style={{ flex: "3 1 520px", minWidth: 0 }}>
                <div className="flex flex-wrap gap-2">
                  <button type="button" aria-pressed={topTen} className={buttonClass(topTen)} onClick={() => setTopTen((v) => !v)}>
                    Position 10 or better
                  </button>
                  <button type="button" aria-pressed={lowRate} className={buttonClass(lowRate)} onClick={() => setLowRate((v) => !v)}>
                    Click rate 1% or lower
                  </button>
                </div>
                {missed.length === 0 ? (
                  <Empty>
                    {(data.missed ?? []).length === 0
                      ? "No search falls short of your usual click rate for its position."
                      : "No search matches both filters. Switch one off."}
                  </Empty>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm" style={{ minWidth: 620 }}>
                      <thead>
                        <tr className="border-b border-border">
                          <th className={TH}>Search</th>
                          <th className={`${TH} text-right`}>Position</th>
                          <th className={`${TH} text-right`}>Impressions</th>
                          <th className={`${TH} text-right`}>Click rate</th>
                          <th className={`${TH} text-right`}>Usual here</th>
                          <th className={`${TH} text-right`}>Clicks missed</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cut(missed, "missed").map((m) => (
                          <tr key={`${m.site_url}|${m.query}`} className="border-b border-border">
                            <Query row={m} all={all} note={m.note} />
                            <td className={NUM}>{m.position.toFixed(1)}</td>
                            <td className={NUM}>{fmt(m.impressions)}</td>
                            <td className={NUM}>{pct(m.ctr)}</td>
                            <td className="px-3 py-2 text-right text-muted-foreground tabular-nums">{pct(m.usual_ctr)}</td>
                            <td className={`${NUM} font-semibold`}>{fmt(m.missed)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <More total={missed.length} open={!!open.missed} onToggle={() => toggle("missed")} />
              </div>
            </div>
          </div>

          <div className={PANEL}>
            <div className={HEADING}>Close to the top</div>
            <div className={SMALL}>
              Searches where you sit at positions 4 to 20. A small move up is worth the most here. The last
              column is what position 3 would bring at your own click rate.
            </div>
            {close.length === 0 ? (
              <Empty>No search sits at positions 4 to 20 with enough impressions.</Empty>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm" style={{ minWidth: 700 }}>
                  <thead>
                    <tr className="border-b border-border">
                      <th className={TH}>Search</th>
                      <th className={`${TH} text-right`}>Position</th>
                      <th className={`${TH} text-right`}>Move in {period} days</th>
                      <th className={`${TH} text-right`}>Impressions</th>
                      <th className={`${TH} text-right`}>Clicks now</th>
                      <th className={`${TH} text-right`}>At position 3</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cut(close, "close").map((c) => (
                      <tr key={`${c.site_url}|${c.query}`} className="border-b border-border">
                        <Query row={c} all={all} />
                        <td className={NUM}>{c.position.toFixed(1)}</td>
                        <td className={`px-3 py-2 text-right tabular-nums ${
                          c.moved === null || Math.abs(c.moved) < 0.05 ? "text-muted-foreground" : c.moved < 0 ? "text-green-400" : "text-red-400"}`}>
                          {c.moved === null ? "new" : Math.abs(c.moved) < 0.05 ? "no move" : `${c.moved < 0 ? "up" : "down"} ${Math.abs(c.moved).toFixed(1)}`}
                        </td>
                        <td className={NUM}>{fmt(c.impressions)}</td>
                        <td className={NUM}>{fmt(c.clicks)}</td>
                        <td className={`${NUM} font-semibold`}>{c.clicks_at_three === null ? "—" : fmt(c.clicks_at_three)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <More total={close.length} open={!!open.close} onToggle={() => toggle("close")} />
          </div>

          <div className={PANEL}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className={HEADING}>Topics you do not cover yet</div>
              <div className="flex flex-wrap gap-2">
                <button type="button" aria-pressed={topic === "support"} className={buttonClass(topic === "support")} onClick={() => setTopic("support")}>
                  Supporting topics ({support.length})
                </button>
                <button type="button" aria-pressed={topic === "never"} className={buttonClass(topic === "never")} onClick={() => setTopic("never")}>
                  Never ranked well ({never.length})
                </button>
                <button type="button" aria-pressed={topic === "pdf"} className={buttonClass(topic === "pdf")} onClick={() => setTopic("pdf")}>
                  Asking for a PDF ({pdf.length})
                </button>
              </div>
            </div>
            {topic === "support" ? (
              <>
                <div className={SMALL}>
                  Real searches Google already ties to one of your main pages, where that page ranks
                  at {supporting?.min_position ?? 50} or worse because it does not answer them. Each one is a supporting post
                  waiting to be written, linked back to the page.{" "}
                  {supporting?.main_pages === "named"
                    ? "Main pages are the money pages you named on the Onboarding tab."
                    : supporting?.main_pages === "mixed"
                      ? "Main pages are the money pages named on the Onboarding tab, or a website's most-clicked pages where none are named."
                      : `Main pages are your ${supporting?.main_count ?? 20} most-clicked pages; name your money pages on the Onboarding tab to choose them yourself.`}
                  {supporting?.stored ? ` ${day(supporting.from)} to ${day(supporting.to)}.` : ""}
                  {supporting?.capped ? " This website has more search-and-page pairs than are kept, so this list is a sample." : ""}
                </div>
                {!supporting?.stored ? (
                  <Empty>This list fills in after the next sync: it needs each search together with its page, which the sync started fetching in v0.13.0.</Empty>
                ) : support.length === 0 ? (
                  <Empty>Nothing here: no main page is being shown for a search it does not answer.</Empty>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm" style={{ minWidth: 620 }}>
                      <thead>
                        <tr className="border-b border-border">
                          <th className={TH}>Search</th>
                          <th className={TH}>The page Google shows</th>
                          <th className={`${TH} text-right`}>Position</th>
                          <th className={`${TH} text-right`}>Impressions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cut(support, "support").map((r) => (
                          <tr key={`${r.site_url}|${r.query}|${r.page}`} className="border-b border-border">
                            <Query row={r} all={all} />
                            <td className={TD}><div style={{ maxWidth: "22rem", overflowWrap: "anywhere" }} title={r.page}>{pathOf(r.page)}</div></td>
                            <td className={NUM}>{r.position.toFixed(1)}</td>
                            <td className={NUM}>{fmt(r.impressions)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <More total={support.length} open={!!open.support} onToggle={() => toggle("support")} />
              </>
            ) : topic === "never" ? (
              <>
                <div className={SMALL}>
                  Searches where your best position, in everything stored, is 30 or worse. Google keeps trying
                  a page of yours for them and it never fits. These need a page of their own.
                </div>
                {never.length === 0 ? <Empty>Nothing here: every search with real demand has ranked better than 30 at some point.</Empty> : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm" style={{ minWidth: 620 }}>
                      <thead>
                        <tr className="border-b border-border">
                          <th className={TH}>Search</th>
                          <th className={`${TH} text-right`}>Best position</th>
                          <th className={`${TH} text-right`}>Impressions</th>
                          <th className={`${TH} text-right`}>Days seen</th>
                          <th className={`${TH} text-right`}>Last seen</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cut(never, "never").map((r) => (
                          <tr key={`${r.site_url}|${r.query}`} className="border-b border-border">
                            <Query row={r} all={all} />
                            <td className={NUM}>{r.best_position.toFixed(1)}</td>
                            <td className={NUM}>{fmt(r.impressions)}</td>
                            <td className={NUM}>{fmt(r.days_seen)}</td>
                            <td className="px-3 py-2 text-right text-muted-foreground tabular-nums">{day(r.last_seen)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <More total={never.length} open={!!open.never} onToggle={() => toggle("never")} />
              </>
            ) : (
              <>
                <div className={SMALL}>
                  Searches that include the word PDF, last {data.curve_days ?? 90} days. People want something to
                  download or print. A PDF version on the page that already ranks is a cheap win.
                </div>
                {pdf.length === 0 ? <Empty>Nobody searched for a PDF and found you.</Empty> : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm" style={{ minWidth: 520 }}>
                      <thead>
                        <tr className="border-b border-border">
                          <th className={TH}>Search</th>
                          <th className={`${TH} text-right`}>Position</th>
                          <th className={`${TH} text-right`}>Impressions</th>
                          <th className={`${TH} text-right`}>Clicks</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cut(pdf, "pdf").map((r) => (
                          <tr key={`${r.site_url}|${r.query}`} className="border-b border-border">
                            <Query row={r} all={all} />
                            <td className={NUM}>{r.position.toFixed(1)}</td>
                            <td className={NUM}>{fmt(r.impressions)}</td>
                            <td className={NUM}>{fmt(r.clicks)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <More total={pdf.length} open={!!open.pdf} onToggle={() => toggle("pdf")} />
              </>
            )}
          </div>

          {worth && worth.rows.length > 0 && (
            <div className={PANEL}>
              <div className={HEADING}>What each page is worth</div>
              <div className={SMALL}>
                Clicks times what a click would cost to buy. Google does not supply the cost, so it comes from you, in
                your own currency.{" "}
                {worth.any_value
                  ? `${worth.valued} of these ${worth.rows.length} pages have a value: together ${money(worth.worth)} in ${period} days.`
                  : "None is set yet, so nothing can be worked out."}{" "}
                <a className="text-primary" href={onboardingHref}>{worth.any_value ? "Edit values" : "Add values"}</a>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm" style={{ minWidth: 560 }}>
                  <thead>
                    <tr className="border-b border-border">
                      <th className={TH}>Page</th>
                      <th className={`${TH} text-right`}>Clicks, {period} days</th>
                      <th className={`${TH} text-right`}>Value of a click</th>
                      <th className={`${TH} text-right`}>Worth, {period} days</th>
                    </tr>
                  </thead>
                  <tbody>
                    {worth.rows.map((r) => (
                      <tr key={`${r.site_url}|${r.page}`} className="border-b border-border">
                        <td className={TD}>
                          <div style={{ maxWidth: "26rem", overflowWrap: "anywhere" }} title={r.page}>{pathOf(r.page)}</div>
                          {all && <div className={SMALL}>{r.site_url}</div>}
                        </td>
                        <td className={NUM}>{fmt(r.clicks)}</td>
                        <td className={NUM}>
                          {r.value === null
                            ? <a className="text-primary" href={onboardingHref}>Add a value</a>
                            : <>{money(r.value)}{r.source === "all" && <div className={SMALL}>every page</div>}</>}
                        </td>
                        <td className={r.worth === null ? "px-3 py-2 text-right text-muted-foreground" : `${NUM} font-semibold`}>
                          {r.worth === null ? "not set" : money(r.worth)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {year && (
            <div className={PANEL}>
              <div className={HEADING}>The year in the search</div>
              {!year.any ? (
                <Empty>No stored search names {year.this_year} or {year.next_year}.</Empty>
              ) : (
                <>
                  <div className={SMALL}>
                    Weekly impressions for searches naming {year.this_year} and {year.next_year}.{" "}
                    {year.crossed_week
                      ? `Searches naming ${year.next_year} have been ahead since the week of ${day(year.crossed_week)}: time to update pages that still say ${year.this_year}.`
                      : latest && latest.next_year > 0
                        ? `${year.next_year} is not ahead yet (${fmt(latest.next_year)} against ${fmt(latest.this_year)} in the latest week).`
                        : `Nobody is searching for ${year.next_year} yet.`}
                  </div>
                  <YearChart weeks={year.weeks} thisYear={year.this_year} nextYear={year.next_year} />
                  {year.next_year_searches.length > 0 && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm" style={{ minWidth: 520 }}>
                        <thead>
                          <tr className="border-b border-border">
                            <th className={TH}>Searches naming {year.next_year}, last {period} days</th>
                            <th className={`${TH} text-right`}>Position</th>
                            <th className={`${TH} text-right`}>Impressions</th>
                            <th className={`${TH} text-right`}>Clicks</th>
                          </tr>
                        </thead>
                        <tbody>
                          {year.next_year_searches.map((r) => (
                            <tr key={`${r.site_url}|${r.query}`} className="border-b border-border">
                              <Query row={r} all={all} />
                              <td className={NUM}>{r.position.toFixed(1)}</td>
                              <td className={NUM}>{fmt(r.impressions)}</td>
                              <td className={NUM}>{fmt(r.clicks)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
