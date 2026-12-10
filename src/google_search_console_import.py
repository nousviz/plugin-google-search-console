"""
src/google_search_console_import.py — CSV/zip importer for UI-only reports.

Search Console keeps four useful reports out of the API: Generative AI
features (AI Overviews / AI Mode), Crawl stats, Page indexing (Coverage) and
Latest links. Google's UI exports them — mostly as zip files of CSVs — and
this module turns those exports into tables, dates read from the rows
themselves so any export range works and re-imports upsert instead of
duplicating.

Design rules:
- The report KIND is detected from content (zip member names + CSV headers),
  never trusted from the filename. The filename is only used to *suggest*
  which property the export belongs to; the operator confirms the property
  explicitly and the API validates it against gsc_sites.
- Everything is parsed in memory (BytesIO); nothing is written to disk.
- Zip bounds: CSV members only, at most MAX_ZIP_MEMBERS members,
  MAX_MEMBER_BYTES uncompressed each. Oversized or odd zips are refused
  with a clear message, not truncated silently.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import sys
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nousviz_sdk import DictCursor, get_pg_conn, log_event

MAX_ZIP_MEMBERS = 20
MAX_MEMBER_BYTES = 20 * 1024 * 1024   # 20 MB uncompressed per CSV
MAX_ROWS = 100_000                    # per CSV, far above any real export

KINDS = ("genai", "crawl", "coverage", "links")


class ImportError_(Exception):
    """Raised with an operator-readable message; mapped to HTTP 400."""


# ── Parsing helpers ──────────────────────────────────────────────────────────

def _num(value: str) -> int:
    """'27,125' -> 27125; '' -> 0."""
    v = (value or "").strip().replace(",", "")
    return int(float(v)) if v else 0


def _num_or_none(value: str) -> int | None:
    v = (value or "").strip().replace(",", "")
    return int(float(v)) if v else None


def _ctr(value: str) -> float:
    """'1.72%' -> 0.0172; '0.81%' -> 0.0081; '' -> 0."""
    v = (value or "").strip().rstrip("%")
    return round(float(v) / 100, 6) if v else 0.0


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat((value or "").strip())


def _rows(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    if len(rows) > MAX_ROWS:
        raise ImportError_(f"CSV has {len(rows):,} rows — above the {MAX_ROWS:,} cap.")
    return rows


def _header(text: str) -> list[str]:
    first = text.lstrip("﻿").splitlines()[0] if text.strip() else ""
    return [h.strip() for h in next(csv.reader([first]), [])]


# ── Payload decoding: a zip of CSVs, or one bare CSV ─────────────────────────

def decode_payload(filename: str, data: bytes) -> dict[str, str]:
    """Return {member_name: csv_text}. A bare CSV becomes {filename: text}."""
    if data[:4] == b"PK\x03\x04":
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise ImportError_(f"Not a readable zip file: {exc}")
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_MEMBERS:
            raise ImportError_(f"Zip has {len(infos)} files — above the {MAX_ZIP_MEMBERS} cap.")
        out: dict[str, str] = {}
        for info in infos:
            name = Path(info.filename).name  # flatten any paths
            if not name.lower().endswith(".csv"):
                raise ImportError_(f"Zip member '{name}' is not a CSV — not a Search Console export?")
            if info.file_size > MAX_MEMBER_BYTES:
                raise ImportError_(f"Zip member '{name}' is {info.file_size:,} bytes uncompressed — above the cap.")
            out[name] = zf.read(info).decode("utf-8-sig", errors="replace")
        if not out:
            raise ImportError_("Zip contains no CSV files.")
        return out
    # Bare CSV
    text = data.decode("utf-8-sig", errors="replace")
    if not text.strip():
        raise ImportError_("The file is empty.")
    return {Path(filename).name or "upload.csv": text}


# ── Kind detection (content-based) ───────────────────────────────────────────

def detect_kind(members: dict[str, str]) -> str:
    names = set(members)
    if "Summary crawl stats chart.csv" in names:
        return "crawl"
    chart = members.get("Chart.csv", "")
    if chart:
        head = _header(chart)
        if head == ["Date", "Not indexed", "Indexed", "Impressions"]:
            return "coverage"
        if head == ["Date", "Clicks", "Impressions", "CTR"] and "Filters.csv" in names:
            return "genai"
    if len(members) == 1:
        only = next(iter(members.values()))
        if _header(only) == ["Linking page", "Last crawled"]:
            return "links"
    raise ImportError_(
        "Couldn't recognise this export. Supported: Generative AI features, "
        "Crawl stats, Page indexing (Coverage) — as Google's zip exports — "
        "and the Latest links CSV."
    )


# ── Property suggestion from the filename ────────────────────────────────────

def guess_site(filename: str, sites: list[str]) -> str | None:
    """'example.com-Crawl-stats-2026-12-01.zip' -> the matching site_url.

    A suggestion only — the operator confirms. Matches domain properties
    first, then URL-prefix properties on the same host.
    """
    stem = Path(filename).name
    for marker in ("-Performance", "-Crawl", "-Coverage", "-Latest"):
        if marker in stem:
            host = stem.split(marker, 1)[0].strip().lower()
            break
    else:
        return None
    if not host:
        return None
    for s in sites:
        if s.lower() == f"sc-domain:{host}":
            return s
    for s in sites:
        low = s.lower()
        if low.startswith("http") and host in low:
            return s
    return None


# ── Writers (one per kind), all upserts ──────────────────────────────────────

def _import_genai(cur, site_url: str, members: dict[str, str]) -> dict[str, Any]:
    daily = []
    for r in _rows(members["Chart.csv"]):
        daily.append((site_url, _date(r["Date"]), _num(r["Clicks"]),
                      _num(r["Impressions"]), _ctr(r["CTR"])))
    cur.executemany(
        """
        INSERT INTO gsc_genai_daily (site_url, date, clicks, impressions, ctr)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (site_url, date) DO UPDATE SET
            clicks = EXCLUDED.clicks, impressions = EXCLUDED.impressions,
            ctr = EXCLUDED.ctr, imported_at = now()
        WHERE gsc_genai_daily.source <> 'api'
        """,
        daily,
    )
    pages = []
    snapshot = dt.date.today()
    for r in _rows(members.get("Pages.csv", "")):
        page = (r.get("Top pages") or "").strip()
        if page:
            pages.append((site_url, snapshot, page[:2000],
                          _num(r["Clicks"]), _num(r["Impressions"])))
    if pages:
        cur.executemany(
            """
            INSERT INTO gsc_genai_pages (site_url, snapshot_date, page, clicks, impressions)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (site_url, snapshot_date, page) DO UPDATE SET
                clicks = EXCLUDED.clicks, impressions = EXCLUDED.impressions
            """,
            pages,
        )
    dates = [d for _, d, *_ in daily]
    return {"rows": len(daily) + len(pages),
            "date_min": min(dates) if dates else None,
            "date_max": max(dates) if dates else None,
            "detail": f"{len(daily)} daily rows, {len(pages)} top pages"}


def _import_crawl(cur, site_url: str, members: dict[str, str]) -> dict[str, Any]:
    rows = []
    for r in _rows(members["Summary crawl stats chart.csv"]):
        rows.append((site_url, _date(r["Date"]), _num(r["Total crawl requests"]),
                     _num(r["Total download size (Bytes)"]),
                     _num(r["Average response time (ms)"])))
    cur.executemany(
        """
        INSERT INTO gsc_crawl_daily (site_url, date, requests, download_bytes, avg_response_ms)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (site_url, date) DO UPDATE SET
            requests = EXCLUDED.requests, download_bytes = EXCLUDED.download_bytes,
            avg_response_ms = EXCLUDED.avg_response_ms, imported_at = now()
        """,
        rows,
    )
    dates = [d for _, d, *_ in rows]
    return {"rows": len(rows), "date_min": min(dates) if dates else None,
            "date_max": max(dates) if dates else None,
            "detail": f"{len(rows)} daily crawl rows"}


def _import_coverage(cur, site_url: str, members: dict[str, str]) -> dict[str, Any]:
    rows = []
    for r in _rows(members["Chart.csv"]):
        rows.append((site_url, _date(r["Date"]), _num_or_none(r["Indexed"]),
                     _num_or_none(r["Not indexed"]), _num_or_none(r["Impressions"])))
    cur.executemany(
        """
        INSERT INTO gsc_coverage_daily (site_url, date, indexed, not_indexed, impressions)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (site_url, date) DO UPDATE SET
            indexed = EXCLUDED.indexed, not_indexed = EXCLUDED.not_indexed,
            impressions = EXCLUDED.impressions, imported_at = now()
        """,
        rows,
    )
    dates = [d for _, d, *_ in rows]
    return {"rows": len(rows), "date_min": min(dates) if dates else None,
            "date_max": max(dates) if dates else None,
            "detail": f"{len(rows)} daily indexing rows"}


def _import_links(cur, site_url: str, members: dict[str, str]) -> dict[str, Any]:
    text = next(iter(members.values()))
    rows = []
    for r in _rows(text):
        page = (r.get("Linking page") or "").strip()
        if not page:
            continue
        crawled = (r.get("Last crawled") or "").strip()
        rows.append((site_url, page[:2000], _date(crawled) if crawled else None))
    cur.executemany(
        """
        INSERT INTO gsc_links_latest (site_url, linking_page, last_crawled)
        VALUES (%s, %s, %s)
        ON CONFLICT (site_url, linking_page) DO UPDATE SET
            last_crawled = GREATEST(COALESCE(EXCLUDED.last_crawled, gsc_links_latest.last_crawled),
                                    COALESCE(gsc_links_latest.last_crawled, EXCLUDED.last_crawled)),
            imported_at = now()
        """,
        rows,
    )
    dates = [d for *_, d in rows if d]
    return {"rows": len(rows), "date_min": min(dates) if dates else None,
            "date_max": max(dates) if dates else None,
            "detail": f"{len(rows)} linking pages"}


_WRITERS = {"genai": _import_genai, "crawl": _import_crawl,
            "coverage": _import_coverage, "links": _import_links}


# ── Entry point ──────────────────────────────────────────────────────────────

def run_import(site_url: str, filename: str, data: bytes) -> dict[str, Any]:
    """Decode, detect, import, log. Raises ImportError_ for operator mistakes."""
    members = decode_payload(filename, data)
    kind = detect_kind(members)
    # Host SDK contract (the 0.5.0/0.5.1 bugs, both): get_pg_conn is a context
    # manager, and DictCursor WRAPS a plain cursor — it is not a psycopg2
    # cursor_factory. Match store.py's usage exactly.
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM gsc_sites WHERE site_url = %s", (site_url,))
        if cur.fetchone() is None:
            raise ImportError_(f"Unknown property: {site_url}")
        try:
            result = _WRITERS[kind](cur, site_url, members)
        except (KeyError, ValueError) as exc:
            raise ImportError_(
                f"The {kind} export didn't parse as expected ({exc}). "
                "Google may have changed the format — re-export and try again."
            )
        cur.execute(
            """
            INSERT INTO gsc_imports (site_url, kind, filename, rows_imported, date_min, date_max)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (site_url, kind, Path(filename).name[:300], result["rows"],
             result["date_min"], result["date_max"]),
        )
    log_event(
        "info",
        f"Imported Search Console {kind} export for {site_url}",
        detail={"site_url": site_url, "kind": kind, "rows": result["rows"]},
    )
    return {"kind": kind, **result}


def list_imports(limit: int = 30) -> list[dict[str, Any]]:
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            """
            SELECT id, site_url, kind, filename, rows_imported,
                   to_char(date_min, 'YYYY-MM-DD') AS date_min,
                   to_char(date_max, 'YYYY-MM-DD') AS date_max,
                   to_char(imported_at, 'YYYY-MM-DD HH24:MI') AS imported_at
            FROM gsc_imports ORDER BY imported_at DESC LIMIT %s
            """,
            (limit,),
        )
        return [dict(r) for r in cur.fetchall()]
