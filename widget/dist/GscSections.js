// GscSections.tsx
import { useCallback, useEffect, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var RANGES = [
  { days: 28, label: "28 days" },
  { days: 90, label: "3 months" }
];
var METRICS = [
  { value: "clicks", label: "Clicks" },
  { value: "impressions", label: "Impressions" }
];
var PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
var HEADING = "text-sm font-semibold text-foreground";
var SMALL = "text-xs text-muted-foreground";
var LABEL = "text-xs font-medium uppercase tracking-wider text-muted-foreground";
var TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
var NUM = "px-3 py-2 text-right text-foreground tabular-nums";
var INPUT = "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
var LINK = "text-xs text-muted-foreground hover:text-foreground transition-colors rounded px-1 focus:outline-none focus:ring-2 focus:ring-primary/50";
function buttonClass(active) {
  const base = "h-9 px-3 rounded-md border text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50";
  return active ? `${base} bg-primary/20 border-primary/40 text-foreground` : `${base} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}
function day(iso) {
  if (!iso) return "\u2014";
  const d = /* @__PURE__ */ new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}
var path = (page) => page.replace(/^https?:\/\/[^/]+/, "") || "/";
var place = (v) => v === null ? "\u2014" : v.toFixed(1);
var rate = (v) => v === null || v === void 0 ? "\u2014" : `${(v * 100).toFixed(2)}%`;
var STEADY = 0.05;
function toneOf(change, before) {
  if (change === null || !change) return "text-muted-foreground";
  if (before && Math.abs(change) < STEADY * before) return "text-muted-foreground";
  return change > 0 ? "text-green-400" : "text-red-400";
}
function pctText(pct, status) {
  if (status === "new") return "new";
  if (status === "gone") return "gone";
  if (pct === null) return "";
  const v = Math.abs(pct) * 100;
  return `${pct > 0 ? "+" : pct < 0 ? "\u2212" : ""}${v.toFixed(v >= 100 ? 0 : 1)}%`;
}
var SPARK_W = 140;
var SPARK_H = 30;
function Spark({ values, tone, label }) {
  if (values.length < 2) return /* @__PURE__ */ jsx("span", { className: SMALL, children: "\u2014" });
  const pad = 3;
  const peak = Math.max(1, ...values);
  const x = (i) => i / (values.length - 1) * (SPARK_W - 2 * pad) + pad;
  const y = (v) => SPARK_H - pad - v / peak * (SPARK_H - 2 * pad);
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values.length - 1;
  return /* @__PURE__ */ jsxs(
    "svg",
    {
      className: tone,
      viewBox: `0 0 ${SPARK_W} ${SPARK_H}`,
      width: SPARK_W,
      height: SPARK_H,
      role: "img",
      "aria-label": label,
      style: { display: "block" },
      children: [
        /* @__PURE__ */ jsx("title", { children: label }),
        /* @__PURE__ */ jsx("path", { d: `${line} L${x(last).toFixed(1)},${SPARK_H} L${x(0).toFixed(1)},${SPARK_H} Z`, fill: "currentColor", fillOpacity: 0.15 }),
        /* @__PURE__ */ jsx("path", { d: line, fill: "none", stroke: "currentColor", strokeWidth: 1.5, strokeLinejoin: "round", strokeLinecap: "round" }),
        /* @__PURE__ */ jsx("circle", { cx: x(last), cy: y(values[last]), r: 2.2, fill: "currentColor" })
      ]
    }
  );
}
function Change({ change, pct, before, status }) {
  const fmt = window.NousViz.widgets.formatNumber;
  if (change === null) return /* @__PURE__ */ jsx("span", { className: SMALL, children: "\u2014" });
  const tone = toneOf(change, before);
  return /* @__PURE__ */ jsxs("div", { className: `tabular-nums ${tone}`, children: [
    /* @__PURE__ */ jsxs("div", { children: [
      change > 0 ? "+" : change < 0 ? "\u2212" : "",
      fmt(Math.abs(change))
    ] }),
    /* @__PURE__ */ jsx("div", { className: "text-xs", children: pctText(pct, status) })
  ] });
}
function Counts({ s }) {
  const fmt = window.NousViz.widgets.formatNumber;
  if (s.rose === void 0) return null;
  const parts = [
    [s.rose ?? 0, "rose", "text-green-400"],
    [s.fell ?? 0, "fell", "text-red-400"],
    [s.new ?? 0, "new", "text-green-400"],
    [s.gone ?? 0, "gone", "text-red-400"]
  ];
  return /* @__PURE__ */ jsx("span", { className: "text-xs text-muted-foreground", children: parts.filter(([n]) => n > 0).map(([n, word, tone], i) => /* @__PURE__ */ jsxs("span", { children: [
    i > 0 && " \xB7 ",
    /* @__PURE__ */ jsx("span", { className: `tabular-nums ${tone}`, children: fmt(n) }),
    " ",
    word
  ] }, word)) });
}
function PageLink({ page }) {
  return /* @__PURE__ */ jsx("div", { title: page, style: { maxWidth: "28rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, children: /^https?:\/\//i.test(page) ? /* @__PURE__ */ jsxs("a", { className: "text-primary hover:underline", href: page, target: "_blank", rel: "noopener noreferrer", children: [
    path(page),
    /* @__PURE__ */ jsx("span", { "aria-hidden": "true", children: " \u2197" })
  ] }) : page || "/" });
}
function PageTable({ rows, metric, names }) {
  const fmt = window.NousViz.widgets.formatNumber;
  const word = metric === "clicks" ? "Clicks" : "Impressions";
  return /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 880 }, children: [
    /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
      /* @__PURE__ */ jsx("th", { className: TH, children: "Page" }),
      names && /* @__PURE__ */ jsx("th", { className: TH, children: "Section" }),
      /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Before" }),
      /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: word }),
      /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Change" }),
      /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Click-through" }),
      /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
      /* @__PURE__ */ jsx("th", { className: TH, children: "Likely reason" })
    ] }) }),
    /* @__PURE__ */ jsx("tbody", { children: rows.map((r) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
      /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-foreground", children: /* @__PURE__ */ jsx(PageLink, { page: r.page }) }),
      names && /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground", children: r.section_id !== null ? names[r.section_id] ?? "\u2014" : "\u2014" }),
      /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right text-muted-foreground tabular-nums", children: fmt(r.before) }),
      /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(r.now) }),
      /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right", children: /* @__PURE__ */ jsx(Change, { change: r.change, pct: r.change_pct, status: r.status }) }),
      /* @__PURE__ */ jsxs("td", { className: NUM, children: [
        rate(r.ctr),
        r.previous_ctr !== null && r.previous_ctr !== void 0 && r.ctr !== null && r.ctr !== void 0 && r.previous_ctr !== r.ctr && /* @__PURE__ */ jsxs("span", { className: "text-xs text-muted-foreground", children: [
          " from ",
          rate(r.previous_ctr)
        ] })
      ] }),
      /* @__PURE__ */ jsxs("td", { className: NUM, children: [
        place(r.position),
        r.previous_position !== null && r.position !== null && r.previous_position !== r.position && /* @__PURE__ */ jsxs("span", { className: "text-xs text-muted-foreground", children: [
          " from ",
          place(r.previous_position)
        ] })
      ] }),
      /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground", children: r.reason })
    ] }, r.page)) })
  ] }) });
}
function GscSections(props) {
  const config = props.config;
  const [sites, setSites] = useState(null);
  const [site, setSite] = useState("");
  const [days, setDays] = useState(28);
  const [metric, setMetric] = useState("clicks");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null);
  const [inside, setInside] = useState(null);
  const [insideError, setInsideError] = useState(null);
  const [managing, setManaging] = useState(false);
  const [draft, setDraft] = useState(null);
  const [preview, setPreview] = useState(null);
  const [previewError, setPreviewError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [removing, setRemoving] = useState(null);
  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;
  const send = useCallback(
    async (url, method, body) => {
      const r = await sdk.apiFetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: body === void 0 ? void 0 : JSON.stringify(body)
      });
      const payload = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : `HTTP ${r.status}`);
      return payload;
    },
    [sdk]
  );
  const load = useCallback(
    (which, span, by) => {
      const query = new URLSearchParams({ site_url: which, days: String(span), metric: by }).toString();
      return sdk.apiFetch(`${config.endpoint}?${query}`).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
        setData(payload);
        setError(null);
      }).catch((e) => setError(e.message)).finally(() => setLoading(false));
    },
    [config.endpoint, sdk]
  );
  useEffect(() => {
    let cancelled = false;
    sdk.apiFetch(config.sites_endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (cancelled) return;
      const list = payload.sites ?? [];
      setSites(list);
      const first = [...list].sort((a, b) => (b.clicks_28d ?? 0) - (a.clicks_28d ?? 0))[0];
      if (first) setSite((current) => current || first.site_url);
    }).catch(() => setSites([]));
    return () => {
      cancelled = true;
    };
  }, [config.sites_endpoint, sdk]);
  useEffect(() => {
    if (!site) return;
    setLoading(true);
    void load(site, days, metric);
  }, [site, days, metric, load]);
  useEffect(() => {
    setInside(null);
    setInsideError(null);
    if (open === null || !site) return;
    let cancelled = false;
    const query = new URLSearchParams({
      site_url: site,
      section_id: String(open),
      days: String(days),
      metric
    }).toString();
    sdk.apiFetch(`${config.endpoint}/pages?${query}`).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (!cancelled) setInside(payload);
    }).catch((e) => {
      if (!cancelled) setInsideError(e.message);
    });
    return () => {
      cancelled = true;
    };
  }, [config.endpoint, open, site, days, metric, data, sdk]);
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
      send(`${config.endpoint}/preview`, "POST", { site_url: site, pattern, id: draftId ?? void 0 }).then((payload) => {
        if (!cancelled) setPreview(payload);
      }).catch((e) => {
        if (!cancelled) setPreviewError(e.message);
      });
    }, 400);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [config.endpoint, drafting, draftPattern, draftId, site, send]);
  const act = (work, done) => {
    setBusy(true);
    setMessage(null);
    work().then((payload) => {
      setMessage({ ok: true, text: typeof payload.toast === "string" ? payload.toast : "Saved." });
      done?.();
      return load(site, days, metric);
    }).catch((e) => setMessage({ ok: false, text: e.message })).finally(() => setBusy(false));
  };
  const sections = data?.sections ?? [];
  const own = sections.filter((s) => !s.built_in);
  const names = {};
  for (const s of sections) names[s.id] = s.label;
  const word = metric === "clicks" ? "clicks" : "impressions";
  const total = data?.total;
  const enough = data?.enough ?? false;
  const startDraft = (from) => {
    setMessage(null);
    setManaging(true);
    setDraft({ id: null, label: "", pattern: "", enabled: true, ...from });
  };
  const saveDraft = () => {
    if (!draft) return;
    act(
      () => send(config.endpoint, "POST", {
        site_url: site,
        id: draft.id ?? void 0,
        label: draft.label,
        pattern: draft.pattern,
        enabled: draft.enabled
      }),
      () => setDraft(null)
    );
  };
  const move = (s, by) => {
    const ids = own.map((r) => r.id);
    const from = ids.indexOf(s.id);
    const to = from + by;
    if (from < 0 || to < 0 || to >= ids.length) return;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    act(() => send(`${config.endpoint}/reorder`, "POST", { site_url: site, ids }));
  };
  const pickSite = (value) => {
    setSite(value);
    setData(null);
    setOpen(null);
    setDraft(null);
    setMessage(null);
    setRemoving(null);
  };
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-4 min-w-0", children: [
    /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end", children: [
      /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "1 1 260px", minWidth: 220 }, children: [
        /* @__PURE__ */ jsx("label", { htmlFor: "gsc-sections-site", className: LABEL, children: "Website" }),
        /* @__PURE__ */ jsxs("select", { id: "gsc-sections-site", className: INPUT, value: site, onChange: (e) => pickSite(e.target.value), children: [
          (sites ?? []).length === 0 && /* @__PURE__ */ jsx("option", { value: "", children: "no websites enabled" }),
          (sites ?? []).map((s) => /* @__PURE__ */ jsx("option", { value: s.site_url, children: s.site_url }, s.site_url))
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-2 items-center", children: [
        METRICS.map((m) => /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            className: buttonClass(m.value === metric),
            "aria-pressed": m.value === metric,
            onClick: () => setMetric(m.value),
            children: m.label
          },
          m.value
        )),
        /* @__PURE__ */ jsx("span", { className: `${SMALL} px-1`, children: "over" }),
        RANGES.map((r) => /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            className: buttonClass(r.days === days),
            "aria-pressed": r.days === days,
            onClick: () => setDays(r.days),
            children: r.label
          },
          r.days
        )),
        /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            className: buttonClass(managing),
            "aria-expanded": managing,
            disabled: !site,
            onClick: () => {
              setManaging(!managing);
              if (managing) setDraft(null);
            },
            children: managing ? "Done" : "Manage sections"
          }
        )
      ] })
    ] }),
    sites !== null && sites.length === 0 && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "No website is switched on yet." }),
      /* @__PURE__ */ jsx("div", { className: SMALL, children: "Switch one on in the Properties tab and run a sync. Its sections are set up here." })
    ] }),
    error && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400", children: [
      "The sections could not be loaded (",
      error,
      ")."
    ] }),
    loading && !data && !error && /* @__PURE__ */ jsx("div", { className: `${PANEL} text-sm text-muted-foreground`, children: "Loading\u2026" }),
    message && /* @__PURE__ */ jsx("div", { className: `bg-card border rounded-lg px-4 py-3 text-sm ${message.ok ? "border-border text-foreground" : "border-red-500/30 text-red-400"}`, children: message.text }),
    data && data.empty && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "No page data is stored for this website yet." }),
      /* @__PURE__ */ jsx("div", { className: SMALL, children: "It fills in with the first sync. Check its last sync in the Properties tab." })
    ] }),
    data && !data.empty && total && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsxs("div", { className: HEADING, children: [
        metric === "clicks" ? "Clicks" : "Impressions",
        " on this website's pages, ",
        day(data.from),
        " to ",
        day(data.to)
      ] }),
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-end gap-6", children: [
        /* @__PURE__ */ jsxs("div", { children: [
          /* @__PURE__ */ jsx("div", { className: "text-2xl font-semibold text-foreground tabular-nums", children: fmt(total.now[metric]) }),
          total.before && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            fmt(total.before[metric]),
            " in the ",
            data.days,
            " days before"
          ] })
        ] }),
        total.change !== null && /* @__PURE__ */ jsx("div", { className: "text-lg", children: /* @__PURE__ */ jsx(Change, { change: total.change, pct: total.change_pct, before: total.before?.[metric] }) }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "1 1 320px" }, children: [
          total.reading && /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: total.reading.text.replace(/the section/g, "the website") }),
          /* @__PURE__ */ jsxs("div", { children: [
            /* @__PURE__ */ jsxs("span", { className: SMALL, children: [
              fmt(total.pages),
              " pages shown in search. "
            ] }),
            /* @__PURE__ */ jsx(Counts, { s: total })
          ] })
        ] })
      ] }),
      !enough && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
        "Change appears once the ",
        data.days,
        " days before are stored (",
        data.previous_days_stored ?? 0,
        " so far)."
      ] })
    ] }),
    managing && data && !data.empty && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center justify-between gap-3", children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Sections of this website" }),
        !draft && /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            className: "h-9 px-3 rounded-md text-sm bg-primary text-primary-foreground",
            disabled: busy,
            onClick: () => startDraft(),
            children: "Add a section"
          }
        )
      ] }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
        "A page goes to the first section in this list whose pattern is found in its address, ignoring case. Plain text such as ",
        /* @__PURE__ */ jsx("span", { className: "font-mono", children: "/blog/" }),
        " works; so does a regular expression. Any change re-sorts every stored day, not only new ones."
      ] }),
      own.length > 0 && /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsx("table", { className: "w-full text-sm", style: { minWidth: 560 }, children: /* @__PURE__ */ jsx("tbody", { children: own.map((s, index) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
        /* @__PURE__ */ jsxs("td", { className: "px-3 py-2", children: [
          /* @__PURE__ */ jsx("span", { className: s.enabled ? "text-foreground" : "text-muted-foreground", children: s.label }),
          !s.enabled && /* @__PURE__ */ jsx("span", { className: SMALL, children: " (off)" })
        ] }),
        /* @__PURE__ */ jsx("td", { className: "px-3 py-2 font-mono text-xs text-muted-foreground", children: s.pattern }),
        /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right", style: { whiteSpace: "nowrap" }, children: removing === s.id ? /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: `${LINK} text-red-400`,
              disabled: busy,
              onClick: () => act(() => send(`${config.endpoint}/${s.id}`, "DELETE"), () => {
                setRemoving(null);
                if (open === s.id) setOpen(null);
              }),
              children: "Delete it"
            }
          ),
          /* @__PURE__ */ jsx("button", { type: "button", className: LINK, disabled: busy, onClick: () => setRemoving(null), children: "Keep" })
        ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: LINK,
              "aria-label": `Move ${s.label} up`,
              title: "Earlier: matched first",
              disabled: busy || index === 0,
              onClick: () => move(s, -1),
              children: "\u25B2"
            }
          ),
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: LINK,
              "aria-label": `Move ${s.label} down`,
              title: "Later: matched after the ones above",
              disabled: busy || index === own.length - 1,
              onClick: () => move(s, 1),
              children: "\u25BC"
            }
          ),
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: LINK,
              disabled: busy,
              onClick: () => startDraft({ id: s.id, label: s.label, pattern: s.pattern, enabled: s.enabled }),
              children: "Edit"
            }
          ),
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: LINK,
              disabled: busy,
              onClick: () => act(() => send(config.endpoint, "POST", {
                site_url: site,
                id: s.id,
                label: s.label,
                pattern: s.pattern,
                enabled: !s.enabled
              })),
              children: s.enabled ? "Turn off" : "Turn on"
            }
          ),
          /* @__PURE__ */ jsx("button", { type: "button", className: LINK, disabled: busy, onClick: () => setRemoving(s.id), children: "Delete" })
        ] }) })
      ] }, s.id)) }) }) }),
      draft && /* @__PURE__ */ jsxs("div", { className: "border border-border rounded-md p-3 flex flex-col gap-3", children: [
        /* @__PURE__ */ jsx("div", { className: LABEL, children: draft.id === null ? "New section" : "Edit section" }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-3", children: [
          /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "1 1 200px" }, children: [
            /* @__PURE__ */ jsx("label", { htmlFor: "gsc-section-name", className: LABEL, children: "Name" }),
            /* @__PURE__ */ jsx(
              "input",
              {
                id: "gsc-section-name",
                className: INPUT,
                type: "text",
                placeholder: "Blog",
                value: draft.label,
                onChange: (e) => setDraft({ ...draft, label: e.target.value })
              }
            )
          ] }),
          /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "2 1 280px" }, children: [
            /* @__PURE__ */ jsx("label", { htmlFor: "gsc-section-pattern", className: LABEL, children: "Found in the address" }),
            /* @__PURE__ */ jsx(
              "input",
              {
                id: "gsc-section-pattern",
                className: `${INPUT} font-mono`,
                type: "text",
                placeholder: "/blog/",
                value: draft.pattern,
                onChange: (e) => setDraft({ ...draft, pattern: e.target.value })
              }
            )
          ] })
        ] }),
        previewError && /* @__PURE__ */ jsx("div", { className: "text-sm text-red-400", children: previewError }),
        preview && /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2 text-sm", children: [
          /* @__PURE__ */ jsxs("div", { className: "text-foreground", children: [
            "Found in ",
            /* @__PURE__ */ jsx("span", { className: "font-semibold tabular-nums", children: fmt(preview.matched_pages) }),
            " of",
            " ",
            /* @__PURE__ */ jsx("span", { className: "tabular-nums", children: fmt(preview.total_pages) }),
            " pages shown in the last ",
            preview.days,
            " days (",
            fmt(preview.clicks),
            " clicks)."
          ] }),
          preview.currently_in.length > 0 && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            "Today those pages are in: ",
            preview.currently_in.map((c) => `${c.label} (${fmt(c.pages)})`).join(", "),
            ". A section higher in the list keeps the pages it already matches."
          ] }),
          /* @__PURE__ */ jsx("div", { className: "flex flex-col gap-1 overflow-x-auto", children: preview.sample.map((p) => /* @__PURE__ */ jsxs("div", { className: "flex gap-3 text-xs", children: [
            /* @__PURE__ */ jsx("span", { className: "tabular-nums text-muted-foreground", style: { minWidth: 56, textAlign: "right" }, children: fmt(p.clicks) }),
            /* @__PURE__ */ jsx("span", { className: "font-mono text-foreground", style: { whiteSpace: "nowrap" }, children: path(p.page) })
          ] }, p.page)) })
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "flex gap-2", children: [
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: "h-9 px-3 rounded-md text-sm bg-primary text-primary-foreground",
              disabled: busy || !draft.label.trim() || !draft.pattern.trim(),
              onClick: saveDraft,
              children: busy ? "Saving\u2026" : "Save section"
            }
          ),
          /* @__PURE__ */ jsx("button", { type: "button", className: buttonClass(false), disabled: busy, onClick: () => setDraft(null), children: "Cancel" })
        ] })
      ] }),
      !draft && data.suggested.length > 0 && /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", children: [
        /* @__PURE__ */ jsx("div", { className: LABEL, children: "Folders no section covers yet" }),
        /* @__PURE__ */ jsx("div", { className: "flex flex-wrap gap-2", children: data.suggested.map((s) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            className: buttonClass(false),
            disabled: busy,
            title: `${s.pattern}: ${fmt(s.pages)} pages, ${fmt(s.clicks)} clicks`,
            onClick: () => startDraft({ label: s.label, pattern: s.pattern }),
            children: [
              s.label,
              " ",
              /* @__PURE__ */ jsxs("span", { className: "text-xs", children: [
                "(",
                fmt(s.pages),
                " pages)"
              ] })
            ]
          },
          s.pattern
        )) }),
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Choosing one fills in the form; nothing is saved until you save it." })
      ] })
    ] }),
    data && !data.empty && data.defined === 0 && !managing && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "This website has no sections yet." }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
        "Group its pages by address (blog posts, reviews, listings) and this page shows which group gained or lost, and whether it was one page or all of them.",
        data.suggested.length > 0 && " These folders hold the most clicks:"
      ] }),
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-2", children: [
        data.suggested.slice(0, 6).map((s) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            className: buttonClass(false),
            onClick: () => startDraft({ label: s.label, pattern: s.pattern }),
            children: [
              s.label,
              " ",
              /* @__PURE__ */ jsxs("span", { className: "text-xs", children: [
                "(",
                fmt(s.pages),
                " pages)"
              ] })
            ]
          },
          s.pattern
        )),
        /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            className: "h-9 px-3 rounded-md text-sm bg-primary text-primary-foreground",
            onClick: () => startDraft(),
            children: "Add your first section"
          }
        )
      ] })
    ] }),
    data && !data.empty && data.defined > 0 && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: HEADING, children: "Section by section" }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
        metric === "clicks" ? "Clicks" : "Impressions",
        " in the last ",
        data.days,
        " days",
        enough ? ` against the ${data.days} days before` : "",
        ". Each line is ",
        word,
        " per day, drawn to its own peak. Select a section to see its pages."
      ] }),
      data.converting && /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: data.converting.text }),
      /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 1120 }, children: [
        /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
          /* @__PURE__ */ jsx("th", { className: TH, children: "Section" }),
          /* @__PURE__ */ jsxs("th", { className: TH, children: [
            metric === "clicks" ? "Clicks" : "Impressions",
            " per day"
          ] }),
          /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: metric === "clicks" ? "Clicks" : "Impressions" }),
          /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Change" }),
          /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Click-through" }),
          /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
          /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Pages" }),
          /* @__PURE__ */ jsx("th", { className: TH, children: "What happened" })
        ] }) }),
        /* @__PURE__ */ jsx("tbody", { children: sections.filter((s) => s.enabled).map((s) => {
          const isOpen = open === s.id;
          const tone = toneOf(s.change, s.before?.[metric]);
          const pagesMoved = s.pages_before !== void 0 ? s.pages - s.pages_before : null;
          return /* @__PURE__ */ jsxs("tr", { className: `border-b border-border ${isOpen ? "bg-secondary/30" : ""}`, children: [
            /* @__PURE__ */ jsxs("td", { className: "px-3 py-2", children: [
              /* @__PURE__ */ jsxs(
                "button",
                {
                  type: "button",
                  className: "text-left text-foreground hover:underline focus:outline-none focus:ring-2 focus:ring-primary/50 rounded",
                  "aria-expanded": isOpen,
                  onClick: () => setOpen(isOpen ? null : s.id),
                  children: [
                    /* @__PURE__ */ jsx("span", { "aria-hidden": "true", children: isOpen ? "\u25BE " : "\u25B8 " }),
                    s.label
                  ]
                }
              ),
              /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground font-mono", children: s.built_in ? "pages no section matches" : s.pattern })
            ] }),
            /* @__PURE__ */ jsx("td", { className: "px-3 py-2", children: /* @__PURE__ */ jsx(
              Spark,
              {
                values: s.series,
                tone: tone === "text-muted-foreground" ? "text-foreground" : tone,
                label: `${s.label}: ${word} per day from ${day(data.from)}`
              }
            ) }),
            /* @__PURE__ */ jsxs("td", { className: NUM, children: [
              fmt(s.now[metric]),
              s.before && /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
                "from ",
                fmt(s.before[metric])
              ] })
            ] }),
            /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right", children: /* @__PURE__ */ jsx(Change, { change: s.change, pct: s.change_pct, before: s.before?.[metric] }) }),
            /* @__PURE__ */ jsxs("td", { className: NUM, children: [
              rate(s.now.ctr),
              s.before && s.before.ctr !== null && /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
                "from ",
                rate(s.before.ctr)
              ] })
            ] }),
            /* @__PURE__ */ jsxs("td", { className: NUM, children: [
              place(s.now.position),
              s.before && s.before.position !== null && /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
                "from ",
                place(s.before.position)
              ] })
            ] }),
            /* @__PURE__ */ jsxs("td", { className: NUM, children: [
              fmt(s.pages),
              pagesMoved !== null && pagesMoved !== 0 && /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
                pagesMoved > 0 ? "+" : "\u2212",
                fmt(Math.abs(pagesMoved)),
                " on before"
              ] })
            ] }),
            /* @__PURE__ */ jsxs("td", { className: "px-3 py-2", children: [
              /* @__PURE__ */ jsx("div", { className: "text-foreground", children: s.reading ? s.reading.text : "\u2014" }),
              /* @__PURE__ */ jsx(Counts, { s }),
              s.click_rate && /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground", style: { marginTop: 4 }, children: s.click_rate.text })
            ] })
          ] }, s.id);
        }) })
      ] }) }),
      open !== null && /* @__PURE__ */ jsxs("div", { className: "border border-border rounded-md p-3 flex flex-col gap-3", children: [
        /* @__PURE__ */ jsxs("div", { className: HEADING, children: [
          "Inside ",
          names[open] ?? "this section"
        ] }),
        insideError && /* @__PURE__ */ jsxs("div", { className: "text-sm text-red-400", children: [
          "Its pages could not be loaded (",
          insideError,
          ")."
        ] }),
        !inside && !insideError && /* @__PURE__ */ jsx("div", { className: SMALL, children: "Loading\u2026" }),
        inside && !enough && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "Gains and losses appear once the ",
          data.days,
          " days before are stored."
        ] }),
        inside && enough && inside.gains.length === 0 && inside.losses.length === 0 && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "No page in this section gained or lost ",
          word,
          " between the two periods."
        ] }),
        inside && enough && inside.gains.length > 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("div", { className: LABEL, children: "Gained most" }),
          /* @__PURE__ */ jsx(PageTable, { rows: inside.gains, metric })
        ] }),
        inside && enough && inside.losses.length > 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("div", { className: LABEL, children: "Lost most" }),
          /* @__PURE__ */ jsx(PageTable, { rows: inside.losses, metric })
        ] }),
        inside && enough && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "Up to 25 each way, of ",
          fmt(inside.pages),
          " pages. The Explorer lists every page of a section."
        ] })
      ] })
    ] }),
    data && !data.empty && enough && data.movers && (data.movers.gains.length > 0 || data.movers.losses.length > 0) && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: HEADING, children: "Single pages that moved most, across the website" }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
        metric === "clicks" ? "Clicks" : "Impressions",
        " in the last ",
        data.days,
        " days against the ",
        data.days,
        " days before. Each page opens in a new tab."
      ] }),
      data.movers.gains.length > 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
        /* @__PURE__ */ jsx("div", { className: LABEL, children: "Gained most" }),
        /* @__PURE__ */ jsx(PageTable, { rows: data.movers.gains, metric, names: data.defined > 0 ? names : void 0 })
      ] }),
      data.movers.losses.length > 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
        /* @__PURE__ */ jsx("div", { className: LABEL, children: "Lost most" }),
        /* @__PURE__ */ jsx(PageTable, { rows: data.movers.losses, metric, names: data.defined > 0 ? names : void 0 })
      ] })
    ] }),
    data && !data.empty && data.defined > 0 && (data.unmatched ?? []).length > 0 && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: HEADING, children: 'Top pages in "Other"' }),
      /* @__PURE__ */ jsx("div", { className: SMALL, children: "No section matches these. If some belong together, add a section for them." }),
      /* @__PURE__ */ jsx("div", { className: "flex flex-col gap-1 overflow-x-auto", children: (data.unmatched ?? []).map((u) => /* @__PURE__ */ jsxs("div", { className: "flex gap-3 text-xs", children: [
        /* @__PURE__ */ jsx("span", { className: "tabular-nums text-muted-foreground", style: { minWidth: 56, textAlign: "right" }, children: fmt(u.clicks) }),
        /* @__PURE__ */ jsx("span", { className: "font-mono text-foreground", style: { whiteSpace: "nowrap" }, children: path(u.page) })
      ] }, u.page)) })
    ] }),
    data && !data.empty && /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
      "Data through ",
      day(data.last_date),
      ". Figures are for pages Google reports, added up per page; they can differ a little from the website's own total on the Overview."
    ] })
  ] });
}
export {
  GscSections as default
};
