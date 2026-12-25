/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscExplorer — searchable, sortable, paginated view of Search Console
 * queries and landing pages.
 *
 * Exists because the declarative `table` panel is a fixed list: no sort, no
 * search, no paging (appendix-gotchas.md G-17), and all three are the point of
 * this tab. Every one of them is done server-side by /explore, so the widget
 * never holds more than one page of rows.
 *
 * Styling sticks to the utilities listed in docs/05-widgets-custom-react.md
 * "Stable utility set" — those are the ones core itself renders, so they
 * survive the host's Tailwind purge. Anything arbitrary uses inline style.
 *
 * Dashboard YAML usage: see dashboards/explorer.yaml.
 */

import { useCallback, useEffect, useMemo, useState } from "react";

interface Config {
  endpoint: string;
  filters_endpoint: string;
  /** Sections of one website; leave out to hide the section filter. */
  sections_endpoint?: string;
  page_size?: number;
  default_days?: number;
  default_dimension?: string;
  day_presets?: number[];
}

interface SiteOption {
  site_url: string;
  clicks_28d: number;
}

interface DimensionOption {
  value: string;
  label: string;
}

interface FiltersResponse {
  sites: SiteOption[];
  dimensions: DimensionOption[];
  coverage: { first_date: string | null; last_date: string | null };
}

interface Row {
  label: string;
  clicks: number;
  impressions: number;
  ctr: number;
  position: number;
  days_present: number;
  branded: boolean | null;
}

interface ExploreResponse {
  rows: Row[];
  total: number;
  totals: { clicks: number; impressions: number };
}

type SortKey = "label" | "clicks" | "impressions" | "ctr" | "position";

type Segment = "all" | "branded" | "non_branded";

const SEGMENTS: Array<{ value: Segment; label: string }> = [
  { value: "all", label: "All queries" },
  { value: "non_branded", label: "Non-branded" },
  { value: "branded", label: "Branded" },
];

const COLUMNS: Array<{ key: SortKey; label: string; numeric: boolean }> = [
  { key: "label", label: "", numeric: false },        // header text filled in per dimension
  { key: "clicks", label: "Clicks", numeric: true },
  { key: "impressions", label: "Impressions", numeric: true },
  { key: "ctr", label: "CTR", numeric: true },
  { key: "position", label: "Avg position", numeric: true },
];

const INPUT_CLASS =
  "w-full h-9 px-3 rounded-md bg-background border border-border text-sm " +
  "text-foreground placeholder:text-muted-foreground " +
  "focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";

const BUTTON_BASE =
  "h-9 px-3 rounded-md border text-sm transition-colors " +
  "focus:outline-none focus:ring-2 focus:ring-primary/50";

function buttonClass(active: boolean): string {
  return active
    ? `${BUTTON_BASE} bg-primary/20 border-primary/40 text-foreground`
    : `${BUTTON_BASE} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}

export default function GscExplorer(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;
  const pageSize = config.page_size ?? 50;
  const dayPresets = config.day_presets ?? [7, 28, 90];

  // Every hook is declared before any early return. React matches hooks by
  // call order, so a `return` above a hook silently breaks the component in a
  // production build (minified error #310) — the failure looks like a blank
  // panel, not an error.
  const [filters, setFilters] = useState<FiltersResponse | null>(null);
  const [filtersError, setFiltersError] = useState<string | null>(null);
  const [site, setSite] = useState<string>("");
  const [dimension, setDimension] = useState<string>(config.default_dimension ?? "query");
  const [days, setDays] = useState<number>(config.default_days ?? 28);
  const [searchInput, setSearchInput] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [sort, setSort] = useState<SortKey>("clicks");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState<number>(0);
  // Branded filter. Queries only: a landing page serves both kinds of search,
  // so there's nothing to classify, and the API rejects the combination.
  const [segment, setSegment] = useState<Segment>("all");
  // Section filter. Pages only, and only for a website that has sections
  // (set up in the Sections tab).
  const [section, setSection] = useState<number | null>(null);
  const [sections, setSections] = useState<Array<{ id: number; label: string }>>([]);

  const [data, setData] = useState<ExploreResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;

  // Load the control options once.
  useEffect(() => {
    let cancelled = false;
    sdk
      .apiFetch(config.filters_endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: FiltersResponse) => {
        if (cancelled) return;
        setFilters(payload);
        if (payload.sites.length > 0) setSite(payload.sites[0].site_url);
      })
      .catch((e: Error) => {
        if (!cancelled) setFiltersError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [config.filters_endpoint, sdk]);

  // Sections belong to one website: read them again when it changes, and
  // drop a choice that belonged to the last one.
  const sectionsEndpoint = config.sections_endpoint;
  useEffect(() => {
    setSection(null);
    setSections([]);
    if (!sectionsEndpoint || !site) return;
    let cancelled = false;
    sdk
      .apiFetch(`${sectionsEndpoint}?${new URLSearchParams({ site_url: site }).toString()}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: { rows?: Array<{ id: number; label: string }> }) => {
        if (!cancelled) setSections(payload.rows ?? []);
      })
      .catch(() => {
        // The filter is an extra: without the list the Explorer still works.
      });
    return () => {
      cancelled = true;
    };
  }, [sectionsEndpoint, site, sdk]);

  // Debounce the search box: one request per pause in typing, not per keypress.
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
      offset: String(page * pageSize),
    });
    if (search) params.set("search", search);
    if (dimension === "query" && segment !== "all") params.set("segment", segment);
    if (dimension === "page" && section !== null) params.set("section", String(section));
    return params.toString();
  }, [site, dimension, days, sort, sortDir, pageSize, page, search, segment, section]);

  useEffect(() => {
    if (!site) {
      // No property selected yet (still loading filters, or none enabled).
      // Not an error state — leave the empty state to the render below.
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    sdk
      .apiFetch(`${config.endpoint}?${query}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((payload: ExploreResponse) => {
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
  }, [config.endpoint, query, site, sdk]);

  const toggleSort = useCallback(
    (key: SortKey) => {
      setPage(0);
      if (key === sort) {
        setSortDir((d) => (d === "desc" ? "asc" : "desc"));
        return;
      }
      setSort(key);
      // Position is the one metric where smaller is better, so default it to
      // ascending — otherwise the first click shows the worst rankings.
      setSortDir(key === "label" || key === "position" ? "asc" : "desc");
    },
    [sort],
  );

  const dimensionLabel =
    filters?.dimensions.find((d) => d.value === dimension)?.label ?? "Query";

  const rows = data?.rows ?? [];
  const total = data?.total ?? 0;
  const firstShown = total === 0 ? 0 : page * pageSize + 1;
  const lastShown = Math.min((page + 1) * pageSize, total);

  if (filtersError) {
    return (
      <div className="bg-card border border-red-500/30 rounded-lg p-4">
        <div className="text-sm text-red-400">
          Couldn't load Explorer options ({filtersError}).
        </div>
        <div className="text-xs text-muted-foreground mt-1">
          Check /system/logs?source=plugin_route for the underlying error.
        </div>
      </div>
    );
  }

  if (filters && filters.sites.length === 0) {
    return (
      <div className="bg-card border border-border rounded-lg p-6">
        <div className="text-sm text-foreground">No properties are enabled.</div>
        <div className="text-xs text-muted-foreground mt-1">
          Open the Properties tab and enable at least one Search Console property,
          then run a sync.
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Controls */}
      <div className="bg-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <div
          className="grid gap-3"
          style={{ gridTemplateColumns: "minmax(220px, 2fr) minmax(180px, 1fr)" }}
        >
          <div className="flex flex-col gap-1">
            <label className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Property
            </label>
            <select
              className={INPUT_CLASS}
              value={site}
              onChange={(e) => {
                setSite(e.target.value);
                setPage(0);
              }}
            >
              {(filters?.sites ?? []).map((s) => (
                <option key={s.site_url} value={s.site_url}>
                  {s.site_url}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Search
            </label>
            <input
              className={INPUT_CLASS}
              type="text"
              placeholder={`Filter ${dimensionLabel.toLowerCase()}s…`}
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-2 items-center">
          {(filters?.dimensions ?? []).map((d) => (
            <button
              key={d.value}
              type="button"
              className={buttonClass(d.value === dimension)}
              onClick={() => {
                setDimension(d.value);
                setPage(0);
                if (d.value !== "query") setSegment("all");
              }}
            >
              {d.label}s
            </button>
          ))}

          {dimension === "query" && (
            <>
              <span className="text-xs text-muted-foreground px-2">Show</span>
              {SEGMENTS.map((sg) => (
                <button
                  key={sg.value}
                  type="button"
                  className={buttonClass(sg.value === segment)}
                  onClick={() => {
                    setSegment(sg.value);
                    setPage(0);
                  }}
                >
                  {sg.label}
                </button>
              ))}
            </>
          )}

          {dimension === "page" && sections.length > 0 && (
            <>
              <span className="text-xs text-muted-foreground px-2">Section</span>
              <button
                type="button"
                className={buttonClass(section === null)}
                onClick={() => {
                  setSection(null);
                  setPage(0);
                }}
              >
                All
              </button>
              {sections.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={buttonClass(s.id === section)}
                  onClick={() => {
                    setSection(s.id);
                    setPage(0);
                  }}
                >
                  {s.label}
                </button>
              ))}
            </>
          )}

          <span className="text-xs text-muted-foreground px-2">Last</span>

          {dayPresets.map((d) => (
            <button
              key={d}
              type="button"
              className={buttonClass(d === days)}
              onClick={() => {
                setDays(d);
                setPage(0);
              }}
            >
              {d}d
            </button>
          ))}
        </div>

        {data && (
          // The totals describe the rows currently selected, filter included —
          // saying "in the last N days" while a search is active would claim
          // the search box didn't change them.
          <div className="text-xs text-muted-foreground">
            {fmt(data.totals.clicks)} clicks and {fmt(data.totals.impressions)}{" "}
            impressions across {fmt(total)} {dimensionLabel.toLowerCase()}
            {total === 1 ? "" : "s"}
            {search ? ` matching "${search}"` : ""}
            {dimension === "query" && segment !== "all"
              ? ` (${segment === "branded" ? "branded" : "non-branded"} only)`
              : ""}{" "}
            in the last {days} days.
          </div>
        )}
      </div>

      {/* Results */}
      <div className="bg-card rounded-lg border border-border overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border">
                {COLUMNS.map((col) => {
                  const active = col.key === sort;
                  return (
                    <th
                      key={col.key}
                      className={
                        "px-4 py-2.5 text-xs font-semibold uppercase tracking-wider " +
                        "cursor-pointer transition-colors " +
                        (active ? "text-foreground" : "text-muted-foreground") +
                        " hover:text-foreground " +
                        (col.numeric ? "text-right" : "text-left")
                      }
                      onClick={() => toggleSort(col.key)}
                    >
                      {col.key === "label" ? dimensionLabel : col.label}
                      {active ? (sortDir === "asc" ? " ▲" : " ▼") : ""}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {loading && (
                <tr>
                  <td
                    className="px-4 py-6 text-muted-foreground text-center"
                    colSpan={COLUMNS.length}
                  >
                    Loading…
                  </td>
                </tr>
              )}

              {!loading && error && (
                <tr>
                  <td
                    className="px-4 py-6 text-red-400 text-center"
                    colSpan={COLUMNS.length}
                  >
                    Couldn't load rows ({error}).
                  </td>
                </tr>
              )}

              {!loading && !error && rows.length === 0 && (
                <tr>
                  <td
                    className="px-4 py-6 text-muted-foreground text-center"
                    colSpan={COLUMNS.length}
                  >
                    {search
                      ? `No ${dimensionLabel.toLowerCase()}s match "${search}" in the last ${days} days.`
                      : `No data for this property in the last ${days} days. Try a longer window, or run a sync.`}
                  </td>
                </tr>
              )}

              {!loading &&
                !error &&
                rows.map((row) => (
                  <tr
                    key={row.label}
                    className="hover:bg-secondary/30 transition-colors"
                  >
                    <td
                      className="px-4 py-2.5 text-foreground"
                      style={{
                        maxWidth: "38rem",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                      title={row.label}
                    >
                      {row.label}
                      {row.branded && (
                        <span
                          className="text-xs text-amber-400 border border-amber-500/30 rounded-md"
                          style={{ marginLeft: 8, padding: "1px 6px" }}
                        >
                          brand
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right text-foreground tabular-nums">
                      {fmt(row.clicks)}
                    </td>
                    <td className="px-4 py-2.5 text-right text-foreground tabular-nums">
                      {fmt(row.impressions)}
                    </td>
                    <td className="px-4 py-2.5 text-right text-foreground tabular-nums">
                      {(row.ctr * 100).toFixed(2)}%
                    </td>
                    <td className="px-4 py-2.5 text-right text-foreground tabular-nums">
                      {row.position.toFixed(1)}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between px-4 py-2.5 border-t border-border">
          <div className="text-xs text-muted-foreground">
            {total === 0
              ? "No rows"
              : `Showing ${fmt(firstShown)}–${fmt(lastShown)} of ${fmt(total)}`}
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              className={buttonClass(false)}
              disabled={page === 0 || loading}
              style={page === 0 || loading ? { opacity: 0.5 } : undefined}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
            >
              Previous
            </button>
            <button
              type="button"
              className={buttonClass(false)}
              disabled={lastShown >= total || loading}
              style={lastShown >= total || loading ? { opacity: 0.5 } : undefined}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
