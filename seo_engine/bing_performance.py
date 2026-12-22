"""Private Bing Webmaster Tools AI Performance CSV history.

Only the selected property, inclusive UTC dates, page URLs and counts are in
scope. Provider provenance and property ownership cannot be verified from a
CSV. No answer, grounding query, publisher record or backlink is created.
"""
import csv
import io
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta

from . import site_graph, store


_SITE = "getpurelabs.com"
_ROOT = "https://" + _SITE + "/"
_FILE = "bing_performance.sqlite"
_MAX_ROWS = 10000
_KEEP = 90
_PREVIEW = 500
_FIELDS = {"url": "url", "page": "url", "cited page": "url", "page url": "url", "cited url": "url",
           "citations": "citations", "total citations": "citations", "date": "date"}
_SECRET = re.compile(r"(?:^|[-_/])(?:bearer|access|keys?|token|credential|api|cookie|secret|"
                     r"password|encrypted|customer|invite|preview|draft|payment|email)(?:[./_-]|$)"
                     r"|[A-Za-z0-9]{24,}|\d{7,}", re.I)


def _now():
    return datetime.now(UTC)


def _date(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError("Use valid YYYY-MM-DD dates.")


def _page(url):
    if not site_graph._safe(url, _ROOT) or _SECRET.search(url):
        raise ValueError("Use public HTTPS pages on getpurelabs.com without private paths, parameters or fragments.")
    return url


def _parse(body):
    if not isinstance(body, dict) or set(body) != {"text", "start", "end"}:
        raise ValueError("Supply the AI Performance CSV and its inclusive UTC date range.")
    start, end = _date(body["start"]), _date(body["end"])
    days = (end - start).days + 1
    if not 1 <= days <= 366 or end >= _now().date():
        raise ValueError("Select 1–366 complete past UTC days, ending before today.")
    text = body["text"]
    if (not isinstance(text, str) or len(text) > 2_097_152 or "\x00" in text
            or len(text.encode("utf-8", errors="replace")) > 2_097_152):
        raise ValueError("Provide a UTF-8 CSV up to 2 MiB.")
    rows, dates, variants = {}, set(), {}
    try:
        reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
        header = [_FIELDS.get(cell.strip().lower()) for cell in next(reader, [])]
        if (None in header or "citations" not in header or len(header) < 2 or len(set(header)) != len(header)):
            raise ValueError("Include only URL or Page, Citations or Total Citations, and optional Date. "
                             "For daily site totals use Date and Citations. Omit all grounding queries.")
        kind = "daily" if "url" not in header else "page_daily" if "date" in header else "pages"
        for i, cells in enumerate(reader, 1):
            if not cells:
                continue
            if i > _MAX_ROWS or len(cells) != len(header) or any(not c.isprintable() for c in cells):
                raise ValueError("Use up to 10,000 rows with exactly the selected columns.")
            row = dict(zip(header, (cell.strip() for cell in cells)))
            raw = row["citations"]
            if not re.fullmatch(r"(?:[0-9]{1,15}|[0-9]{1,3}(?:,[0-9]{3}){1,4})", raw):
                raise ValueError("Citations must be non-negative whole numbers.")
            count = int(raw.replace(",", ""))
            page, day = "", ""
            if "url" in row:
                page = _page(row["url"])
                if variants.setdefault(page.rstrip("/"), page) != page:
                    raise ValueError("Ambiguous page aliases. Check URLs with and without a trailing slash.")
            if "date" in row:
                day = row["date"]
                if not start <= _date(day) <= end:
                    raise ValueError("A CSV date falls outside the selected window.")
                dates.add(day)
            if rows.setdefault((page, day), count) != count:
                raise ValueError("Conflicting counts for the same page or date. Use a single report dimension.")
    except csv.Error:
        raise ValueError("Check the AI Performance CSV formatting and column sizes.") from None
    if not rows or sum(rows.values()) >= 2**53:
        raise ValueError("Provide a nonempty report with safe whole-number totals.")
    if "date" in header and len(dates) != days:
        raise ValueError("Include every date in the window. A missing row is not a reported zero.")
    return kind, rows


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Check the private AI Performance database.")
    if not path.exists() and not write:
        yield None
        return
    fd = os.open(path, os.O_NOFOLLOW | (os.O_RDWR | os.O_CREAT if write else os.O_RDONLY), 0o600)
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1 or info.st_uid != os.getuid():
            raise ValueError("Use a private database owned by this account.")
        if write:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS imports(
                id INTEGER PRIMARY KEY, start TEXT NOT NULL, end TEXT NOT NULL, kind TEXT NOT NULL,
                imported TEXT NOT NULL, n INTEGER NOT NULL, total INTEGER NOT NULL,
                UNIQUE(start,end,kind))""")
            db.execute("""CREATE TABLE IF NOT EXISTS counts(
                report INTEGER REFERENCES imports ON DELETE CASCADE, url TEXT NOT NULL,
                day TEXT NOT NULL, citations INTEGER NOT NULL, PRIMARY KEY(report,url,day))""")
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE name='imports' AND type='table'").fetchone():
            yield None
            return
        yield db


def _counts(db, report):
    if not report:
        return {}
    return {(row["url"], row["day"]): row["citations"] for row in
            db.execute("SELECT * FROM counts WHERE report=?", (report["id"],))}


def ingest(body):
    kind, rows = _parse(body)
    start, end = body["start"], body["end"]
    with _database(True) as db:
        old = db.execute("SELECT * FROM imports WHERE start=? AND end=? AND kind=?", (start, end, kind)).fetchone()
        if rows != _counts(db, old):
            if old:
                db.execute("DELETE FROM imports WHERE id=?", (old["id"],))
            key = db.execute("""INSERT INTO imports(start,end,kind,imported,n,total) VALUES(?,?,?,?,?,?)""",
                             (start, end, kind, _now().isoformat(timespec="seconds"),
                              len(rows), sum(rows.values()))).lastrowid
            db.executemany("INSERT INTO counts VALUES(?,?,?,?)", ((key, u, d, n) for (u, d), n in rows.items()))
            db.execute("DELETE FROM imports WHERE id NOT IN (SELECT id FROM imports ORDER BY id DESC LIMIT ?)",
                       (_KEEP,))
    return snapshot()


def _page_counts(rows, days):
    counts, coverage = Counter(), Counter()
    for (page, day), value in rows.items():
        _page(page)
        counts[page] += value
        coverage[page] += 1 if day else days
    return counts, coverage


def _history(report):
    is_site = report["kind"] == "daily"
    return dict(start=report["start"], end=report["end"], kind=report["kind"], rows=report["n"],
                imported=report["imported"], citations=report["total"] if is_site else None,
                page_citations=None if is_site else report["total"])


def snapshot(domain=_SITE):
    if domain != _SITE:
        raise ValueError("AI Performance imports cover getpurelabs.com only.")
    result = dict(metrics=dict(citations=None, page_citations=None, pages=None, cited_pages=None,
                               days=None, previous_citations=None, change=None, change_pct=None, imports=0),
                  start=None, end=None, kind=None, pages=[], daily=[], history=[], opportunities=[],
                  summary="Bing AI Performance · unmeasured",
                  notes=[
                      "User-supplied Bing Webmaster Tools CSV. Property, source and coverage are unverified. "
                      "Date-only files are attributed to getpurelabs.com by the importer.",
                      "Site citations use Date and Citations only. Page counts cover the supplied URLs. "
                      "Never add page and site totals or count them as reviewed answers or backlinks.",
                      "Shows the latest ending window. The most recent page export for that range wins. "
                      "Changes require an immediately preceding equal window of the same kind.",
                      f"Repeat rows count once. Corrected files replace the matching range and kind. "
                      f"Retains {_KEEP} imports locally and previews {_PREVIEW} pages.",
                  ])
    with _database() as db:
        if db is None:
            return result
        reports = list(db.execute("SELECT * FROM imports ORDER BY end DESC, id DESC"))
        if not reports:
            return result
        latest = reports[0]
        start, end = _date(latest["start"]), _date(latest["end"])
        days = (end - start).days + 1

        def find(kinds, previous=False):
            for item in reports:
                offset = days if previous else 0
                if (item["kind"] in kinds and _date(item["start"]).toordinal() == start.toordinal() - offset
                        and _date(item["end"]).toordinal() == end.toordinal() - offset):
                    return item
            return None

        site = find(("daily",))
        before = find(("daily",), True) if site else None
        page = find(("pages", "page_daily"))
        daily_rows = _counts(db, site)
        pages = _counts(db, page)
        prior = _counts(db, find((page["kind"],), True)) if page else {}
    result.update(start=str(start), end=str(end), kind=latest["kind"], history=[_history(r) for r in reports])
    metrics = result["metrics"]
    metrics.update(days=days, imports=len(reports))
    labels = []
    if site:
        metrics["citations"] = site["total"]
        labels.append(f"{site['total']:,} reported site citations")
        if before:
            delta = site["total"] - before["total"]
            metrics.update(previous_citations=before["total"], change=delta,
                           change_pct=round(delta / before["total"] * 100, 2) if before["total"] else None)
    page_days = Counter()
    if page:
        totals, coverage = _page_counts(pages, days)
        previous, prior_coverage = _page_counts(prior, days)
        metrics.update(pages=len(totals), cited_pages=sum(c > 0 for c in totals.values()),
                       page_citations=page["total"])
        labels.append(f"{metrics['cited_pages']:,} cited pages in the sample")
        for url in sorted(totals, key=lambda u: (-totals[u], u))[:_PREVIEW]:
            old = previous[url] if coverage[url] == prior_coverage[url] == days else None
            result["pages"].append(dict(url=url, citations=totals[url], days=coverage[url],
                                        previous=old, change=totals[url]-old if old is not None else None))
        for (_, day), count in pages.items():
            if day:
                page_days[day] += count
        if any(n != days for n in coverage.values()):
            result["notes"].append("Sparse page series include reported dates only. Partial pages have no change.")
    for day in sorted(set(page_days) | {d for _, d in daily_rows}):
        result["daily"].append(dict(date=day, citations=daily_rows.get(("", day)), page_citations=page_days.get(day)))
    result["summary"] = "Bing AI Performance · " + " · ".join(labels)
    return result
