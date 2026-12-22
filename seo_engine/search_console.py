"""Local, operator-supplied Search Console performance exports for getpurelabs.com.

CSV rows may omit anonymized queries or be truncated. Keep each dimension
independent. Never infer page/query pairs or compare two separate uploads.
"""
import csv
import io
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from . import paired_google, store

_SITE = "getpurelabs.com"
_LIMIT = 2 * 1024 * 1024
_TYPES = {"top pages": "pages", "top queries": "queries"}
_FIELDS = ("clicks", "impressions", "ctr", "position")
_PRIVATE = re.compile(
    r"(?:^|/)(?:admin|wp-admin|wp-login|account[s]?|my-account|private|checkout|cart|"
    r"log[-_]?(?:in|out)|sign[-_]?(?:in|out)|auth|oauth|reset|password|preview|"
    r"drafts?|orders?|api|dashboard|sessions?|tokens?|invoices?|internal|secret|keys?|"
    r"members?|profiles?|billing|unsubscribe|callback|verify-email|invite|"
    r"[a-z0-9_]{26,}|[0-9a-f-]{32,})(?:[./_-]|$)", re.I)
_SENSITIVE = re.compile(
    r"[@<>]|://|(?:api[_ -]?key|password|secret|token)\s*[:=]|"
    r"\b(?:sk-|ghp_|github_pat_|bearer\s+)[a-z0-9_-]{10,}|"
    r"\b[a-z0-9_-]{32,}\b|(?:\d[\s.()-]*){10,}|%[0-9a-f]{2}", re.I)


def _headers(row):
    """Accept four measures, optionally repeated with two consistent period labels."""
    kind = _TYPES.get(row[0].strip().casefold()) if row else None
    if not kind or len(row) not in (5, 9, 13):
        raise ValueError("Use Top pages or Top queries with Clicks, Impressions, CTR and Position.")
    groups = {}
    for column, name in enumerate(row[1:], 1):
        name = " ".join(name.casefold().split())
        match = re.search(r"\b(clicks|impressions|ctr|position)\b", name)
        if not match:
            raise ValueError("Unexpected performance column.")
        field = match[1]
        label = (name[:match.start()] + name[match.end():]).strip(" ()[]:–-")
        if not re.fullmatch(r"[a-z0-9 /.,–-]{0,65}", label):
            raise ValueError("Unsupported report period label.")
        group = groups.setdefault(label, {})
        if field in group:
            raise ValueError("Duplicate performance column.")
        group[field] = column
    if any(set(g) != set(_FIELDS) for g in groups.values()):
        raise ValueError("Each period needs the same four performance measures.")
    if len(groups) == 3:
        # Ignore exported difference fields. Recompute from the two observed values.
        for label in ("difference", "diff", "change"):
            if label in groups:
                del groups[label]
                break
    if len(groups) == 1 and "" in groups:
        return kind, list(groups.items())
    if len(groups) != 2 or "" in groups:
        raise ValueError("Use a standard report or one two-period comparison.")
    periods = list(groups.items())
    # Preserve ambiguous dates in exported order instead of assuming a locale.
    if re.match(r"(?:previous|prior|baseline)\b", periods[0][0]):
        periods.reverse()
    return kind, periods


def _key(value, kind):
    if not value or not value.isprintable() or value[0] in "+-=@":
        raise ValueError
    if kind == "queries":
        if len(value) > 300 or _SENSITIVE.search(value):
            raise ValueError
        return value
    if not re.fullmatch(r"https://(?:www\.)?getpurelabs\.com(?:/[A-Za-z0-9_~-][A-Za-z0-9_~.-]{0,99})*/?",
                        value) or len(value) > 400 or _PRIVATE.search(value):
        raise ValueError
    return value


def _count(raw):
    if re.fullmatch(r"[0-9]{1,15}", raw):
        return int(raw)
    if re.fullmatch(r"[0-9]{1,3}([., '\u00a0\u202f])[0-9]{3}(?:\1[0-9]{3}){0,3}", raw):
        return int(re.sub(r"[^0-9]", "", raw))
    raise ValueError


def _number(raw):
    if not re.fullmatch(r"[0-9]{1,9}(?:[.,][0-9]{1,9})?", raw):
        raise ValueError
    return float(raw.replace(",", "."))


def _measures(row, columns):
    clicks, impressions, rate, rank = (row[columns[key]].strip() for key in _FIELDS)
    clicks, impressions = _count(clicks), _count(impressions)
    if clicks > impressions:
        raise ValueError
    if not impressions:
        if any(value not in ("", "-", "—", "–", "N/A") and _number(value) != 0
               for value in (rate.removesuffix("%").strip(), rank)):
            raise ValueError
        return dict(clicks=0, impressions=0, ctr=None, position=None)
    # Report the exported percentage, allowing its rounding precision. Do not
    # silently treat a fractional spreadsheet ratio as percentage points.
    value = rate.removesuffix("%").strip().replace(",", ".")
    ctr, position = _number(value), _number(rank)
    precision = len(value.partition(".")[2])
    if (ctr > 100 or position < 1 or
            abs(100 * clicks / impressions - ctr) > .5 * 10 ** -precision + 1e-8):
        raise ValueError
    return dict(clicks=clicks, impressions=impressions, ctr=ctr, position=position)


def _parse(text):
    if not isinstance(text, str) or not text.strip() or len(text) > _LIMIT:
        raise ValueError("Upload a nonempty UTF-8 performance CSV up to 2 MiB.")
    try:
        if len(text.encode("utf-8")) > _LIMIT:
            raise ValueError("CSV exceeds 2 MiB.")
    except UnicodeError:
        raise ValueError("Use UTF-8 text.") from None
    stream = io.StringIO(text.lstrip("\ufeff"), newline="")
    first = stream.readline()
    stream.seek(0)
    delimiter = next((d for d in (",", ";", "\t") if d in first), ",")
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    records = {}
    try:
        header = next(reader, [])
        kind, groups = _headers(header)
        for row in reader:
            if not row:
                continue
            try:
                if len(row) != len(header):
                    raise ValueError
                key = _key(row[0].strip(), kind)
                if key in records:
                    raise ValueError
                measures = [_measures(row, columns) for _, columns in groups]
            except ValueError:
                raise ValueError(f"Check row {reader.line_num} for duplicates, unsafe data, "
                                 "invalid values or inconsistent CTR.") from None
            records[key] = measures
    except csv.Error:
        raise ValueError("Malformed CSV. Export the performance table again.") from None
    if not records:
        raise ValueError("No data rows in this export.")
    return kind, list(label for label, _ in groups), records


def import_csv(text: str) -> dict:
    """Replace only the validated report dimension. A bad upload leaves both intact."""
    kind, labels, records = _parse(text)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    path = store.ROOT / "search-console.sqlite"
    if path.is_symlink():
        raise ValueError("Use a regular local report database.")
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(path, timeout=2)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS reports(
                kind TEXT PRIMARY KEY, imported_at TEXT NOT NULL, labels TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS performance(
                kind TEXT, name TEXT, measures TEXT NOT NULL, PRIMARY KEY(kind,name))""")
            db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?)", (kind, now, json.dumps(labels)))
            db.execute("DELETE FROM performance WHERE kind=?", (kind,))
            db.executemany("INSERT INTO performance VALUES(?,?,?)",
                           ((kind, name, json.dumps(values)) for name, values in records.items()))
    except (OSError, sqlite3.Error):
        raise ValueError("Local report storage unavailable. Retry when it is writable.") from None
    return dict(type=kind, rows=len(records), imported_at=now, comparison=len(labels) == 2)


def _empty(note):
    return dict(summary=note, metrics={}, reports={}, pages=[], queries=[], opportunities=[],
                ctr_opportunities=[], near_top_ten=[], changes=[], notes=[note])


def _difference(item, previous):
    change = dict(item)
    for key in _FIELDS:
        # Position uses the same subtraction as clicks. A negative change is better.
        change["delta_" + key] = (round(item[key] - previous[key], 9)
                                  if item[key] is not None and previous[key] is not None else None)
    return change


def _report(db, output, kind, imported_at, labels):
    periods = json.loads(labels)
    dimension = "page" if kind == "pages" else "query"
    rows, changes = [], []
    for name, measures in db.execute(
            "SELECT name, measures FROM performance WHERE kind=? ORDER BY name", (kind,)):
        values = json.loads(measures)
        item = {"type": kind, dimension: _key(name, kind), **values[0]}
        rows.append(item)
        if len(periods) == 2:
            changes.append(_difference(item, values[1]))
    clicks = sum(row["clicks"] for row in rows)
    impressions = sum(row["impressions"] for row in rows)
    ctr = round(100 * clicks / impressions, 3) if impressions else None
    output["reports"][kind] = dict(imported_at=imported_at, rows=len(rows), periods=periods,
                                   comparison=len(periods) == 2, clicks=clicks,
                                   impressions=impressions, ctr=ctr)
    output["metrics"].update({kind + "_rows": len(rows), kind + "_clicks": clicks,
                              kind + "_impressions": impressions, kind + "_ctr_pct": ctr})
    output[kind] = sorted(rows, key=lambda r: (-r["clicks"], -r["impressions"]))[:25]
    output["changes"].extend(sorted(changes, key=lambda r: -abs(r["delta_clicks"]))[:20])
    rows.sort(key=lambda r: -r["impressions"])
    near = [r for r in rows if r["position"] is not None and 10 < r["position"] <= 20]
    weaker = [r for r in rows if r["impressions"] >= 20 and r["position"] <= 10
              and (r["clicks"] == 0 or r["clicks"] * impressions < clicks * r["impressions"])]
    output["near_top_ten"].extend(near[:20])
    output["ctr_opportunities"].extend(weaker[:20])
    for items, title, advice in (
        (weaker, "Review title and snippet", "Check whether the snippet answers the search intent."),
        (near, "Near the top ten", "Check coverage and relevant internal links."),
    ):
        for item in items[:5]:
            context = f"Query “{item['query']}” · " if kind == "queries" else ""
            detail = (f"{context}{item['impressions']} impressions · {item['clicks']} clicks · "
                      f"{item['ctr']}% CTR · average position {item['position']}. {advice}")
            output["opportunities"].append(dict(title=title, detail=detail, url=item.get("page", ""),
                                                priority="high" if item in weaker else "medium"))


def snapshot(domain="getpurelabs.com") -> dict:
    """Local reports only. No property lookup or remote requests."""
    if domain != _SITE:
        return _empty("Choose getpurelabs.com to review its private Search Console exports.")
    path = store.ROOT / "search-console.sqlite"
    if not path.is_file() or path.is_symlink():
        result = _empty("Import a Search Console Top pages or Top queries CSV to see performance.")
        if not path.exists() and not path.is_symlink():
            preview = paired_google.preview({"gsc": ""}, search_details=True)
            if "summary" in preview:
                result.update(preview)
                result["notes"].append("Import a Search Console CSV for the separate export analysis.")
            else:
                result["notes"].extend(preview.get("notes", []))
        return result
    result = _empty("")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            for kind, stamp, labels in db.execute("SELECT kind,imported_at,labels FROM reports ORDER BY kind"):
                if kind not in ("pages", "queries"):
                    raise ValueError
                _report(db, result, kind, stamp, labels)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError, RecursionError):
        return _empty("Local report unavailable. Check your saved exports.")
    result["summary"] = " · ".join(f"{r['rows']} {kind} ({r['clicks']} clicks)"
                                   for kind, r in result["reports"].items())
    result["notes"] = [
        "Each dimension covers exported rows only. Page and query measures overlap and are reported separately.",
        "Queries do not identify the property or landing page. Confirm the selected property before upload.",
        "CTR review uses at least 20 impressions, average position 1–10 and zero clicks or below-report CTR. "
        "Near top ten means average position above 10 through 20.",
        "Comparisons use the first listed period minus the second within one export. "
        "CTR changes are percentage points. Lower average position is better. Upload times are not reporting dates.",
    ]
    return result
