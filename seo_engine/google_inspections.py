"""Private history for Pure Admin's pure-url-inspection.json export.

These imported observations describe the version in Google's index. They
cannot trigger a fetch, a submission or an indexing request.
"""
import json
import os
import re
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from . import store

_FILE = "google_inspections.sqlite"
_ZONE = ZoneInfo("America/Toronto")
_HOME = "https://getpurelabs.com/"
_SITES = (_HOME, "sc-domain:getpurelabs.com")
_LIMIT = 500
_KEEP = 5000
_BYTES = 1024 * 1024
_GUIDE = re.compile(r"research-(?:documentation|tools|glossary)(?:/[a-z][a-z0-9]{0,31}(?:-[a-z0-9]{1,32})*)?")
_PRIVATE = re.compile(
    r"\d{6}|[a-z0-9]{24}|(?:^|[-/])(?:products?|catalog|shop|buy|sale|pricing|offers?|downloads?|internal|"
    r"secret|keys?|protected|unlisted|members?|profiles?|billing|drafts?|private|preview|admin|tokens?|"
    r"sessions?|password|accounts?|auth|customers?|orders?|checkout|email|reset|login|logout|bearer|"
    r"cookie|oauth|credentials)(?:-|$)"
)
_STATES = {
    "verdict": ("PASS", "NEUTRAL", "FAIL", "VERDICT_UNSPECIFIED", "PARTIAL"),
    "robots_txt_state": ("ROBOTS_TXT_STATE_UNSPECIFIED", "ALLOWED", "DISALLOWED"),
    "indexing_state": ("INDEXING_STATE_UNSPECIFIED", "INDEXING_ALLOWED", "BLOCKED_BY_META_TAG",
                       "BLOCKED_BY_HTTP_HEADER", "BLOCKED_BY_ROBOTS_TXT"),
    "page_fetch_state": ("PAGE_FETCH_STATE_UNSPECIFIED", "SUCCESSFUL", "SOFT_404", "BLOCKED_ROBOTS_TXT",
                         "NOT_FOUND", "ACCESS_DENIED", "SERVER_ERROR", "REDIRECT_ERROR", "ACCESS_FORBIDDEN",
                         "BLOCKED_4XX", "INTERNAL_CRAWL_ERROR", "INVALID_URL"),
}
# Coverage is Google's localized free text, unlike the enum fields. Preserve
# only known en-US labels, so a file cannot insert arbitrary text into history.
_COVERAGE = {
    "Submitted and indexed", "Indexed, not submitted in sitemap", "Indexed, not submitted in any sitemap",
    "Indexed, though blocked by robots.txt", "Indexed without content", "URL is unknown to Google",
    "URL is on Google", "URL is not on Google", "Page is indexed", "Indexed", "Not indexed",
    "Crawled - currently not indexed", "Discovered - currently not indexed", "Page with redirect",
    "Alternate page with proper canonical tag", "Duplicate without user-selected canonical",
    "Duplicate, Google chose different canonical than user", "Duplicate, submitted URL not selected as canonical",
    "Blocked by robots.txt", "Blocked by page removal tool", "Blocked by other 4xx issue",
    "Blocked due to unauthorized request (401)", "Blocked due to access forbidden (403)",
    "Not found (404)", "Soft 404", "Server error (5xx)", "Redirect error", "Excluded by 'noindex' tag",
    "Excluded by ‘noindex’ tag", "Submitted URL marked 'noindex'", "Submitted URL blocked by robots.txt",
    "Submitted URL not found (404)", "Submitted URL seems to be a Soft 404", "Submitted URL has crawl issue",
}
_COMPARE = (*_STATES, "coverage_state", "google_canonical", "user_canonical")
_FIELDS = {"site", "url", "checked_at", "last_crawl_time", *_COMPARE}


def _now():
    return datetime.now(UTC)


def _require(condition):
    if not condition:
        raise ValueError("Invalid Google inspection export. Use the original file from Admin Studio.")


def _url(value):
    _require(type(value) is str and value.startswith(_HOME) and len(value) <= 400)
    path = value[len(_HOME):]
    _require(path in ("", "research-library/study-design") or
             (_GUIDE.fullmatch(path) and not _PRIVATE.search(path)))


def _timestamp(value, *, checked=False):
    suffix = r"\.\d{3}Z" if checked else r"(?:\.\d{1,9})?Z"
    _require(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d" + suffix, value, re.ASCII))
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid inspection date.") from None


def _validated(row, now):
    _require(type(row) is dict and row.keys() == _FIELDS and row["site"] in _SITES)
    _url(row["url"])
    checked = _timestamp(row["checked_at"], checked=True)
    _require(2022 <= checked.year and checked <= now + timedelta(minutes=1))
    if row["last_crawl_time"] is not None:
        _require(_timestamp(row["last_crawl_time"]) <= checked + timedelta(minutes=1))
    for key, allowed in _STATES.items():
        _require((key != "verdict" and row[key] is None) or row[key] in allowed)
    for key in ("google_canonical", "user_canonical"):
        if row[key] is not None:
            _url(row[key])
    label = row["coverage_state"]
    _require(label is None or type(label) is str and label in _COVERAGE)
    return checked.astimezone(_ZONE).date().isoformat()


def _distinct(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _parse(body, now):
    try:
        if type(body) is str:
            _require(len(body) <= _BYTES and len(body.encode()) <= _BYTES)
            body = json.loads(body, object_pairs_hook=_distinct)
        _require(type(body) is list and 1 <= len(body) <= _LIMIT)
        rows = [(_validated(row, now), row) for row in body]
        _require(len({r["url"] for _, r in rows}) == len(rows) and len(_encode(body)) <= _BYTES)
        return rows
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError("Use an unmodified Google URL Inspection export with 1–500 unique Pure pages.") from None


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Check the private Google inspection database.")
    if not write and not path.exists():
        yield None
        return
    flags = (os.O_RDWR | os.O_CREAT) if write else os.O_RDONLY
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_uid != os.getuid()
                or meta.st_mode & 0o077):
            raise ValueError("Use an owner-only inspection database.")
    finally:
        os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 16384)
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS checks(
                url TEXT NOT NULL, day TEXT NOT NULL, checked TEXT NOT NULL,
                payload TEXT NOT NULL, PRIMARY KEY(url,day))""")
        yield db


def ingest(body):
    """Save the newest check for each page and Toronto day, atomically."""
    rows = _parse(body, _now())
    inserted = set()
    with _database(write=True) as db:
        for day, row in rows:
            url, stamp, payload = row["url"], row["checked_at"], _encode(row)
            prior = db.execute("SELECT checked,payload FROM checks WHERE url=? AND day=?", (url, day)).fetchone()
            if prior and stamp <= prior[0]:
                if stamp == prior[0] and payload != prior[1]:
                    raise ValueError("Conflicting inspection results at the same check time.")
                continue
            db.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?)", (url, day, stamp, payload))
            inserted.add((url, day))
        if db.execute("SELECT count(DISTINCT url) FROM checks").fetchone()[0] > _LIMIT:
            raise ValueError("This history supports up to 500 distinct public Pure pages.")
        # Keep at least the last observation of each page, even when a
        # different group of pages has been checked more recently.
        db.execute("""DELETE FROM checks WHERE rowid IN (
            SELECT rowid FROM checks ORDER BY
            (row_number() OVER (PARTITION BY url ORDER BY day DESC) = 1) DESC,
            checked DESC, url LIMIT -1 OFFSET ?)""", (_KEEP,))
        history = _read(db)
        added = sum((r["url"], r["checked_day"]) in inserted for r in history)
    return dict(_report(history), added=added, saved=bool(added),
                reason=f"Saved {added} page check{'s' if added != 1 else ''}." if added else "No newer checks retained.")


def _read(db):
    if db is None:
        return []
    records = db.execute("SELECT url, day, checked, payload FROM checks ORDER BY checked, url LIMIT ?", (_KEEP + 1,)).fetchall()
    _require(len(records) <= _KEEP)
    now = _now()
    rows = []
    for url, day, stamp, text in records:
        try:
            row = json.loads(text, object_pairs_hook=_distinct)
            _require(_validated(row, now) == day and row["url"] == url and row["checked_at"] == stamp)
            _require(_encode(row) == text)
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise ValueError("Check the private inspection history.") from None
        rows.append(dict(row, checked_day=day))
    return rows


def snapshot(domain="getpurelabs.com"):
    if domain != "getpurelabs.com":
        raise ValueError("URL Inspection applies only to getpurelabs.com.")
    with _database() as db:
        rows = _read(db)
    return _report(rows)


def _report(rows):
    latest = {}
    for row in rows:
        prior = latest.get(row["url"])
        row["previous_day"] = prior["checked_day"] if prior else None
        gap = (datetime.fromisoformat(row["checked_day"]) - datetime.fromisoformat(prior["checked_day"])).days if prior else None
        comparable = gap == 1 and row["site"] == prior["site"]
        google, declared = row["google_canonical"], row["user_canonical"]
        row.update(days_between=gap, previous_verdict=prior["verdict"] if comparable else None,
                   changed_fields=", ".join(k for k in _COMPARE if row[k] != prior[k]) if comparable else None,
                   verdict_changed=row["verdict"] != prior["verdict"] if comparable else None,
                   canonical_mismatch=google != declared if google and declared else None)
        latest[row["url"]] = row
    pages = sorted(latest.values(), key=lambda r: r["url"])
    counts = {k: sum(p["verdict"] == k for p in pages) for k in ("PASS", "NEUTRAL", "FAIL")}
    metrics = dict(inspection_pages=len(pages), inspection_checks=len(rows), inspection_pass=counts["PASS"],
                   inspection_excluded=counts["NEUTRAL"], inspection_fail=counts["FAIL"],
                   inspection_unknown=len(pages)-sum(counts.values()),
                   inspection_changes=sum(bool(p["changed_fields"]) for p in pages),
                   inspection_canonical_mismatches=sum(p["canonical_mismatch"] is True for p in pages))
    summary = (f"{len(pages)} inspected pages · {counts['PASS']} passed · latest check {rows[-1]['checked_day']}"
               if rows else "Google URL Inspection unmeasured.")
    return dict(metrics=metrics, summary=summary, inspection_pages=pages, inspection_history=rows[-1000:][::-1],
                opportunities=[], notes=[
                    "Owner-imported Google index records. Each page shows its latest observation of Google’s indexed version.",
                    "Changes compare consecutive Toronto dates on the same property. Missing dates and canonical values stay unknown.",
                    "Only the last check per page and date is retained. History displays the latest 1,000 of up to 5,000 saved checks."
                ])


def import_file(path, *, expected_pages=None):
    """Import one explicitly chosen local export, preserving the web validation rules."""
    if store.ROOT.is_symlink() or store.ROOT.stat().st_uid != os.getuid():
        raise ValueError("Run this command from your local PureStudio project.")
    if not os.fspath(path).lower().endswith(".json"):
        raise ValueError("Choose an inspection JSON file.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        meta = os.fstat(source.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_uid != os.getuid()
                or meta.st_mode & 0o022 or not 0 < meta.st_size <= _BYTES):
            raise ValueError("Choose a local export you own, up to 1 MiB.")
        data = source.read(_BYTES + 1)
        if len(data) != meta.st_size:
            raise ValueError("The export changed. Choose a completed download.")
    raw = data.decode("utf-8")
    if expected_pages is not None and len(_parse(raw, _now())) != expected_pages:
        raise ValueError("This file has a different page count. Choose the intended export.")
    return ingest(raw)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Save a Google inspection export on this Mac.")
    parser.add_argument("--import-file", required=True, metavar="JSON")
    parser.add_argument("--expect-pages", type=int, metavar="COUNT")
    args = parser.parse_args()
    try:
        report = import_file(args.import_file, expected_pages=args.expect_pages)
    except (OSError, sqlite3.Error, UnicodeError):
        parser.exit(1, "Could not read the selected export or local history. "
                       "Choose the JSON file in Google history.\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(report["reason"], report["summary"])


if __name__ == "__main__":
    main()
