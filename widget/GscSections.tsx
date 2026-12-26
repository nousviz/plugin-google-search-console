/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscSections — the Sections tab (v0.18.0).
 *
 * Which part of a website moved between this period and the one before, and
 * whether it was one page or many. A section is a name and a pattern matched
 * against the page address; a page belongs to the first section that matches
 * it and the rest fall into "Other", so the rows add up to the page total.
 *
 * Every figure and every sentence is worked out on the server each time the
 * page loads (src/google_search_console_sections.py). After a write the
 * widget re-reads rather than patching its own state: the server is the
 * authority on which page is in which section.
 *
 * Same drawing rules as the other widgets here: inline SVG lines, labels in
 * HTML, host utility classes only.
 *
 * Dashboard YAML usage: see dashboards/sections.yaml.
 */

import { useCallback, useEffect, useState } from "react";

interface Config {
  endpoint: string;
  sites_endpoint: string;
}

type Metric = "clicks" | "impressions";

interface Figures {
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
}

interface Summary {
  now: Figures;
  before: Figures | null;
  pages: number;
  change: number | null;
  change_pct: number | null;
  pages_before?: number;
  rose?: number;
  fell?: number;
  new?: number;
  gone?: number;
  gain?: number;
  loss?: number;
  typical_pct?: number | null;
  reading: { kind: string; text: string } | null;
  click_rate?: { kind: string; text: string } | null;
}

interface Section extends Summary {
  id: number;
  slug: string;
  label: string;
  pattern: string;
  priority: number;
  built_in: boolean;
  enabled: boolean;
  series: number[];
}

interface PageRow {
  page: string;
  section_id: number | null;
  now: number;
  before: number;
  change: number;
  change_pct: number | null;
  clicks: number;
  impressions: number;
  position: number | null;
  previous_position: number | null;
  ctr?: number | null;
  previous_ctr?: number | null;
  status: "new" | "gone" | "both";
  reason: string;
}

interface Movers {
  gains: PageRow[];
  losses: PageRow[];
}

interface Suggestion {
  label: string;
  pattern: string;
  pages: number;
  clicks: number;
  impressions: number;
}

interface Payload {
  site_url: string;
  days: number;
  metric: Metric;
  last_date: string | null;
  empty: boolean;
  defined: number;
  from?: string;
  to?: string;
  before_from?: string;
  before_to?: string;
  enough?: boolean;
  previous_days_stored?: number;
  total?: Summary;
  sections: Section[];
  converting?: { best: number; worst: number; text: string } | null;
  movers?: Movers;
  unmatched?: Array<{ page: string; clicks: number; impressions: number }>;
  suggested: Suggestion[];
}

interface Preview {
  matched_pages: number;
  total_pages: number;
  clicks: number;
  days: number;
  currently_in: Array<{ label: string; pages: number }>;
  sample: Array<{ page: string; clicks: number }>;
}

interface Draft {
  id: number | null;
  label: string;
  pattern: string;
  enabled: boolean;
}

const RANGES: Array<{ days: number; label: string }> = [
  { days: 28, label: "28 days" },
  { days: 90, label: "3 months" },
];
const METRICS: Array<{ value: Metric; label: string }> = [
  { value: "clicks", label: "Clicks" },
  { value: "impressions", label: "Impressions" },
];

const PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
const HEADING = "text-sm font-semibold text-foreground";
const SMALL = "text-xs text-muted-foreground";
const LABEL = "text-xs font-medium uppercase tracking-wider text-muted-foreground";
const TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
const NUM = "px-3 py-2 text-right text-foreground tabular-nums";
const INPUT =
  "w-full h-9 px-3 rounded-md bg-background border border-border text-sm " +
  "text-foreground placeholder:text-muted-foreground " +
  "focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
const LINK =
  "text-xs text-muted-foreground hover:text-foreground transition-colors rounded px-1 " +
  "focus:outline-none focus:ring-2 focus:ring-primary/50";

function buttonClass(active: boolean): string {
  const base =
    "h-9 px-3 rounded-md border text-sm transition-colors " +
    "focus:outline-none focus:ring-2 focus:ring-primary/50";
  return active
    ? `${base} bg-primary/20 border-primary/40 text-foreground`
    : `${base} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}

function day(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

const path = (page: string): string => page.replace(/^https?:\/\/[^/]+/, "") || "/";
const place = (v: number | null): string => (v === null ? "—" : v.toFixed(1));
const rate = (v: number | null | undefined): string => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(2)}%`);

// A change smaller than this is drawn and worded as steady, as on the Overview.
const STEADY = 0.05;

function toneOf(change: number | null, before: number | null | undefined): string {
  if (change === null || !change) return "text-muted-foreground";
  if (before && Math.abs(change) < STEADY * before) return "text-muted-foreground";
  return change > 0 ? "text-green-400" : "text-red-400";
}

function pctText(pct: number | null, status?: PageRow["status"]): string {
  if (status === "new") return "new";
  if (status === "gone") return "gone";
  if (pct === null) return "";
  const v = Math.abs(pct) * 100;
  return `${pct > 0 ? "+" : pct < 0 ? "−" : ""}${v.toFixed(v >= 100 ? 0 : 1)}%`;
}

const SPARK_W = 140;
const SPARK_H = 30;

/** A section's figure per day over the period, scaled to its own peak. */
function Spark({ values, tone, label }: { values: number[]; tone: string; label: string }) {
  if (values.length < 2) return <span className={SMALL}>—</span>;
  const pad = 3;
  const peak = Math.max(1, ...values);
  const x = (i: number) => (i / (values.length - 1)) * (SPARK_W - 2 * pad) + pad;
  const y = (v: number) => SPARK_H - pad - (v / peak) * (SPARK_H - 2 * pad);
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values.length - 1;
  return (
    <svg className={tone} viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} width={SPARK_W} height={SPARK_H} role="img"
      aria-label={label} style={{ display: "block" }}>
      <title>{label}</title>
      <path d={`${line} L${x(last).toFixed(1)},${SPARK_H} L${x(0).toFixed(1)},${SPARK_H} Z`} fill="currentColor" fillOpacity={0.15} />
      <path d={line} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(last)} cy={y(values[last])} r={2.2} fill="currentColor" />
    </svg>
  );
}

function Change({ change, pct, before, status }: {
  change: number | null;
  pct: number | null;
  before?: number | null;
  status?: PageRow["status"];
}) {
  const fmt = window.NousViz.widgets.formatNumber;
  if (change === null) return <span className={SMALL}>—</span>;
  const tone = toneOf(change, before);
  return (
    <div className={`tabular-nums ${tone}`}>
      <div>{change > 0 ? "+" : change < 0 ? "−" : ""}{fmt(Math.abs(change))}</div>
      <div className="text-xs">{pctText(pct, status)}</div>
    </div>
  );
}

/** How many pages moved which way, in one line. */
function Counts({ s }: { s: Summary }) {
  const fmt = window.NousViz.widgets.formatNumber;
  if (s.rose === undefined) return null;
  const parts: Array<[number, string, string]> = [
    [s.rose ?? 0, "rose", "text-green-400"],
    [s.fell ?? 0, "fell", "text-red-400"],
    [s.new ?? 0, "new", "text-green-400"],
    [s.gone ?? 0, "gone", "text-red-400"],
  ];
  return (
    <span className="text-xs text-muted-foreground">
      {parts.filter(([n]) => n > 0).map(([n, word, tone], i) => (
        <span key={word}>
          {i > 0 && " · "}
          <span className={`tabular-nums ${tone}`}>{fmt(n)}</span> {word}
        </span>
      ))}
    </span>
  );
}

function PageLink({ page }: { page: string }) {
  return (
    <div title={page} style={{ maxWidth: "28rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
      {/^https?:\/\//i.test(page) ? (
        <a className="text-primary hover:underline" href={page} target="_blank" rel="noopener noreferrer">
          {path(page)}
          <span aria-hidden="true"> ↗</span>
        </a>
      ) : (page || "/")}
    </div>
  );
}

/** Gains then losses for a set of pages, largest change first. */
function PageTable({ rows, metric, names }: {
  rows: PageRow[];
  metric: Metric;
  names?: Record<number, string>;
}) {
  const fmt = window.NousViz.widgets.formatNumber;
  const word = metric === "clicks" ? "Clicks" : "Impressions";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" style={{ minWidth: 880 }}>
        <thead>
          <tr className="border-b border-border">
            <th className={TH}>Page</th>
            {names && <th className={TH}>Section</th>}
            <th className={`${TH} text-right`}>Before</th>
            <th className={`${TH} text-right`}>{word}</th>
            <th className={`${TH} text-right`}>Change</th>
            <th className={`${TH} text-right`}>Click-through</th>
            <th className={`${TH} text-right`}>Position</th>
            <th className={TH}>Likely reason</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.page} className="border-b border-border">
              <td className="px-3 py-2 text-foreground"><PageLink page={r.page} /></td>
              {names && (
                <td className="px-3 py-2 text-muted-foreground">
                  {r.section_id !== null ? names[r.section_id] ?? "—" : "—"}
                </td>
              )}
              <td className="px-3 py-2 text-right text-muted-foreground tabular-nums">{fmt(r.before)}</td>
              <td className={NUM}>{fmt(r.now)}</td>
              <td className="px-3 py-2 text-right">
                <Change change={r.change} pct={r.change_pct} status={r.status} />
              </td>
              <td className={NUM}>
                {rate(r.ctr)}
                {r.previous_ctr !== null && r.previous_ctr !== undefined && r.ctr !== null && r.ctr !== undefined && r.previous_ctr !== r.ctr && (
                  <span className="text-xs text-muted-foreground"> from {rate(r.previous_ctr)}</span>
                )}
              </td>
              <td className={NUM}>
                {place(r.position)}
                {r.previous_position !== null && r.position !== null && r.previous_position !== r.position && (
                  <span className="text-xs text-muted-foreground"> from {place(r.previous_position)}</span>
                )}
              </td>
              <td className="px-3 py-2 text-muted-foreground">{r.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function GscSections(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;

  // All hooks before any early return — React matches hooks by call order.
  const [sites, setSites] = useState<Array<{ site_url: string; clicks_28d?: number }> | null>(null);
  const [site, setSite] = useState<string>("");
  const [days, setDays] = useState<number>(28);
  const [metric, setMetric] = useState<Metric>("clicks");
  const [data, setData] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [inside, setInside] = useState<(Movers & { pages: number }) | null>(null);
  const [insideError, setInsideError] = useState<string | null>(null);
  const [managing, setManaging] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [removing, setRemoving] = useState<number | null>(null);

  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;

  /** A JSON request; a refusal carries a sentence written for the operator. */
  const send = useCallback(
    async (url: string, method: string, body?: unknown): Promise<Record<string, unknown>> => {
      const r = await sdk.apiFetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const payload = (await r.json().catch(() => ({}))) as Record<string, unknown>;
      if (!r.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : `HTTP ${r.status}`);
      return payload;
    },
    [sdk],
  );

  const load = useCallback(
    (which: string, span: number, by: Metric) => {
      const query = new URLSearchParams({ site_url: which, days: String(span), metric: by }).toString();
      return sdk
        .apiFetch(`${config.endpoint}?${query}`)
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
        .then((payload: Payload) => {
          setData(payload);
          setError(null);
        })
        .catch((e: Error) => setError(e.message))
        .finally(() => setLoading(false));
    },
    [config.endpoint, sdk],
  );

  useEffect(() => {
    let cancelled = false;
    sdk
      .apiFetch(config.sites_endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: { sites?: Array<{ site_url: string; clicks_28d?: number }> }) => {
        if (cancelled) return;
        const list = payload.sites ?? [];
        setSites(list);
        // Sections belong to one website, so there is no "all websites"
        // view: start on the one with the most clicks.
        const first = [...list].sort((a, b) => (b.clicks_28d ?? 0) - (a.clicks_28d ?? 0))[0];
        if (first) setSite((current) => current || first.site_url);
      })
      .catch(() => setSites([]));
    return () => {
      cancelled = true;
    };
  }, [config.sites_endpoint, sdk]);

  useEffect(() => {
    if (!site) return;
    setLoading(true);
    void load(site, days, metric);
  }, [site, days, metric, load]);

  // Inside the open section: its biggest gains and losses.
  useEffect(() => {
    setInside(null);
    setInsideError(null);
    if (open === null || !site) return;
    let cancelled = false;
    const query = new URLSearchParams({
      site_url: site, section_id: String(open), days: String(days), metric,
    }).toString();
    sdk
      .apiFetch(`${config.endpoint}/pages?${query}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: Movers & { pages: number }) => {
        if (!cancelled) setInside(payload);
      })
      .catch((e: Error) => {
        if (!cancelled) setInsideError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [config.endpoint, open, site, days, metric, data, sdk]);

  // What the pattern being typed matches: one request per pause in typing.
  const drafting = draft !== null;
  const draftPattern = draft?.pattern ?? "";
  const draftId = draft?.id ?? null;
  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    const pattern = draftPattern.trim();
    if (!drafting || !pattern || !site) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      send(`${config.endpoint}/preview`, "POST", { site_url: site, pattern, id: draftId ?? undefined })
        .then((payload) => {
          if (!cancelled) setPreview(payload as unknown as Preview);
        })
        .catch((e: Error) => {
          if (!cancelled) setPreviewError(e.message);
        });
    }, 400);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [config.endpoint, drafting, draftPattern, draftId, site, send]);

  /** One write: say how it went, then read everything again. */
  const act = (work: () => Promise<Record<string, unknown>>, done?: () => void) => {
    setBusy(true);
    setMessage(null);
    work()
      .then((payload) => {
        setMessage({ ok: true, text: typeof payload.toast === "string" ? payload.toast : "Saved." });
        done?.();
        return load(site, days, metric);
      })
      .catch((e: Error) => setMessage({ ok: false, text: e.message }))
      .finally(() => setBusy(false));
  };

  const sections = data?.sections ?? [];
  const own = sections.filter((s) => !s.built_in);
  const names: Record<number, string> = {};
  for (const s of sections) names[s.id] = s.label;
  const word = metric === "clicks" ? "clicks" : "impressions";
  const total = data?.total;
  const enough = data?.enough ?? false;

  const startDraft = (from?: Partial<Draft>) => {
    setMessage(null);
    setManaging(true);
    setDraft({ id: null, label: "", pattern: "", enabled: true, ...from });
  };

  const saveDraft = () => {
    if (!draft) return;
    act(
      () => send(config.endpoint, "POST", {
        site_url: site, id: draft.id ?? undefined, label: draft.label, pattern: draft.pattern, enabled: draft.enabled,
      }),
      () => setDraft(null),
    );
  };

  const move = (s: Section, by: -1 | 1) => {
    const ids = own.map((r) => r.id);
    const from = ids.indexOf(s.id);
    const to = from + by;
    if (from < 0 || to < 0 || to >= ids.length) return;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    act(() => send(`${config.endpoint}/reorder`, "POST", { site_url: site, ids }));
  };

  const pickSite = (value: string) => {
    setSite(value);
    setData(null);
    setOpen(null);
    setDraft(null);
    setMessage(null);
    setRemoving(null);
  };

  return (
    <div className="flex flex-col gap-4 min-w-0">
      <div className="bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end">
        <div className="flex flex-col gap-1" style={{ flex: "1 1 260px", minWidth: 220 }}>
          <label htmlFor="gsc-sections-site" className={LABEL}>Website</label>
          <select id="gsc-sections-site" className={INPUT} value={site} onChange={(e) => pickSite(e.target.value)}>
            {(sites ?? []).length === 0 && <option value="">no websites enabled</option>}
            {(sites ?? []).map((s) => (
              <option key={s.site_url} value={s.site_url}>{s.site_url}</option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap gap-2 items-center">
          {METRICS.map((m) => (
            <button key={m.value} type="button" className={buttonClass(m.value === metric)} aria-pressed={m.value === metric}
              onClick={() => setMetric(m.value)}>
              {m.label}
            </button>
          ))}
          <span className={`${SMALL} px-1`}>over</span>
          {RANGES.map((r) => (
            <button key={r.days} type="button" className={buttonClass(r.days === days)} aria-pressed={r.days === days}
              onClick={() => setDays(r.days)}>
              {r.label}
            </button>
          ))}
          <button type="button" className={buttonClass(managing)} aria-expanded={managing} disabled={!site}
            onClick={() => {
              setManaging(!managing);
              if (managing) setDraft(null);
            }}>
            {managing ? "Done" : "Manage sections"}
          </button>
        </div>
      </div>

      {sites !== null && sites.length === 0 && (
        <div className={PANEL}>
          <div className="text-sm text-foreground">No website is switched on yet.</div>
          <div className={SMALL}>Switch one on in the Properties tab and run a sync. Its sections are set up here.</div>
        </div>
      )}

      {error && (
        <div className="bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400">
          The sections could not be loaded ({error}).
        </div>
      )}

      {loading && !data && !error && <div className={`${PANEL} text-sm text-muted-foreground`}>Loading…</div>}

      {message && (
        <div className={`bg-card border rounded-lg px-4 py-3 text-sm ${
          message.ok ? "border-border text-foreground" : "border-red-500/30 text-red-400"}`}>
          {message.text}
        </div>
      )}

      {data && data.empty && (
        <div className={PANEL}>
          <div className="text-sm text-foreground">No page data is stored for this website yet.</div>
          <div className={SMALL}>It fills in with the first sync. Check its last sync in the Properties tab.</div>
        </div>
      )}

      {data && !data.empty && total && (
        <div className={PANEL}>
          <div className={HEADING}>
            {metric === "clicks" ? "Clicks" : "Impressions"} on this website's pages, {day(data.from)} to {day(data.to)}
          </div>
          <div className="flex flex-wrap items-end gap-6">
            <div>
              <div className="text-2xl font-semibold text-foreground tabular-nums">{fmt(total.now[metric])}</div>
              {total.before && <div className={SMALL}>{fmt(total.before[metric])} in the {data.days} days before</div>}
            </div>
            {total.change !== null && (
              <div className="text-lg">
                <Change change={total.change} pct={total.change_pct} before={total.before?.[metric]} />
              </div>
            )}
            <div className="flex flex-col gap-1" style={{ flex: "1 1 320px" }}>
              {total.reading && <div className="text-sm text-foreground">{total.reading.text.replace(/the section/g, "the website")}</div>}
              <div>
                <span className={SMALL}>{fmt(total.pages)} pages shown in search. </span>
                <Counts s={total} />
              </div>
            </div>
          </div>
          {!enough && (
            <div className={SMALL}>
              Change appears once the {data.days} days before are stored ({data.previous_days_stored ?? 0} so far).
            </div>
          )}
        </div>
      )}

      {managing && data && !data.empty && (
        <div className={PANEL}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className={HEADING}>Sections of this website</div>
            {!draft && (
              <button type="button" className="h-9 px-3 rounded-md text-sm bg-primary text-primary-foreground"
                disabled={busy} onClick={() => startDraft()}>
                Add a section
              </button>
            )}
          </div>
          <div className={SMALL}>
            A page goes to the first section in this list whose pattern is found in its address, ignoring case.
            Plain text such as <span className="font-mono">/blog/</span> works; so does a regular expression.
            Any change re-sorts every stored day, not only new ones.
          </div>

          {own.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-sm" style={{ minWidth: 560 }}>
                <tbody>
                  {own.map((s, index) => (
                    <tr key={s.id} className="border-b border-border">
                      <td className="px-3 py-2">
                        <span className={s.enabled ? "text-foreground" : "text-muted-foreground"}>{s.label}</span>
                        {!s.enabled && <span className={SMALL}> (off)</span>}
                      </td>
                      <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{s.pattern}</td>
                      <td className="px-3 py-2 text-right" style={{ whiteSpace: "nowrap" }}>
                        {removing === s.id ? (
                          <>
                            <button type="button" className={`${LINK} text-red-400`} disabled={busy}
                              onClick={() => act(() => send(`${config.endpoint}/${s.id}`, "DELETE"), () => {
                                setRemoving(null);
                                if (open === s.id) setOpen(null);
                              })}>
                              Delete it
                            </button>
                            <button type="button" className={LINK} disabled={busy} onClick={() => setRemoving(null)}>Keep</button>
                          </>
                        ) : (
                          <>
                            <button type="button" className={LINK} aria-label={`Move ${s.label} up`} title="Earlier: matched first"
                              disabled={busy || index === 0} onClick={() => move(s, -1)}>▲</button>
                            <button type="button" className={LINK} aria-label={`Move ${s.label} down`} title="Later: matched after the ones above"
                              disabled={busy || index === own.length - 1} onClick={() => move(s, 1)}>▼</button>
                            <button type="button" className={LINK} disabled={busy}
                              onClick={() => startDraft({ id: s.id, label: s.label, pattern: s.pattern, enabled: s.enabled })}>
                              Edit
                            </button>
                            <button type="button" className={LINK} disabled={busy}
                              onClick={() => act(() => send(config.endpoint, "POST", {
                                site_url: site, id: s.id, label: s.label, pattern: s.pattern, enabled: !s.enabled,
                              }))}>
                              {s.enabled ? "Turn off" : "Turn on"}
                            </button>
                            <button type="button" className={LINK} disabled={busy} onClick={() => setRemoving(s.id)}>Delete</button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {draft && (
            <div className="border border-border rounded-md p-3 flex flex-col gap-3">
              <div className={LABEL}>{draft.id === null ? "New section" : "Edit section"}</div>
              <div className="flex flex-wrap gap-3">
                <div className="flex flex-col gap-1" style={{ flex: "1 1 200px" }}>
                  <label htmlFor="gsc-section-name" className={LABEL}>Name</label>
                  <input id="gsc-section-name" className={INPUT} type="text" placeholder="Blog" value={draft.label}
                    onChange={(e) => setDraft({ ...draft, label: e.target.value })} />
                </div>
                <div className="flex flex-col gap-1" style={{ flex: "2 1 280px" }}>
                  <label htmlFor="gsc-section-pattern" className={LABEL}>Found in the address</label>
                  <input id="gsc-section-pattern" className={`${INPUT} font-mono`} type="text" placeholder="/blog/" value={draft.pattern}
                    onChange={(e) => setDraft({ ...draft, pattern: e.target.value })} />
                </div>
              </div>
              {previewError && <div className="text-sm text-red-400">{previewError}</div>}
              {preview && (
                <div className="flex flex-col gap-2 text-sm">
                  <div className="text-foreground">
                    Found in <span className="font-semibold tabular-nums">{fmt(preview.matched_pages)}</span> of{" "}
                    <span className="tabular-nums">{fmt(preview.total_pages)}</span> pages shown in the last {preview.days} days
                    ({fmt(preview.clicks)} clicks).
                  </div>
                  {preview.currently_in.length > 0 && (
                    <div className={SMALL}>
                      Today those pages are in: {preview.currently_in.map((c) => `${c.label} (${fmt(c.pages)})`).join(", ")}.
                      A section higher in the list keeps the pages it already matches.
                    </div>
                  )}
                  <div className="flex flex-col gap-1 overflow-x-auto">
                    {preview.sample.map((p) => (
                      <div key={p.page} className="flex gap-3 text-xs">
                        <span className="tabular-nums text-muted-foreground" style={{ minWidth: 56, textAlign: "right" }}>{fmt(p.clicks)}</span>
                        <span className="font-mono text-foreground" style={{ whiteSpace: "nowrap" }}>{path(p.page)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <div className="flex gap-2">
                <button type="button" className="h-9 px-3 rounded-md text-sm bg-primary text-primary-foreground"
                  disabled={busy || !draft.label.trim() || !draft.pattern.trim()} onClick={saveDraft}>
                  {busy ? "Saving…" : "Save section"}
                </button>
                <button type="button" className={buttonClass(false)} disabled={busy} onClick={() => setDraft(null)}>Cancel</button>
              </div>
            </div>
          )}

          {!draft && data.suggested.length > 0 && (
            <div className="flex flex-col gap-2">
              <div className={LABEL}>Folders no section covers yet</div>
              <div className="flex flex-wrap gap-2">
                {data.suggested.map((s) => (
                  <button key={s.pattern} type="button" className={buttonClass(false)} disabled={busy}
                    title={`${s.pattern}: ${fmt(s.pages)} pages, ${fmt(s.clicks)} clicks`}
                    onClick={() => startDraft({ label: s.label, pattern: s.pattern })}>
                    {s.label} <span className="text-xs">({fmt(s.pages)} pages)</span>
                  </button>
                ))}
              </div>
              <div className={SMALL}>Choosing one fills in the form; nothing is saved until you save it.</div>
            </div>
          )}
        </div>
      )}

      {data && !data.empty && data.defined === 0 && !managing && (
        <div className={PANEL}>
          <div className="text-sm text-foreground">This website has no sections yet.</div>
          <div className={SMALL}>
            Group its pages by address (blog posts, reviews, listings) and this page shows which group gained or
            lost, and whether it was one page or all of them.
            {data.suggested.length > 0 && " These folders hold the most clicks:"}
          </div>
          <div className="flex flex-wrap gap-2">
            {data.suggested.slice(0, 6).map((s) => (
              <button key={s.pattern} type="button" className={buttonClass(false)}
                onClick={() => startDraft({ label: s.label, pattern: s.pattern })}>
                {s.label} <span className="text-xs">({fmt(s.pages)} pages)</span>
              </button>
            ))}
            <button type="button" className="h-9 px-3 rounded-md text-sm bg-primary text-primary-foreground"
              onClick={() => startDraft()}>
              Add your first section
            </button>
          </div>
        </div>
      )}

      {data && !data.empty && data.defined > 0 && (
        <div className={PANEL}>
          <div className={HEADING}>Section by section</div>
          <div className={SMALL}>
            {metric === "clicks" ? "Clicks" : "Impressions"} in the last {data.days} days
            {enough ? ` against the ${data.days} days before` : ""}. Each line is {word} per day, drawn to its own
            peak. Select a section to see its pages.
          </div>
          {data.converting && <div className="text-sm text-foreground">{data.converting.text}</div>}
          <div className="overflow-x-auto">
            <table className="w-full text-sm" style={{ minWidth: 1120 }}>
              <thead>
                <tr className="border-b border-border">
                  <th className={TH}>Section</th>
                  <th className={TH}>{metric === "clicks" ? "Clicks" : "Impressions"} per day</th>
                  <th className={`${TH} text-right`}>{metric === "clicks" ? "Clicks" : "Impressions"}</th>
                  <th className={`${TH} text-right`}>Change</th>
                  <th className={`${TH} text-right`}>Click-through</th>
                  <th className={`${TH} text-right`}>Position</th>
                  <th className={`${TH} text-right`}>Pages</th>
                  <th className={TH}>What happened</th>
                </tr>
              </thead>
              <tbody>
                {sections.filter((s) => s.enabled).map((s) => {
                  const isOpen = open === s.id;
                  const tone = toneOf(s.change, s.before?.[metric]);
                  const pagesMoved = s.pages_before !== undefined ? s.pages - s.pages_before : null;
                  return (
                    <tr key={s.id} className={`border-b border-border ${isOpen ? "bg-secondary/30" : ""}`}>
                      <td className="px-3 py-2">
                        <button type="button" className="text-left text-foreground hover:underline focus:outline-none focus:ring-2 focus:ring-primary/50 rounded"
                          aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : s.id)}>
                          <span aria-hidden="true">{isOpen ? "▾ " : "▸ "}</span>{s.label}
                        </button>
                        <div className="text-xs text-muted-foreground font-mono">
                          {s.built_in ? "pages no section matches" : s.pattern}
                        </div>
                      </td>
                      <td className="px-3 py-2">
                        <Spark values={s.series} tone={tone === "text-muted-foreground" ? "text-foreground" : tone}
                          label={`${s.label}: ${word} per day from ${day(data.from)}`} />
                      </td>
                      <td className={NUM}>
                        {fmt(s.now[metric])}
                        {s.before && <div className="text-xs text-muted-foreground">from {fmt(s.before[metric])}</div>}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <Change change={s.change} pct={s.change_pct} before={s.before?.[metric]} />
                      </td>
                      <td className={NUM}>
                        {rate(s.now.ctr)}
                        {s.before && s.before.ctr !== null && <div className="text-xs text-muted-foreground">from {rate(s.before.ctr)}</div>}
                      </td>
                      <td className={NUM}>
                        {place(s.now.position)}
                        {s.before && s.before.position !== null && <div className="text-xs text-muted-foreground">from {place(s.before.position)}</div>}
                      </td>
                      <td className={NUM}>
                        {fmt(s.pages)}
                        {pagesMoved !== null && pagesMoved !== 0 && (
                          <div className="text-xs text-muted-foreground">
                            {pagesMoved > 0 ? "+" : "−"}{fmt(Math.abs(pagesMoved))} on before
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <div className="text-foreground">{s.reading ? s.reading.text : "—"}</div>
                        <Counts s={s} />
                        {s.click_rate && <div className="text-xs text-muted-foreground" style={{ marginTop: 4 }}>{s.click_rate.text}</div>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {open !== null && (
            <div className="border border-border rounded-md p-3 flex flex-col gap-3">
              <div className={HEADING}>Inside {names[open] ?? "this section"}</div>
              {insideError && <div className="text-sm text-red-400">Its pages could not be loaded ({insideError}).</div>}
              {!inside && !insideError && <div className={SMALL}>Loading…</div>}
              {inside && !enough && (
                <div className={SMALL}>Gains and losses appear once the {data.days} days before are stored.</div>
              )}
              {inside && enough && inside.gains.length === 0 && inside.losses.length === 0 && (
                <div className={SMALL}>No page in this section gained or lost {word} between the two periods.</div>
              )}
              {inside && enough && inside.gains.length > 0 && (
                <>
                  <div className={LABEL}>Gained most</div>
                  <PageTable rows={inside.gains} metric={metric} />
                </>
              )}
              {inside && enough && inside.losses.length > 0 && (
                <>
                  <div className={LABEL}>Lost most</div>
                  <PageTable rows={inside.losses} metric={metric} />
                </>
              )}
              {inside && enough && (
                <div className={SMALL}>
                  Up to 25 each way, of {fmt(inside.pages)} pages. The Explorer lists every page of a section.
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {data && !data.empty && enough && data.movers && (data.movers.gains.length > 0 || data.movers.losses.length > 0) && (
        <div className={PANEL}>
          <div className={HEADING}>Single pages that moved most, across the website</div>
          <div className={SMALL}>
            {metric === "clicks" ? "Clicks" : "Impressions"} in the last {data.days} days against the {data.days} days
            before. Each page opens in a new tab.
          </div>
          {data.movers.gains.length > 0 && (
            <>
              <div className={LABEL}>Gained most</div>
              <PageTable rows={data.movers.gains} metric={metric} names={data.defined > 0 ? names : undefined} />
            </>
          )}
          {data.movers.losses.length > 0 && (
            <>
              <div className={LABEL}>Lost most</div>
              <PageTable rows={data.movers.losses} metric={metric} names={data.defined > 0 ? names : undefined} />
            </>
          )}
        </div>
      )}

      {data && !data.empty && data.defined > 0 && (data.unmatched ?? []).length > 0 && (
        <div className={PANEL}>
          <div className={HEADING}>Top pages in "Other"</div>
          <div className={SMALL}>No section matches these. If some belong together, add a section for them.</div>
          <div className="flex flex-col gap-1 overflow-x-auto">
            {(data.unmatched ?? []).map((u) => (
              <div key={u.page} className="flex gap-3 text-xs">
                <span className="tabular-nums text-muted-foreground" style={{ minWidth: 56, textAlign: "right" }}>{fmt(u.clicks)}</span>
                <span className="font-mono text-foreground" style={{ whiteSpace: "nowrap" }}>{path(u.page)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {data && !data.empty && (
        <div className={SMALL}>
          Data through {day(data.last_date)}. Figures are for pages Google reports, added up per page; they can
          differ a little from the website's own total on the Overview.
        </div>
      )}
    </div>
  );
}
