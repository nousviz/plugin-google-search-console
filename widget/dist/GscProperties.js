// GscProperties.tsx
import { useCallback, useEffect, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var PERMISSION_LABEL = {
  siteOwner: "Owner",
  siteFullUser: "Full",
  siteRestrictedUser: "Restricted"
};
var PLATFORM_LABEL = {
  youtube: "YouTube",
  instagram: "Instagram",
  tiktok: "TikTok",
  x: "X"
};
function typeLabel(row) {
  if (row.site_type === "platform") {
    const name = PLATFORM_LABEL[row.platform ?? ""];
    return `${name ? `${name} profile` : "Social profile"}${row.handle ? ` (${row.handle})` : ""}`;
  }
  return row.site_type === "domain" ? "Domain property" : "URL prefix";
}
function statusClass(status) {
  if (status === "success") return "text-green-400";
  if (status === "error") return "text-red-400";
  if (status === "cancelled") return "text-amber-400";
  return "text-muted-foreground";
}
function GscProperties(props) {
  const config = props.config;
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [pending, setPending] = useState(null);
  const [toggleError, setToggleError] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [brandSaving, setBrandSaving] = useState(null);
  const [brandMessages, setBrandMessages] = useState({});
  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;
  const load = useCallback(() => {
    setLoading(true);
    return sdk.apiFetch(config.endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      setData(payload);
      setError(null);
      setLoading(false);
    }).catch((e) => {
      setError(e.message);
      setLoading(false);
    });
  }, [config.endpoint, sdk]);
  useEffect(() => {
    let cancelled = false;
    sdk.apiFetch(config.endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (cancelled) return;
      setData(payload);
      setLoading(false);
    }).catch((e) => {
      if (cancelled) return;
      setError(e.message);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [config.endpoint, sdk]);
  const activeRunId = data?.active_run?.id ?? null;
  useEffect(() => {
    if (activeRunId === null) return;
    const timer = setInterval(() => {
      load();
    }, 1e4);
    return () => clearInterval(timer);
  }, [activeRunId, load]);
  const toggle = useCallback(
    (row) => {
      setPending(row.site_url);
      setToggleError(null);
      sdk.apiFetch(config.toggle_endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site_url: row.site_url, enabled: !row.enabled })
      }).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then(() => load()).catch((e) => setToggleError(e.message)).finally(() => setPending(null));
    },
    [config.toggle_endpoint, load, sdk]
  );
  const brandEndpoint = config.brand_endpoint ?? `${config.endpoint}/brand`;
  const saveBrand = useCallback(
    (row) => {
      const pattern = drafts[row.site_url] ?? row.brand_pattern;
      setBrandSaving(row.site_url);
      sdk.apiFetch(brandEndpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site_url: row.site_url, pattern })
      }).then(async (r) => {
        const body = await r.json().catch(() => ({}));
        if (!r.ok) {
          throw new Error(body.detail ?? `HTTP ${r.status}`);
        }
        return body;
      }).then((body) => {
        setBrandMessages((m) => ({ ...m, [row.site_url]: { ok: true, text: body.toast } }));
        setDrafts((d) => {
          const next = { ...d };
          delete next[row.site_url];
          return next;
        });
        return load();
      }).catch(
        (e) => setBrandMessages((m) => ({ ...m, [row.site_url]: { ok: false, text: e.message } }))
      ).finally(() => setBrandSaving(null));
    },
    [brandEndpoint, drafts, load, sdk]
  );
  if (loading && !data) {
    return /* @__PURE__ */ jsx("div", { className: "bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground", children: "Loading properties\u2026" });
  }
  if (error && !data) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4", children: [
      /* @__PURE__ */ jsxs("div", { className: "text-sm text-red-400", children: [
        "Couldn't load properties (",
        error,
        ")."
      ] }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground mt-1", children: "Check /system/logs?source=plugin_route." })
    ] });
  }
  const rows = data?.rows ?? [];
  const activeRun = data?.active_run ?? null;
  const progress = activeRun?.progress ?? {};
  function historyLine(row) {
    const h = row.history;
    if (!h || h.status === "empty") return null;
    if (h.status === "complete") return "all of Google's history stored";
    const left = `${fmt(h.days_left)} older ${h.days_left === 1 ? "day" : "days"}`;
    if (h.status === "off") return `${left} not fetched \xB7 history off`;
    return row.enabled ? `${left} to fetch` : `${left} not fetched \xB7 property off`;
  }
  function syncCell(row) {
    if (activeRun && row.enabled && progress.property === row.site_url) {
      return /* @__PURE__ */ jsxs(Fragment, { children: [
        /* @__PURE__ */ jsx("div", { className: "text-primary", children: "syncing now" }),
        /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
          progress.day ? progress.phase === "history" ? `fetching older history \xB7 ${progress.day}` : `backfilling ${progress.day}` : activeRun.status === "queued" ? "starting\u2026" : "fetching from Google\u2026",
          progress.rows_written ? ` \xB7 ${fmt(progress.rows_written)} rows` : ""
        ] })
      ] });
    }
    if (activeRun && row.enabled && !row.last_synced_at) {
      return /* @__PURE__ */ jsxs(Fragment, { children: [
        /* @__PURE__ */ jsx("div", { className: "text-muted-foreground", children: row.days_covered > 0 ? "backfill in progress" : "queued" }),
        /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground", children: row.days_covered > 0 && row.last_date ? `data to ${row.last_date}` : "waiting for its turn this run" })
      ] });
    }
    return /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsx("div", { className: statusClass(row.last_sync_status), children: row.last_sync_status ?? "never" }),
      /* @__PURE__ */ jsx(
        "div",
        {
          className: "text-xs text-muted-foreground",
          title: row.last_sync_error ?? sdk.formatAbsoluteTime(row.last_synced_at),
          children: row.last_synced_at ? `${sdk.formatRelativeTime(row.last_synced_at)} \xB7 ${fmt(
            row.rows_last_sync
          )} rows` : "\u2014"
        }
      )
    ] });
  }
  if (rows.length === 0) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-6", children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "No properties discovered yet." }),
      /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground mt-2", style: { maxWidth: "42rem" }, children: [
        "Save your service account key on the Settings tab and click",
        " ",
        /* @__PURE__ */ jsx("span", { className: "text-foreground", children: "Test connection" }),
        ". If it still finds nothing, the account hasn't been granted access: in Search Console open each property \u2192 Settings \u2192 Users and permissions \u2192 Add user, and paste the service account's client_email. Restricted permission is enough."
      ] })
    ] });
  }
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-3", children: [
    /* @__PURE__ */ jsxs("div", { className: "flex items-center justify-between", children: [
      /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
        data?.enabled ?? 0,
        " of ",
        data?.total ?? 0,
        " properties syncing. Disabling keeps the history already stored. Brand terms are a regular expression matched against search queries \u2014 e.g. ",
        /* @__PURE__ */ jsx("code", { children: "acmeboots|acme boots" }),
        " \u2014 and saving re-classifies all stored history.",
        activeRun && /* @__PURE__ */ jsxs("span", { className: "text-primary", children: [
          " ",
          "Sync run #",
          activeRun.id,
          " in progress \u2014 this table refreshes itself. A first backfill takes ~10\u201315 minutes per property."
        ] }),
        data?.full_history !== false ? /* @__PURE__ */ jsxs("span", { children: [
          " ",
          "Google keeps 16 months and drops the oldest day every night. Older days are fetched oldest first, for up to an hour per sync run, until none are left."
        ] }) : /* @__PURE__ */ jsxs("span", { children: [
          " ",
          "Full history is off in Settings, so days older than the backfill window are not fetched and Google drops one of them every night."
        ] })
      ] }),
      /* @__PURE__ */ jsx(
        "button",
        {
          type: "button",
          className: "h-9 px-3 rounded-md border border-border bg-background text-sm text-muted-foreground hover:bg-secondary/30 hover:text-foreground transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50",
          onClick: () => load(),
          children: "Reload"
        }
      )
    ] }),
    toggleError && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg px-4 py-2.5 text-sm text-red-400", children: [
      "Couldn't change that property (",
      toggleError,
      ")."
    ] }),
    /* @__PURE__ */ jsx("div", { className: "bg-card rounded-lg border border-border overflow-hidden", children: /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", children: [
      /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
        /* @__PURE__ */ jsx("th", { className: "text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Property" }),
        /* @__PURE__ */ jsx("th", { className: "text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Access" }),
        /* @__PURE__ */ jsx("th", { className: "text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Brand terms" }),
        /* @__PURE__ */ jsx("th", { className: "text-right px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Clicks (28d)" }),
        /* @__PURE__ */ jsx("th", { className: "text-right px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Days stored" }),
        /* @__PURE__ */ jsx("th", { className: "text-left px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Last sync" }),
        /* @__PURE__ */ jsx("th", { className: "text-right px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground", children: "Syncing" })
      ] }) }),
      /* @__PURE__ */ jsx("tbody", { className: "divide-y divide-border", children: rows.map((row) => /* @__PURE__ */ jsxs("tr", { className: "hover:bg-secondary/30 transition-colors", children: [
        /* @__PURE__ */ jsxs("td", { className: "px-4 py-2.5 text-foreground", children: [
          /* @__PURE__ */ jsx(
            "div",
            {
              style: {
                maxWidth: "26rem",
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap"
              },
              title: row.site_url,
              children: row.site_url
            }
          ),
          /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
            typeLabel(row),
            row.first_date && row.last_date ? ` \xB7 ${row.first_date} \u2192 ${row.last_date}` : ""
          ] })
        ] }),
        /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5 text-muted-foreground", children: PERMISSION_LABEL[row.permission_level ?? ""] ?? row.permission_level ?? "\u2014" }),
        /* @__PURE__ */ jsxs("td", { className: "px-4 py-2.5", style: { minWidth: 260 }, children: [
          /* @__PURE__ */ jsxs("div", { className: "flex gap-2", children: [
            /* @__PURE__ */ jsx(
              "input",
              {
                className: "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow",
                style: { fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" },
                type: "text",
                placeholder: "no brand terms",
                value: drafts[row.site_url] ?? row.brand_pattern,
                onChange: (e) => setDrafts((d) => ({ ...d, [row.site_url]: e.target.value })),
                onKeyDown: (e) => {
                  if (e.key === "Enter") saveBrand(row);
                }
              }
            ),
            drafts[row.site_url] !== void 0 && drafts[row.site_url] !== row.brand_pattern && /* @__PURE__ */ jsx(
              "button",
              {
                type: "button",
                disabled: brandSaving === row.site_url,
                className: "h-9 px-3 rounded-md border text-sm transition-colors bg-primary/20 border-primary/40 text-foreground hover:bg-primary/20 focus:outline-none focus:ring-2 focus:ring-primary/50",
                style: brandSaving === row.site_url ? { opacity: 0.5 } : void 0,
                onClick: () => saveBrand(row),
                children: brandSaving === row.site_url ? "\u2026" : "Save"
              }
            )
          ] }),
          brandMessages[row.site_url] && /* @__PURE__ */ jsx(
            "div",
            {
              className: `text-xs mt-1 ${brandMessages[row.site_url].ok ? "text-muted-foreground" : "text-red-400"}`,
              children: brandMessages[row.site_url].text
            }
          )
        ] }),
        /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5 text-right text-foreground tabular-nums", children: fmt(row.clicks_28d) }),
        /* @__PURE__ */ jsxs("td", { className: "px-4 py-2.5 text-right text-foreground tabular-nums", children: [
          fmt(row.days_covered),
          historyLine(row) && /* @__PURE__ */ jsx(
            "div",
            {
              className: "text-xs text-muted-foreground",
              style: { whiteSpace: "nowrap" },
              children: historyLine(row)
            }
          )
        ] }),
        /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5", children: syncCell(row) }),
        /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5 text-right", children: /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            disabled: pending === row.site_url,
            className: "h-9 px-3 rounded-md border text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50 " + (row.enabled ? "bg-primary/20 border-primary/40 text-foreground hover:bg-primary/20" : "bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground"),
            style: pending === row.site_url ? { opacity: 0.5 } : void 0,
            onClick: () => toggle(row),
            children: pending === row.site_url ? "\u2026" : row.enabled ? "On" : "Off"
          }
        ) })
      ] }, row.site_url)) })
    ] }) }) })
  ] });
}
export {
  GscProperties as default
};
