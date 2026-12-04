// GscImports.tsx
import { useCallback, useEffect, useRef, useState } from "/api/widget-runtime/react.js";
import { jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var KIND_LABELS = {
  genai: "Generative AI",
  crawl: "Crawl stats",
  coverage: "Page indexing",
  links: "Latest links"
};
var SELECT_CLASS = "h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50";
function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result || "");
      resolve(url.slice(url.indexOf(",") + 1));
    };
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
}
function GscImports(props) {
  const config = props.config;
  const sdk = window.NousViz.widgets;
  const [overview, setOverview] = useState(null);
  const [site, setSite] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [message, setMessage] = useState(null);
  const fileInput = useRef(null);
  const refresh = useCallback(() => {
    sdk.apiFetch(config.overview_endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((body) => {
      setOverview(body);
      setSite((s) => s || body.sites[0] || "");
    }).catch((e) => setMessage({ ok: false, text: e.message }));
  }, [config.overview_endpoint, sdk]);
  useEffect(refresh, [refresh]);
  const handleFiles = useCallback(
    async (files) => {
      if (busy || !files.length) return;
      setBusy(true);
      setMessage(null);
      try {
        for (const file of Array.from(files)) {
          const guessRes = await sdk.apiFetch(
            `${config.overview_endpoint}?guess=${encodeURIComponent(file.name)}`
          );
          const guessBody = guessRes.ok ? await guessRes.json() : { imports: [], sites: [] };
          const target = guessBody.suggested_site && guessBody.suggested_site === site ? site : guessBody.suggested_site && guessBody.sites.includes(guessBody.suggested_site) ? guessBody.suggested_site : site;
          if (guessBody.suggested_site && guessBody.suggested_site !== site) {
            setSite(guessBody.suggested_site);
          }
          if (!target) throw new Error("Pick a property first.");
          const content_b64 = await fileToBase64(file);
          const res = await sdk.apiFetch(config.endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ site_url: target, filename: file.name, content_b64 })
          });
          const body = await res.json();
          if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
          setMessage({ ok: true, text: `${body.toast} \u2192 ${target}` });
        }
        refresh();
      } catch (e) {
        setMessage({ ok: false, text: e.message });
      } finally {
        setBusy(false);
      }
    },
    [busy, site, config.endpoint, config.overview_endpoint, sdk, refresh]
  );
  if (overview && overview.sites.length === 0) {
    return /* @__PURE__ */ jsxs("div", { className: "p-4 text-sm text-muted-foreground", children: [
      "No enabled properties yet \u2014 connect the service account on the Settings tab and run ",
      /* @__PURE__ */ jsx("span", { className: "text-foreground", children: "Test connection" }),
      ", then come back here to import Search Console's UI exports."
    ] });
  }
  return /* @__PURE__ */ jsxs("div", { className: "space-y-4", children: [
    /* @__PURE__ */ jsxs("div", { className: "flex items-center gap-3", children: [
      /* @__PURE__ */ jsx("label", { className: "text-sm text-muted-foreground", children: "Import into" }),
      /* @__PURE__ */ jsx("select", { className: SELECT_CLASS, value: site, onChange: (e) => setSite(e.target.value), children: (overview?.sites ?? []).map((s) => /* @__PURE__ */ jsx("option", { value: s, children: s }, s)) }),
      /* @__PURE__ */ jsx("span", { className: "text-xs text-muted-foreground", children: "the filename pre-selects this when it names the property" })
    ] }),
    /* @__PURE__ */ jsxs(
      "div",
      {
        role: "button",
        tabIndex: 0,
        "aria-label": "Drop Search Console export files here, or press Enter to choose files",
        onClick: () => fileInput.current?.click(),
        onKeyDown: (e) => {
          if (e.key === "Enter" || e.key === " ") fileInput.current?.click();
        },
        onDragOver: (e) => {
          e.preventDefault();
          setDragOver(true);
        },
        onDragLeave: () => setDragOver(false),
        onDrop: (e) => {
          e.preventDefault();
          setDragOver(false);
          handleFiles(e.dataTransfer.files);
        },
        className: "rounded-md border-2 border-dashed p-8 text-center cursor-pointer transition-colors " + (dragOver ? "border-primary bg-primary/10" : "border-border hover:border-primary/50"),
        children: [
          /* @__PURE__ */ jsx(
            "input",
            {
              ref: fileInput,
              type: "file",
              multiple: true,
              accept: ".zip,.csv",
              className: "hidden",
              onChange: (e) => {
                if (e.target.files) handleFiles(e.target.files);
                e.target.value = "";
              }
            }
          ),
          /* @__PURE__ */ jsx("p", { className: "text-sm text-foreground", children: busy ? "Importing\u2026" : "Drop Search Console exports here (zip or CSV), or click to choose" }),
          /* @__PURE__ */ jsx("p", { className: "mt-2 text-xs text-muted-foreground", children: "Generative AI features \xB7 Crawl stats \xB7 Page indexing \xB7 Latest links \u2014 exactly as Google exports them. Dates are read from the rows, so overlapping re-imports de-duplicate." })
        ]
      }
    ),
    message && /* @__PURE__ */ jsx("div", { className: "text-sm " + (message.ok ? "text-green-400" : "text-red-400"), children: message.text }),
    /* @__PURE__ */ jsxs("div", { children: [
      /* @__PURE__ */ jsx("h3", { className: "text-sm text-muted-foreground mb-2", children: "Recent imports" }),
      (overview?.imports ?? []).length === 0 ? /* @__PURE__ */ jsx("p", { className: "text-sm text-muted-foreground", children: "Nothing imported yet. Monthly habit that works: export the Generative AI report (\u201CLast 3 months\u201D) on the 1st, drop it here." }) : /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", children: [
        /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsxs("tr", { className: "text-left text-xs text-muted-foreground border-b border-border", children: [
          /* @__PURE__ */ jsx("th", { className: "py-2 pr-3", children: "When" }),
          /* @__PURE__ */ jsx("th", { className: "py-2 pr-3", children: "Report" }),
          /* @__PURE__ */ jsx("th", { className: "py-2 pr-3", children: "Property" }),
          /* @__PURE__ */ jsx("th", { className: "py-2 pr-3", children: "File" }),
          /* @__PURE__ */ jsx("th", { className: "py-2 pr-3 text-right", children: "Rows" }),
          /* @__PURE__ */ jsx("th", { className: "py-2", children: "Covers" })
        ] }) }),
        /* @__PURE__ */ jsx("tbody", { children: (overview?.imports ?? []).map((row) => /* @__PURE__ */ jsxs("tr", { className: "border-b border-border/50", children: [
          /* @__PURE__ */ jsx("td", { className: "py-2 pr-3 whitespace-nowrap", children: row.imported_at }),
          /* @__PURE__ */ jsx("td", { className: "py-2 pr-3", children: KIND_LABELS[row.kind] ?? row.kind }),
          /* @__PURE__ */ jsx("td", { className: "py-2 pr-3", children: row.site_url }),
          /* @__PURE__ */ jsx("td", { className: "py-2 pr-3 break-all", children: row.filename }),
          /* @__PURE__ */ jsx("td", { className: "py-2 pr-3 text-right font-mono", children: row.rows_imported }),
          /* @__PURE__ */ jsx("td", { className: "py-2 whitespace-nowrap", children: row.date_min ? `${row.date_min} \u2192 ${row.date_max}` : "\u2014" })
        ] }, row.id)) })
      ] })
    ] })
  ] });
}
export {
  GscImports as default
};
