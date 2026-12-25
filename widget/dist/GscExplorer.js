// GscExplorer.tsx
import { useCallback, useEffect, useMemo, useState } from "/api/widget-runtime/react.js";
import { Fragment, jsx, jsxs } from "/api/widget-runtime/react-jsx-runtime.js";
var SEGMENTS = [
  { value: "all", label: "All queries" },
  { value: "non_branded", label: "Non-branded" },
  { value: "branded", label: "Branded" }
];
var COLUMNS = [
  { key: "label", label: "", numeric: false },
  // header text filled in per dimension
  { key: "clicks", label: "Clicks", numeric: true },
  { key: "impressions", label: "Impressions", numeric: true },
  { key: "ctr", label: "CTR", numeric: true },
  { key: "position", label: "Avg position", numeric: true }
];
var INPUT_CLASS = "w-full h-9 px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";
var BUTTON_BASE = "h-9 px-3 rounded-md border text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-primary/50";
function buttonClass(active) {
  return active ? `${BUTTON_BASE} bg-primary/20 border-primary/40 text-foreground` : `${BUTTON_BASE} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}
function GscExplorer(props) {
  const config = props.config;
  const pageSize = config.page_size ?? 50;
  const dayPresets = config.day_presets ?? [7, 28, 90];
  const [filters, setFilters] = useState(null);
  const [filtersError, setFiltersError] = useState(null);
  const [site, setSite] = useState("");
  const [dimension, setDimension] = useState(config.default_dimension ?? "query");
  const [days, setDays] = useState(config.default_days ?? 28);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("clicks");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(0);
  const [segment, setSegment] = useState("all");
  const [section, setSection] = useState(null);
  const [sections, setSections] = useState([]);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;
  useEffect(() => {
    let cancelled = false;
    sdk.apiFetch(config.filters_endpoint).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (cancelled) return;
      setFilters(payload);
      if (payload.sites.length > 0) setSite(payload.sites[0].site_url);
    }).catch((e) => {
      if (!cancelled) setFiltersError(e.message);
    });
    return () => {
      cancelled = true;
    };
  }, [config.filters_endpoint, sdk]);
  const sectionsEndpoint = config.sections_endpoint;
  useEffect(() => {
    setSection(null);
    setSections([]);
    if (!sectionsEndpoint || !site) return;
    let cancelled = false;
    sdk.apiFetch(`${sectionsEndpoint}?${new URLSearchParams({ site_url: site }).toString()}`).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
      if (!cancelled) setSections(payload.rows ?? []);
    }).catch(() => {
    });
    return () => {
      cancelled = true;
    };
  }, [sectionsEndpoint, site, sdk]);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setPage(0);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);
  const query = useMemo(() => {
    const params = new URLSearchParams({
      site_url: site,
      dimension,
      days: String(days),
      sort,
      sort_dir: sortDir,
      limit: String(pageSize),
      offset: String(page * pageSize)
    });
    if (search) params.set("search", search);
    if (dimension === "query" && segment !== "all") params.set("segment", segment);
    if (dimension === "page" && section !== null) params.set("section", String(section));
    return params.toString();
  }, [site, dimension, days, sort, sortDir, pageSize, page, search, segment, section]);
  useEffect(() => {
    if (!site) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    sdk.apiFetch(`${config.endpoint}?${query}`).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))).then((payload) => {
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
  }, [config.endpoint, query, site, sdk]);
  const toggleSort = useCallback(
    (key) => {
      setPage(0);
      if (key === sort) {
        setSortDir((d) => d === "desc" ? "asc" : "desc");
        return;
      }
      setSort(key);
      setSortDir(key === "label" || key === "position" ? "asc" : "desc");
    },
    [sort]
  );
  const dimensionLabel = filters?.dimensions.find((d) => d.value === dimension)?.label ?? "Query";
  const rows = data?.rows ?? [];
  const total = data?.total ?? 0;
  const firstShown = total === 0 ? 0 : page * pageSize + 1;
  const lastShown = Math.min((page + 1) * pageSize, total);
  if (filtersError) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-red-500/30 rounded-lg p-4", children: [
      /* @__PURE__ */ jsxs("div", { className: "text-sm text-red-400", children: [
        "Couldn't load Explorer options (",
        filtersError,
        ")."
      ] }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground mt-1", children: "Check /system/logs?source=plugin_route for the underlying error." })
    ] });
  }
  if (filters && filters.sites.length === 0) {
    return /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-6", children: [
      /* @__PURE__ */ jsx("div", { className: "text-sm text-foreground", children: "No properties are enabled." }),
      /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground mt-1", children: "Open the Properties tab and enable at least one Search Console property, then run a sync." })
    ] });
  }
  return /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-4", children: [
    /* @__PURE__ */ jsxs("div", { className: "bg-card border border-border rounded-lg p-4 flex flex-col gap-3", children: [
      /* @__PURE__ */ jsxs(
        "div",
        {
          className: "grid gap-3",
          style: { gridTemplateColumns: "minmax(220px, 2fr) minmax(180px, 1fr)" },
          children: [
            /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
              /* @__PURE__ */ jsx("label", { className: "text-xs font-medium uppercase tracking-wider text-muted-foreground", children: "Property" }),
              /* @__PURE__ */ jsx(
                "select",
                {
                  className: INPUT_CLASS,
                  value: site,
                  onChange: (e) => {
                    setSite(e.target.value);
                    setPage(0);
                  },
                  children: (filters?.sites ?? []).map((s) => /* @__PURE__ */ jsx("option", { value: s.site_url, children: s.site_url }, s.site_url))
                }
              )
            ] }),
            /* @__PURE__ */ jsxs("div", { className: "flex flex-col gap-1", children: [
              /* @__PURE__ */ jsx("label", { className: "text-xs font-medium uppercase tracking-wider text-muted-foreground", children: "Search" }),
              /* @__PURE__ */ jsx(
                "input",
                {
                  className: INPUT_CLASS,
                  type: "text",
                  placeholder: `Filter ${dimensionLabel.toLowerCase()}s\u2026`,
                  value: searchInput,
                  onChange: (e) => setSearchInput(e.target.value)
                }
              )
            ] })
          ]
        }
      ),
      /* @__PURE__ */ jsxs("div", { className: "flex flex-wrap gap-2 items-center", children: [
        (filters?.dimensions ?? []).map((d) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            className: buttonClass(d.value === dimension),
            onClick: () => {
              setDimension(d.value);
              setPage(0);
              if (d.value !== "query") setSegment("all");
            },
            children: [
              d.label,
              "s"
            ]
          },
          d.value
        )),
        dimension === "query" && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("span", { className: "text-xs text-muted-foreground px-2", children: "Show" }),
          SEGMENTS.map((sg) => /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: buttonClass(sg.value === segment),
              onClick: () => {
                setSegment(sg.value);
                setPage(0);
              },
              children: sg.label
            },
            sg.value
          ))
        ] }),
        dimension === "page" && sections.length > 0 && /* @__PURE__ */ jsxs(Fragment, { children: [
          /* @__PURE__ */ jsx("span", { className: "text-xs text-muted-foreground px-2", children: "Section" }),
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: buttonClass(section === null),
              onClick: () => {
                setSection(null);
                setPage(0);
              },
              children: "All"
            }
          ),
          sections.map((s) => /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: buttonClass(s.id === section),
              onClick: () => {
                setSection(s.id);
                setPage(0);
              },
              children: s.label
            },
            s.id
          ))
        ] }),
        /* @__PURE__ */ jsx("span", { className: "text-xs text-muted-foreground px-2", children: "Last" }),
        dayPresets.map((d) => /* @__PURE__ */ jsxs(
          "button",
          {
            type: "button",
            className: buttonClass(d === days),
            onClick: () => {
              setDays(d);
              setPage(0);
            },
            children: [
              d,
              "d"
            ]
          },
          d
        ))
      ] }),
      data && // The totals describe the rows currently selected, filter included —
      // saying "in the last N days" while a search is active would claim
      // the search box didn't change them.
      /* @__PURE__ */ jsxs("div", { className: "text-xs text-muted-foreground", children: [
        fmt(data.totals.clicks),
        " clicks and ",
        fmt(data.totals.impressions),
        " ",
        "impressions across ",
        fmt(total),
        " ",
        dimensionLabel.toLowerCase(),
        total === 1 ? "" : "s",
        search ? ` matching "${search}"` : "",
        dimension === "query" && segment !== "all" ? ` (${segment === "branded" ? "branded" : "non-branded"} only)` : "",
        " ",
        "in the last ",
        days,
        " days."
      ] })
    ] }),
    /* @__PURE__ */ jsxs("div", { className: "bg-card rounded-lg border border-border overflow-hidden", children: [
      /* @__PURE__ */ jsx("div", { className: "overflow-x-auto", children: /* @__PURE__ */ jsxs("table", { className: "w-full text-sm", children: [
        /* @__PURE__ */ jsx("thead", { children: /* @__PURE__ */ jsx("tr", { className: "border-b border-border", children: COLUMNS.map((col) => {
          const active = col.key === sort;
          return /* @__PURE__ */ jsxs(
            "th",
            {
              className: "px-4 py-2.5 text-xs font-semibold uppercase tracking-wider cursor-pointer transition-colors " + (active ? "text-foreground" : "text-muted-foreground") + " hover:text-foreground " + (col.numeric ? "text-right" : "text-left"),
              onClick: () => toggleSort(col.key),
              children: [
                col.key === "label" ? dimensionLabel : col.label,
                active ? sortDir === "asc" ? " \u25B2" : " \u25BC" : ""
              ]
            },
            col.key
          );
        }) }) }),
        /* @__PURE__ */ jsxs("tbody", { className: "divide-y divide-border", children: [
          loading && /* @__PURE__ */ jsx("tr", { children: /* @__PURE__ */ jsx(
            "td",
            {
              className: "px-4 py-6 text-muted-foreground text-center",
              colSpan: COLUMNS.length,
              children: "Loading\u2026"
            }
          ) }),
          !loading && error && /* @__PURE__ */ jsx("tr", { children: /* @__PURE__ */ jsxs(
            "td",
            {
              className: "px-4 py-6 text-red-400 text-center",
              colSpan: COLUMNS.length,
              children: [
                "Couldn't load rows (",
                error,
                ")."
              ]
            }
          ) }),
          !loading && !error && rows.length === 0 && /* @__PURE__ */ jsx("tr", { children: /* @__PURE__ */ jsx(
            "td",
            {
              className: "px-4 py-6 text-muted-foreground text-center",
              colSpan: COLUMNS.length,
              children: search ? `No ${dimensionLabel.toLowerCase()}s match "${search}" in the last ${days} days.` : `No data for this property in the last ${days} days. Try a longer window, or run a sync.`
            }
          ) }),
          !loading && !error && rows.map((row) => /* @__PURE__ */ jsxs(
            "tr",
            {
              className: "hover:bg-secondary/30 transition-colors",
              children: [
                /* @__PURE__ */ jsxs(
                  "td",
                  {
                    className: "px-4 py-2.5 text-foreground",
                    style: {
                      maxWidth: "38rem",
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap"
                    },
                    title: row.label,
                    children: [
                      row.label,
                      row.branded && /* @__PURE__ */ jsx(
                        "span",
                        {
                          className: "text-xs text-amber-400 border border-amber-500/30 rounded-md",
                          style: { marginLeft: 8, padding: "1px 6px" },
                          children: "brand"
                        }
                      )
                    ]
                  }
                ),
                /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5 text-right text-foreground tabular-nums", children: fmt(row.clicks) }),
                /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5 text-right text-foreground tabular-nums", children: fmt(row.impressions) }),
                /* @__PURE__ */ jsxs("td", { className: "px-4 py-2.5 text-right text-foreground tabular-nums", children: [
                  (row.ctr * 100).toFixed(2),
                  "%"
                ] }),
                /* @__PURE__ */ jsx("td", { className: "px-4 py-2.5 text-right text-foreground tabular-nums", children: row.position.toFixed(1) })
              ]
            },
            row.label
          ))
        ] })
      ] }) }),
      /* @__PURE__ */ jsxs("div", { className: "flex items-center justify-between px-4 py-2.5 border-t border-border", children: [
        /* @__PURE__ */ jsx("div", { className: "text-xs text-muted-foreground", children: total === 0 ? "No rows" : `Showing ${fmt(firstShown)}\u2013${fmt(lastShown)} of ${fmt(total)}` }),
        /* @__PURE__ */ jsxs("div", { className: "flex gap-2", children: [
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: buttonClass(false),
              disabled: page === 0 || loading,
              style: page === 0 || loading ? { opacity: 0.5 } : void 0,
              onClick: () => setPage((p) => Math.max(0, p - 1)),
              children: "Previous"
            }
          ),
          /* @__PURE__ */ jsx(
            "button",
            {
              type: "button",
              className: buttonClass(false),
              disabled: lastShown >= total || loading,
              style: lastShown >= total || loading ? { opacity: 0.5 } : void 0,
              onClick: () => setPage((p) => p + 1),
              children: "Next"
            }
          )
        ] })
      ] })
    ] })
  ] });
}
export {
  GscExplorer as default
};
