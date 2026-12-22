"""Reuse HTML analysis only after a fresh, byte-identical public response."""

import hashlib
import json
import sqlite3
from dataclasses import fields

from seo_engine import site_graph
from . import extraction, report

# Bump when changing HTML extraction semantics. Keep timing, traversal,
# response and cross-page fields from the new crawl, even on a match.
_VERSION = 2
_FRESH = {"url", "depth", "status", "final_url", "response_ms", "redirects",
          "in_sitemap", "inlinks", "duplicate", "orphan", "render_delta"}
_ANALYSIS = {f.name: f.type for f in fields(report.Page) if f.name not in _FRESH}
_DERIVED = {"Duplicate content", "Outside sitemap", "Orphan candidate"}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _previous(key, page, digest):
    # Read one result at a time. Never take a baseline from an unfinished,
    # combined, JavaScript or single-page report.
    with report.database() as db:
        row = db.execute("""SELECT * FROM pages WHERE audit=(
                SELECT id FROM audits WHERE id<? AND url=? AND state='Complete'
                AND CASE WHEN json_valid(options) THEN
                    json_extract(options,'$.render_js')=0
                    AND NOT coalesce(json_extract(options,'$.sample_only'),0)
                    AND json_type(options,'$.sitemap_completion_of') IS NULL
                    AND json_type(options,'$.retry_rendering_of') IS NULL END
                ORDER BY id DESC LIMIT 1)
            AND url=? AND final_url=url AND status=200 AND redirects='[]'
            AND internal IS NOT NULL AND length(quality)<=8192 AND instr(quality,?)""",
            (key, extraction._ROOT, page.url, digest)).fetchone()
    if not row:
        return False
    data = {name: json.loads(row[name]) if kind in (list, dict) else row[name]
            for name, kind in _ANALYSIS.items()}
    if not all(type(data[name]) is kind for name, kind in _ANALYSIS.items()):
        return False
    quality = data["quality"]
    if quality.pop("html_input", None) != digest:
        return False
    proof = quality.pop("html_result", None)
    quality.pop("reused_from", None)
    data["issues"] = [s for s in data["issues"] if s not in _DERIVED]
    # Corrupt or edited captures must be re-extracted. In particular, never
    # discover links from an unchecked copy of a previous page.
    if not quality or proof != _digest([digest, data]):
        return False
    quality.update(html_input=digest, html_result=proof, reused_from=row["audit"])
    for name, value in data.items():
        setattr(page, name, value)
    return True


def analyze(worker, page, headers, body, extract):
    """Runs off-loop, after fresh robots, redirects and header privacy checks."""
    from .crawler import _SKIP_HEADERS

    eligible = (page.status == 200 and page.final_url == page.url and not page.redirects
                and not page.issues and site_graph._safe(page.url, extraction._ROOT)
                and isinstance(body, bytes) and not _SKIP_HEADERS.intersection(headers)
                and headers.get("vary", "").lower().strip() in ("", "accept-encoding")
                and "no-store" not in headers.get("cache-control", "").lower())
    if eligible:
        digest = _digest([_VERSION, page.url, hashlib.sha256(body).hexdigest(),
                          headers.get("content-type"), headers.get("cache-control"), headers.get("vary"),
                          [rule.model_dump() for rule in worker.options.extractors], worker.custom_rules])
        if getattr(worker.options, "incremental", False):
            try:
                if _previous(worker.key, page, digest):
                    return
            except (sqlite3.Error, ValueError, TypeError, RecursionError):
                pass  # A missing or unreadable baseline is always a full parse.
    extract(page, body, worker.options.extractors, worker.custom_rules)
    # quality is empty on noindex, authenticated or otherwise unsafe pages.
    if eligible and page.quality and not any(s.startswith("Extraction failed") for s in page.issues):
        data = {name: getattr(page, name) for name in _ANALYSIS}
        proof = _digest([digest, data])
        page.quality.update(html_input=digest, html_result=proof)


def summary(key):
    # Include visits committed before Stop, and count only this crawl.
    with report.database() as db:
        reused = db.execute("""SELECT count(*) FROM pages WHERE audit=?
                            AND CASE WHEN json_valid(quality)
                            THEN json_extract(quality,'$.reused_from')>0 END""", (key,)).fetchone()[0]
    return f"Incremental HTML · Reused analysis for {reused} byte-identical page{'s' if reused != 1 else ''}"
