/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscProperties — which Search Console properties this plugin syncs.
 *
 * The whole point of the discovery flow: the operator drops in a service
 * account key and this table fills itself in. Toggling a property is a write,
 * so it can't be a declarative panel.
 *
 * Disabling a property stops future syncs and hides it from the Overview, but
 * deliberately keeps its stored history — re-enabling shouldn't mean
 * re-downloading months of data. The UI says so, because "will this delete my
 * data?" is the obvious question when you click a toggle off.
 *
 * Dashboard YAML usage: see dashboards/properties.yaml.
 */

import { useCallback, useEffect, useState } from "react";

interface Config {
  endpoint: string;
  toggle_endpoint: string;
  brand_endpoint?: string;
}

interface BrandMessage {
  ok: boolean;
  text: string;
}

interface PropertyRow {
  site_url: string;
  site_type: string;          // domain | url_prefix | platform (a social profile, v0.17.0)
  platform?: string | null;   // youtube | instagram | tiktok | x
  handle?: string | null;
  permission_level: string | null;
  enabled: boolean;
  last_synced_at: string | null;
  last_sync_status: string | null;
  last_sync_error: string | null;
  rows_last_sync: number;
  brand_pattern: string;
  days_covered: number;
  first_date: string | null;
  last_date: string | null;
  clicks_28d: number;
  impressions_28d: number;
  // v0.6.0: how much of Google's 16-month window this property holds.
  history?: HistoryStatus;
}

interface HistoryStatus {
  status: "empty" | "complete" | "fetching" | "waiting" | "off";
  available_from: string;
  asked_from: string | null;
  days_left: number;
}

interface ActiveRun {
  id: number;
  status: string;
  started_at: string | null;
  heartbeat_at: string | null;
  // Merged by the sync loop's heartbeat(): phase, property, day,
  // property_index, properties_total, rows_written, history_days_left — all
  // optional. phase is "history" while older days are being fetched.
  progress: Record<string, unknown>;
}

interface PropertiesResponse {
  rows: PropertyRow[];
  total: number;
  enabled: number;
  active_run?: ActiveRun | null;
  full_history?: boolean;
}

// Google's own vocabulary, translated into what it means for this plugin.
const PERMISSION_LABEL: Record<string, string> = {
  siteOwner: "Owner",
  siteFullUser: "Full",
  siteRestrictedUser: "Restricted",
};

const PLATFORM_LABEL: Record<string, string> = {
  youtube: "YouTube",
  instagram: "Instagram",
  tiktok: "TikTok",
  x: "X",
};

// What kind of property a row is. A social profile (Search Console's
// "platform property") is named by its platform, with its handle when Google
// gives one.
function typeLabel(row: { site_type: string; platform?: string | null; handle?: string | null }): string {
  if (row.site_type === "platform") {
    const name = PLATFORM_LABEL[row.platform ?? ""];
    return `${name ? `${name} profile` : "Social profile"}${row.handle ? ` (${row.handle})` : ""}`;
  }
  return row.site_type === "domain" ? "Domain property" : "URL prefix";
}

function statusClass(status: string | null): string {
  if (status === "success") return "text-green-400";
  if (status === "error") return "text-red-400";
  if (status === "cancelled") return "text-amber-400";
  return "text-muted-foreground";
}

export default function GscProperties(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;

  // All hooks first — see the note in GscExplorer about hook ordering.
  const [data, setData] = useState<PropertiesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [toggleError, setToggleError] = useState<string | null>(null);
  // Brand pattern edits: the unsaved text per site, which site is saving,
  // and the last save result per site (shown inline, next to the input).
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [brandSaving, setBrandSaving] = useState<string | null>(null);
  const [brandMessages, setBrandMessages] = useState<Record<string, BrandMessage>>({});

  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;

  const load = useCallback(() => {
    setLoading(true);
    return sdk
      .apiFetch(config.endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: PropertiesResponse) => {
        setData(payload);
        setError(null);
        setLoading(false);
      })
      .catch((e: Error) => {
        setError(e.message);
        setLoading(false);
      });
  }, [config.endpoint, sdk]);

  useEffect(() => {
    let cancelled = false;
    sdk
      .apiFetch(config.endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: PropertiesResponse) => {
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
  }, [config.endpoint, sdk]);

  // While a sync run is in flight, re-read every 10s so Days stored and the
  // per-property state advance on their own — a first backfill takes minutes,
  // and a frozen table reading "never" looks broken even when it isn't.
  const activeRunId = data?.active_run?.id ?? null;
  useEffect(() => {
    if (activeRunId === null) return;
    const timer = setInterval(() => {
      load();
    }, 10_000);
    return () => clearInterval(timer);
  }, [activeRunId, load]);

  const toggle = useCallback(
    (row: PropertyRow) => {
      setPending(row.site_url);
      setToggleError(null);
      sdk
        .apiFetch(config.toggle_endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ site_url: row.site_url, enabled: !row.enabled }),
        })
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
        // Re-read rather than patching local state: the server is the authority
        // on what's enabled, and a failed write must not leave a lying toggle.
        .then(() => load())
        .catch((e: Error) => setToggleError(e.message))
        .finally(() => setPending(null));
    },
    [config.toggle_endpoint, load, sdk],
  );

  const brandEndpoint = config.brand_endpoint ?? `${config.endpoint}/brand`;

  const saveBrand = useCallback(
    (row: PropertyRow) => {
      const pattern = drafts[row.site_url] ?? row.brand_pattern;
      setBrandSaving(row.site_url);
      sdk
        .apiFetch(brandEndpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ site_url: row.site_url, pattern }),
        })
        .then(async (r) => {
          const body = await r.json().catch(() => ({}));
          if (!r.ok) {
            // A 400 carries Postgres' own explanation of what's wrong with the
            // pattern — show it verbatim rather than a generic failure.
            throw new Error(body.detail ?? `HTTP ${r.status}`);
          }
          return body;
        })
        .then((body: { toast: string }) => {
          setBrandMessages((m) => ({ ...m, [row.site_url]: { ok: true, text: body.toast } }));
          setDrafts((d) => {
            const next = { ...d };
            delete next[row.site_url];
            return next;
          });
          return load();
        })
        .catch((e: Error) =>
          setBrandMessages((m) => ({ ...m, [row.site_url]: { ok: false, text: e.message } })),
        )
        .finally(() => setBrandSaving(null));
    },
    [brandEndpoint, drafts, load, sdk],
  );

  if (loading && !data) {
    return (
      <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">
        Loading properties…
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="bg-card border border-red-500/30 rounded-lg p-4">
        <div className="text-sm text-red-400">Couldn't load properties ({error}).</div>
        <div className="text-xs text-muted-foreground mt-1">
          Check /system/logs?source=plugin_route.
        </div>
      </div>
    );
  }

  const rows = data?.rows ?? [];
  const activeRun = data?.active_run ?? null;
  const progress = (activeRun?.progress ?? {}) as {
    phase?: string;
    property?: string;
    day?: string;
    rows_written?: number;
  };

  // Second line of the Days stored cell: how much of Google's 16 months is
  // held. Without it "90 days stored" reads as complete when 400 older days
  // are still on Google's side and one of them disappears every night.
  function historyLine(row: PropertyRow) {
    const h = row.history;
    if (!h || h.status === "empty") return null;
    if (h.status === "complete") return "all of Google's history stored";
    const left = `${fmt(h.days_left)} older ${h.days_left === 1 ? "day" : "days"}`;
    if (h.status === "off") return `${left} not fetched · history off`;
    return row.enabled ? `${left} to fetch` : `${left} not fetched · property off`;
  }

  // The Last sync column, aware of the run in flight. Without this, a first
  // backfill shows "never" for its whole duration — the stamp only lands when
  // a property *finishes* — and every operator reads that as broken.
  function syncCell(row: PropertyRow) {
    if (activeRun && row.enabled && progress.property === row.site_url) {
      return (
        <>
          <div className="text-primary">syncing now</div>
          <div className="text-xs text-muted-foreground">
            {progress.day
              ? progress.phase === "history"
                ? `fetching older history · ${progress.day}`
                : `backfilling ${progress.day}`
              : activeRun.status === "queued"
                ? "starting…"
                : "fetching from Google…"}
            {progress.rows_written ? ` · ${fmt(progress.rows_written)} rows` : ""}
          </div>
        </>
      );
    }
    if (activeRun && row.enabled && !row.last_synced_at) {
      return (
        <>
          <div className="text-muted-foreground">
            {row.days_covered > 0 ? "backfill in progress" : "queued"}
          </div>
          <div className="text-xs text-muted-foreground">
            {row.days_covered > 0 && row.last_date
              ? `data to ${row.last_date}`
              : "waiting for its turn this run"}
          </div>
        </>
      );
    }
    return (
      <>
        <div className={statusClass(row.last_sync_status)}>
          {row.last_sync_status ?? "never"}
        </div>
        <div
          className="text-xs text-muted-foreground"
          title={row.last_sync_error ?? sdk.formatAbsoluteTime(row.last_synced_at)}
        >
          {row.last_synced_at
            ? `${sdk.formatRelativeTime(row.last_synced_at)} · ${fmt(
                row.rows_last_sync,
              )} rows`
            : "—"}
        </div>
      </>
    );
  }

  if (rows.length === 0) {
    return (
      <div className="bg-card border border-border rounded-lg p-6">
        <div className="text-sm text-foreground">No properties discovered yet.</div>
        <div className="text-xs text-muted-foreground mt-2" style={{ maxWidth: "42rem" }}>
          Save your service account key on the Settings tab and click{" "}
          <span className="text-foreground">Test connection</span>. If it still finds
          nothing, the account hasn't been granted access: in Search Console open each
          property → Settings → Users and permissions → Add user, and paste the service
          account's client_email. Restricted permission is enough.
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <div className="text-xs text-muted-foreground">
          {data?.enabled ?? 0} of {data?.total ?? 0} properties syncing. Disabling keeps
          the history already stored. Brand terms are a regular expression matched
          against search queries — e.g. <code>acmeboots|acme boots</code> — and
          saving re-classifies all stored history.
          {activeRun && (
            <span className="text-primary">
              {" "}
              Sync run #{activeRun.id} in progress — this table refreshes itself. A
              first backfill takes ~10–15 minutes per property.
            </span>
          )}
          {data?.full_history !== false ? (
            <span>
              {" "}
              Google keeps 16 months and drops the oldest day every night. Older days
              are fetched oldest first, for up to an hour per sync run, until none
              are left.
            </span>
          ) : (
            <span>
              {" "}
              Full history is off in Settings, so days older than the backfill window
              are not fetched and Google drops one of them every night.
            </span>
          )}
        </div>
        <button
          type="button"
          className={
            "h-9 px-3 rounded-md border border-border bg-background text-sm " +
            "text-muted-foreground hover:bg-secondary/30 hover:text-foreground " +
            "transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50"
          }
          onClick={() => load()}
        >
          Reload
        </button>
      </div>

      {toggleError && (
        <div className="bg-card border border-red-500/30 rounded-lg px-4 py-2.5 text-sm text-red-400">
          Couldn't change that property ({toggleError}).
        </div>
      )}

      <div className="bg-card rounded-lg border border-border overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border">
                <th className="text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Property
                </th>
                <th className="text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Access
                </th>
                <th className="text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Brand terms
                </th>
                <th className="text-right px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Clicks (28d)
                </th>
                <th className="text-right px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Days stored
                </th>
                <th className="text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Last sync
                </th>
                <th className="text-right px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Syncing
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((row) => (
                <tr key={row.site_url} className="hover:bg-secondary/30 transition-colors">
                  <td className="px-4 py-2.5 text-foreground">
                    <div
                      style={{
                        maxWidth: "26rem",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                      title={row.site_url}
                    >
                      {row.site_url}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {typeLabel(row)}
                      {row.first_date && row.last_date
                        ? ` · ${row.first_date} → ${row.last_date}`
                        : ""}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-muted-foreground">
                    {PERMISSION_LABEL[row.permission_level ?? ""] ??
                      row.permission_level ??
                      "—"}
                  </td>
                  <td className="px-4 py-2.5" style={{ minWidth: 260 }}>
                    <div className="flex gap-2">
                      <input
                        className={
                          "w-full h-9 px-3 rounded-md bg-background border border-border text-sm " +
                          "text-foreground placeholder:text-muted-foreground " +
                          "focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow"
                        }
                        style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}
                        type="text"
                        placeholder="no brand terms"
                        value={drafts[row.site_url] ?? row.brand_pattern}
                        onChange={(e) =>
                          setDrafts((d) => ({ ...d, [row.site_url]: e.target.value }))
                        }
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveBrand(row);
                        }}
                      />
                      {drafts[row.site_url] !== undefined &&
                        drafts[row.site_url] !== row.brand_pattern && (
                          <button
                            type="button"
                            disabled={brandSaving === row.site_url}
                            className={
                              "h-9 px-3 rounded-md border text-sm transition-colors " +
                              "bg-primary/20 border-primary/40 text-foreground hover:bg-primary/20 " +
                              "focus:outline-none focus:ring-2 focus:ring-primary/50"
                            }
                            style={brandSaving === row.site_url ? { opacity: 0.5 } : undefined}
                            onClick={() => saveBrand(row)}
                          >
                            {brandSaving === row.site_url ? "…" : "Save"}
                          </button>
                        )}
                    </div>
                    {brandMessages[row.site_url] && (
                      <div
                        className={`text-xs mt-1 ${
                          brandMessages[row.site_url].ok ? "text-muted-foreground" : "text-red-400"
                        }`}
                      >
                        {brandMessages[row.site_url].text}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right text-foreground tabular-nums">
                    {fmt(row.clicks_28d)}
                  </td>
                  <td className="px-4 py-2.5 text-right text-foreground tabular-nums">
                    {fmt(row.days_covered)}
                    {historyLine(row) && (
                      <div
                        className="text-xs text-muted-foreground"
                        style={{ whiteSpace: "nowrap" }}
                      >
                        {historyLine(row)}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-2.5">{syncCell(row)}</td>
                  <td className="px-4 py-2.5 text-right">
                    <button
                      type="button"
                      disabled={pending === row.site_url}
                      className={
                        "h-9 px-3 rounded-md border text-sm transition-colors " +
                        "focus:outline-none focus:ring-2 focus:ring-primary/50 " +
                        (row.enabled
                          ? "bg-primary/20 border-primary/40 text-foreground hover:bg-primary/20"
                          : "bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground")
                      }
                      style={pending === row.site_url ? { opacity: 0.5 } : undefined}
                      onClick={() => toggle(row)}
                    >
                      {pending === row.site_url ? "…" : row.enabled ? "On" : "Off"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
