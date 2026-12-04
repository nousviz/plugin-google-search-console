// GscChanges.tsx
import { useCallback, useEffect, useMemo, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var ALL = "";
var PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
var HEADING = "text-sm font-semibold text-foreground";
var SMALL = "text-xs text-muted-foreground";
var LABEL = "text-xs font-medium uppercase tracking-wider text-muted-foreground";
var TH = "text-left px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground";
var NUM = "px-3 py-2 text-right text-foreground tabular-nums";
var INPUT = "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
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
var path = (page) => page.replace(/^https?:\/\/[^/]+/, "") || "/";
var rate = (v) => v === null ? "\u2014" : `${(v * 100).toFixed(1)}%`;
var place = (v) => v === null ? "\u2014" : v.toFixed(1);
var perDay = (v) => v === null ? "\u2014" : v >= 100 ? v.toFixed(0) : v.toFixed(1);
function tone(result) {
  if (result === "better") return "text-green-400";
  if (result === "worse") return "text-red-400";
  return "text-muted-foreground";
}
function niceCeiling(value) {
  if (!(value > 0)) return 1;
  const power = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / power;
  const step = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((s) => lead <= s) ?? 10;
  return step * power;
}
var CHART_W = 1e3;
var CHART_H = 180;
function Days({ change, window: span }) {
  const [hover, setHover] = useState(null);
  const series = change.series ?? [];
  const total = span * 2;
  const high = useMemo(() => niceCeiling(Math.max(1, ...series.map((s) => s.clicks))), [series]);
  if (series.length < 2) {
    return /* @__PURE__ */ jsx("div", { className: "text-sm text-muted-foreground", children: "The days for this change are not loaded. Pick a more recent one." });
  }
  const x = (i) => i / (total - 1) * CHART_W;
  const y = (v) => CHART_H - v / high * CHART_H;
  const line = (after) => {
    let d = "";
    series.forEach((s, i) => {
      if (s.after !== after) return;
      d += `${d ? "L" : "M"}${x(i).toFixed(1)},${y(s.clicks).toFixed(1)} `;
    });
    return d.trim();
  };
  const split = (span - 0.5) / (total - 1) * 100;
  const hovered = hover !== null && hover < series.length ? series[hover] : null;
  const first = Date.parse(series[0].date);
  const lastDay = new Date(first + (total - 1) * 864e5).toISOString().slice(0, 10);
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", style: { flex: "3 1 520px", minWidth: 0 }, children: [
    /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center justify-between gap-3", children: [
      /* @__PURE__ */ jsxs("div", { className: "text-xs font-semibold text-foreground", style: { overflowWrap: "anywhere" }, children: [
        "Clicks a day: ",
        path(change.page)
      ] }),
      /* @__PURE__ */ jsxs("div", { className: "flex gap-4 text-xs text-muted-foreground", children: [
        /* @__PURE__ */ jsxs("span", { className: "flex items-center gap-2", children: [
          /* @__PURE__ */ jsx("span", { style: { display: "inline-block", width: 16, height: 2, background: "currentColor", opacity: 0.6 } }),
          "Before"
        ] }),
        /* @__PURE__ */ jsxs("span", { className: "flex items-center gap-2", children: [
          /* @__PURE__ */ jsx("span", { className: "text-primary", style: { display: "inline-block", width: 16, height: 2, background: "currentColor" } }),
          "After"
        ] })
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: "flex gap-3", style: { paddingTop: 14 }, children: [
      /* @__PURE__ */ jsx("div", { className: `${SMALL} tabular-nums`, style: { position: "relative", width: 34, height: CHART_H, flex: "none" }, children: [high, high / 2, 0].map((t, i) => /* @__PURE__ */ jsx("span", { style: { position: "absolute", right: 0, top: i * CHART_H / 2 - 7 }, children: Number.isInteger(t) ? t : t.toFixed(1) }, i)) }),
      /* @__PURE__ */ jsxs("div", { style: { flex: 1, minWidth: 0 }, children: [
        /* @__PURE__ */ jsxs(
          "div",
          {
            style: { position: "relative", height: CHART_H },
            onMouseLeave: () => setHover(null),
            onMouseMove: (e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = (e.clientX - rect.left) / rect.width;
              setHover(Math.max(0, Math.min(total - 1, Math.round(ratio * (total - 1)))));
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
                        d: line(false),
                        fill: "none",
                        className: "text-muted-foreground",
                        stroke: "currentColor",
                        strokeOpacity: 0.6,
                        strokeWidth: 2,
                        vectorEffect: "non-scaling-stroke",
                        strokeLinejoin: "round",
                        strokeLinecap: "round"
                      }
                    ),
                    /* @__PURE__ */ jsx(
                      "path",
                      {
                        d: line(true),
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
              /* @__PURE__ */ jsx(
                "div",
                {
                  className: "text-amber-400",
                  style: { position: "absolute", top: 0, bottom: 0, left: `${split}%`, width: 1, background: "currentColor" }
                }
              ),
              /* @__PURE__ */ jsx(
                "span",
                {
                  className: "bg-card border border-border text-foreground",
                  style: {
                    position: "absolute",
                    top: -14,
                    left: `${split}%`,
                    transform: "translateX(-50%)",
                    padding: "0 8px",
                    borderRadius: 10,
                    fontSize: 11,
                    lineHeight: "18px",
                    whiteSpace: "nowrap"
                  },
                  children: day(change.changed_on, false)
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
                      left: `${hover / (total - 1) * 100}%`,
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
                      top: 12,
                      pointerEvents: "none",
                      whiteSpace: "nowrap",
                      zIndex: 1,
                      left: `${hover / (total - 1) * 100}%`,
                      transform: hover > total * 0.6 ? "translateX(calc(-100% - 10px))" : "translateX(10px)"
                    },
                    children: [
                      /* @__PURE__ */ jsx("div", { className: "text-muted-foreground", children: day(hovered.date) }),
                      /* @__PURE__ */ jsxs("div", { className: "text-foreground tabular-nums", children: [
                        /* @__PURE__ */ jsx("span", { className: "font-semibold", children: hovered.clicks }),
                        " clicks, ",
                        hovered.after ? "after" : "before"
                      ] })
                    ]
                  }
                )
              ] })
            ]
          }
        ),
        /* @__PURE__ */ jsxs("div", { className: `flex justify-between ${SMALL} tabular-nums`, style: { marginTop: 8 }, children: [
          /* @__PURE__ */ jsx("span", { children: day(series[0].date) }),
          /* @__PURE__ */ jsx("span", { children: day(lastDay) })
        ] })
      ] })
    ] })
  ] });
}
function GscChanges(props) {
  const config = props.config;
  const today = (/* @__PURE__ */ new Date()).toISOString().slice(0, 10);
  const [sites, setSites] = useState([]);
  const [site, setSite] = useState(ALL);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState(null);
  const [form, setForm] = useState({ site_url: "", page: "", changed_on: today, kind: "title", note: "" });
  const [saving, setSaving] = useState(false);
  const [formMessage, setFormMessage] = useState(null);
  const [removing, setRemoving] = useState(null);
  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;
  const load = useCallback(
    (which) => {
      const query = which ? `?site_url=${encodeURIComponent(which)}` : "";
      return sdk.apiFetch(`${config.endpoint}${query}`).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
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
      setForm((f) => f.site_url || !list.length ? f : { ...f, site_url: list[0].site_url });
    }).catch(() => {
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
    sdk.apiFetch(config.endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(form)
    }).then(async (r) => {
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
      return body;
    }).then((saved) => {
      setFormMessage({ ok: true, text: `Logged for ${path(saved.page)}.` });
      setForm((f) => ({ ...f, page: "", note: "" }));
      setSelected(saved.id);
      return load(site);
    }).catch((e) => setFormMessage({ ok: false, text: e.message })).finally(() => setSaving(false));
  };
  const remove = (id) => {
    if (removing !== id) {
      setRemoving(id);
      return;
    }
    sdk.apiFetch(`${config.endpoint}/${id}`, { method: "DELETE" }).then(() => load(site)).finally(() => {
      setRemoving(null);
      setSelected((s) => s === id ? null : s);
    });
  };
  const changes = data?.changes ?? [];
  const all = !site;
  const current = changes.find((c) => c.id === selected) ?? changes[0] ?? null;
  const losing = data?.losing ?? null;
  const competing = data?.competing;
  const span = data?.window ?? 28;
  const pct = (now, then) => {
    if (!then) return "\u2014";
    const p = (now - then) / then * 100;
    return `${p >= 0 ? "+" : "\u2212"}${Math.abs(p).toFixed(0)}%`;
  };
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-4", children: [
    /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 flex flex-wrap gap-3 items-end", children: [
      /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { minWidth: 240, flex: "1 1 240px" }, children: [
        /* @__PURE__ */ jsx("label", { htmlFor: "gsc-changes-site", className: LABEL, children: "Website" }),
        /* @__PURE__ */ jsxs("select", { id: "gsc-changes-site", className: INPUT, value: site, onChange: (e) => setSite(e.target.value), children: [
          /* @__PURE__ */ jsx("option", { value: ALL, children: "All websites" }),
          sites.map((s) => /* @__PURE__ */ jsx("option", { value: s.site_url, children: s.site_url }, s.site_url))
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: SMALL, style: { flex: "2 1 320px" }, children: [
        "Google supplies the numbers. Only you know what you changed and when. Log it here and the plugin compares the ",
        span,
        " days before with the ",
        span,
        " days after."
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsx("div", { className: HEADING, children: "Log a change" }),
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-3 items-end", children: [
        (all || sites.length === 0) && /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "2 1 200px" }, children: [
          /* @__PURE__ */ jsx("label", { htmlFor: "gsc-change-site", className: LABEL, children: "On website" }),
          /* @__PURE__ */ jsxs(
            "select",
            {
              id: "gsc-change-site",
              className: INPUT,
              value: form.site_url,
              onChange: (e) => setForm({ ...form, site_url: e.target.value }),
              children: [
                sites.length === 0 && /* @__PURE__ */ jsx("option", { value: "", children: "no websites enabled" }),
                sites.map((s) => /* @__PURE__ */ jsx("option", { value: s.site_url, children: s.site_url }, s.site_url))
              ]
            }
          )
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "3 1 240px" }, children: [
          /* @__PURE__ */ jsx("label", { htmlFor: "gsc-change-page", className: LABEL, children: "Page" }),
          /* @__PURE__ */ jsx(
            "input",
            {
              id: "gsc-change-page",
              className: INPUT,
              type: "text",
              placeholder: "/guides/your-page or the full address",
              value: form.page,
              onChange: (e) => setForm({ ...form, page: e.target.value }),
              onKeyDown: (e) => {
                if (e.key === "Enter" && form.page.trim()) submit();
              }
            }
          )
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "1 1 150px" }, children: [
          /* @__PURE__ */ jsx("label", { htmlFor: "gsc-change-date", className: LABEL, children: "Date it went live" }),
          /* @__PURE__ */ jsx(
            "input",
            {
              id: "gsc-change-date",
              className: INPUT,
              type: "date",
              max: today,
              value: form.changed_on,
              onChange: (e) => setForm({ ...form, changed_on: e.target.value })
            }
          )
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "1 1 190px" }, children: [
          /* @__PURE__ */ jsx("label", { htmlFor: "gsc-change-kind", className: LABEL, children: "What changed" }),
          /* @__PURE__ */ jsx(
            "select",
            {
              id: "gsc-change-kind",
              className: INPUT,
              value: form.kind,
              onChange: (e) => setForm({ ...form, kind: e.target.value }),
              children: (data?.kinds ?? [{ value: "title", label: "Title and description" }]).map((k) => /* @__PURE__ */ jsx("option", { value: k.value, children: k.label }, k.value))
            }
          )
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "3 1 240px" }, children: [
          /* @__PURE__ */ jsx("label", { htmlFor: "gsc-change-note", className: LABEL, children: "Note" }),
          /* @__PURE__ */ jsx(
            "input",
            {
              id: "gsc-change-note",
              className: INPUT,
              type: "text",
              placeholder: "what you did, in a few words",
              value: form.note,
              onChange: (e) => setForm({ ...form, note: e.target.value }),
              onKeyDown: (e) => {
                if (e.key === "Enter" && form.page.trim()) submit();
              }
            }
          )
        ] }),
        /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            disabled: saving || !form.page.trim() || !form.site_url,
            className: "h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground hover:bg-primary/20 focus:outline-none focus:ring-2 focus:ring-primary/50",
            style: saving || !form.page.trim() || !form.site_url ? { opacity: 0.5 } : void 0,
            onClick: submit,
            children: saving ? "Logging\u2026" : "Log change"
          }
        )
      ] }),
      formMessage && /* @__PURE__ */ jsx("div", { className: `text-sm ${formMessage.ok ? "text-green-400" : "text-red-400"}`, role: "status", children: formMessage.text })
    ] }),
    loading && !data && /* @__PURE__ */ jsx("div", { className: "bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground", children: "Loading\u2026" }),
    error && /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400", children: [
      "Couldn't load the changes (",
      error,
      "). Check /system/logs?source=plugin_route."
    ] }),
    !error && data && /* @__PURE__ */ jsxs(Fragment, { children: [
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Before and after" }),
        changes.length === 0 ? /* @__PURE__ */ jsxs("div", { className: "text-sm text-muted-foreground", children: [
          "Nothing logged yet",
          all ? "" : " for this website",
          ". Log a change above and it appears here with its",
          " ",
          span,
          " days before and after."
        ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            "Daily averages for the ",
            span,
            " days each side of the change. A difference smaller than 10%, or than the page's own week-to-week swing, counts as no clear change. Pick a row to see the days."
          ] }),
          /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 860 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: "Date" }),
              /* @__PURE__ */ jsx("th", { className: TH, children: "Page" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks a day" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Click rate" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
              /* @__PURE__ */ jsx("th", { className: TH, children: "Result" }),
              /* @__PURE__ */ jsx("th", { className: TH })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: changes.map((c) => {
              const active = current !== null && c.id === current.id;
              return /* @__PURE__ */ jsxs("tr", { className: `border-b border-border ${active ? "bg-primary/20" : ""}`, children: [
                /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground tabular-nums", style: { whiteSpace: "nowrap" }, children: day(c.changed_on) }),
                /* @__PURE__ */ jsxs("td", { className: "px-3 py-2", children: [
                  /* @__PURE__ */ jsx(
                    "button",
                    {
                      type: "button",
                      "aria-pressed": active,
                      onClick: () => setSelected(c.id),
                      className: "text-left text-foreground hover:text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 rounded-md",
                      style: { maxWidth: "26rem", overflowWrap: "anywhere" },
                      children: path(c.page)
                    }
                  ),
                  /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
                    c.kind_label,
                    all ? ` \xB7 ${c.site_url}` : "",
                    c.note ? ` \xB7 ${c.note}` : ""
                  ] })
                ] }),
                /* @__PURE__ */ jsxs("td", { className: NUM, children: [
                  perDay(c.before.clicks_per_day),
                  " \u2192 ",
                  perDay(c.after.clicks_per_day)
                ] }),
                /* @__PURE__ */ jsxs("td", { className: NUM, children: [
                  rate(c.before.ctr),
                  " \u2192 ",
                  rate(c.after.ctr)
                ] }),
                /* @__PURE__ */ jsxs("td", { className: NUM, children: [
                  place(c.before.position),
                  " \u2192 ",
                  place(c.after.position)
                ] }),
                /* @__PURE__ */ jsxs("td", { className: "px-3 py-2", style: { whiteSpace: "nowrap" }, children: [
                  /* @__PURE__ */ jsx(
                    "span",
                    {
                      className: tone(c.result),
                      "aria-hidden": "true",
                      style: { display: "inline-block", width: 8, height: 8, borderRadius: 4, background: "currentColor", marginRight: 8 }
                    }
                  ),
                  /* @__PURE__ */ jsx("span", { className: "text-foreground", children: c.label })
                ] }),
                /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right", children: /* @__PURE__ */ jsx(
                  "button",
                  {
                    type: "button",
                    className: buttonClass(removing === c.id),
                    onClick: () => remove(c.id),
                    onBlur: () => setRemoving((r) => r === c.id ? null : r),
                    children: removing === c.id ? "Click again to remove" : "Remove"
                  }
                ) })
              ] }, c.id);
            }) })
          ] }) }),
          current && /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap border-t border-border", style: { gap: 24, paddingTop: 16 }, children: [
            /* @__PURE__ */ jsx(Days, { change: current, window: span }),
            /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-3", style: { flex: "1 1 280px", minWidth: 0 }, children: [
              /* @__PURE__ */ jsxs("div", { className: "text-xs font-semibold text-foreground", children: [
                current.kind_label,
                ", ",
                day(current.changed_on)
              ] }),
              current.note && /* @__PURE__ */ jsx("div", { className: SMALL, children: current.note }),
              /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", children: [
                /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
                  /* @__PURE__ */ jsx("th", { className: TH }),
                  /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Before" }),
                  /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "After" })
                ] }) }),
                /* @__PURE__ */ jsxs("tbody", { children: [
                  /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
                    /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground", children: "Clicks a day" }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: perDay(current.before.clicks_per_day) }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: perDay(current.after.clicks_per_day) })
                  ] }),
                  /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
                    /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground", children: "Click rate" }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: rate(current.before.ctr) }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: rate(current.after.ctr) })
                  ] }),
                  /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
                    /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground", children: "Position" }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: place(current.before.position) }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: place(current.after.position) })
                  ] }),
                  /* @__PURE__ */ jsxs("tr", { children: [
                    /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-muted-foreground", children: "Days" }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: current.before.days }),
                    /* @__PURE__ */ jsx("td", { className: NUM, children: current.after.days })
                  ] })
                ] })
              ] }),
              /* @__PURE__ */ jsxs("div", { className: "text-sm text-foreground", style: { lineHeight: 1.5 }, children: [
                /* @__PURE__ */ jsxs("span", { className: `${tone(current.result)} font-semibold`, children: [
                  current.label,
                  "."
                ] }),
                " ",
                current.reading
              ] })
            ] })
          ] })
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Pages losing clicks" }),
        !losing ? /* @__PURE__ */ jsx("div", { className: "text-sm text-muted-foreground", children: "No page data stored for this selection yet." }) : !losing.enough ? /* @__PURE__ */ jsxs("div", { className: "text-sm text-muted-foreground", children: [
          "This compares the last three months with the same three months a year ago, and only",
          " ",
          losing.then_days_stored,
          " of those ",
          losing.days,
          " earlier days are stored so far. It fills in as older history arrives (see the Overview)."
        ] }) : /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
            day(losing.from),
            " to ",
            day(losing.to),
            " against ",
            day(losing.then_from),
            " to ",
            day(losing.then_to),
            ", which takes the season out. Pages down a fifth or more, biggest loss first.",
            losing.caution.includes("impressions") && " Google counted impressions differently a year ago (see the notes on the Overview), so trust the clicks column first."
          ] }),
          losing.pages.length === 0 ? /* @__PURE__ */ jsx("div", { className: "text-sm text-muted-foreground", children: "No page is down a fifth or more on a year ago." }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 900 }, children: [
            /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("th", { className: TH, children: "Page" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks then" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks now" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Impressions" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Click rate" }),
              /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" }),
              /* @__PURE__ */ jsx("th", { className: TH, children: "What happened" })
            ] }) }),
            /* @__PURE__ */ jsx("tbody", { children: losing.pages.map((p) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
              /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-foreground", children: /* @__PURE__ */ jsx("div", { title: p.page, style: { maxWidth: "22rem", overflowWrap: "anywhere" }, children: path(p.page) }) }),
              /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-right text-muted-foreground tabular-nums", children: fmt(p.clicks_then) }),
              /* @__PURE__ */ jsxs("td", { className: NUM, children: [
                fmt(p.clicks),
                /* @__PURE__ */ jsx("div", { className: "text-xs text-red-400", children: pct(p.clicks, p.clicks_then) })
              ] }),
              /* @__PURE__ */ jsx("td", { className: NUM, children: pct(p.impressions, p.impressions_then) }),
              /* @__PURE__ */ jsxs("td", { className: NUM, children: [
                rate(p.ctr_then),
                " \u2192 ",
                rate(p.ctr)
              ] }),
              /* @__PURE__ */ jsxs("td", { className: NUM, children: [
                place(p.position_then),
                " \u2192 ",
                place(p.position)
              ] }),
              /* @__PURE__ */ jsxs("td", { className: "px-3 py-2", children: [
                /* @__PURE__ */ jsx("div", { className: "text-foreground", children: p.cause }),
                /* @__PURE__ */ jsx("div", { className: SMALL, children: p.next })
              ] })
            ] }, p.page)) })
          ] }) })
        ] })
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "Pages competing for the same search" }),
        /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "Searches where two of your pages both get clicks. It only matters when both pages answer the same need. If they do, merge them or point one at the other.",
          competing?.stored ? ` Non-brand searches, ${day(competing.from)} to ${day(competing.to)}.` : ""
        ] }),
        !competing?.stored ? /* @__PURE__ */ jsx("div", { className: "text-sm text-muted-foreground", children: "This list fills in after the next sync: it needs each search together with its page, which the sync started fetching in v0.13.0." }) : competing.rows.length === 0 ? /* @__PURE__ */ jsxs("div", { className: "text-sm text-muted-foreground", children: [
          "No search is split between two of your pages: where a search has ",
          competing.min_clicks,
          " clicks or more, one page takes nearly all of them."
        ] }) : /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", style: { minWidth: 640 }, children: [
          /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "border-b border-border", children: [
            /* @__PURE__ */ jsx("th", { className: TH, children: "Search" }),
            /* @__PURE__ */ jsx("th", { className: TH, children: "Page" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Share of the clicks" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Clicks" }),
            /* @__PURE__ */ jsx("th", { className: `${TH} text-right`, children: "Position" })
          ] }) }),
          /* @__PURE__ */ jsx("tbody", { children: competing.rows.map((s) => s.pages.map((p, i) => /* @__PURE__ */ jsxs("tr", { className: i === s.pages.length - 1 ? "border-b border-border" : "", children: [
            /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-foreground", children: i === 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
              /* @__PURE__ */ jsx("div", { style: { maxWidth: "22rem", overflowWrap: "anywhere" }, children: s.query }),
              /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
                fmt(s.clicks),
                " clicks",
                all ? ` \xB7 ${s.site_url}` : ""
              ] })
            ] }) }),
            /* @__PURE__ */ jsx("td", { className: "px-3 py-2 text-foreground", children: /* @__PURE__ */ jsx("div", { style: { maxWidth: "24rem", overflowWrap: "anywhere" }, title: p.page, children: path(p.page) }) }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: /* @__PURE__ */ jsxs("div", { className: "flex items-center justify-end gap-2", children: [
              /* @__PURE__ */ jsx(
                "span",
                {
                  className: "text-primary",
                  "aria-hidden": "true",
                  style: { display: "inline-block", height: 6, width: Math.max(2, Math.round(p.share * 80)), background: "currentColor", borderRadius: 3 }
                }
              ),
              (p.share * 100).toFixed(0),
              "%"
            ] }) }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: fmt(p.clicks) }),
            /* @__PURE__ */ jsx("td", { className: NUM, children: p.position.toFixed(1) })
          ] }, `${s.site_url}|${s.query}|${p.page}`))) })
        ] }) })
      ] })
    ] })
  ] });
}
export {
  GscChanges as default
};
