// GscOpportunities.tsx
import { useEffect, useMemo, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var ALL = "";
var SHOWN = 12;
var PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
var HEADING = "text-sm font-semibold text-foreground";
var SMALL = "text-xs text-muted-foreground";
var TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
var TD = "px-3 py-2 text-foreground";
var NUM = "px-3 py-2 text-right text-foreground tabular-nums";
var INPUT = "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
function buttonClass(active) {
  const base = "h-9 px-3 rounded-md border text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50";
  return active ? `${base} bg-primary/20 border-primary/40 text-foreground` : `${base} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}
function day(iso, withYear = true) {
  if (!iso) return "\u2014";
  const d = /* @__PURE__ */ new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: withYear ? "numeric" : void 0,
    timeZone: "UTC"
  });
}
var pct = (v, digits = 1) => v === null || v === void 0 ? "\u2014" : `${(v * 100).toFixed(digits)}%`;
function niceCeiling(value) {
  if (!(value > 0)) return 1;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
}
function compact(value) {
  if (value >= 1e6) return `${(value / 1e6).toFixed(1).replace(".0", "")}M`;
  if (value >= 1e4) return `${Math.round(value / 1e3)}K`;
  return window.NousViz.widgets.formatNumber(Math.round(value));
}
function Query({ row, all, note }) {
  return /* @__PURE__ */ jsxs("td", { className: TD, children: [
    /* @__PURE__ */ jsx("div", { style: { maxWidth: "28rem", overflowWrap: "anywhere" }, children: row.query }),
    all && /* @__PURE__ */ jsx("div", { className: SMALL, children: row.site_url }),
    note ? /* @__PURE__ */ jsx("div", { className: SMALL, children: note }) : null
  ] });
}
function More({ total, open, onToggle }) {
  if (total <= SHOWN) return null;
  return /* @__PURE__ */ jsx("div", { children: /* @__PURE__ */ jsx("button", { type: "button", className: buttonClass(false), onClick: onToggle, children: open ? "Show fewer" : `Show all ${total}` }) });
}
function pathOf(url) {
  try {
    const u = new URL(url);
    return u.pathname + u.search || "/";
  } catch {
    return url;
  }
}
function Empty({ children }) {
  return /* @__PURE__ */ jsx("div", { className: "text-sm text-muted-foreground", children });
}
function Curve({ curve, days }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const top = curve.filter((c) => c.position <= 10);
  const max = Math.max(1e-4, ...top.map((c) => c.ctr ?? 0));
  const known = top.filter((c) => c.ctr !== null).length;
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", style: { flex: "1 1 300px", minWidth: 0 }, children: [
    /* @__PURE__ */ jsx("div", { className: "text-xs font-semibold text-foreground", children: "Your click rate at each position" }),
    /* @__PURE__ */ jsx("div", { className: "flex items-end border-b border-border", style: { height: 170, gap: 2 }, children: top.map((c) => /* @__PURE__ */ jsxs(
      "div",
      {
        className: "flex flex-col items-center",
        title: c.ctr === null ? `Position ${c.position}: too few impressions to say (${fmt(c.impressions)})` : `Position ${c.position}: ${pct(c.ctr)} of ${fmt(c.impressions)} impressions clicked`,
        style: { flex: 1, height: "100%", justifyContent: "flex-end", gap: 4 },
        children: [
          /* @__PURE__ */ jsx("span", { className: `${SMALL} tabular-nums`, style: { fontSize: 11 }, children: c.ctr === null ? "\u2014" : (c.ctr * 100).toFixed(1) }),
          /* @__PURE__ */ jsx(
            "div",
            {
              className: "text-primary",
              style: {
                width: "100%",
                maxWidth: 24,
                height: c.ctr === null ? 0 : Math.max(2, c.ctr / max * 130),
                background: "currentColor",
                borderRadius: "4px 4px 0 0"
              }
            }
          )
        ]
      },
      c.position
    )) }),
    /* @__PURE__ */ jsx("div", { className: `flex ${SMALL} tabular-nums`, style: { gap: 2 }, children: top.map((c) => /* @__PURE__ */ jsx("span", { style: { flex: 1, textAlign: "center" }, children: c.position }, c.position)) }),
    /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
      "Per cent of impressions clicked, by position in Google, from your own non-brand searches over ",
      days,
      " days.",
      known < 10 && " A dash means too few impressions at that position to trust a rate; searches there are not compared."
    ] })
  ] });
}
var CHART_W = 1e3;
var CHART_H = 160;
function YearChart({ weeks, thisYear, nextYear }) {
  const [hover, setHover] = useState(null);
  const high = useMemo(
    () => niceCeiling(Math.max(1, ...weeks.map((w) => Math.max(w.this_year, w.next_year)))),
    [weeks]
  );
  if (weeks.length < 2) return /* @__PURE__ */ jsx(Empty, { children: "Not enough whole weeks stored to draw this yet." });
  const n = weeks.length;
  const x = (i) => i / (n - 1) * CHART_W;
  const y = (v) => CHART_H - v / high * CHART_H;
  const path = (key) => weeks.map((w, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(w[key]).toFixed(1)}`).join(" ");
  const hovered = hover !== null ? weeks[hover] : null;
  const fmt = window.NousViz.widgets.formatNumber;
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", children: [
    /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-4 text-xs text-muted-foreground", children: [
      /* @__PURE__ */ jsxs("span", { className: "flex items-center gap-2", children: [
        /* @__PURE__ */ jsx("span", { className: "text-primary", style: { display: "inline-block", width: 16, height: 2, background: "currentColor" } }),
        "Searches with ",
        nextYear
      ] }),
      /* @__PURE__ */ jsxs("span", { className: "flex items-center gap-2", children: [
        /* @__PURE__ */ jsx("span", { className: "text-amber-400", style: { display: "inline-block", width: 16, height: 2, background: "currentColor" } }),
        "Searches with ",
        thisYear
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: "flex gap-3", style: { paddingTop: 8 }, children: [
      /* @__PURE__ */ jsx("div", { className: `${SMALL} tabular-nums`, style: { position: "relative", width: 40, height: CHART_H, flex: "none" }, children: [high, high / 2, 0].map((t, i) => /* @__PURE__ */ jsx("span", { style: { position: "absolute", right: 0, top: i * CHART_H / 2 - 7 }, children: compact(t) }, i)) }),
      /* @__PURE__ */ jsxs("div", { style: { flex: 1, minWidth: 0 }, children: [
        /* @__PURE__ */ jsxs(
          "div",
          {
            style: { position: "relative", height: CHART_H },
            onMouseLeave: () => setHover(null),
            onMouseMove: (e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = (e.clientX - rect.left) / rect.width;
              setHover(Math.max(0, Math.min(n - 1, Math.round(ratio * (n - 1)))));
            },
            children: [
              /* @__PURE__ */ jsxs(
                "svg",
                {
                  viewBox: `0 0 ${CHART_W} ${CHART_H}`,
                  preserveAspectRatio: "none",
                  "aria-hidden": "true",
                  style: { position: "absolute", left: 0, top: 0, width: "100%", height: "100%", overflow: "visible" },
                  children: [
                    [0, CHART_H / 2, CHART_H].map((gy) => /* @__PURE__ */ jsx(
                      "line",
                      {
                        x1: 0,
                        y1: gy,
                        x2: CHART_W,
                        y2: gy,
                        className: "text-muted-foreground",
                        stroke: "currentColor",
                        strokeOpacity: gy === CHART_H ? 0.35 : 0.15,
                        vectorEffect: "non-scaling-stroke"
                      },
                      gy
                    )),
                    /* @__PURE__ */ jsx(
                      "path",
                      {
                        d: path("this_year"),
                        fill: "none",
                        className: "text-amber-400",
                        stroke: "currentColor",
                        strokeWidth: 2,
                        vectorEffect: "non-scaling-stroke",
                        strokeLinejoin: "round",
                        strokeLinecap: "round"
                      }
                    ),
                    /* @__PURE__ */ jsx(
                      "path",
                      {
                        d: path("next_year"),
                        fill: "none",
                        className: "text-primary",
                        stroke: "currentColor",
                        strokeWidth: 2,
                        vectorEffect: "non-scaling-stroke",
                        strokeLinejoin: "round",
                        strokeLinecap: "round"
                      }
                    )
                  ]
                }
              ),
              hover !== null && hovered && /* @__PURE__ */ jsxs(Fragment, { children: [
                /* @__PURE__ */ jsx(
                  "div",
                  {
                    className: "text-foreground",
                    style: {
                      position: "absolute",
                      top: 0,
                      bottom: 0,
                      left: `${hover / (n - 1) * 100}%`,
                      width: 1,
                      background: "currentColor",
                      opacity: 0.35,
                      pointerEvents: "none"
                    }
                  }
                ),
                /* @__PURE__ */ jsxs(
                  "div",
                  {
                    className: "bg-card border border-border rounded-md px-3 py-2 text-xs",
                    style: {
                      position: "absolute",
                      top: 8,
                      pointerEvents: "none",
                      whiteSpace: "nowrap",
                      zIndex: 1,
                      left: `${hover / (n - 1) * 100}%`,
                      transform: hover > n * 0.6 ? "translateX(calc(-100% - 10px))" : "translateX(10px)"
                    },
                    children: [
                      /* @__PURE__ */ jsxs("div", { className: "text-muted-foreground", children: [
                        "Week of ",
                        day(hovered.week)
                      ] }),
                      /* @__PURE__ */ jsxs("div", { className: "text-foreground tabular-nums", children: [
                        fmt(hovered.next_year),
                        " with ",
                        nextYear
                      ] }),
                      /* @__PURE__ */ jsxs("div", { className: "text-foreground tabular-nums", children: [
                        fmt(hovered.this_year),
                        " with ",
                        thisYear
                      ] })
                    ]
                  }
                )
              ] })
            ]
          }
        ),
        /* @__PURE__ */ jsxs("div", { className: `flex justify-between ${SMALL} tabular-nums`, style: { marginTop: 8 }, children: [
          /* @__PURE__ */ jsx("span", { children: day(weeks[0].week) }),
          /* @__PURE__ */ jsx("span", { children: day(weeks[n - 1].week) })
        ] })
      ] })
    ] })
  ] });
}
function GscOpportunities(props) {
  const config = props.config;
  const [sites, setSites] = useState([]);
  const [site, setSite] = useState(ALL);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [topTen, setTopTen] = useState(true);
  const [lowRate, setLowRate] = useState(false);
  const [topic, setTopic] = useState("support");
  const [open, setOpen] = useState({});
  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;
  useEffect(() => {
    let cancelled = false;
    sdk.apiFetch(config.sites_endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (!cancelled) setSites(payload.sites ?? []);
    }).catch(() => {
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
    sdk.apiFetch(query ? `${config.endpoint}?${query}` : config.endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (cancelled) return;
      setData(payload);
      setOpen({});
      setLoading(false);
    }).catch((e) => {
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
    [data, topTen, lowRate]
  );
  const missedTotal = missed.reduce((sum, m) => sum + m.missed, 0);
  const cut = (rows, key) => open[key] ? rows : rows.slice(0, SHOWN);
  const toggle = (key) => setOpen((o) => ({ ...o, [key]: !o[key] }));
  const close = data?.close ?? [];
  const worth = data?.value;
  const onboardingHref = config.onboarding_href ?? "/plugin/google-search-console/onboarding";
  const money = (v) => v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const supporting = data?.supporting;
  const support = supporting?.rows ?? [];
  const never = data?.never_ranked ?? [];
  const pdf = data?.pdf ?? [];
  const year = data?.year;
  const period = data?.period_days ?? 28;
  const latest = year && year.weeks.length ? year.weeks[year.weeks.length - 1] : null;
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-4", children: [
    /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end", children: [
      /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { minWidth: 240, flex: "1 1 240px" }, children: [
        /* @__PURE__ */ jsx("label", { htmlFor: "gsc-opps-site", className: "text-xs font-medium uppercase tracking-wider text-muted-foreground", children: "Website" }),
        /* @__PURE__ */ jsxs("select", { id: "gsc-opps-site", className: INPUT, value: site, onChange: (e) => setSite(e.target.value), children: [
          /* @__PURE__ */ jsx("option", { value: ALL, children: "All websites" }),
          sites.map((s) => /* @__PURE__ */ jsx("option", { value: s.site_url, children: s.site_url }, s.site_url))
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, style: { flex: "2 1 320px" }, children: [
        "Non-brand searches that Google names, with at least ",
        data?.min_impressions ?? 100,
        " impressions in ",
        period,
        " days. Google hides the rest, so every list here is a floor.",
        loading && data ? " Loading\u2026" : ""
      ] })
    ] }),
    loading && !data && /* @__PURE__ */ jsx("div", { className: "bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground", children: "Loading\u2026" }),
    error && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400", children: [
      "Couldn't load the opportunities (",
      error,
      "). Check /system/logs?source=plugin_route."
    ] }),
    !error && data && data.empty && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-6", children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "No searches stored for this selection yet." }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground mt-1", children: "Run a sync from Settings, or check the website's Last sync on the Properties tab." })
    ] }),
    !error && data && !data.empty && /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-baseline justify-between gap-3", children: [
          /* @__PURE__ */ jsx("div", { className: HEADING, children: "Clicks you are missing" }),
          /* @__PURE__ */ jsxs("div", { className: "text-sm text-foreground tabular-nums", children: [
            /* @__PURE__ */ jsx("span", { className: "font-semibold", children: fmt(missedTotal) }),
            /* @__PURE__ */ jsxs("span", { className: "text-muted-foreground", children: [
              " clicks in ",
              period,
              " days, ",
              missed.length,
              " ",
              missed.length === 1 ? "search" : "searches"
            ] })
          ] })
        ] }),
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Searches where you already rank but fewer people click than your other searches at that position. A better title or description is the usual fix, and it needs no change in ranking." }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap", style: { gap: 24 }, children: [
          /* @__PURE__ */ jsx(Curve, { curve: data.curve ?? [], days: data.curve_days ?? 90 }),
          /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-3", style: { flex: "3 1 520px", minWidth: 0 }, children: [
            /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-2", children: [
              /* @__PURE__ */ jsx("button", { type: "button", "aria-pressed": topTen, className: buttonClass(topTen), onClick: () => setTopTen((v) => !v), children: "Position 10 or better" }),
              /* @__PURE__ */ jsx("button", { type: "button", "aria-pressed": lowRate, className: buttonClass(lowRate), onClick: () => setLowRate((v) => !v), children: "Click rate 1% or lower" })
            ] }),
            missed.length === 0 ? /* @__PURE__ */ jsx(Empty, { children: (data.missed ?? []).length === 0 ? "No search falls short of your usual click rate for its position." : "No search matches both filters. Switch one off." }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 620 }, children: [
              /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
                /* @__PURE__ */ jsx("th", { className: TH, children: "Search" }),
                /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
                /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
                /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Click rate" }),
                /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Usual here" }),
                /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks missed" })
              ] }) }),
              /* @__PURE__ */ jsx("tbody", { children: cut(missed, "missed").map((m) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
                /* @__PURE__ */ jsx(Query, { row: m, all, note: m.note }),
                /* @__PURE__ */ jsx("td", { className: NUM, children: m.position.toFixed(1) }),
                /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(m.impressions) }),
                /* @__PURE__ */ jsx("td", { className: NUM, children: pct(m.ctr) }),
                /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right text-muted-foreground tabular-nums", children: pct(m.usual_ctr) }),
                /* @__PURE__ */ jsx("td", { className: `${NUM} font-semibold`, children: fmt(m.missed) })
              ] }, `${m.site_url}|${m.query}`)) })
            ] }) }),
            /* @__PURE__ */ jsx(More, { total: missed.length, open: !!open.missed, onToggle: () => toggle("missed") })
          ] })
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Close to the top" }),
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Searches where you sit at positions 4 to 20. A small move up is worth the most here. The last column is what position 3 would bring at your own click rate." }),
        close.length === 0 ? /* @__PURE__ */ jsx(Empty, { children: "No search sits at positions 4 to 20 with enough impressions." }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 700 }, children: [
          /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
            /* @__PURE__ */ jsx("th", { className: TH, children: "Search" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
            /* @__PURE__ */ jsxs("th", { className: `${TH} text-right`, children: [
              "Move in ",
              period,
              " days"
            ] }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks now" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "At position 3" })
          ] }) }),
          /* @__PURE__ */ jsx("tbody", { children: cut(close, "close").map((c) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
            /* @__PURE__ */ jsx(Query, { row: c, all }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: c.position.toFixed(1) }),
            /* @__PURE__ */ jsx("td", { className: `px-3 py-2 text-right tabular-nums ${c.moved === null || Math.abs(c.moved) < 0.05 ? "text-muted-foreground" : c.moved < 0 ? "text-green-400" : "text-red-400"}`, children: c.moved === null ? "new" : Math.abs(c.moved) < 0.05 ? "no move" : `${c.moved < 0 ? "up" : "down"} ${Math.abs(c.moved).toFixed(1)}` }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(c.impressions) }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(c.clicks) }),
            /* @__PURE__ */ jsx("td", { className: `${NUM} font-semibold`, children: c.clicks_at_three === null ? "\u2014" : fmt(c.clicks_at_three) })
          ] }, `${c.site_url}|${c.query}`)) })
        ] }) }),
        /* @__PURE__ */ jsx(More, { total: close.length, open: !!open.close, onToggle: () => toggle("close") })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center justify-between gap-3", children: [
          /* @__PURE__ */ jsx("div", { className: HEADING, children: "Topics you do not cover yet" }),
          /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-2", children: [
            /* @__PURE__ */ jsxs("button", { type: "button", "aria-pressed": topic === "support", className: buttonClass(topic === "support"), onClick: () => setTopic("support"), children: [
              "Supporting topics (",
              support.length,
              ")"
            ] }),
            /* @__PURE__ */ jsxs("button", { type: "button", "aria-pressed": topic === "never", className: buttonClass(topic === "never"), onClick: () => setTopic("never"), children: [
              "Never ranked well (",
              never.length,
              ")"
            ] }),
            /* @__PURE__ */ jsxs("button", { type: "button", "aria-pressed": topic === "pdf", className: buttonClass(topic === "pdf"), onClick: () => setTopic("pdf"), children: [
              "Asking for a PDF (",
              pdf.length,
              ")"
            ] })
          ] })
        ] }),
        topic === "support" ? /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            "Real searches Google already ties to one of your main pages, where that page ranks at ",
            supporting?.min_position ?? 50,
            " or worse because it does not answer them. Each one is a supporting post waiting to be written, linked back to the page.",
            " ",
            supporting?.main_pages === "named" ? "Main pages are the money pages you named on the Onboarding tab." : supporting?.main_pages === "mixed" ? "Main pages are the money pages named on the Onboarding tab, or a website's most-clicked pages where none are named." : `Main pages are your ${supporting?.main_count ?? 20} most-clicked pages; name your money pages on the Onboarding tab to choose them yourself.`,
            supporting?.stored ? ` ${day(supporting.from)} to ${day(supporting.to)}.` : "",
            supporting?.capped ? " This website has more search-and-page pairs than are kept, so this list is a sample." : ""
          ] }),
          !supporting?.stored ? /* @__PURE__ */ jsx(Empty, { children: "This list fills in after the next sync: it needs each search together with its page, which the sync started fetching in v0.13.0." }) : support.length === 0 ? /* @__PURE__ */ jsx(Empty, { children: "Nothing here: no main page is being shown for a search it does not answer." }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 620 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: "Search" }),
              /* @__PURE__ */ jsx("th", { className: TH, children: "The page Google shows" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: cut(support, "support").map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx(Query, { row: r, all }),
              /* @__PURE__ */ jsx("td", { className: TD, children: /* @__PURE__ */ jsx("div", { style: { maxWidth: "22rem", overflowWrap: "anywhere" }, title: r.page, children: pathOf(r.page) }) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: r.position.toFixed(1) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.impressions) })
            ] }, `${r.site_url}|${r.query}|${r.page}`)) })
          ] }) }),
          /* @__PURE__ */ jsx(More, { total: support.length, open: !!open.support, onToggle: () => toggle("support") })
        ] }) : topic === "never" ? /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("div", { className: SMALL, children: "Searches where your best position, in everything stored, is 30 or worse. Google keeps trying a page of yours for them and it never fits. These need a page of their own." }),
          never.length === 0 ? /* @__PURE__ */ jsx(Empty, { children: "Nothing here: every search with real demand has ranked better than 30 at some point." }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 620 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: "Search" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Best position" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Days seen" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Last seen" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: cut(never, "never").map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx(Query, { row: r, all }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: r.best_position.toFixed(1) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.impressions) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.days_seen) }),
              /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right text-muted-foreground tabular-nums", children: day(r.last_seen) })
            ] }, `${r.site_url}|${r.query}`)) })
          ] }) }),
          /* @__PURE__ */ jsx(More, { total: never.length, open: !!open.never, onToggle: () => toggle("never") })
        ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            "Searches that include the word PDF, last ",
            data.curve_days ?? 90,
            " days. People want something to download or print. A PDF version on the page that already ranks is a cheap win."
          ] }),
          pdf.length === 0 ? /* @__PURE__ */ jsx(Empty, { children: "Nobody searched for a PDF and found you." }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 520 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: "Search" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: cut(pdf, "pdf").map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx(Query, { row: r, all }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: r.position.toFixed(1) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.impressions) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.clicks) })
            ] }, `${r.site_url}|${r.query}`)) })
          ] }) }),
          /* @__PURE__ */ jsx(More, { total: pdf.length, open: !!open.pdf, onToggle: () => toggle("pdf") })
        ] })
      ] }),
      worth && worth.rows.length > 0 && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "What each page is worth" }),
        /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "Clicks times what a click would cost to buy. Google does not supply the cost, so it comes from you, in your own currency.",
          " ",
          worth.any_value ? `${worth.valued} of these ${worth.rows.length} pages have a value: together ${money(worth.worth)} in ${period} days.` : "None is set yet, so nothing can be worked out.",
          " ",
          /* @__PURE__ */ jsx("a", { className: "text-primary", href: onboardingHref, children: worth.any_value ? "Edit values" : "Add values" })
        ] }),
        /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 560 }, children: [
          /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
            /* @__PURE__ */ jsx("th", { className: TH, children: "Page" }),
            /* @__PURE__ */ jsxs("th", { className: `${TH} text-right`, children: [
              "Clicks, ",
              period,
              " days"
            ] }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Value of a click" }),
            /* @__PURE__ */ jsxs("th", { className: `${TH} text-right`, children: [
              "Worth, ",
              period,
              " days"
            ] })
          ] }) }),
          /* @__PURE__ */ jsx("tbody", { children: worth.rows.map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
            /* @__PURE__ */ jsxs("td", { className: TD, children: [
              /* @__PURE__ */ jsx("div", { style: { maxWidth: "26rem", overflowWrap: "anywhere" }, title: r.page, children: pathOf(r.page) }),
              all && /* @__PURE__ */ jsx("div", { className: SMALL, children: r.site_url })
            ] }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.clicks) }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: r.value === null ? /* @__PURE__ */ jsx("a", { className: "text-primary", href: onboardingHref, children: "Add a value" }) : /* @__PURE__ */ jsxs(Fragment, { children: [
              money(r.value),
              r.source === "all" && /* @__PURE__ */ jsx("div", { className: SMALL, children: "every page" })
            ] }) }),
            /* @__PURE__ */ jsx("td", { className: r.worth === null ? "px-3 py-2 text-right text-muted-foreground" : `${NUM} font-semibold`, children: r.worth === null ? "not set" : money(r.worth) })
          ] }, `${r.site_url}|${r.page}`)) })
        ] }) })
      ] }),
      year && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "The year in the search" }),
        !year.any ? /* @__PURE__ */ jsxs(Empty, { children: [
          "No stored search names ",
          year.this_year,
          " or ",
          year.next_year,
          "."
        ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            "Weekly impressions for searches naming ",
            year.this_year,
            " and ",
            year.next_year,
            ".",
            " ",
            year.crossed_week ? `Searches naming ${year.next_year} have been ahead since the week of ${day(year.crossed_week)}: time to update pages that still say ${year.this_year}.` : latest && latest.next_year > 0 ? `${year.next_year} is not ahead yet (${fmt(latest.next_year)} against ${fmt(latest.this_year)} in the latest week).` : `Nobody is searching for ${year.next_year} yet.`
          ] }),
          /* @__PURE__ */ jsx(YearChart, { weeks: year.weeks, thisYear: year.this_year, nextYear: year.next_year }),
          year.next_year_searches.length > 0 && /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 520 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsxs("th", { className: TH, children: [
                "Searches naming ",
                year.next_year,
                ", last ",
                period,
                " days"
              ] }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: year.next_year_searches.map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx(Query, { row: r, all }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: r.position.toFixed(1) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.impressions) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.clicks) })
            ] }, `${r.site_url}|${r.query}`)) })
          ] }) })
        ] })
      ] })
    ] })
  ] });
}
export {
  GscOpportunities as default
};
