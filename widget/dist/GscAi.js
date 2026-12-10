// GscAi.tsx
import { useEffect, useMemo, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var ALL = "";
var PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
var HEADING = "text-sm font-semibold text-foreground";
var SMALL = "text-xs text-muted-foreground";
var TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
var TD = "px-3 py-2 text-foreground";
var NUM = "px-3 py-2 text-right text-foreground tabular-nums";
var INPUT = "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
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
function signed(v, digits = 0) {
  if (v === null || v === void 0) return "\u2014";
  const n = (Math.abs(v) * 100).toFixed(digits);
  return `${v < 0 ? "\u2212" : "+"}${n}%`;
}
function niceCeiling(value) {
  if (!(value > 0)) return 100;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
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
function Figure({ label, value, sub, muted }) {
  return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 flex flex-col gap-1", style: { minWidth: 0 }, children: [
    /* @__PURE__ */ jsx("div", { className: "text-xs font-medium uppercase tracking-wider text-muted-foreground", style: { minHeight: "2.2em" }, children: label }),
    /* @__PURE__ */ jsx(
      "div",
      {
        className: `font-semibold tabular-nums ${muted ? "text-muted-foreground" : "text-foreground"}`,
        style: { fontSize: 26, lineHeight: 1.2 },
        children: value
      }
    ),
    /* @__PURE__ */ jsx("div", { className: SMALL, children: sub })
  ] });
}
var CHART_W = 1e3;
var CHART_H = 180;
function Trend({ weeks, hasAi, baseWeek }) {
  const [hover, setHover] = useState(null);
  const shown = useMemo(() => {
    const first = weeks.findIndex((w) => w.all_index !== null);
    return first < 0 ? [] : weeks.slice(first);
  }, [weeks]);
  const high = useMemo(
    () => niceCeiling(Math.max(100, ...shown.map((w) => Math.max(w.all_index ?? 0, w.ai_index ?? 0)))),
    [shown]
  );
  if (shown.length < 2) return /* @__PURE__ */ jsx(Empty, { children: "Not enough whole weeks stored to draw this yet." });
  const n = shown.length;
  const x = (i) => i / (n - 1) * CHART_W;
  const y = (v) => CHART_H - v / high * CHART_H;
  const path = (key) => {
    let out = "";
    let pen = false;
    shown.forEach((w, i) => {
      const v = w[key];
      if (v === null) {
        pen = false;
        return;
      }
      out += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      pen = true;
    });
    return out.trim();
  };
  const hovered = hover !== null ? shown[hover] : null;
  const fmt = window.NousViz.widgets.formatNumber;
  const lastAi = [...shown].reverse().find((w) => w.ai_index !== null);
  const lastAll = shown[n - 1];
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", children: [
    /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-4 text-xs text-muted-foreground", children: [
      /* @__PURE__ */ jsxs("span", { className: "flex items-center gap-2", children: [
        /* @__PURE__ */ jsx("span", { className: "text-primary", style: { display: "inline-block", width: 16, height: 2, background: "currentColor" } }),
        "In AI answers",
        hasAi && lastAi ? `: ${lastAi.ai_index?.toFixed(0)}` : ": no figures yet"
      ] }),
      /* @__PURE__ */ jsxs("span", { className: "flex items-center gap-2", children: [
        /* @__PURE__ */ jsx("span", { className: "text-amber-400", style: { display: "inline-block", width: 16, height: 2, background: "currentColor" } }),
        "All search: ",
        lastAll.all_index?.toFixed(0) ?? "\u2014"
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: "flex gap-3", style: { paddingTop: 8 }, children: [
      /* @__PURE__ */ jsx("div", { className: `${SMALL} tabular-nums`, style: { position: "relative", width: 40, height: CHART_H, flex: "none" }, children: [high, high / 2, 0].map((t, i) => /* @__PURE__ */ jsx("span", { style: { position: "absolute", right: 0, top: i * CHART_H / 2 - 7 }, children: Math.round(t) }, i)) }),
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
                      "line",
                      {
                        x1: 0,
                        y1: y(100),
                        x2: CHART_W,
                        y2: y(100),
                        className: "text-muted-foreground",
                        stroke: "currentColor",
                        strokeOpacity: 0.35,
                        strokeDasharray: "4 4",
                        vectorEffect: "non-scaling-stroke"
                      }
                    ),
                    /* @__PURE__ */ jsx(
                      "path",
                      {
                        d: path("all_index"),
                        fill: "none",
                        className: "text-amber-400",
                        stroke: "currentColor",
                        strokeWidth: 2,
                        vectorEffect: "non-scaling-stroke",
                        strokeLinejoin: "round",
                        strokeLinecap: "round"
                      }
                    ),
                    hasAi && /* @__PURE__ */ jsx(
                      "path",
                      {
                        d: path("ai_index"),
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
                      /* @__PURE__ */ jsx("div", { className: "text-foreground tabular-nums", children: hovered.ai === null ? "No AI figures for this week" : `${fmt(hovered.ai)} in AI answers (${hovered.ai_index?.toFixed(0) ?? "\u2014"})` }),
                      /* @__PURE__ */ jsx("div", { className: "text-foreground tabular-nums", children: hovered.all === null ? "\u2014" : `${fmt(hovered.all)} all search (${hovered.all_index?.toFixed(0) ?? "\u2014"})` })
                    ]
                  }
                )
              ] })
            ]
          }
        ),
        /* @__PURE__ */ jsxs("div", { className: `flex justify-between ${SMALL} tabular-nums`, style: { marginTop: 8 }, children: [
          /* @__PURE__ */ jsx("span", { children: day(shown[0].week) }),
          /* @__PURE__ */ jsx("span", { children: day(shown[n - 1].week) })
        ] })
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
      "Weekly impressions, whole weeks only, both set to 100 in the week of ",
      day(baseWeek),
      " so their growth can be compared on one scale. ",
      hasAi ? "The AI line is Google's own count." : "There is no AI line yet: it needs one whole week of Google's AI figures."
    ] })
  ] });
}
var READING_CLASS = {
  ai: "text-red-400",
  part: "text-amber-400",
  rank: "text-muted-foreground",
  other: "text-muted-foreground",
  good: "text-green-400",
  quiet: "text-muted-foreground",
  unknown: "text-muted-foreground"
};
function GscAi(props) {
  const config = props.config;
  const [sites, setSites] = useState([]);
  const [site, setSite] = useState(ALL);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [picked, setPicked] = useState(null);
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
  const google = data?.google;
  const li = data?.last_import;
  const groups = data?.groups ?? [];
  const open = groups.find((g) => g.id === picked) ?? groups.find((g) => g.searches > 0) ?? groups[0];
  const pages = data?.pages;
  const hidden = data?.hidden;
  const prompts = data?.prompts;
  const period = data?.period_days ?? 28;
  const importsPath = config.imports_path ?? "/plugin/google-search-console/imports";
  const stale = li?.imported && typeof li.days_ago === "number" && li.days_ago > 35;
  const src = data?.ai_source;
  const fed = !!src && src.api > 0;
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-4", children: [
    /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end", children: [
      /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { minWidth: 240, flex: "1 1 240px" }, children: [
        /* @__PURE__ */ jsx("label", { htmlFor: "gsc-ai-site", className: "text-xs font-medium uppercase tracking-wider text-muted-foreground", children: "Website" }),
        /* @__PURE__ */ jsxs("select", { id: "gsc-ai-site", className: INPUT, value: site, onChange: (e) => setSite(e.target.value), children: [
          /* @__PURE__ */ jsx("option", { value: ALL, children: "All websites" }),
          sites.map((s) => /* @__PURE__ */ jsx("option", { value: s.site_url, children: s.site_url }, s.site_url))
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, style: { flex: "2 1 320px" }, children: [
        "Two kinds of number on this page: what Google counted in its AI answers, and what is guessed from how a search is worded. They are never added together.",
        loading && data ? " Loading\u2026" : ""
      ] })
    ] }),
    loading && !data && /* @__PURE__ */ jsx("div", { className: "bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground", children: "Loading\u2026" }),
    error && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400", children: [
      "Couldn't load the AI page (",
      error,
      "). Check /system/logs?source=plugin_route."
    ] }),
    !error && data && data.empty && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-6", children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "Nothing stored for this selection yet." }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground mt-1", children: "Run a sync from Settings, or check the website's Last sync on the Properties tab." })
    ] }),
    !error && data && !data.empty && /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsxs("div", { className: "grid gap-3", style: { gridTemplateColumns: "repeat(auto-fit, minmax(min(220px, 100%), 1fr))" }, children: [
        /* @__PURE__ */ jsx(
          Figure,
          {
            label: "Times shown in Google's AI answers",
            value: google?.imported ? fmt(google.impressions ?? 0) : "\u2014",
            muted: !google?.imported,
            sub: google?.imported ? `${period} days to ${day(google.through)}, Google's own count.${google.impressions_change === null || google.impressions_change === void 0 ? "" : ` ${google.impressions_change >= 0 ? "Up" : "Down"} ${pct(Math.abs(google.impressions_change), 0)} on the ${period} days before.`}` : "None yet. They arrive with the next sync."
          }
        ),
        /* @__PURE__ */ jsx(
          Figure,
          {
            label: "Clicks from AI answers",
            value: google?.imported ? fmt(google.clicks ?? 0) : "\u2014",
            muted: !google?.imported,
            sub: google?.imported ? `A click rate of ${pct(google.ctr)}, against ${pct(google.all_ctr)} for all search over the same days.` : "Comes with the same figures."
          }
        ),
        /* @__PURE__ */ jsx(
          Figure,
          {
            label: "Searches that read like prompts",
            value: fmt(prompts?.searches ?? 0),
            sub: `Long, follow-up and instruction groups, each search counted once, last ${period} days. ${prompts && prompts.previous > 0 ? `${prompts.searches >= prompts.previous ? "Up" : "Down"} from ${fmt(prompts.previous)}.` : "None in the days before."}`
          }
        ),
        /* @__PURE__ */ jsx(
          Figure,
          {
            label: "Impressions Google hides",
            value: pct(hidden?.share, 0),
            sub: "From searches Google will not name. Prompts are over-represented here, so every guessed count is a floor."
          }
        )
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Google's AI answers against all search" }),
        /* @__PURE__ */ jsx(Trend, { weeks: data.trend?.weeks ?? [], hasAi: !!data.trend?.has_ai, baseWeek: data.trend?.base_week ?? null }),
        /* @__PURE__ */ jsxs(
          "div",
          {
            className: "flex flex-wrap items-center gap-3 text-xs",
            style: { borderTop: "1px solid hsl(var(--border))", paddingTop: 12 },
            children: [
              fed ? /* @__PURE__ */ jsxs("span", { className: "text-muted-foreground", style: { flex: "1 1 320px" }, children: [
                "Google's AI figures arrive with each sync",
                src && src.websites > 1 && src.api < src.websites ? ` for ${src.api} of ${src.websites} websites` : "",
                src?.from && src?.through ? `, ${day(src.from)} to ${day(src.through)}` : "",
                ".",
                " ",
                "Google offers them from 18 May 2026, with no average position and no list of searches.",
                src && src.websites > 1 && src.api < src.websites ? " The other websites get theirs on a coming sync." : " For earlier days, import Google's report."
              ] }) : /* @__PURE__ */ jsxs("span", { className: stale || !li?.imported ? "text-amber-400" : "text-muted-foreground", style: { flex: "1 1 320px" }, children: [
                "Google's AI figures arrive with the next sync, back to 18 May 2026.",
                " ",
                li?.imported ? `Until then this page shows the report you imported on ${day(li.imported_on)}${li.covers_to ? `, covering up to ${day(li.covers_to)}` : ""}.` : "If a sync has run on this version and this line has not changed, Google refused the request: see the sync's log."
              ] }),
              /* @__PURE__ */ jsx(
                "a",
                {
                  href: importsPath,
                  className: "h-9 px-3 rounded-md border border-border bg-background text-sm text-foreground hover:bg-secondary/30 flex items-center",
                  children: fed ? "Import earlier days" : li?.imported ? "Import the latest" : "Import the report"
                }
              )
            ]
          }
        )
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Searches that read like prompts" }),
        /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "Google does not say which searches came through AI Mode, so these groups go by wording. One search can sit in several groups, so do not add them up. Last ",
          period,
          " days, named searches only",
          all ? ", all websites" : "",
          "."
        ] }),
        /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 560 }, children: [
          /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
            /* @__PURE__ */ jsx("th", { className: TH, children: "Group" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Searches" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Click rate" })
          ] }) }),
          /* @__PURE__ */ jsx("tbody", { children: groups.map((g) => {
            const on = open?.id === g.id;
            return /* @__PURE__ */ jsxs(
              "tr",
              {
                tabIndex: 0,
                role: "button",
                "aria-pressed": on,
                className: `border-b border-border cursor-pointer hover:bg-secondary/30 ${on ? "bg-primary/20" : ""}`,
                onClick: () => setPicked(g.id),
                onKeyDown: (e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setPicked(g.id);
                  }
                },
                children: [
                  /* @__PURE__ */ jsx("td", { className: TD, children: g.label }),
                  /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(g.searches) }),
                  /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(g.impressions) }),
                  /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(g.clicks) }),
                  /* @__PURE__ */ jsx("td", { className: NUM, children: pct(g.ctr) })
                ]
              },
              g.id
            );
          }) })
        ] }) }),
        open && /* @__PURE__ */ jsxs("div", { className: "border border-border rounded-md p-3 flex flex-col gap-2", children: [
          /* @__PURE__ */ jsx("div", { className: "text-sm font-semibold text-foreground", children: open.label }),
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            open.what,
            open.id === "tracking" && data.tracking_rule ? ` Counted here: ${data.tracking_rule.min_words} words or more, seen on at least ${data.tracking_rule.min_days} of the ${period} days.` : ""
          ] }),
          open.examples.length === 0 ? /* @__PURE__ */ jsxs(Empty, { children: [
            "No named search matched in these ",
            period,
            " days."
          ] }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 420 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: open.searches > open.examples.length ? `Biggest ${open.examples.length} of ${fmt(open.searches)}` : "Searches" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: open.examples.map((x) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("td", { className: TD, children: /* @__PURE__ */ jsx("div", { style: { maxWidth: "40rem", overflowWrap: "anywhere" }, children: x.query }) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(x.impressions) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(x.clicks) })
            ] }, x.query)) })
          ] }) })
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Pages Google's AI shows" }),
        !pages?.imported ? /* @__PURE__ */ jsx(Empty, { children: "No pages yet. They arrive with the next sync: each page Google shows in its AI answers appears here with how much of its visibility is inside one." }) : /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            pages.source === "import" ? "From the report you imported" : "Google's own count",
            pages.from && pages.to ? `, ${day(pages.from)} to ${day(pages.to)}` : "",
            pages.source === "mixed" ? " (each website over its own dates)" : "",
            ". The share is how much of a page's visibility now happens inside an AI answer. Clicks are set against the same dates a year earlier. A high share with falling clicks is the page being read by the AI instead of visited."
          ] }),
          /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 820 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: "Page" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "In AI answers" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "All impressions" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Share in AI" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks, year on year" }),
              /* @__PURE__ */ jsx("th", { className: TH, children: "Reading" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: pages.rows.map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsxs("td", { className: TD, children: [
                /* @__PURE__ */ jsx("div", { style: { maxWidth: "24rem", overflowWrap: "anywhere" }, title: r.page, children: pathOf(r.page) }),
                all && /* @__PURE__ */ jsx("div", { className: SMALL, children: r.site_url })
              ] }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.ai_impressions) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: r.all_impressions === null ? "\u2014" : fmt(r.all_impressions) }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: pct(r.share, 0) }),
              /* @__PURE__ */ jsx(
                "td",
                {
                  className: `px-3 py-2 text-right tabular-nums ${r.clicks_change === null ? "text-muted-foreground" : r.clicks_change <= -0.1 ? "text-red-400" : r.clicks_change >= 0.1 ? "text-green-400" : "text-foreground"}`,
                  title: r.clicks === null ? void 0 : `${fmt(r.clicks)} clicks${r.clicks_year_ago === null ? "" : `, ${fmt(r.clicks_year_ago)} a year earlier`}`,
                  children: signed(r.clicks_change, 1)
                }
              ),
              /* @__PURE__ */ jsx("td", { className: `px-3 py-2 ${READING_CLASS[r.reading_kind]}`, children: r.reading })
            ] }, `${r.site_url}|${r.page}`)) })
          ] }) })
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "What this page cannot show" }),
        /* @__PURE__ */ jsxs("div", { className: "grid gap-4", style: { gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))" }, children: [
          /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
            /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "Which searches were AI" }),
            /* @__PURE__ */ jsx("div", { className: SMALL, children: "Google counts AI Overviews and AI Mode inside the normal totals and does not mark the searches. The groups above are an informed guess." })
          ] }),
          /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
            /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "Searches Google hides" }),
            /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
              hidden?.share === null || hidden?.share === void 0 ? "Google does not name every search." : `${pct(hidden.share, 0)} of your impressions come from searches Google does not name.`,
              " ",
              "Long, one-off prompts are exactly the kind it hides, so every count here is a floor."
            ] })
          ] }),
          /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
            /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "Other assistants" }),
            /* @__PURE__ */ jsx("div", { className: SMALL, children: "ChatGPT, Perplexity and the Gemini app never appear in Search Console. Visits they send show up as referrals in your analytics, not here." })
          ] })
        ] })
      ] })
    ] })
  ] });
}
export {
  GscAi as default
};
