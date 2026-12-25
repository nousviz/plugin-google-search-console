"""
src/google_search_console_onboarding.py — the Onboarding tab.

Two halves, kept apart on purpose.

THE ENGINE (first half) reads onboarding.yaml, validates an answer by its
declared type, stores it, scores how much is answered and assembles the
brief. It knows nothing about Search Console. It is written so that it could
move into the SDK and serve any plugin that ships an onboarding.yaml; the
only things it needs from a plugin are a table name and the two registries
below.

THIS PLUGIN'S PART (second half) fills those registries: suggesters that
pre-fill answers from stored data, the one question answered elsewhere in the
plugin (brand terms), and progress against the goal.

Reference: PLAN.md "v0.10.0".
"""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any, Callable

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import get_pg_conn, DictCursor

from google_search_console_countries import country_name, country_options, find_country

# ═════════════════════════════════════════════════════════════════════════════
# THE ENGINE — nothing below this line, down to the next banner, is specific
# to Search Console.
# ═════════════════════════════════════════════════════════════════════════════

QUESTIONS_FILE = Path(__file__).resolve().parent.parent / "onboarding.yaml"
ALERTS_FILE = Path(__file__).resolve().parent.parent / "alerts.yaml"
ALERTS_HREF = "/alerts"             # core's Alerts page, where a ready-made alert is switched on
TABLE = "gsc_onboarding"            # the only name the engine takes from the plugin
SCOPE_COLUMN = "site_url"           # what one set of answers belongs to

QUESTION_TYPES = ("text", "choice", "multi", "list", "group", "records", "linked")
FIELD_TYPES = ("text", "number", "date", "choice")
ITEM_KINDS = ("url", "domain", "code", "text")
_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")

# Filled by the plugin's part: name -> function(cur, scope) -> list of
# suggestions, and question id -> function(cur, scope) -> value or None.
SUGGESTERS: dict[str, Callable[[Any, str], list[dict[str, Any]]]] = {}
LINKED: dict[str, Callable[[Any, str], Any]] = {}


class OnboardingError(ValueError):
    """An answer cannot be saved. The message is shown to the owner."""


_definition_cache: dict[str, Any] = {}


def load_definition(path: Path | None = None) -> dict[str, Any]:
    """The question file, checked. Raises ValueError naming what is wrong."""
    path = path or QUESTIONS_FILE
    stamp = (str(path), path.stat().st_mtime)
    if _definition_cache.get("stamp") == stamp:
        return _definition_cache["value"]
    raw = yaml.safe_load(path.read_text()) or {}
    questions = raw.get("questions") or []
    seen: set[str] = set()
    for q in questions:
        qid = str(q.get("id") or "")
        if not _IDENT.match(qid) or qid in seen:
            raise ValueError(f"onboarding.yaml: bad or repeated id '{qid}'")
        seen.add(qid)
        if q.get("type") not in QUESTION_TYPES:
            raise ValueError(f"onboarding.yaml: {qid}: unknown type '{q.get('type')}'")
        for key in ("label", "used_for", "section"):
            if not str(q.get(key) or "").strip():
                raise ValueError(f"onboarding.yaml: {qid}: needs {key}")
        if q["type"] in ("choice", "multi") and not q.get("options"):
            raise ValueError(f"onboarding.yaml: {qid}: needs options")
        if q["type"] == "list" and q.get("item", "text") not in ITEM_KINDS:
            raise ValueError(f"onboarding.yaml: {qid}: unknown item '{q.get('item')}'")
        if q["type"] == "list" and q.get("item") == "code":
            q["options"] = country_options()    # what the box offers to pick from
        if q["type"] in ("group", "records"):
            fields = q.get("fields") or []
            if not fields:
                raise ValueError(f"onboarding.yaml: {qid}: needs fields")
            for f in fields:
                if not _IDENT.match(str(f.get("id") or "")) or f.get("type") not in FIELD_TYPES:
                    raise ValueError(f"onboarding.yaml: {qid}: bad field {f.get('id')!r}")
                if f["type"] == "choice" and not f.get("options"):
                    raise ValueError(f"onboarding.yaml: {qid}.{f['id']}: needs options")
    total = sum(int(q.get("weight") or 0) for q in questions)
    if questions and total != 100:
        raise ValueError(f"onboarding.yaml: weights add to {total}, not 100")
    needs = raw.get("alert_needs") or {}
    for alert_id, wanted in needs.items():
        unknown = [w for w in (wanted or []) if w not in seen]
        if unknown:
            raise ValueError(f"onboarding.yaml: alert_needs.{alert_id}: unknown question {unknown[0]!r}")
    value = {"version": raw.get("version", 1), "title": raw.get("title", "Onboarding"),
             "intro": raw.get("intro", ""), "questions": questions, "alert_needs": needs}
    _definition_cache.update(stamp=stamp, value=value)
    return value


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value if value is not None else "").split())[:limit]


def _option_values(options: list[Any]) -> list[str]:
    return [str(o["value"] if isinstance(o, dict) else o) for o in options]


def _clean_field(field: dict[str, Any], value: Any, where: str) -> Any:
    """One field of a group or a record. Returns None for "left empty"."""
    label = field.get("label") or field["id"]
    if value is None or (isinstance(value, str) and not value.strip()):
        if field.get("required"):
            raise OnboardingError(f"{where}{label} is needed.")
        return None
    kind = field["type"]
    if kind == "text":
        return _clean_text(value, int(field.get("max_length") or 200)) or None
    if kind == "number":
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise OnboardingError(f"{where}{label} has to be a number.") from None
        if number != number or number in (float("inf"), float("-inf")):
            raise OnboardingError(f"{where}{label} has to be a number.")
        if "min" in field and number < float(field["min"]):
            raise OnboardingError(f"{where}{label} has to be at least {field['min']}.")
        if "max" in field and number > float(field["max"]):
            raise OnboardingError(f"{where}{label} has to be at most {field['max']}.")
        return int(number) if number == int(number) else round(number, 4)
    if kind == "date":
        try:
            return dt.date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            raise OnboardingError(f"{where}{label} has to be a date, as YYYY-MM-DD.") from None
    if kind == "choice":
        if str(value) not in _option_values(field["options"]):
            raise OnboardingError(f"{where}{label}: pick one from the list.")
        return str(value)
    raise OnboardingError(f"{where}{label} cannot be saved.")


def _clean_item(kind: str, value: Any) -> str | None:
    text = _clean_text(value, 500)
    if not text:
        return None
    if kind == "domain":
        host = re.sub(r"^https?://", "", text.lower()).split("/")[0].split(":")[0]
        host = host[4:] if host.startswith("www.") else host
        if not _DOMAIN.match(host):
            raise OnboardingError(f"'{text[:60]}' is not a domain. Give it like example.com.")
        return host
    if kind == "url":
        if not (text.startswith("/") or text.lower().startswith(("http://", "https://"))):
            raise OnboardingError(f"'{text[:60]}' has to be a path starting with / or a full address.")
        return text
    if kind == "code":
        # Stored as the three-letter code the data uses, whatever was given:
        # a name, or a code of either length.
        code = find_country(text)
        if code is None:
            raise OnboardingError(f"'{text[:40]}' is not a country we know. Pick it from the list.")
        return code
    return text[:200]


def validate_answer(question: dict[str, Any], value: Any) -> Any:
    """The answer in the shape it is stored in, or None when it is empty.

    Raises OnboardingError with a sentence for the owner. None means "clear
    the answer": an empty answer is never stored.
    """
    kind = question["type"]
    if kind == "linked":
        raise OnboardingError("This one is answered on another tab.")
    if kind == "text":
        return _clean_text(value, int(question.get("max_length") or 500)) or None
    if kind == "choice":
        if value in (None, ""):
            return None
        if str(value) not in _option_values(question["options"]):
            raise OnboardingError("Pick one from the list.")
        return str(value)
    if kind == "multi":
        if not isinstance(value, list):
            raise OnboardingError("Pick from the list.")
        allowed = _option_values(question["options"])
        if any(str(v) not in allowed for v in value):
            raise OnboardingError("Pick from the list.")
        picked = [v for v in allowed if v in {str(x) for x in value}]   # file order, no repeats
        return picked or None
    if kind == "list":
        if not isinstance(value, list):
            raise OnboardingError("Give a list.")
        items: list[str] = []
        for raw in value:
            item = _clean_item(question.get("item", "text"), raw)
            if item and item not in items:
                items.append(item)
        limit = int(question.get("max_items") or 50)
        if len(items) > limit:
            raise OnboardingError(f"At most {limit} here.")
        return items or None
    if kind == "group":
        if not isinstance(value, dict):
            raise OnboardingError("Fill in the fields.")
        if all(value.get(f["id"]) in (None, "") for f in question["fields"]):
            return None
        return {f["id"]: _clean_field(f, value.get(f["id"]), "") for f in question["fields"]}
    if kind == "records":
        if not isinstance(value, list):
            raise OnboardingError("Give a list of rows.")
        rows = []
        for n, raw in enumerate(value, start=1):
            if not isinstance(raw, dict) or all(raw.get(f["id"]) in (None, "") for f in question["fields"]):
                continue
            rows.append({f["id"]: _clean_field(f, raw.get(f["id"]), f"Row {n}: ") for f in question["fields"]})
        limit = int(question.get("max_items") or 50)
        if len(rows) > limit:
            raise OnboardingError(f"At most {limit} rows here.")
        dated = [f["id"] for f in question["fields"] if f["type"] == "date"]
        if dated:
            rows.sort(key=lambda r: r.get(dated[0]) or "")
        return rows or None
    raise OnboardingError("This question cannot be answered here.")


def question_by_id(question_id: str) -> dict[str, Any]:
    for q in load_definition()["questions"]:
        if q["id"] == question_id:
            return q
    raise OnboardingError("That question is not part of onboarding.")


def read_answers(cur: Any, scope: str) -> dict[str, Any]:
    """Stored answers for one scope, plus the ones answered elsewhere."""
    cur.execute(f"SELECT question_id, value FROM {TABLE} WHERE {SCOPE_COLUMN} = %s", (scope,))
    # The driver hands a jsonb value back already decoded, so a string here is
    # a text answer, not JSON waiting to be parsed.
    answers: dict[str, Any] = {row["question_id"]: row["value"] for row in cur.fetchall()}
    known = {q["id"] for q in load_definition()["questions"]}
    answers = {k: v for k, v in answers.items() if k in known}   # a retired question is ignored
    for question_id, resolver in LINKED.items():
        value = resolver(cur, scope)
        if value not in (None, "", []):
            answers[question_id] = value
    return answers


def save_answer(scope: str, question_id: str, value: Any) -> dict[str, Any]:
    """Validate and store one answer. An empty answer removes the row."""
    question = question_by_id(question_id)
    cleaned = validate_answer(question, value)
    with get_pg_conn() as conn:
        cur = conn.cursor()
        if cleaned is None:
            cur.execute(f"DELETE FROM {TABLE} WHERE {SCOPE_COLUMN} = %s AND question_id = %s", (scope, question_id))
        else:
            cur.execute(
                f"""
                INSERT INTO {TABLE} ({SCOPE_COLUMN}, question_id, value, updated_at)
                VALUES (%s, %s, %s::jsonb, now())
                ON CONFLICT ({SCOPE_COLUMN}, question_id) DO UPDATE
                SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                """,
                (scope, question_id, json.dumps(cleaned)),
            )
        conn.commit()
    return {"question_id": question_id, "value": cleaned, "answered": cleaned is not None}


def score(answers: dict[str, Any]) -> dict[str, Any]:
    """How much of onboarding is answered, by the weights in the file."""
    questions = load_definition()["questions"]
    got = sum(int(q.get("weight") or 0) for q in questions if q["id"] in answers)
    return {"score": got, "answered": sum(1 for q in questions if q["id"] in answers), "questions": len(questions),
            "missing": [q["id"] for q in questions if q["id"] not in answers]}


def _say(question: dict[str, Any], value: Any) -> str:
    """One answer as a line of plain text, for the brief."""
    kind = question["type"]
    labels = {str(o["value"]): str(o["label"]) for o in question.get("options") or [] if isinstance(o, dict)}
    if kind == "choice":
        return labels.get(str(value), str(value))
    if kind == "multi":
        return ", ".join(labels.get(str(v), str(v)) for v in value)
    if kind == "list" and question.get("item") == "code":
        return ", ".join(f"{country_name(v)} ({v})" for v in value)
    if kind == "list":
        return ", ".join(str(v) for v in value)
    if kind == "group":
        parts = []
        for f in question["fields"]:
            v = value.get(f["id"])
            if v in (None, ""):
                continue
            options = {str(o["value"]): str(o["label"]) for o in f.get("options") or [] if isinstance(o, dict)}
            parts.append(f"{f.get('label') or f['id']}: {options.get(str(v), v)}")
        return "; ".join(parts)
    if kind == "records":
        lines = []
        for row in value:
            lines.append(" · ".join(str(row[f["id"]]) for f in question["fields"] if row.get(f["id"]) not in (None, "")))
        return "\n    " + "\n    ".join(lines)
    return str(value)


def brief(scope: str, answers: dict[str, Any], extra: list[str] | None = None) -> str:
    """The answers as one short text an agent reads before the numbers."""
    questions = load_definition()["questions"]
    lines = [f"About {scope}, as told by its owner:"]
    for q in questions:
        if q["id"] in answers:
            lines.append(f"- {q['label']} {_say(q, answers[q['id']])}")
    lines.extend(extra or [])
    missing = [q["label"] for q in questions if q["id"] not in answers]
    if missing:
        lines.append("Not answered yet: " + " ".join(missing))
    if len(lines) == 1 + (1 if missing else 0) + len(extra or []):
        lines.insert(1, "- Nothing has been answered yet. Treat every assumption about goals as a guess.")
    return "\n".join(lines)


def available_alerts(answers: dict[str, Any], path: Path | None = None) -> list[dict[str, Any]]:
    """The plugin's ready-made alerts, and whether each has what it needs.

    Read from alerts.yaml, the file core reads. An alert that depends on an
    onboarding answer (alert_needs in onboarding.yaml) is "waiting" until the
    answer is given, because until then its query returns no rows. Whether
    the owner has switched an alert on is not known here: that lives in
    core, out of a plugin's reach.
    """
    path = path or ALERTS_FILE
    if not path.exists():
        return []
    definition = load_definition()
    labels = {q["id"]: q["label"] for q in definition["questions"]}
    out = []
    for spec in (yaml.safe_load(path.read_text()) or {}).get("queries") or []:
        alert_id = str(spec.get("id") or "")
        waiting = [labels[q] for q in definition["alert_needs"].get(alert_id, []) if q not in answers]
        out.append({"id": alert_id, "label": str(spec.get("label") or alert_id),
                    "description": " ".join(str(spec.get("description") or "").split()),
                    "ready": not waiting, "waiting_for": waiting})
    return out


def suggestions_for(cur: Any, scope: str, answers: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Pre-fill suggestions per question, minus what is already answered."""
    out: dict[str, list[dict[str, Any]]] = {}
    for q in load_definition()["questions"]:
        suggester = SUGGESTERS.get(str(q.get("suggest") or ""))
        if not suggester:
            continue
        have = answers.get(q["id"]) or []
        taken = {json.dumps(v, sort_keys=True) if isinstance(v, dict) else str(v) for v in have} if isinstance(have, list) else set()
        fresh = []
        for s in suggester(cur, scope):
            key = json.dumps(s["value"], sort_keys=True) if isinstance(s["value"], dict) else str(s["value"])
            if key not in taken and not s.get("already", lambda _have: False)(have):
                fresh.append({k: v for k, v in s.items() if k != "already"})
        out[q["id"]] = fresh
    return out


# ═════════════════════════════════════════════════════════════════════════════
# THIS PLUGIN'S PART — Search Console's suggesters, its one linked question,
# and progress against the goal.
# ═════════════════════════════════════════════════════════════════════════════

SUGGEST_DAYS = 90
STEP = 0.30               # a week this far from its recent normal is a step
STEP_BASELINE_WEEKS = 4
STEP_MIN_CLICKS = 50      # a baseline smaller than this is too thin to call
GOAL_DAYS = 30


def _path(page: str) -> str:
    rest = page.split("://", 1)[-1]
    return rest[rest.find("/"):] if "/" in rest else "/"


def suggest_top_pages(cur: Any, site_url: str) -> list[dict[str, Any]]:
    """The ten pages with the most clicks in 90 days, as paths."""
    cur.execute(
        """
        SELECT MAX(p.page) AS page, SUM(p.clicks) AS clicks
        FROM gsc_page_daily p
        WHERE p.site_url = %s AND p.date > (SELECT MAX(date) FROM gsc_page_daily WHERE site_url = %s) - %s
        GROUP BY p.page_hash
        HAVING SUM(p.clicks) > 0
        ORDER BY SUM(p.clicks) DESC, 1
        LIMIT 10
        """,
        (site_url, site_url, SUGGEST_DAYS),
    )
    return [{"value": _path(r["page"]), "label": _path(r["page"]), "why": f"{int(r['clicks']):,} clicks in {SUGGEST_DAYS} days"}
            for r in cur.fetchall()]


def suggest_top_countries(cur: Any, site_url: str) -> list[dict[str, Any]]:
    """Countries with 5% or more of the clicks in 90 days, most first."""
    cur.execute(
        """
        SELECT d.country, SUM(d.clicks) AS clicks
        FROM gsc_dim_daily d
        WHERE d.site_url = %s AND d.country <> ''
          AND d.date > (SELECT MAX(date) FROM gsc_dim_daily WHERE site_url = %s) - %s
        GROUP BY d.country
        HAVING SUM(d.clicks) > 0
        ORDER BY SUM(d.clicks) DESC, 1
        """,
        (site_url, site_url, SUGGEST_DAYS),
    )
    rows = cur.fetchall()
    total = sum(int(r["clicks"]) for r in rows) or 1
    return [{"value": r["country"], "label": country_name(r["country"]), "why": f"{int(r['clicks']) / total * 100:.0f}% of clicks"}
            for r in rows if int(r["clicks"]) / total >= 0.05][:8]


def find_steps(weeks: list[tuple[dt.date, int]]) -> list[dict[str, Any]]:
    """Weeks where clicks jumped or fell against the four weeks before.

    `weeks` is whole weeks in date order. A week is a step when it is 30% or
    more away from the median of the previous four and that median is at
    least 50 clicks. Only the first week of a run is reported: once clicks
    have stepped, the weeks that stay at the new level are the new normal,
    not more steps.
    """
    out = []
    previous_was_step = False
    for i in range(STEP_BASELINE_WEEKS, len(weeks)):
        base = statistics.median(c for _d, c in weeks[i - STEP_BASELINE_WEEKS:i])
        day, clicks = weeks[i]
        if base < STEP_MIN_CLICKS:
            previous_was_step = False
            continue
        change = (clicks - base) / base
        is_step = abs(change) >= STEP
        if is_step and not previous_was_step:
            out.append({"date": day, "change": round(change, 4), "clicks": clicks, "usual": int(base)})
        previous_was_step = is_step
    return out


def suggest_step_changes(cur: Any, site_url: str) -> list[dict[str, Any]]:
    """Step changes in stored history, newest first, as events to explain."""
    cur.execute(
        """
        SELECT date_trunc('week', d.date)::date AS week, SUM(d.clicks) AS clicks, COUNT(*) AS days
        FROM gsc_daily d WHERE d.site_url = %s GROUP BY 1 ORDER BY 1
        """,
        (site_url,),
    )
    weeks = [(r["week"], int(r["clicks"])) for r in cur.fetchall() if int(r["days"]) == 7]
    out = []
    for step in reversed(find_steps(weeks)[-8:]):
        when = step["date"].isoformat()
        moved = "rose" if step["change"] > 0 else "fell"
        out.append({
            "value": {"date": when, "title": "", "note": ""},
            "label": f"Clicks {moved} {abs(step['change']) * 100:.0f}% in the week of {step['date'].day} {step['date'].strftime('%b %Y')}",
            "why": f"{step['clicks']:,} clicks against a usual {step['usual']:,}. Do you know why?",
            # An event already logged within a week of this one answers it.
            "already": lambda have, d=step["date"]: any(
                abs((dt.date.fromisoformat(str(e.get("date"))[:10]) - d).days) <= 7 for e in have if isinstance(e, dict) and e.get("date")
            ),
        })
    return out


def linked_brand_terms(cur: Any, site_url: str) -> str | None:
    """Brand terms live on the Properties tab; onboarding only reads them."""
    cur.execute("SELECT brand_pattern FROM gsc_sites WHERE site_url = %s", (site_url,))
    row = cur.fetchone()
    return (row or {}).get("brand_pattern") or None


SUGGESTERS.update(top_pages=suggest_top_pages, top_countries=suggest_top_countries, step_changes=suggest_step_changes)
LINKED.update(brand_terms=linked_brand_terms)


def goal_progress(cur: Any, site_url: str, answers: dict[str, Any]) -> dict[str, Any] | None:
    """Where the website stands against its goal, over the last 30 stored days."""
    goal = answers.get("goal")
    if not isinstance(goal, dict) or not goal.get("target"):
        return None
    metric = goal.get("metric")
    cur.execute("SELECT MAX(date) AS last FROM gsc_daily WHERE site_url = %s", (site_url,))
    end = (cur.fetchone() or {}).get("last")
    if end is None:
        return None
    start = end - dt.timedelta(days=GOAL_DAYS - 1)
    note = ""
    if metric == "clicks":
        cur.execute("SELECT SUM(clicks) AS n FROM gsc_daily WHERE site_url = %s AND date BETWEEN %s AND %s", (site_url, start, end))
        now = int((cur.fetchone() or {}).get("n") or 0)
    elif metric == "non_brand_clicks":
        # Google's own split covers hidden searches too; the plugin's regex
        # split sees named searches only and so reads low.
        cur.execute(
            "SELECT SUM(clicks) AS n, COUNT(*) AS days FROM gsc_branded_daily "
            "WHERE site_url = %s AND classification = 'NON_BRANDED' AND date BETWEEN %s AND %s",
            (site_url, start, end),
        )
        row = cur.fetchone() or {}
        if int(row.get("days") or 0):
            now = int(row.get("n") or 0)
        else:
            cur.execute(
                "SELECT SUM(clicks) AS n FROM gsc_query_daily WHERE site_url = %s AND NOT is_branded AND date BETWEEN %s AND %s",
                (site_url, start, end),
            )
            now = int((cur.fetchone() or {}).get("n") or 0)
            note = "Counted from the searches Google names, so the real figure is higher."
    elif metric == "money_page_clicks":
        pages = [p for p in (answers.get("money_pages") or []) if isinstance(p, str)]
        if not pages:
            return {"metric": metric, "target": goal["target"], "by": goal.get("by"), "now": None, "share": None,
                    "note": "Name your money pages to measure this goal."}
        paths = [(_path(p).rstrip("/") or "") for p in pages]
        cur.execute(
            """
            SELECT SUM(p.clicks) AS n FROM gsc_page_daily p
            WHERE p.site_url = %s AND p.date BETWEEN %s AND %s
              AND rtrim(regexp_replace(p.page, '^https?://[^/]+', ''), '/') = ANY(%s)
            """,
            (site_url, start, end, paths),
        )
        now = int((cur.fetchone() or {}).get("n") or 0)
    else:
        return None
    target = float(goal["target"])
    labels = {"clicks": "clicks", "non_brand_clicks": "non-brand clicks", "money_page_clicks": "clicks to money pages"}
    return {"metric": metric, "metric_label": labels[metric], "target": goal["target"], "by": goal.get("by"),
            "now": now, "share": round(now / target, 4) if target else None,
            "from": start.isoformat(), "to": end.isoformat(), "note": note}


def events_as_notes(answers: dict[str, Any], start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    """Onboarding events inside a period, in the Overview's note shape."""
    notes = []
    for n, event in enumerate(answers.get("events") or []):
        try:
            when = dt.date.fromisoformat(str(event.get("date"))[:10])
        except (ValueError, AttributeError):
            continue
        if not start <= when <= end:
            continue
        notes.append({
            "id": f"event-{when.isoformat()}-{n}", "title": str(event.get("title") or "Event"),
            "text": str(event.get("note") or "Told to the plugin in onboarding."),
            "source": "Onboarding", "url": "/plugin/google-search-console/onboarding", "confirmed": True,
            "start": when.isoformat(), "end": None, "affects": [], "mark": when.isoformat(),
            "applies_to": "this period", "yours": True,
        })
    return notes


def build_onboarding(site_url: str | None) -> dict[str, Any]:
    """Everything the Onboarding widget draws for one website."""
    definition = load_definition()
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute("SELECT site_url FROM gsc_sites WHERE enabled ORDER BY site_url")
        sites = [r["site_url"] for r in cur.fetchall()]
        site_url = site_url if site_url in sites else (sites[0] if sites else None)
        if site_url is None:
            return {**definition, "site_url": None, "sites": [], "answers": {}, "suggestions": {},
                    "score": score({}), "goal": None, "brief": "",
                    "alerts": available_alerts({}), "alerts_href": ALERTS_HREF}
        answers = read_answers(cur, site_url)
        progress = goal_progress(cur, site_url, answers)
        extra = []
        if progress and progress.get("now") is not None:
            extra.append(f"- Progress on the goal: {progress['now']:,} {progress['metric_label']} in the last "
                         f"{GOAL_DAYS} days, {progress['share'] * 100:.0f}% of the target.")
        return {**definition, "site_url": site_url, "sites": sites, "answers": answers,
                "suggestions": suggestions_for(cur, site_url, answers), "score": score(answers),
                "goal": progress, "brief": brief(site_url, answers, extra),
                "alerts": available_alerts(answers), "alerts_href": ALERTS_HREF}


def overview_block(cur: Any, site_url: str | None) -> dict[str, Any]:
    """What the Overview shows about onboarding: one website's score and goal,
    or how many websites have started."""
    if site_url:
        answers = read_answers(cur, site_url)
        return {"site_url": site_url, **score(answers), "goal": goal_progress(cur, site_url, answers)}
    cur.execute("SELECT site_url FROM gsc_sites WHERE enabled")
    sites = [r["site_url"] for r in cur.fetchall()]
    scores = [score(read_answers(cur, s))["score"] for s in sites]
    return {"site_url": None, "websites": len(sites), "started": sum(1 for s in scores if s > 0),
            "score": round(sum(scores) / len(scores)) if scores else 0, "goal": None}
