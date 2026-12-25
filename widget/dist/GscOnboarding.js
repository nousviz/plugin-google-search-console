// GscOnboarding.tsx
import { useCallback, useEffect, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
var HEADING = "text-sm font-semibold text-foreground";
var SMALL = "text-xs text-muted-foreground";
var LABEL = "text-xs font-medium uppercase tracking-wider text-muted-foreground";
var INPUT = "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
function buttonClass(active) {
  const base = "h-9 px-3 rounded-md border text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50";
  return active ? `${base} bg-primary/20 border-primary/40 text-foreground` : `${base} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}
var PLACEHOLDER = {
  url: "/guides/your-page",
  domain: "example.com",
  code: "Type a country, for example Canada",
  text: ""
};
var plain = (text) => text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
function matching(options, typed, taken, limit) {
  const q = plain(typed);
  if (!q) return [];
  const open = options.filter((o) => !taken.includes(String(o.value)));
  const tests = [
    (o) => String(o.value).toLowerCase() === q || (o.also ?? []).includes(q) || plain(String(o.label)) === q,
    (o) => plain(String(o.label)).startsWith(q),
    (o) => q.length >= 3 && (o.also ?? []).some((a) => a.startsWith(q)),
    (o) => plain(String(o.label)).split(/[^a-z0-9]+/).some((word) => word.startsWith(q))
  ];
  const found = [];
  for (const test of tests) for (const o of open) if (!found.includes(o) && test(o)) found.push(o);
  return found.slice(0, limit);
}
var same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
function emptyFor(q) {
  if (q.type === "multi" || q.type === "list" || q.type === "records") return [];
  if (q.type === "group") return {};
  return "";
}
function Meter({ share }) {
  const width = Math.max(0, Math.min(1, share)) * 100;
  return /* @__PURE__ */ jsxs("div", { style: { position: "relative", height: 8, flex: 1, minWidth: 80 }, children: [
    /* @__PURE__ */ jsx(
      "div",
      {
        className: "text-muted-foreground rounded-md",
        style: { position: "absolute", top: 0, bottom: 0, left: 0, right: 0, background: "currentColor", opacity: 0.18 }
      }
    ),
    /* @__PURE__ */ jsx(
      "div",
      {
        className: "text-primary rounded-md",
        style: { position: "absolute", top: 0, bottom: 0, left: 0, width: `${width}%`, background: "currentColor" }
      }
    )
  ] });
}
function FieldInput({ field, value, onChange, id }) {
  const shown = value === null || value === void 0 ? "" : String(value);
  if (field.type === "choice") {
    return /* @__PURE__ */ jsxs("select", { id, className: INPUT, value: shown, onChange: (e) => onChange(e.target.value), children: [
      /* @__PURE__ */ jsx("option", { value: "", children: "choose\u2026" }),
      (field.options ?? []).map((o) => /* @__PURE__ */ jsx("option", { value: o.value, children: o.label }, o.value))
    ] });
  }
  return /* @__PURE__ */ jsx(
    "input",
    {
      id,
      className: INPUT,
      value: shown,
      onChange: (e) => onChange(e.target.value),
      type: field.type === "number" ? "number" : field.type === "date" ? "date" : "text",
      min: field.type === "number" ? field.min : void 0,
      maxLength: field.type === "text" ? field.max_length ?? 200 : void 0
    }
  );
}
function QuestionCard({ question, stored, suggestions, onSave }) {
  const [draft, setDraft] = useState(stored ?? emptyFor(question));
  const [adding, setAdding] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);
  const storedKey = JSON.stringify(stored ?? null);
  useEffect(() => {
    setDraft(stored ?? emptyFor(question));
    setAdding("");
  }, [storedKey, question.id]);
  const answered = stored !== void 0 && stored !== null;
  const dirty = !same(draft, stored ?? emptyFor(question));
  const base = `onb-${question.id}`;
  const save = (value) => {
    setSaving(true);
    setMessage(null);
    onSave(value).then(() => setMessage({ ok: true, text: "Saved." })).catch((e) => setMessage({ ok: false, text: e.message })).finally(() => setSaving(false));
  };
  let body = null;
  if (question.type === "linked") {
    body = /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center gap-3", children: [
      /* @__PURE__ */ jsx("span", { className: "text-sm text-foreground", style: { overflowWrap: "anywhere" }, children: answered ? String(stored) : /* @__PURE__ */ jsx("span", { className: "text-muted-foreground", children: "Not set yet." }) }),
      question.href && /* @__PURE__ */ jsx("a", { className: "text-sm text-primary", href: question.href, children: question.link_label ?? "Open" })
    ] });
  } else if (question.type === "text") {
    body = /* @__PURE__ */ jsx(
      "textarea",
      {
        id: base,
        "aria-label": question.label,
        rows: 3,
        maxLength: question.max_length ?? 500,
        className: "w-full px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow",
        style: { paddingTop: 8, paddingBottom: 8, resize: "vertical" },
        value: String(draft ?? ""),
        onChange: (e) => setDraft(e.target.value)
      }
    );
  } else if (question.type === "choice") {
    body = /* @__PURE__ */ jsxs(
      "select",
      {
        id: base,
        "aria-label": question.label,
        className: INPUT,
        value: String(draft ?? ""),
        onChange: (e) => setDraft(e.target.value),
        style: { maxWidth: 420 },
        children: [
          /* @__PURE__ */ jsx("option", { value: "", children: "choose\u2026" }),
          (question.options ?? []).map((o) => /* @__PURE__ */ jsx("option", { value: o.value, children: o.label }, o.value))
        ]
      }
    );
  } else if (question.type === "multi") {
    const picked = Array.isArray(draft) ? draft : [];
    body = /* @__PURE__ */ jsx("div", { className: "flex flex-wrap gap-2", children: (question.options ?? []).map((o) => {
      const on = picked.includes(o.value);
      return /* @__PURE__ */ jsx(
        "button",
        {
          type: "button",
          "aria-pressed": on,
          className: buttonClass(on),
          onClick: () => setDraft(on ? picked.filter((v) => v !== o.value) : [...picked, o.value]),
          children: o.label
        },
        o.value
      );
    }) });
  } else if (question.type === "list") {
    const items = Array.isArray(draft) ? draft : [];
    const add = (value) => {
      const v = value.trim();
      if (v && !items.includes(v)) setDraft([...items, v]);
      setAdding("");
    };
    const open = suggestions.filter((s) => typeof s.value === "string" && !items.includes(s.value));
    const choices = question.item === "code" ? question.options ?? [] : null;
    const named = (item) => String(choices?.find((o) => String(o.value) === item)?.label ?? (choices ? item.toUpperCase() : item));
    const limit = question.max_items ?? 0;
    const full = limit > 0 && items.length >= limit;
    const found = choices ? matching(choices, adding, items, 8) : [];
    const take = (value) => {
      if (!full) add(value);
    };
    body = /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", children: [
      items.length > 0 && /* @__PURE__ */ jsx("div", { className: "flex flex-wrap gap-2", children: items.map((item) => /* @__PURE__ */ jsxs(
        "span",
        {
          className: "bg-background border border-border rounded-md text-sm text-foreground flex items-center",
          title: choices ? item.toUpperCase() : void 0,
          style: { paddingLeft: 10, height: 32, gap: 4, maxWidth: "100%" },
          children: [
            /* @__PURE__ */ jsx("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, children: named(item) }),
            /* @__PURE__ */ jsx(
              "button",
              {
                type: "button",
                "aria-label": `Remove ${named(item)}`,
                className: "text-muted-foreground hover:text-foreground",
                style: { width: 28, height: 30 },
                onClick: () => setDraft(items.filter((i) => i !== item)),
                children: "\xD7"
              }
            )
          ]
        },
        item
      )) }),
      choices ? /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", children: [
        /* @__PURE__ */ jsxs("div", { className: "flex gap-2 items-center", style: { maxWidth: 480 }, children: [
          /* @__PURE__ */ jsx(
            "input",
            {
              id: base,
              "aria-label": `Find a country to add to: ${question.label}`,
              className: INPUT,
              type: "text",
              autoComplete: "off",
              disabled: full,
              placeholder: full ? `That is all ${limit}. Remove one to add another.` : PLACEHOLDER.code,
              value: adding,
              onChange: (e) => setAdding(e.target.value),
              onKeyDown: (e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  if (found.length > 0) take(String(found[0].value));
                }
                if (e.key === "Escape") setAdding("");
              }
            }
          ),
          limit > 0 && /* @__PURE__ */ jsxs("span", { className: SMALL, style: { whiteSpace: "nowrap" }, children: [
            items.length,
            " of ",
            limit
          ] })
        ] }),
        adding.trim() !== "" && !full && (found.length > 0 ? /* @__PURE__ */ jsx("div", { className: "flex flex-wrap gap-2", role: "listbox", "aria-label": "Matching countries", children: found.map((o, n) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            role: "option",
            "aria-selected": n === 0,
            className: buttonClass(n === 0),
            title: n === 0 ? "Enter adds this one" : void 0,
            onClick: () => take(String(o.value)),
            children: [
              "+ ",
              o.label,
              " ",
              /* @__PURE__ */ jsxs("span", { className: "text-muted-foreground", children: [
                "\xB7 ",
                String(o.value).toUpperCase()
              ] })
            ]
          },
          String(o.value)
        )) }) : /* @__PURE__ */ jsxs("div", { className: SMALL, children: [
          "No country matches \u201C",
          adding.trim(),
          "\u201D. Try the start of its name."
        ] }))
      ] }) : /* @__PURE__ */ jsxs("div", { className: "flex gap-2", style: { maxWidth: 480 }, children: [
        /* @__PURE__ */ jsx(
          "input",
          {
            id: base,
            "aria-label": `Add to: ${question.label}`,
            className: INPUT,
            type: "text",
            placeholder: PLACEHOLDER[question.item ?? "text"],
            value: adding,
            onChange: (e) => setAdding(e.target.value),
            onKeyDown: (e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add(adding);
              }
            }
          }
        ),
        /* @__PURE__ */ jsx("button", { type: "button", className: buttonClass(false), disabled: !adding.trim(), onClick: () => add(adding), children: "Add" })
      ] }),
      open.length > 0 && !full && /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Suggested from your data. Click to add." }),
        /* @__PURE__ */ jsx("div", { className: "flex flex-wrap gap-2", children: open.map((s) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            className: buttonClass(false),
            title: s.why,
            onClick: () => take(String(s.value)),
            style: { height: "auto", minHeight: 36, paddingTop: 4, paddingBottom: 4, textAlign: "left" },
            children: [
              "+ ",
              s.label,
              s.why ? /* @__PURE__ */ jsxs("span", { className: "text-muted-foreground", children: [
                " \xB7 ",
                s.why
              ] }) : null
            ]
          },
          String(s.value)
        )) })
      ] })
    ] });
  } else if (question.type === "group") {
    const row = draft && !Array.isArray(draft) && typeof draft === "object" ? draft : {};
    body = /* @__PURE__ */ jsx("div", { className: "flex flex-wrap gap-3 items-end", children: (question.fields ?? []).map((f) => /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "1 1 180px", maxWidth: 320 }, children: [
      /* @__PURE__ */ jsx("label", { htmlFor: `${base}-${f.id}`, className: LABEL, children: f.label ?? f.id }),
      /* @__PURE__ */ jsx(FieldInput, { id: `${base}-${f.id}`, field: f, value: row[f.id], onChange: (v) => setDraft({ ...row, [f.id]: v }) })
    ] }, f.id)) });
  } else if (question.type === "records") {
    const rows = Array.isArray(draft) ? draft : [];
    const fields = question.fields ?? [];
    const set = (i, id, v) => setDraft(rows.map((r, n) => n === i ? { ...r, [id]: v } : r));
    const blank = () => Object.fromEntries(fields.map((f) => [f.id, ""]));
    const open = suggestions.filter((s) => typeof s.value === "object");
    body = /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-2", children: [
      rows.map((r, i) => /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-2 items-end", children: [
        fields.map((f) => /* @__PURE__ */ jsxs(
          "div",
          {
            className: "flex flex-col gap-1",
            style: { flex: f.type === "date" ? "0 1 160px" : "2 1 200px", minWidth: 0 },
            children: [
              /* @__PURE__ */ jsx("label", { htmlFor: `${base}-${i}-${f.id}`, className: LABEL, children: f.label ?? f.id }),
              /* @__PURE__ */ jsx(FieldInput, { id: `${base}-${i}-${f.id}`, field: f, value: r[f.id], onChange: (v) => set(i, f.id, v) })
            ]
          },
          f.id
        )),
        /* @__PURE__ */ jsx("button", { type: "button", className: buttonClass(false), onClick: () => setDraft(rows.filter((_r, n) => n !== i)), children: "Remove" })
      ] }, i)),
      /* @__PURE__ */ jsx("div", { children: /* @__PURE__ */ jsx("button", { type: "button", className: buttonClass(false), onClick: () => setDraft([...rows, blank()]), children: "Add a row" }) }),
      open.length > 0 && /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Found in your data. Click one to add it, then say what happened." }),
        /* @__PURE__ */ jsx("div", { className: "flex flex-col gap-2", children: open.map((s) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            className: buttonClass(false),
            style: { height: "auto", minHeight: 36, paddingTop: 6, paddingBottom: 6, textAlign: "left" },
            onClick: () => setDraft([...rows, { ...blank(), ...s.value }]),
            children: [
              "+ ",
              s.label,
              s.why ? /* @__PURE__ */ jsxs("span", { className: "text-muted-foreground", children: [
                " \xB7 ",
                s.why
              ] }) : null
            ]
          },
          s.label
        )) })
      ] })
    ] });
  }
  return /* @__PURE__ */ jsxs("div", { className: "border-t border-border flex flex-col gap-2", style: { paddingTop: 16 }, children: [
    /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-baseline justify-between gap-3", children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm font-semibold text-foreground", children: question.label }),
      /* @__PURE__ */ jsx("div", { className: `text-xs tabular-nums ${answered ? "text-green-400" : "text-muted-foreground"}`, children: answered ? `Answered \xB7 ${question.weight} of ${question.weight}` : `Not answered \xB7 worth ${question.weight}` })
    ] }),
    question.help && /* @__PURE__ */ jsx("div", { className: SMALL, children: question.help }),
    body,
    /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center gap-3", children: [
      question.type !== "linked" && /* @__PURE__ */ jsxs(Fragment, { children: [
        /* @__PURE__ */ jsx(
          "button",
          {
            type: "button",
            disabled: saving || !dirty,
            onClick: () => save(draft),
            className: "h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground hover:bg-primary/20 focus:outline-none focus:ring-2 focus:ring-primary/50",
            style: saving || !dirty ? { opacity: 0.5 } : void 0,
            children: saving ? "Saving\u2026" : "Save"
          }
        ),
        answered && /* @__PURE__ */ jsx("button", { type: "button", className: buttonClass(false), disabled: saving, onClick: () => save(emptyFor(question)), children: "Clear" })
      ] }),
      message && !dirty && /* @__PURE__ */ jsx("span", { className: `text-xs ${message.ok ? "text-green-400" : "text-red-400"}`, role: "status", children: message.text }),
      message && dirty && !message.ok && /* @__PURE__ */ jsx("span", { className: "text-xs text-red-400", role: "status", children: message.text }),
      /* @__PURE__ */ jsxs("span", { className: SMALL, style: { flex: "1 1 240px" }, children: [
        "Used for: ",
        question.used_for
      ] })
    ] })
  ] });
}
function GscOnboarding(props) {
  const config = props.config;
  const [site, setSite] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;
  const load = useCallback(
    (which) => {
      const query = which ? `?site_url=${encodeURIComponent(which)}` : "";
      return sdk.apiFetch(`${config.endpoint}${query}`).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
        setData(payload);
        setError(null);
        if (payload.site_url && payload.site_url !== which) setSite(payload.site_url);
      }).catch((e) => setError(e.message)).finally(() => setLoading(false));
    },
    [config.endpoint, sdk]
  );
  useEffect(() => {
    setLoading(true);
    void load(site);
  }, [site, load]);
  const save = (questionId, value) => sdk.apiFetch(config.endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ site_url: data?.site_url, question_id: questionId, value })
  }).then(async (r) => {
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
  }).then(() => load(data?.site_url ?? ""));
  if (loading && !data) {
    return /* @__PURE__ */ jsx("div", { className: "bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground", children: "Loading\u2026" });
  }
  if (error && !data) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400", children: [
      "Couldn't load onboarding (",
      error,
      "). Check /system/logs?source=plugin_route."
    ] });
  }
  if (!data) return null;
  const sections = [];
  for (const q of data.questions) {
    const last = sections[sections.length - 1];
    if (last && last.name === q.section) last.questions.push(q);
    else sections.push({ name: q.section, questions: [q] });
  }
  const goal = data.goal;
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-4", children: [
    /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-end gap-3", children: [
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { minWidth: 240, flex: "1 1 240px" }, children: [
          /* @__PURE__ */ jsx("label", { htmlFor: "onb-site", className: LABEL, children: "Website" }),
          /* @__PURE__ */ jsxs("select", { id: "onb-site", className: INPUT, value: data.site_url ?? "", onChange: (e) => setSite(e.target.value), children: [
            data.sites.length === 0 && /* @__PURE__ */ jsx("option", { value: "", children: "no websites enabled" }),
            data.sites.map((s) => /* @__PURE__ */ jsx("option", { value: s, children: s }, s))
          ] })
        ] }),
        /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", style: { flex: "2 1 320px" }, children: [
          /* @__PURE__ */ jsxs("div", { className: "flex items-baseline justify-between gap-3", children: [
            /* @__PURE__ */ jsx("span", { className: HEADING, children: data.title }),
            /* @__PURE__ */ jsxs("span", { className: "text-sm text-foreground tabular-nums", children: [
              /* @__PURE__ */ jsx("span", { className: "font-semibold", children: data.score.score }),
              /* @__PURE__ */ jsxs("span", { className: "text-muted-foreground", children: [
                " of 100 \xB7 ",
                data.score.answered,
                " of ",
                data.score.questions,
                " answered"
              ] })
            ] })
          ] }),
          /* @__PURE__ */ jsx("div", { className: "flex items-center gap-3", children: /* @__PURE__ */ jsx(Meter, { share: data.score.score / 100 }) })
        ] })
      ] }),
      /* @__PURE__ */ jsx("div", { className: SMALL, children: data.intro }),
      error && /* @__PURE__ */ jsxs("div", { className: "text-xs text-red-400", children: [
        "Couldn't refresh (",
        error,
        ")."
      ] }),
      goal && /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center gap-3 border-t border-border", style: { paddingTop: 12 }, children: [
        /* @__PURE__ */ jsxs("span", { className: "text-sm text-foreground", children: [
          "Goal: ",
          fmt(goal.target),
          " ",
          goal.metric_label ?? "",
          " per 30 days",
          goal.by ? ` by ${goal.by}` : "",
          ".",
          goal.now !== null ? ` Now ${fmt(goal.now)}${goal.share !== null ? `, ${(goal.share * 100).toFixed(0)}% there` : ""}.` : ""
        ] }),
        goal.share !== null && /* @__PURE__ */ jsx(Meter, { share: goal.share }),
        goal.note && /* @__PURE__ */ jsx("span", { className: SMALL, children: goal.note })
      ] })
    ] }),
    data.site_url === null ? /* @__PURE__ */ jsx("div", { className: "bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground", children: "Switch on a website on the Properties tab first. Onboarding is answered per website." }) : /* @__PURE__ */ jsxs(Fragment, { children: [
      sections.map((section) => /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: section.name }),
        section.questions.map((q) => /* @__PURE__ */ jsx(
          QuestionCard,
          {
            question: q,
            stored: data.answers[q.id],
            suggestions: data.suggestions[q.id] ?? [],
            onSave: (value) => save(q.id, value)
          },
          `${data.site_url}-${q.id}`
        ))
      ] }, section.name)),
      data.alerts && data.alerts.length > 0 && /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-center justify-between gap-3", children: [
          /* @__PURE__ */ jsx("div", { className: HEADING, children: "Alerts you can switch on" }),
          /* @__PURE__ */ jsx(
            "a",
            {
              href: data.alerts_href ?? "/alerts",
              className: "h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground flex items-center",
              children: "Open Alerts"
            }
          )
        ] }),
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Ready-made for this plugin. In Alerts, choose New alert, pick one, then set how big a move you want to hear about, how often to check and where to send it. This page cannot see which ones you have switched on." }),
        data.alerts.map((a) => /* @__PURE__ */ jsxs("div", { className: "border-t border-border flex flex-col gap-1", style: { paddingTop: 12 }, children: [
          /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap items-baseline justify-between gap-3", children: [
            /* @__PURE__ */ jsx("span", { className: "text-sm font-semibold text-foreground", children: a.label }),
            /* @__PURE__ */ jsx("span", { className: `text-xs ${a.ready ? "text-green-400" : "text-amber-400"}`, children: a.ready ? "Ready" : `Waiting for: ${a.waiting_for.join(" ")}` })
          ] }),
          /* @__PURE__ */ jsx("div", { className: SMALL, children: a.description })
        ] }, a.id))
      ] }),
      /* @__PURE__ */ jsxs("div", { className: PANEL, children: [
        /* @__PURE__ */ jsx("div", { className: HEADING, children: "What an agent reads first" }),
        /* @__PURE__ */ jsx("div", { className: SMALL, children: "Built from your answers. An agent working on this website loads this before it looks at any number." }),
        /* @__PURE__ */ jsx(
          "pre",
          {
            className: "bg-background border border-border rounded-md text-sm text-foreground",
            style: { margin: 0, padding: 12, whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontFamily: "inherit", lineHeight: 1.5 },
            children: data.brief
          }
        )
      ] })
    ] })
  ] });
}
export {
  GscOnboarding as default
};
