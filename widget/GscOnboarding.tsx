/// <reference path="./nousviz_widget_types.d.ts" />
/**
 * GscOnboarding — the Onboarding tab (v0.10.0).
 *
 * Draws the questions the plugin declares in onboarding.yaml and saves the
 * answers, one question at a time. It knows nothing about Search Console:
 * every label, option, field and suggestion comes from the endpoint, so the
 * same component can serve another plugin's question file unchanged. (The
 * name carries this plugin's prefix only because widget names must be unique
 * across plugins.)
 *
 * After a save the widget re-reads the page rather than patching its own
 * state: the server validates and normalises every answer, and the score and
 * the suggestions depend on what was stored, not on what was typed.
 *
 * Dashboard YAML usage: see dashboards/onboarding.yaml.
 */

import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";

interface Config {
  endpoint: string;
}

interface Option {
  value: string;
  label: string;
  also?: string[];   // what else a person might type for it
}

interface Field {
  id: string;
  label?: string;
  type: "text" | "number" | "date" | "choice";
  required?: boolean;
  options?: Option[];
  max_length?: number;
  min?: number;
}

interface Question {
  id: string;
  section: string;
  label: string;
  help?: string;
  used_for: string;
  weight: number;
  type: "text" | "choice" | "multi" | "list" | "group" | "records" | "linked";
  options?: Option[];
  item?: "url" | "domain" | "code" | "text";
  max_items?: number;
  fields?: Field[];
  max_length?: number;
  href?: string;
  link_label?: string;
}

type Row = Record<string, string | number | null>;
type Answer = string | string[] | Row | Row[] | null;

interface Suggestion {
  value: string | Row;
  label: string;
  why?: string;
}

interface Payload {
  title: string;
  intro: string;
  questions: Question[];
  site_url: string | null;
  sites: string[];
  answers: Record<string, Answer>;
  suggestions: Record<string, Suggestion[]>;
  score: { score: number; answered: number; questions: number };
  goal: {
    metric_label?: string;
    target: number;
    by?: string | null;
    now: number | null;
    share: number | null;
    note?: string;
  } | null;
  brief: string;
  alerts?: Array<{ id: string; label: string; description: string; ready: boolean; waiting_for: string[] }>;
  alerts_href?: string;
}

const PANEL = "bg-card border border-border rounded-lg p-4 flex flex-col gap-3";
const HEADING = "text-sm font-semibold text-foreground";
const SMALL = "text-xs text-muted-foreground";
const LABEL = "text-xs font-medium uppercase tracking-wider text-muted-foreground";
const INPUT =
  "w-full h-9 px-3 rounded-md bg-background border border-border text-sm " +
  "text-foreground placeholder:text-muted-foreground " +
  "focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow";

function buttonClass(active: boolean): string {
  const base =
    "h-9 px-3 rounded-md border text-sm transition-colors " +
    "focus:outline-none focus:ring-2 focus:ring-primary/50";
  return active
    ? `${base} bg-primary/20 border-primary/40 text-foreground`
    : `${base} bg-background border-border text-muted-foreground hover:bg-secondary/30 hover:text-foreground`;
}

const PLACEHOLDER: Record<string, string> = {
  url: "/guides/your-page",
  domain: "example.com",
  code: "Type a country, for example Canada",
  text: "",
};

// Lower case, no accents: "turk" finds Türkiye.
const plain = (text: string): string => text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

/** Up to `limit` choices matching what was typed: an exact code or other
 *  spelling first ("uk" is the United Kingdom before it is Ukraine), then
 *  names that start with it, then other spellings that do, then names with
 *  a word that starts with it. */
function matching(options: Option[], typed: string, taken: string[], limit: number): Option[] {
  const q = plain(typed);
  if (!q) return [];
  const open = options.filter((o) => !taken.includes(String(o.value)));
  const tests: Array<(o: Option) => boolean> = [
    (o) => String(o.value).toLowerCase() === q || (o.also ?? []).includes(q) || plain(String(o.label)) === q,
    (o) => plain(String(o.label)).startsWith(q),
    (o) => q.length >= 3 && (o.also ?? []).some((a) => a.startsWith(q)),
    (o) => plain(String(o.label)).split(/[^a-z0-9]+/).some((word) => word.startsWith(q)),
  ];
  const found: Option[] = [];
  for (const test of tests) for (const o of open) if (!found.includes(o) && test(o)) found.push(o);
  return found.slice(0, limit);
}

const same = (a: unknown, b: unknown): boolean => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

function emptyFor(q: Question): Answer {
  if (q.type === "multi" || q.type === "list" || q.type === "records") return [];
  if (q.type === "group") return {};
  return "";
}

function Meter({ share }: { share: number }) {
  const width = Math.max(0, Math.min(1, share)) * 100;
  return (
    <div style={{ position: "relative", height: 8, flex: 1, minWidth: 80 }}>
      <div className="text-muted-foreground rounded-md"
        style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, background: "currentColor", opacity: 0.18 }} />
      <div className="text-primary rounded-md"
        style={{ position: "absolute", top: 0, bottom: 0, left: 0, width: `${width}%`, background: "currentColor" }} />
    </div>
  );
}

// ── One field of a group or a record ────────────────────────────────────────

function FieldInput({ field, value, onChange, id }: {
  field: Field;
  value: string | number | null | undefined;
  onChange: (v: string) => void;
  id: string;
}) {
  const shown = value === null || value === undefined ? "" : String(value);
  if (field.type === "choice") {
    return (
      <select id={id} className={INPUT} value={shown} onChange={(e) => onChange(e.target.value)}>
        <option value="">choose…</option>
        {(field.options ?? []).map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    );
  }
  return (
    <input id={id} className={INPUT} value={shown} onChange={(e) => onChange(e.target.value)}
      type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"}
      min={field.type === "number" ? field.min : undefined}
      maxLength={field.type === "text" ? field.max_length ?? 200 : undefined} />
  );
}

// ── One question ────────────────────────────────────────────────────────────

function QuestionCard({ question, stored, suggestions, onSave }: {
  question: Question;
  stored: Answer | undefined;
  suggestions: Suggestion[];
  onSave: (value: Answer) => Promise<void>;
}) {
  const [draft, setDraft] = useState<Answer>(stored ?? emptyFor(question));
  const [adding, setAdding] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // When the stored answer changes (a save, or another website), start again from it.
  const storedKey = JSON.stringify(stored ?? null);
  useEffect(() => {
    setDraft(stored ?? emptyFor(question));
    setAdding("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storedKey, question.id]);

  const answered = stored !== undefined && stored !== null;
  const dirty = !same(draft, stored ?? emptyFor(question));
  const base = `onb-${question.id}`;

  const save = (value: Answer) => {
    setSaving(true);
    setMessage(null);
    onSave(value)
      .then(() => setMessage({ ok: true, text: "Saved." }))
      .catch((e: Error) => setMessage({ ok: false, text: e.message }))
      .finally(() => setSaving(false));
  };

  let body: ReactNode = null;

  if (question.type === "linked") {
    body = (
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-foreground" style={{ overflowWrap: "anywhere" }}>
          {answered ? String(stored) : <span className="text-muted-foreground">Not set yet.</span>}
        </span>
        {question.href && (
          <a className="text-sm text-primary" href={question.href}>{question.link_label ?? "Open"}</a>
        )}
      </div>
    );
  } else if (question.type === "text") {
    body = (
      <textarea id={base} aria-label={question.label} rows={3} maxLength={question.max_length ?? 500}
        className="w-full px-3 rounded-md bg-background border border-border text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50 transition-shadow"
        style={{ paddingTop: 8, paddingBottom: 8, resize: "vertical" }}
        value={String(draft ?? "")} onChange={(e) => setDraft(e.target.value)} />
    );
  } else if (question.type === "choice") {
    body = (
      <select id={base} aria-label={question.label} className={INPUT} value={String(draft ?? "")}
        onChange={(e) => setDraft(e.target.value)} style={{ maxWidth: 420 }}>
        <option value="">choose…</option>
        {(question.options ?? []).map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    );
  } else if (question.type === "multi") {
    const picked = Array.isArray(draft) ? (draft as string[]) : [];
    body = (
      <div className="flex flex-wrap gap-2">
        {(question.options ?? []).map((o) => {
          const on = picked.includes(o.value);
          return (
            <button key={o.value} type="button" aria-pressed={on} className={buttonClass(on)}
              onClick={() => setDraft(on ? picked.filter((v) => v !== o.value) : [...picked, o.value])}>
              {o.label}
            </button>
          );
        })}
      </div>
    );
  } else if (question.type === "list") {
    const items = Array.isArray(draft) ? (draft as string[]) : [];
    const add = (value: string) => {
      const v = value.trim();
      if (v && !items.includes(v)) setDraft([...items, v]);
      setAdding("");
    };
    const open = suggestions.filter((s) => typeof s.value === "string" && !items.includes(s.value));
    // A list of codes is picked from the choices the endpoint sends, never
    // typed in: what is typed only searches them.
    const choices = question.item === "code" ? (question.options ?? []) : null;
    const named = (item: string): string =>
      String(choices?.find((o) => String(o.value) === item)?.label ?? (choices ? item.toUpperCase() : item));
    const limit = question.max_items ?? 0;
    const full = limit > 0 && items.length >= limit;
    const found = choices ? matching(choices, adding, items, 8) : [];
    const take = (value: string) => { if (!full) add(value); };
    body = (
      <div className="flex flex-col gap-2">
        {items.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {items.map((item) => (
              <span key={item} className="bg-background border border-border rounded-md text-sm text-foreground flex items-center"
                title={choices ? item.toUpperCase() : undefined}
                style={{ paddingLeft: 10, height: 32, gap: 4, maxWidth: "100%" }}>
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{named(item)}</span>
                <button type="button" aria-label={`Remove ${named(item)}`} className="text-muted-foreground hover:text-foreground"
                  style={{ width: 28, height: 30 }} onClick={() => setDraft(items.filter((i) => i !== item))}>
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
        {choices ? (
          <div className="flex flex-col gap-2">
            <div className="flex gap-2 items-center" style={{ maxWidth: 480 }}>
              <input id={base} aria-label={`Find a country to add to: ${question.label}`} className={INPUT} type="text"
                autoComplete="off" disabled={full}
                placeholder={full ? `That is all ${limit}. Remove one to add another.` : PLACEHOLDER.code} value={adding}
                onChange={(e) => setAdding(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") { e.preventDefault(); if (found.length > 0) take(String(found[0].value)); }
                  if (e.key === "Escape") setAdding("");
                }} />
              {limit > 0 && <span className={SMALL} style={{ whiteSpace: "nowrap" }}>{items.length} of {limit}</span>}
            </div>
            {adding.trim() !== "" && !full && (
              found.length > 0 ? (
                <div className="flex flex-wrap gap-2" role="listbox" aria-label="Matching countries">
                  {found.map((o, n) => (
                    <button key={String(o.value)} type="button" role="option" aria-selected={n === 0}
                      className={buttonClass(n === 0)} title={n === 0 ? "Enter adds this one" : undefined}
                      onClick={() => take(String(o.value))}>
                      + {o.label} <span className="text-muted-foreground">· {String(o.value).toUpperCase()}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className={SMALL}>No country matches “{adding.trim()}”. Try the start of its name.</div>
              )
            )}
          </div>
        ) : (
          <div className="flex gap-2" style={{ maxWidth: 480 }}>
            <input id={base} aria-label={`Add to: ${question.label}`} className={INPUT} type="text"
              placeholder={PLACEHOLDER[question.item ?? "text"]} value={adding}
              onChange={(e) => setAdding(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(adding); } }} />
            <button type="button" className={buttonClass(false)} disabled={!adding.trim()} onClick={() => add(adding)}>Add</button>
          </div>
        )}
        {open.length > 0 && !full && (
          <div className="flex flex-col gap-1">
            <div className={SMALL}>Suggested from your data. Click to add.</div>
            <div className="flex flex-wrap gap-2">
              {open.map((s) => (
                <button key={String(s.value)} type="button" className={buttonClass(false)} title={s.why}
                  onClick={() => take(String(s.value))} style={{ height: "auto", minHeight: 36, paddingTop: 4, paddingBottom: 4, textAlign: "left" }}>
                  + {s.label}{s.why ? <span className="text-muted-foreground"> · {s.why}</span> : null}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  } else if (question.type === "group") {
    const row = (draft && !Array.isArray(draft) && typeof draft === "object" ? draft : {}) as Row;
    body = (
      <div className="flex flex-wrap gap-3 items-end">
        {(question.fields ?? []).map((f) => (
          <div key={f.id} className="flex flex-col gap-1" style={{ flex: "1 1 180px", maxWidth: 320 }}>
            <label htmlFor={`${base}-${f.id}`} className={LABEL}>{f.label ?? f.id}</label>
            <FieldInput id={`${base}-${f.id}`} field={f} value={row[f.id]} onChange={(v) => setDraft({ ...row, [f.id]: v })} />
          </div>
        ))}
      </div>
    );
  } else if (question.type === "records") {
    const rows = Array.isArray(draft) ? (draft as Row[]) : [];
    const fields = question.fields ?? [];
    const set = (i: number, id: string, v: string) => setDraft(rows.map((r, n) => (n === i ? { ...r, [id]: v } : r)));
    const blank = (): Row => Object.fromEntries(fields.map((f) => [f.id, ""]));
    const open = suggestions.filter((s) => typeof s.value === "object");
    body = (
      <div className="flex flex-col gap-2">
        {rows.map((r, i) => (
          <div key={i} className="flex flex-wrap gap-2 items-end">
            {fields.map((f) => (
              <div key={f.id} className="flex flex-col gap-1"
                style={{ flex: f.type === "date" ? "0 1 160px" : "2 1 200px", minWidth: 0 }}>
                <label htmlFor={`${base}-${i}-${f.id}`} className={LABEL}>{f.label ?? f.id}</label>
                <FieldInput id={`${base}-${i}-${f.id}`} field={f} value={r[f.id]} onChange={(v) => set(i, f.id, v)} />
              </div>
            ))}
            <button type="button" className={buttonClass(false)} onClick={() => setDraft(rows.filter((_r, n) => n !== i))}>
              Remove
            </button>
          </div>
        ))}
        <div>
          <button type="button" className={buttonClass(false)} onClick={() => setDraft([...rows, blank()])}>Add a row</button>
        </div>
        {open.length > 0 && (
          <div className="flex flex-col gap-1">
            <div className={SMALL}>Found in your data. Click one to add it, then say what happened.</div>
            <div className="flex flex-col gap-2">
              {open.map((s) => (
                <button key={s.label} type="button" className={buttonClass(false)}
                  style={{ height: "auto", minHeight: 36, paddingTop: 6, paddingBottom: 6, textAlign: "left" }}
                  onClick={() => setDraft([...rows, { ...blank(), ...(s.value as Row) }])}>
                  + {s.label}{s.why ? <span className="text-muted-foreground"> · {s.why}</span> : null}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="border-t border-border flex flex-col gap-2" style={{ paddingTop: 16 }}>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="text-sm font-semibold text-foreground">{question.label}</div>
        <div className={`text-xs tabular-nums ${answered ? "text-green-400" : "text-muted-foreground"}`}>
          {answered ? `Answered · ${question.weight} of ${question.weight}` : `Not answered · worth ${question.weight}`}
        </div>
      </div>
      {question.help && <div className={SMALL}>{question.help}</div>}
      {body}
      <div className="flex flex-wrap items-center gap-3">
        {question.type !== "linked" && (
          <>
            <button type="button" disabled={saving || !dirty} onClick={() => save(draft)}
              className="h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground hover:bg-primary/20 focus:outline-none focus:ring-2 focus:ring-primary/50"
              style={saving || !dirty ? { opacity: 0.5 } : undefined}>
              {saving ? "Saving…" : "Save"}
            </button>
            {answered && (
              <button type="button" className={buttonClass(false)} disabled={saving} onClick={() => save(emptyFor(question))}>
                Clear
              </button>
            )}
          </>
        )}
        {message && !dirty && (
          <span className={`text-xs ${message.ok ? "text-green-400" : "text-red-400"}`} role="status">{message.text}</span>
        )}
        {message && dirty && !message.ok && <span className="text-xs text-red-400" role="status">{message.text}</span>}
        <span className={SMALL} style={{ flex: "1 1 240px" }}>Used for: {question.used_for}</span>
      </div>
    </div>
  );
}

// ── Widget ──────────────────────────────────────────────────────────────────

export default function GscOnboarding(props: CustomWidgetProps) {
  const config = props.config as unknown as Config;

  const [site, setSite] = useState<string>("");
  const [data, setData] = useState<Payload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const sdk = window.NousViz.widgets;
  const fmt = sdk.formatNumber;

  const load = useCallback(
    (which: string) => {
      const query = which ? `?site_url=${encodeURIComponent(which)}` : "";
      return sdk
        .apiFetch(`${config.endpoint}${query}`)
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
        .then((payload: Payload) => {
          setData(payload);
          setError(null);
          if (payload.site_url && payload.site_url !== which) setSite(payload.site_url);
        })
        .catch((e: Error) => setError(e.message))
        .finally(() => setLoading(false));
    },
    [config.endpoint, sdk],
  );

  useEffect(() => {
    setLoading(true);
    void load(site);
  }, [site, load]);

  const save = (questionId: string, value: Answer): Promise<void> =>
    sdk
      .apiFetch(config.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ site_url: data?.site_url, question_id: questionId, value }),
      })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        // A 400 carries a sentence written for the owner; show it as it is.
        if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
      })
      .then(() => load(data?.site_url ?? ""));

  if (loading && !data) {
    return <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">Loading…</div>;
  }
  if (error && !data) {
    return (
      <div className="bg-card border border-red-500/30 rounded-lg p-4 text-sm text-red-400">
        Couldn't load onboarding ({error}). Check /system/logs?source=plugin_route.
      </div>
    );
  }
  if (!data) return null;

  const sections: Array<{ name: string; questions: Question[] }> = [];
  for (const q of data.questions) {
    const last = sections[sections.length - 1];
    if (last && last.name === q.section) last.questions.push(q);
    else sections.push({ name: q.section, questions: [q] });
  }
  const goal = data.goal;

  return (
    <div className="flex flex-col gap-4">
      <div className={PANEL}>
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1" style={{ minWidth: 240, flex: "1 1 240px" }}>
            <label htmlFor="onb-site" className={LABEL}>Website</label>
            <select id="onb-site" className={INPUT} value={data.site_url ?? ""} onChange={(e) => setSite(e.target.value)}>
              {data.sites.length === 0 && <option value="">no websites enabled</option>}
              {data.sites.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1" style={{ flex: "2 1 320px" }}>
            <div className="flex items-baseline justify-between gap-3">
              <span className={HEADING}>{data.title}</span>
              <span className="text-sm text-foreground tabular-nums">
                <span className="font-semibold">{data.score.score}</span>
                <span className="text-muted-foreground"> of 100 · {data.score.answered} of {data.score.questions} answered</span>
              </span>
            </div>
            <div className="flex items-center gap-3"><Meter share={data.score.score / 100} /></div>
          </div>
        </div>
        <div className={SMALL}>{data.intro}</div>
        {error && <div className="text-xs text-red-400">Couldn't refresh ({error}).</div>}
        {goal && (
          <div className="flex flex-wrap items-center gap-3 border-t border-border" style={{ paddingTop: 12 }}>
            <span className="text-sm text-foreground">
              Goal: {fmt(goal.target)} {goal.metric_label ?? ""} per 30 days{goal.by ? ` by ${goal.by}` : ""}.
              {goal.now !== null ? ` Now ${fmt(goal.now)}${goal.share !== null ? `, ${(goal.share * 100).toFixed(0)}% there` : ""}.` : ""}
            </span>
            {goal.share !== null && <Meter share={goal.share} />}
            {goal.note && <span className={SMALL}>{goal.note}</span>}
          </div>
        )}
      </div>

      {data.site_url === null ? (
        <div className="bg-card border border-border rounded-lg p-6 text-sm text-muted-foreground">
          Switch on a website on the Properties tab first. Onboarding is answered per website.
        </div>
      ) : (
        <>
          {sections.map((section) => (
            <div key={section.name} className={PANEL}>
              <div className={HEADING}>{section.name}</div>
              {section.questions.map((q) => (
                <QuestionCard key={`${data.site_url}-${q.id}`} question={q} stored={data.answers[q.id]}
                  suggestions={data.suggestions[q.id] ?? []} onSave={(value) => save(q.id, value)} />
              ))}
            </div>
          ))}

          {data.alerts && data.alerts.length > 0 && (
            <div className={PANEL}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className={HEADING}>Alerts you can switch on</div>
                <a href={data.alerts_href ?? "/alerts"}
                  className="h-9 px-3 rounded-md border border-primary/40 bg-primary/20 text-sm text-foreground flex items-center">
                  Open Alerts
                </a>
              </div>
              <div className={SMALL}>
                Ready-made for this plugin. In Alerts, choose New alert, pick one, then set how big a move you
                want to hear about, how often to check and where to send it. This page cannot see which ones
                you have switched on.
              </div>
              {data.alerts.map((a) => (
                <div key={a.id} className="border-t border-border flex flex-col gap-1" style={{ paddingTop: 12 }}>
                  <div className="flex flex-wrap items-baseline justify-between gap-3">
                    <span className="text-sm font-semibold text-foreground">{a.label}</span>
                    <span className={`text-xs ${a.ready ? "text-green-400" : "text-amber-400"}`}>
                      {a.ready ? "Ready" : `Waiting for: ${a.waiting_for.join(" ")}`}
                    </span>
                  </div>
                  <div className={SMALL}>{a.description}</div>
                </div>
              ))}
            </div>
          )}

          <div className={PANEL}>
            <div className={HEADING}>What an agent reads first</div>
            <div className={SMALL}>
              Built from your answers. An agent working on this website loads this before it looks at any number.
            </div>
            <pre className="bg-background border border-border rounded-md text-sm text-foreground"
              style={{ margin: 0, padding: 12, whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontFamily: "inherit", lineHeight: 1.5 }}>
              {data.brief}
            </pre>
          </div>
        </>
      )}
    </div>
  );
}
