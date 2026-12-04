/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscChanges — the Changes tab (v0.9.0).
 *
 * Log what was changed on a page and when; see the 28 days before against
 * the 28 days after, with a result and a one-line reading; and see which
 * pages are losing clicks against the same season a year ago.
 *
 * Every verdict is computed on the server each time the page loads
 * (src/google_search_console_changes.py). After a write the widget re-reads
 * rather than patching its own state: the server is the authority on what is
 * in the log.
 *
 * Same drawing rules as the other widgets here: inline SVG lines that scale
 * with the container, labels in HTML, host utility classes only.
 *
 * Dashboard YAML usage: see dashboards/changes.yaml.
 */

import { useCallback, useEffect, useMemo, useState } from "react";

interface Config {
  endpoint: string;
  sites_endpoint: string;
}

interface Side {
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  days: number;
  clicks_per_day: number | null;
}

interface Change {
  id: number;
  site_url: string;
  page: string;
  changed_on: string;
  kind: string;
  kind_label: string;
  note: string;
  before: Side;
  after: Side;
  swing: number;
  result: "better" | "worse" | "flat" | "early";
  label: string;
  change: number | null;
  reading: string;
  series?: Array<{ date: string; clicks: number; after: boolean }>;
}

interface LosingPage {
  page: string;
  clicks: number;
  clicks_then: number;
  change: number;
  impressions: number;
  impressions_then: number;
  ctr: number | null;
  ctr_then: number | null;
  position: number | null;
  position_then: number | null;
  cause: string;
  next: string;
}

interface PairWindow {
  stored: boolean;
  from: string | null;
  to: string | null;
  pairs: number;
  days: number;
  capped: boolean;
}

interface Competing extends PairWindow {
  rows: Array<{
    site_url: string;
    query: string;
    clicks: number;
    pages: Array<{ page: string; clicks: number; impressions: number; share: number; position: number }>;
  }>;
  min_clicks: number;
  second_share: number;
}

interface Payload {
  site_url: string | null;
  last_date: string | null;
  window: number;
  kinds: Array<{ value: string; label: string }>;
  changes: Change[];
  losing: {
    enough: boolean;
    from: string;
    to: string;
    then_from: string;
    then_to: string;
    then_days_stored: number;
    days: number;
    caution: string[];
    pages: LosingPage[];
  } | null;
  competing?: Competing;
}

const ALL = "";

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

const path = (page: string): string => page.replace(/^https?:\/\/[^/]+/, "") || "/";
const rate = (v: number | null): string => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);
const place = (v: number | null): string => (v === null ? "—" : v.toFixed(1));
const perDay = (v: number | null): string => (v === null ? "—" : v >= 100 ? v.toFixed(0) : v.toFixed(1));

function tone(result: Change["result"]): string {
  if (result === "better") return "text-green-400";
  if (result === "worse") return "text-red-400";
  return "text-muted-foreground";
}

function niceCeiling(value: number): number {
  if (!(value > 0)) return 1;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
}

// ── The days around one change ──────────────────────────────────────────────

const CHART_W = 1000;
const CHART_H = 180;

function Days({ change, window: span }: { change: Change; window: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const series = change.series ?? [];
  const total = span * 2;
  const high = useMemo(() => niceCeiling(Math.max(1, ...series.map((s) => s.clicks))), [series]);

  if (series.length < 2) {
    return <div className="text-sm text-muted-foreground">The days for this change are not loaded. Pick a more recent one.</div>;
  }

  // The axis always spans the full 56 days, so a change still in progress
  // shows how much of the "after" period is left to come.
  const x = (i: number) => (i / (total - 1)) * CHART_W;
  const y = (v: number) => CHART_H - (v / high) * CHART_H;
  const line = (after: boolean) => {
    let d = "";
    series.forEach((s, i) => {
      if (s.after !== after) return;
      d += `${d ? "L" : "M"}${x(i).toFixed(1)},${y(s.clicks).toFixed(1)} `;
    });
    return d.trim();
  };
  const split = ((span - 0.5) / (total - 1)) * 100;
  const hovered = hover !== null && hover < series.length ? series[hover] : null;
  const first = Date.parse(series[0].date);
  const lastDay = new Date(first + (total - 1) * 86400000).toISOString().slice(0, 10);

  return (
    <div className="flex flex-col gap-2" style={{ flex: "3 1 520px", minWidth: 0 }}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs font-semibold text-foreground" style={{ overflowWrap: "anywhere" }}>
          Clicks a day: {path(change.page)}
        </div>
        <div className="flex gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-2">
            <span style={{ display: "inline-block", width: 16, height: 2, background: "currentColor", opacity: 0.6 }} />
            Before
          </span>
          <span className="flex items-center gap-2">
            <span className="text-primary" style={{ display: "inline-block", width: 16, height: 2, background: "currentColor" }} />
            After
          </span>
        </div>
      </div>
      <div className="flex gap-3" style={{ paddingTop: 14 }}>
        <div className={`${SMALL} tabular-nums`} style={{ position: "relative", width: 34, height: CHART_H, flex: "none" }}>
          {[high, high / 2, 0].map((t, i) => (
            <span key={i} style={{ position: "absolute", right: 0, top: (i * CHART_H) / 2 - 7 }}>
              {Number.isInteger(t) ? t : t.toFixed(1)}
            </span>
          ))}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ position: "relative", height: CHART_H }}
            onMouseLeave={() => setHover(null)}
            onMouseMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = (e.clientX - rect.left) / rect.width;
              setHover(Math.max(0, Math.min(total - 1, Math.round(ratio * (total - 1)))));
            }}>
            <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} preserveAspectRatio="none" aria-hidden="true"
              style={{ position: "absolute", left: 0, top: 0, width: "100%", height: "100%", overflow: "visible" }}>
              {[0, CHART_H / 2, CHART_H].map((gy) => (
                <line key={gy} x1={0} y1={gy} x2={CHART_W} y2={gy} className="text-muted-foreground"
                  stroke="currentColor" strokeOpacity={gy === CHART_H ? 0.35 : 0.15} vectorEffect="non-scaling-stroke" />
              ))}
              <path d={line(false)} fill="none" className="text-muted-foreground" stroke="currentColor" strokeOpacity={0.6}
                strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
              <path d={line(true)} fill="none" className="text-primary" stroke="currentColor" strokeWidth={2}
                vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
            </svg>
            <div className="text-amber-400"
              style={{ position: "absolute", top: 0, bottom: 0, left: `${split}%`, width: 1, background: "currentColor" }} />
            <span className="bg-card border border-border text-foreground"
              style={{ position: "absolute", top: -14, left: `${split}%`, transform: "translateX(-50%)", padding: "0 8px",
                borderRadius: 10, fontSize: 11, lineHeight: "18px", whiteSpace: "nowrap" }}>
              {day(change.changed_on, false)}
            </span>
            {hover !== null && hovered && (
              <>
                <div className="text-foreground"
                  style={{ position: "absolute", top: 0, bottom: 0, left: `${(hover / (total - 1)) * 100}%`, width: 1,
                    background: "currentColor", opacity: 0.35, pointerEvents: "none" }} />
                <div className="bg-card border border-border rounded-md px-3 py-2 text-xs"
                  style={{ position: "absolute", top: 12, pointerEvents: "none", whiteSpace: "nowrap", zIndex: 1,
                    left: `${(hover / (total - 1)) * 100}%`,
                    transform: hover > total * 0.6 ? "translateX(calc(-100% - 10px))" : "translateX(10px)" }}>
                  <div className="text-muted-foreground">{day(hovered.date)}</div>
                  <div className="text-foreground tabular-nums">
                    <span className="font-semibold">{hovered.clicks}</span> clicks, {hovered.after ? "after" : "before"}
                  </div>
                </div>
              </>
            )}
          </div>
          <div className={`flex justify-between ${SMALL} tabular-nums`} style={{ marginTop: 8 }}>
            <span>{day(series[0].date)}</span>
            <span>{day(lastDay)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Widget ──────────────────────────────────────────────────────────────────

export default function GscChanges(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;
  const today = new Date().toISOString().slice(0, 10);

  // All hooks before any early return — React matches hooks by call order.
  const [sites, setSites] = useState<Array<{ site_url: string }>>([]);
  const [site, setSite] = useState<string>(ALL);
  const [data, setData] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [form, setForm] = useState({ site_url: "", page: "", changed_on: today, kind: "title", note: "" });
  const [saving, setSaving] = useState(false);
  const [formMessage, setFormMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [removing, setRemoving] = useState<number | null>(null);

  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;

  const load = useCallback(
    (which: string) => {
      const query = which ? `?site_url=${encodeURIComponent(which)}` : "";
      return sdk
        .apiFetch(`${config.endpoint}${query}`)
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
      .then((payload: { sites?: Array<{ site_url: string }> }) => {
        if (cancelled) return;
        const list = payload.sites ?? [];
        setSites(list);
        setForm((f) => (f.site_url || !list.length ? f : { ...f, site_url: list[0].site_url }));
      })
      .catch(() => {
        // Without the list nothing can be logged; the form says so.
      });
    return () => {
      cancelled = true;
    };
  }, [config.sites_endpoint, sdk]);

  useEffect(() => {
    setLoading(true);
    void load(site);
    if (site) setForm((f) => ({ ...f, site_url: site }));
  }, [site, load]);

  const submit = () => {
    setSaving(true);
    setFormMessage(null);
    sdk
      .apiFetch(config.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(form),
      })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        // A 400 carries a sentence written for the operator; show it as it is.
        if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
        return body as { id: number; page: string };
      })
      .then((saved) => {
        setFormMessage({ ok: true, text: `Logged for ${path(saved.page)}.` });
        setForm((f) => ({ ...f, page: "", note: "" }));
        setSelected(saved.id);
        return load(site);
      })
      .catch((e: Error) => setFormMessage({ ok: false, text: e.message }))
      .finally(() => setSaving(false));
  };

  const remove = (id: number) => {
    if (removing !== id) {
      setRemoving(id); // first click arms it, second click removes
      return;
    }
    sdk
      .apiFetch(`${config.endpoint}/${id}`, { method: "DELETE" })
      .then(() => load(site))
      .finally(() => {
        setRemoving(null);
        setSelected((s) => (s === id ? null : s));
      });
  };

  const changes = data?.changes ?? [];
  const all = !site;
  const current = changes.find((c) => c.id === selected) ?? changes[0] ?? null;
  const losing = data?.losing ?? null;
  const competing = data?.competing;
  const span = data?.window ?? 28;
  const pct = (now: number, then: number): string => {
    if (!then) return "—";
    const p = ((now - then) / then) * 100;
    return `${p >= 0 ? "+" : "−"}${Math.abs(p).toFixed(0)}%`;
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end">
        <div className="flex flex-col gap-1" style={{ minWidth: 240, flex: "1 1 240px" }}>
          <label htmlFor="gsc-changes-site" className={LABEL}>Website</label>
          <select id="gsc-changes-site" className={INPUT} value={site} onChange={(e) => setSite(e.target.value)}>
            <option value={ALL}>All websites</option>
            {sites.map((s) => (
              <option key={s.site_url} value={s.site_url}>{s.site_url}</option>
            ))}
          </select>
        </div>
        <div className={SMALL} style={{ flex: "2 1 320px" }}>
          Google supplies the numbers. Only you know what you changed and when. Log it here and the
          plugin compares the {span} days before with the {span} days after.
        </div>
      </div>

      <div className={PANEL}>
        <div className={HEADING}>Log a change</div>
        <div className="flex flex-wrap gap-3 items-end">
          {(all || sites.length === 0) && (
            <div className="flex flex-col gap-1" style={{ flex: "2 1 200px" }}>
              <label htmlFor="gsc-change-site" className={LABEL}>On website</label>
              <select id="gsc-change-site" className={INPUT} value={form.site_url}
                onChange={(e) => setForm({ ...form, site_url: e.target.value })}>
                {sites.length === 0 && <option value="">no websites enabled</option>}
                {sites.map((s) => (
                  <option key={s.site_url} value={s.site_url}>{s.site_url}</option>
                ))}
              </select>
            </div>
          )}
          <div className="flex flex-col gap-1" style={{ flex: "3 1 240px" }}>
            <label htmlFor="gsc-change-page" className={LABEL}>Page</label>
            <input id="gsc-change-page" className={INPUT} type="text" placeholder="/guides/your-page or the full address"
              value={form.page} onChange={(e) => setForm({ ...form, page: e.target.value })}
              onKeyDown={(e) => { if (e.key === "Enter" && form.page.trim()) submit(); }} />
          </div>
          <div className="flex flex-col gap-1" style={{ flex: "1 1 150px" }}>
            <label htmlFor="gsc-change-date" className={LABEL}>Date it went live</label>
            <input id="gsc-change-date" className={INPUT} type="date" max={today}
              value={form.changed_on} onChange={(e) => setForm({ ...form, changed_on: e.target.value })} />
          </div>
          <div className="flex flex-col gap-1" style={{ flex: "1 1 190px" }}>
            <label htmlFor="gsc-change-kind" className={LABEL}>What changed</label>
            <select id="gsc-change-kind" className={INPUT} value={form.kind}
              onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              {(data?.kinds ?? [{ value: "title", label: "Title and description" }]).map((k) => (
                <option key={k.value} value={k.value}>{k.label}</option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1" style={{ flex: "3 1 240px" }}>
            <label htmlFor="gsc-change-note" className={LABEL}>Note</label>
            <input id="gsc-change-note" className={INPUT} type="text" placeholder="what you did, in a few words"
              value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })}
              onKeyDown={(e) => { if (e.key === "Enter" && form.page.trim()) submit(); }} />
          </div>
          <button type="button" disabled={saving || !form.page.trim() || !form.site_url}
            className="h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground hover:bg-primary/20 focus:outline-none focus:ring-2 focus:ring-primary/50"
            style={saving || !form.page.trim() || !form.site_url ? { opacity: 0.5 } : undefined}
            onClick={submit}>
            {saving ? "Logging…" : "Log change"}
          </button>
        </div>
        {formMessage && (
          <div className={`text-sm ${formMessage.ok ? "text-green-400" : "text-red-400"}`} role="status">
            {formMessage.text}
          </div>
        )}
      </div>

      {loading && !data && (
        <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">Loading…</div>
      )}

      {error && (
        <div className="bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400">
          Couldn't load the changes ({error}). Check /system/logs?source=plugin_route.
        </div>
      )}

      {!error && data && (
        <>
          <div className={PANEL}>
            <div className={HEADING}>Before and after</div>
            {changes.length === 0 ? (
              <div className="text-sm text-muted-foreground">
                Nothing logged yet{all ? "" : " for this website"}. Log a change above and it appears here with its
                {" "}{span} days before and after.
              </div>
            ) : (
              <>
                <div className={SMALL}>
                  Daily averages for the {span} days each side of the change. A difference smaller than 10%, or
                  than the page's own week-to-week swing, counts as no clear change. Pick a row to see the days.
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm" style={{ minWidth: 860 }}>
                    <thead>
                      <tr className="border-b border-border">
                        <th className={TH}>Date</th>
                        <th className={TH}>Page</th>
                        <th className={`${TH} text-right`}>Clicks a day</th>
                        <th className={`${TH} text-right`}>Click rate</th>
                        <th className={`${TH} text-right`}>Position</th>
                        <th className={TH}>Result</th>
                        <th className={TH} />
                      </tr>
                    </thead>
                    <tbody>
                      {changes.map((c) => {
                        const active = current !== null && c.id === current.id;
                        return (
                          <tr key={c.id} className={`border-b border-border ${active ? "bg-primary/20" : ""}`}>
                            <td className="px-3 py-2 text-muted-foreground tabular-nums" style={{ whiteSpace: "nowrap" }}>
                              {day(c.changed_on)}
                            </td>
                            <td className="px-3 py-2">
                              <button type="button" aria-pressed={active} onClick={() => setSelected(c.id)}
                                className="text-left text-foreground hover:text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 rounded-md"
                                style={{ maxWidth: "26rem", overflowWrap: "anywhere" }}>
                                {path(c.page)}
                              </button>
                              <div className={SMALL}>
                                {c.kind_label}{all ? ` · ${c.site_url}` : ""}{c.note ? ` · ${c.note}` : ""}
                              </div>
                            </td>
                            <td className={NUM}>{perDay(c.before.clicks_per_day)} → {perDay(c.after.clicks_per_day)}</td>
                            <td className={NUM}>{rate(c.before.ctr)} → {rate(c.after.ctr)}</td>
                            <td className={NUM}>{place(c.before.position)} → {place(c.after.position)}</td>
                            <td className="px-3 py-2" style={{ whiteSpace: "nowrap" }}>
                              <span className={tone(c.result)} aria-hidden="true"
                                style={{ display: "inline-block", width: 8, height: 8, borderRadius: 4, background: "currentColor", marginRight: 8 }} />
                              <span className="text-foreground">{c.label}</span>
                            </td>
                            <td className="px-3 py-2 text-right">
                              <button type="button" className={buttonClass(removing === c.id)} onClick={() => remove(c.id)}
                                onBlur={() => setRemoving((r) => (r === c.id ? null : r))}>
                                {removing === c.id ? "Click again to remove" : "Remove"}
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {current && (
                  <div className="flex flex-wrap border-t border-border" style={{ gap: 24, paddingTop: 16 }}>
                    <Days change={current} window={span} />
                    <div className="flex flex-col gap-3" style={{ flex: "1 1 280px", minWidth: 0 }}>
                      <div className="text-xs font-semibold text-foreground">
                        {current.kind_label}, {day(current.changed_on)}
                      </div>
                      {current.note && <div className={SMALL}>{current.note}</div>}
                      <table className="w-full text-sm">
                        <thead>
                          <tr className="border-b border-border">
                            <th className={TH} />
                            <th className={`${TH} text-right`}>Before</th>
                            <th className={`${TH} text-right`}>After</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr className="border-b border-border">
                            <td className="px-3 py-2 text-muted-foreground">Clicks a day</td>
                            <td className={NUM}>{perDay(current.before.clicks_per_day)}</td>
                            <td className={NUM}>{perDay(current.after.clicks_per_day)}</td>
                          </tr>
                          <tr className="border-b border-border">
                            <td className="px-3 py-2 text-muted-foreground">Click rate</td>
                            <td className={NUM}>{rate(current.before.ctr)}</td>
                            <td className={NUM}>{rate(current.after.ctr)}</td>
                          </tr>
                          <tr className="border-b border-border">
                            <td className="px-3 py-2 text-muted-foreground">Position</td>
                            <td className={NUM}>{place(current.before.position)}</td>
                            <td className={NUM}>{place(current.after.position)}</td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2 text-muted-foreground">Days</td>
                            <td className={NUM}>{current.before.days}</td>
                            <td className={NUM}>{current.after.days}</td>
                          </tr>
                        </tbody>
                      </table>
                      <div className="text-sm text-foreground" style={{ lineHeight: 1.5 }}>
                        <span className={`${tone(current.result)} font-semibold`}>{current.label}.</span> {current.reading}
                      </div>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>

          <div className={PANEL}>
            <div className={HEADING}>Pages losing clicks</div>
            {!losing ? (
              <div className="text-sm text-muted-foreground">No page data stored for this selection yet.</div>
            ) : !losing.enough ? (
              <div className="text-sm text-muted-foreground">
                This compares the last three months with the same three months a year ago, and only{" "}
                {losing.then_days_stored} of those {losing.days} earlier days are stored so far. It fills in as
                older history arrives (see the Overview).
              </div>
            ) : (
              <>
                <div className={SMALL}>
                  {day(losing.from)} to {day(losing.to)} against {day(losing.then_from)} to {day(losing.then_to)},
                  which takes the season out. Pages down a fifth or more, biggest loss first.
                  {losing.caution.includes("impressions") &&
                    " Google counted impressions differently a year ago (see the notes on the Overview), so trust the clicks column first."}
                </div>
                {losing.pages.length === 0 ? (
                  <div className="text-sm text-muted-foreground">No page is down a fifth or more on a year ago.</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm" style={{ minWidth: 900 }}>
                      <thead>
                        <tr className="border-b border-border">
                          <th className={TH}>Page</th>
                          <th className={`${TH} text-right`}>Clicks then</th>
                          <th className={`${TH} text-right`}>Clicks now</th>
                          <th className={`${TH} text-right`}>Impressions</th>
                          <th className={`${TH} text-right`}>Click rate</th>
                          <th className={`${TH} text-right`}>Position</th>
                          <th className={TH}>What happened</th>
                        </tr>
                      </thead>
                      <tbody>
                        {losing.pages.map((p) => (
                          <tr key={p.page} className="border-b border-border">
                            <td className="px-3 py-2 text-foreground">
                              <div title={p.page} style={{ maxWidth: "22rem", overflowWrap: "anywhere" }}>{path(p.page)}</div>
                            </td>
                            <td className="px-3 py-2 text-right text-muted-foreground tabular-nums">{fmt(p.clicks_then)}</td>
                            <td className={NUM}>
                              {fmt(p.clicks)}
                              <div className="text-xs text-red-400">{pct(p.clicks, p.clicks_then)}</div>
                            </td>
                            <td className={NUM}>{pct(p.impressions, p.impressions_then)}</td>
                            <td className={NUM}>{rate(p.ctr_then)} → {rate(p.ctr)}</td>
                            <td className={NUM}>{place(p.position_then)} → {place(p.position)}</td>
                            <td className="px-3 py-2">
                              <div className="text-foreground">{p.cause}</div>
                              <div className={SMALL}>{p.next}</div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </div>

          <div className={PANEL}>
            <div className={HEADING}>Pages competing for the same search</div>
            <div className={SMALL}>
              Searches where two of your pages both get clicks. It only matters when both pages answer the same need.
              If they do, merge them or point one at the other.
              {competing?.stored ? ` Non-brand searches, ${day(competing.from)} to ${day(competing.to)}.` : ""}
            </div>
            {!competing?.stored ? (
              <div className="text-sm text-muted-foreground">
                This list fills in after the next sync: it needs each search together with its page, which the sync
                started fetching in v0.13.0.
              </div>
            ) : competing.rows.length === 0 ? (
              <div className="text-sm text-muted-foreground">
                No search is split between two of your pages: where a search has {competing.min_clicks} clicks or more,
                one page takes nearly all of them.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm" style={{ minWidth: 640 }}>
                  <thead>
                    <tr className="border-b border-border">
                      <th className={TH}>Search</th>
                      <th className={TH}>Page</th>
                      <th className={`${TH} text-right`}>Share of the clicks</th>
                      <th className={`${TH} text-right`}>Clicks</th>
                      <th className={`${TH} text-right`}>Position</th>
                    </tr>
                  </thead>
                  <tbody>
                    {competing.rows.map((s) => s.pages.map((p, i) => (
                      <tr key={`${s.site_url}|${s.query}|${p.page}`} className={i === s.pages.length - 1 ? "border-b border-border" : ""}>
                        <td className="px-3 py-2 text-foreground">
                          {i === 0 && (
                            <>
                              <div style={{ maxWidth: "22rem", overflowWrap: "anywhere" }}>{s.query}</div>
                              <div className={SMALL}>{fmt(s.clicks)} clicks{all ? ` · ${s.site_url}` : ""}</div>
                            </>
                          )}
                        </td>
                        <td className="px-3 py-2 text-foreground">
                          <div style={{ maxWidth: "24rem", overflowWrap: "anywhere" }} title={p.page}>{path(p.page)}</div>
                        </td>
                        <td className={NUM}>
                          <div className="flex items-center justify-end gap-2">
                            <span className="text-primary" aria-hidden="true"
                              style={{ display: "inline-block", height: 6, width: Math.max(2, Math.round(p.share * 80)), background: "currentColor", borderRadius: 3 }} />
                            {(p.share * 100).toFixed(0)}%
                          </div>
                        </td>
                        <td className={NUM}>{fmt(p.clicks)}</td>
                        <td className={NUM}>{p.position.toFixed(1)}</td>
                      </tr>
                    )))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
