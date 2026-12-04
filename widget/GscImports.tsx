/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscImports — drag-and-drop importer for Search Console's UI-only exports.
 *
 * Google exports the Generative AI, Crawl stats and Coverage reports as zips
 * of CSVs and Latest links as a bare CSV; this widget takes either, exactly
 * as downloaded. The file goes to POST /import as base64 JSON; the server
 * detects the report kind from the file's own content and upserts by the
 * dates inside the rows, so re-importing overlapping ranges is safe.
 *
 * The property dropdown is the one real decision: the server suggests a
 * property from the filename (GET /imports?guess=<name>) but never trusts
 * it — the operator confirms before import.
 *
 * Dashboard YAML usage: see dashboards/imports.yaml.
 */

import { useCallback, useEffect, useRef, useState } from "react";

interface Config {
  endpoint: string;          // POST /import
  overview_endpoint: string; // GET /imports
}

interface ImportRow {
  id: number;
  site_url: string;
  kind: string;
  filename: string;
  rows_imported: number;
  date_min: string | null;
  date_max: string | null;
  imported_at: string;
}

interface Overview {
  imports: ImportRow[];
  sites: string[];
  suggested_site?: string | null;
}

const KIND_LABELS: Record<string, string> = {
  genai: "Generative AI",
  crawl: "Crawl stats",
  coverage: "Page indexing",
  links: "Latest links",
};

const SELECT_CLASS =
  "h-9 px-3 rounded-md bg-background border border-border text-sm " +
  "text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50";

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result || "");
      resolve(url.slice(url.indexOf(",") + 1)); // strip data:...;base64,
    };
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
}

export default function GscImports(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;
  const sdk = window.NousViz.widgets;

  const [overview, setOverview] = useState<Overview | null>(null);
  const [site, setSite] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => {
    sdk
      .apiFetch(config.overview_endpoint)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((body: Overview) => {
        setOverview(body);
        setSite((s) => s || body.sites[0] || "");
      })
      .catch((e: Error) => setMessage({ ok: false, text: e.message }));
  }, [config.overview_endpoint, sdk]);

  useEffect(refresh, [refresh]);

  const handleFiles = useCallback(
    async (files: FileList | File[]) => {
      if (busy || !files.length) return;
      setBusy(true);
      setMessage(null);
      try {
        for (const file of Array.from(files)) {
          // Ask the server which property the filename suggests.
          const guessRes = await sdk.apiFetch(
            `${config.overview_endpoint}?guess=${encodeURIComponent(file.name)}`,
          );
          const guessBody: Overview = guessRes.ok ? await guessRes.json() : { imports: [], sites: [] };
          const target =
            guessBody.suggested_site && guessBody.suggested_site === site
              ? site
              : guessBody.suggested_site && guessBody.sites.includes(guessBody.suggested_site)
                ? guessBody.suggested_site
                : site;
          if (guessBody.suggested_site && guessBody.suggested_site !== site) {
            setSite(guessBody.suggested_site);
          }
          if (!target) throw new Error("Pick a property first.");

          const content_b64 = await fileToBase64(file);
          const res = await sdk.apiFetch(config.endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ site_url: target, filename: file.name, content_b64 }),
          });
          const body = await res.json();
          if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
          setMessage({ ok: true, text: `${body.toast} → ${target}` });
        }
        refresh();
      } catch (e) {
        setMessage({ ok: false, text: (e as Error).message });
      } finally {
        setBusy(false);
      }
    },
    [busy, site, config.endpoint, config.overview_endpoint, sdk, refresh],
  );

  if (overview && overview.sites.length === 0) {
    return (
      <div className="p-4 text-sm text-muted-foreground">
        No enabled properties yet — connect the service account on the
        Settings tab and run <span className="text-foreground">Test connection</span>,
        then come back here to import Search Console&apos;s UI exports.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <label className="text-sm text-muted-foreground">Import into</label>
        <select className={SELECT_CLASS} value={site} onChange={(e) => setSite(e.target.value)}>
          {(overview?.sites ?? []).map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <span className="text-xs text-muted-foreground">
          the filename pre-selects this when it names the property
        </span>
      </div>

      <div
        role="button"
        tabIndex={0}
        aria-label="Drop Search Console export files here, or press Enter to choose files"
        onClick={() => fileInput.current?.click()}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") fileInput.current?.click(); }}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={
          "rounded-md border-2 border-dashed p-8 text-center cursor-pointer transition-colors " +
          (dragOver ? "border-primary bg-primary/10" : "border-border hover:border-primary/50")
        }
      >
        <input
          ref={fileInput}
          type="file"
          multiple
          accept=".zip,.csv"
          className="hidden"
          onChange={(e) => { if (e.target.files) handleFiles(e.target.files); e.target.value = ""; }}
        />
        <p className="text-sm text-foreground">
          {busy ? "Importing…" : "Drop Search Console exports here (zip or CSV), or click to choose"}
        </p>
        <p className="mt-2 text-xs text-muted-foreground">
          Generative AI features · Crawl stats · Page indexing · Latest links —
          exactly as Google exports them. Dates are read from the rows, so
          overlapping re-imports de-duplicate.
        </p>
      </div>

      {message && (
        <div className={"text-sm " + (message.ok ? "text-green-400" : "text-red-400")}>
          {message.text}
        </div>
      )}

      <div>
        <h3 className="text-sm text-muted-foreground mb-2">Recent imports</h3>
        {(overview?.imports ?? []).length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nothing imported yet. Monthly habit that works: export the
            Generative AI report (“Last 3 months”) on the 1st, drop it here.
          </p>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-muted-foreground border-b border-border">
                <th className="py-2 pr-3">When</th>
                <th className="py-2 pr-3">Report</th>
                <th className="py-2 pr-3">Property</th>
                <th className="py-2 pr-3">File</th>
                <th className="py-2 pr-3 text-right">Rows</th>
                <th className="py-2">Covers</th>
              </tr>
            </thead>
            <tbody>
              {(overview?.imports ?? []).map((row) => (
                <tr key={row.id} className="border-b border-border/50">
                  <td className="py-2 pr-3 whitespace-nowrap">{row.imported_at}</td>
                  <td className="py-2 pr-3">{KIND_LABELS[row.kind] ?? row.kind}</td>
                  <td className="py-2 pr-3">{row.site_url}</td>
                  <td className="py-2 pr-3 break-all">{row.filename}</td>
                  <td className="py-2 pr-3 text-right font-mono">{row.rows_imported}</td>
                  <td className="py-2 whitespace-nowrap">
                    {row.date_min ? `${row.date_min} → ${row.date_max}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
