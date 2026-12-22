"""Offline, opt-in snapshots of selected SEO Intelligence report previews."""

import argparse
import csv
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from datetime import UTC, datetime
from zipfile import ZIP_DEFLATED, ZipFile

from .opportunity_engine import _url

# New dashboard panels and user-defined tables require an explicit export review.
# Register, extraction and publisher research only expose aggregates.
_TABLES = {
    "paired_google": "", "render_delta": "", "references": "", "verification": "",
    "journal": "", "local_answers": "", "provider_index": "", "market_answers": "",
    "lab": "", "model_panel": "", "portfolio_watch": "", "inbox": "",
    "public_rank": "", "archive_index": "", "open_graph": "",
    "experiments": "", "tasks": "", "delivery": "", "web_index": "publishers destinations", "prompts": "",
    "priorities": "queue quick_wins decay pages signals",
    "pulse": "alerts changes trends alert_history",
    "social": "channels competitors daily",
    "maps": "queries grid movements history",
    "backlink_audit": "domains targets attributes",
    "release": "pages issues segments transitions crawls",
    "magic": "groups",
    "traffic": "domains markets channels leaders changes trends",
    "logs": "daily statuses paths",
    "portfolio": "properties changes markets",
    "competitive": "competitors landing_pages markets series",
    "explorer": "domains pages attributes",
    "voice": "host_share provider_share source_changes provider_overlap",
    "forecast": "pages benchmarks periods",
    "extraction": "",
    "register": "",
    "links": "prospects gaps verified_direct",
    "graph": "pages repairs",
    "keywords": "rankings search_results",
    "ai": "providers trend sources segments",
    "console": "pages near_top_ten ctr_opportunities changes",
    "publishers": "",
    "sources": "matches references",
    "history": "daily",
    "activity": "passes",
    "analytics": "periods pages referrals",
    "quality": "issues pages",
    "rankings": "markets rankings",
    "coverage": "destinations",
    "comparison": "issues changes",
    "share": "hosts markets comparisons",
    "perception": "brand_performance platforms weekly cited_domains competitors",
    "briefs": "",
}
_FIELDS = re.compile(r"[a-z][a-z0-9_]{0,47}")
_PRIVATE = re.compile(r"token|password|secret|credential|draft|prompt|email|contact|cookie|"
                      r"bearer|private|session_id|authorization|access_key|api_?key|^key$|^raw")
_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,39}[a-z0-9])?\.)+[a-z]{2,24}")
_DATE = re.compile(r"\d{4}-\d\d(?:-\d\d(?:[ T]\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)?)?)?")
_LABELS = frozenset("""
    high medium low checked broken review unchecked new persistent resolved unknown present
    independent directory owned restricted unverified lost regained Google CSV GA4 gsc ga4
    mobile desktop google bing duckduckgo paid organic pages queries accessibility schema
    similarity hreflang ChatGPT Claude Perplexity Gemini Copilot instagram tiktok youtube
    linkedin facebook x CTR Impressions Mixed
""".split()) | {"Click decline", "Search opportunity", "Availability", "On-page", "Internal paths",
                "Log errors", "References", "Exposure", "Peer CTR", "Previous CTR", "Higher band CTR"}
_MAX_SIZE = 32 * 1024 * 1024
_MAX_COLUMNS = 96


def _cell(value):
    """Protect Excel-family importers even after Unicode normalization and trimming."""
    if isinstance(value, str):
        for ch in unicodedata.normalize("NFKC", value):
            if ch.isspace() or unicodedata.category(ch)[0] in "CZ":
                continue
            if ch in "=+-@":
                return "'" + value
            break
    return value


def _csv(rows):
    fields = dict.fromkeys(key for row in rows for key in row)
    if len(fields) > _MAX_COLUMNS:
        raise ValueError("column limit")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    writer.writerow(map(_cell, fields))
    for row in rows:
        writer.writerow(_cell(row.get(key)) for key in fields)
    return stream.getvalue().encode("utf-8-sig")


def _clean(row, metrics=False):
    """Project numeric measures and narrowly typed public dimensions. No free text."""
    if not isinstance(row, dict):
        return {}
    result = {}
    for key, value in row.items():
        if not isinstance(key, str) or not _FIELDS.fullmatch(key) or _PRIVATE.search(key):
            continue
        if value is None or isinstance(value, bool) or (
                type(value) in (int, float) and -10**18 <= value <= 10**18 and math.isfinite(value)):
            result[key] = value
        elif isinstance(value, str) and len(value) <= 240:
            if key in ("day", "date", "month", "week", "checked", "latest_date", "previous_date") and _DATE.fullmatch(value):
                result[key] = value
            elif metrics:
                continue
            elif key in ("url", "page", "target") and _url(value):
                result[key] = value
            elif key == "path" and _url("https://getpurelabs.com" + value):
                result[key] = value
            elif key in ("host", "domain", "publisher") and _DOMAIN.fullmatch(value) and not _PRIVATE.search(value):
                result[key] = value
            elif key in ("priority", "audit", "status", "state", "dimension", "family", "scenario", "channel",
                         "category", "device", "engine", "source", "provider", "larger_drag", "platform") and value in _LABELS:
                result[key] = value
        if len(result) > _MAX_COLUMNS:
            raise ValueError("column limit")
    return result


def _project(name, report, limit):
    failed = not isinstance(report, dict) or bool(report.get("error"))
    report = {} if failed else report
    metrics = _clean(report.get("metrics"), metrics=True)
    tables, counts = {}, {}
    for key in _TABLES[name].split():
        rows = report.get(key)
        if not isinstance(rows, list):
            continue
        preview = rows[:limit]
        clean = []
        for row in preview:
            if not isinstance(row, dict) or name == "console" and "query" in row:
                continue
            safe = _clean(row)
            if any(v is not None for v in safe.values()):
                clean.append(safe)
        counts[key] = dict(available=len(rows), exported=len(clean), omitted=len(preview) - len(clean),
                           truncated=len(rows) > limit)
        if clean:
            tables[key] = clean
    # Construct summaries from the same sanitized measurements. Never copy
    # exception strings, prompts, crawl messages or arbitrary dashboard prose.
    values = [f"{k.replace('_', ' ')} {v}" for k, v in metrics.items() if v is not None]
    state = "unavailable" if failed else "reported" if tables or values else "unmeasured"
    summary = " · ".join(values[:5]) or (f"{sum(map(len, tables.values()))} exported rows" if tables else state)
    return dict(status=state, summary=summary, tables=counts), dict(metrics=metrics, tables=tables)


def _write(stream, selected, limit, modules):
    manifest = dict(version=1, site="getpurelabs.com", generated=datetime.now(UTC).isoformat(),
                    selected=list(selected), limit_per_table=limit, reports={},
                    scope="Selected local dashboard previews only. Source previews can already be capped. "
                          "Reported means values were returned. Zero inventory counts do not establish measurement. "
                          "Blank cells and null values are unmeasured or excluded. "
                          "Free text, credentials, contacts, drafts and unapproved fields are excluded.")
    total = 0
    reports = {}
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        def add(name, body):
            nonlocal total
            total += len(body)
            if total > _MAX_SIZE:
                raise ValueError("archive size limit")
            archive.writestr(name, body)

        for name in selected:
            meta, report = _project(name, modules.get(name), limit)
            manifest["reports"][name] = meta
            reports[name] = report
            if report["metrics"]:
                add(f"{name}/metrics.csv", _csv([report["metrics"]]))
            for key, rows in report["tables"].items():
                add(f"{name}/{key}.csv", _csv(rows))
        for name, data in (("reports.json", reports), ("manifest.json", manifest)):
            add(name, json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8"))


def export(selected, output, limit=500):
    """Publish with an atomic no-replace hard link on the destination volume."""
    if (not selected or any(k not in _TABLES for k in selected) or len(set(selected)) != len(selected)
            or type(limit) is not int or not 1 <= limit <= 1000):
        raise ValueError("Invalid selection or row limit")
    dest = Path(output)
    if dest.suffix.lower() != ".zip":
        raise ValueError("ZIP required")
    if os.path.lexists(dest):
        raise FileExistsError("Output already exists")
    from dashboard.intelligence import _reports
    modules = _reports()
    # A shared temporary directory on another volume would lose atomicity.
    with tempfile.NamedTemporaryFile(mode="w+b", dir=dest.parent, prefix=".pure-export-") as stream:
        os.fchmod(stream.fileno(), 0o600)
        _write(stream, selected, limit, modules)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, dest, follow_symlinks=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--list", action="store_true", help="Show exportable report names and exit")
    parser.add_argument("--reports", help="Comma-separated report names")
    parser.add_argument("--output", type=Path, help="New .zip file in an existing private directory")
    parser.add_argument("--limit", default=500, type=int, help="Rows per evidence table, 1 to 1000")
    args = parser.parse_args(argv)
    if args.list:
        if args.reports is not None or args.output is not None:
            parser.error("--list cannot export reports")
        print("\n".join(sorted(_TABLES)))
        return 0
    selected = [s.strip() for s in (args.reports or "").split(",")]
    if len(set(selected)) != len(selected) or any(s not in _TABLES for s in selected):
        parser.error("Select distinct report names from --list")
    if not args.output or args.output.suffix.lower() != ".zip" or not 1 <= args.limit <= 1000:
        parser.error("Provide --output FILE.zip and a limit between 1 and 1000")
    try:
        export(selected, args.output, args.limit)
    except FileExistsError:
        print("Destination already exists. Choose a new file.", file=sys.stderr)
        return 1
    except Exception:
        print("Export failed. Check local reports, destination permissions and the 32 MiB size limit.", file=sys.stderr)
        return 1
    print(f"Saved {len(selected)} reports. See manifest.json for coverage and limits.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
