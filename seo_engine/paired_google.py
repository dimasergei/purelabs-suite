"""Local history for explicit transfers from the paired Admin Studio tab.

The bridge owns consent. This reader never opens a grant, contacts a provider,
or merges an imported report into the service-account or CSV stores.
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from . import store

_SITE = "getpurelabs.com"
_SITES = ("https://getpurelabs.com/", "sc-domain:getpurelabs.com")
_PROPERTY = "properties/567971585"
_FILE = "paired_google.sqlite"
_ZONE = ZoneInfo("America/Los_Angeles")
_KEEP = 90
_MAX_BYTES = 256 * 1024
_WINDOWS = ("current", "previous")
_GSC = {"clicks": "clicks", "impressions": "impressions", "ctr": "ctr_pct", "position": "position"}
_GA = {"sessions": "sessions", "activeUsers": "active_users", "engagedSessions": "engaged_sessions",
       "keyEvents": "key_events"}
_TABLES = ("periods", "pages", "queries", "channels", "ctr_opportunities", "history")
_CTR_NOTE = ("CTR review compares at least 50 impressions in both periods, current position up to 20 and a "
             "change of at most one position. Click gap applies the prior CTR to current impressions with a "
             "minimum one-click difference. Page and query estimates overlap. This scenario cannot predict gains.")
_REASONS = {"ok": "One or both periods have no reported total.",
            "disconnected": "No eligible connected Google reporting grant.",
            "unavailable": "Google reporting is unavailable for this property."}
_CHANNELS = {"Direct", "Cross-network", "Paid Shopping", "Paid Search", "Paid Social", "Paid Video",
             "Display", "Paid Other", "Organic Shopping", "Organic Social", "Organic Video", "Organic Search",
             "Referral", "Email", "Affiliates", "Audio", "SMS", "Mobile Push Notifications", "Unassigned",
             "(other)", "(not set)"}
# Mirror the public query vocabulary in Admin's studio-search-performance.js.
_TERMS = set("""
a an the and or for of in at by on with to from is are which who where when can do does
what how why vs versus without as you your my it use using find free online examples example tools tool
pure labs lab purelabs getpurelabs get data research researcher researchers scientific science technical
documentation documented document documents sample samples identifier identifiers tracking trace traceable
traceability record records handoff handoffs guide guides source sources tracing dataset datasets reporting
report reports results result check checks checking template templates worksheet worksheets audit verified
certificates certificate analysis coa coas read reading interpret interpreting compare comparing verify
verification scope accreditation accredited quality control assurance safety sheet sheets sds msds standard
standards uncertainty measurement measurements unit units conversion convert converter calculator formula
calculation metric concentration literacy provenance reproducibility transparent transparency glossary
supplier suppliers checklist mismatch mismatched batch lot number testing tests test third party independent
laboratory labelling purity peptide peptides products product reviews review canada canadian
best official website site search brand education teaching classroom exercise exercises citation citations
meaning explain explained difference between limits detection limit value values less than decimal
mg mcg ug g l ml ppm ppb mass volume percent iso 17025 87 denominator
""".split())
_PAGE = re.compile(
    r"https://(?:www\.)?getpurelabs\.com/(?:"
    r"(?:about|contact|faq|research-glossary|unit-converter)/?|"
    r"(?:research-documentation|research-tools|guides|articles|blog|research|resources)(?:/[a-z0-9-]+)?/?)?"
)
_PRIVATE = re.compile(
    r"[0-9]{6}|[a-z0-9]{24}|(?:^|[-/])(?:admin|account|private|preview|auth|profile|password|secret|order|"
    r"token|checkout|customer|session|email|draft|reset|login|bearer|cookie|api-key|oauth|credentials)(?:[-/]|$)"
)


def _now():
    return datetime.now(UTC)


def _dates(now):
    end = now.astimezone(_ZONE).date() - timedelta(days=4)
    return {key: {"start": str(end - timedelta(days=n + 27)), "end": str(end - timedelta(days=n))}
            for key, n in zip(_WINDOWS, (0, 28))}


def _require(ok):
    if not ok:
        raise ValueError("Invalid private Google report. Refresh it in Admin Studio and try again.")


def _object(row, keys):
    _require(type(row) is dict and row.keys() == set(keys))


def _measure(row, fields):
    if row is None:
        return None
    _object(row, fields)
    _require(any(value is not None for value in row.values()))
    clean = {}
    for key in fields:
        value = row[key]
        if value is not None:
            _require(type(value) in (int, float) and 0 <= value <= 2**53 - 1 and math.isfinite(value))
            if key not in ("ctr", "position", "keyEvents"):
                _require(int(value) == value)
                value = int(value)
        clean[key] = value
    if fields is _GSC:
        clicks, views, ctr, pos = (clean[k] for k in fields)
        _require(ctr is None or ctr <= 1)
        _require(pos is None or pos >= 1 or pos == views == 0)
        if views == 0:
            _require(ctr in (None, 0) and pos in (None, 0))
        if clicks is not None and views is not None:
            _require(clicks <= views)
            if views and ctr is not None:
                _require(math.isclose(clicks / views, ctr, abs_tol=1e-6))
    return clean


def _label(field, value, site):
    _require(type(value) is str and 0 < len(value) <= 500)
    if field == "channel":
        _require(value in _CHANNELS)
    elif field == "query":
        _require(len(value) <= 120 and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 -]*", value))
        _require(value == " ".join(value.split()) and set(re.split("[ -]+", value.lower())) <= _TERMS)
    else:
        _require(_PAGE.fullmatch(value) and not _PRIVATE.search(value))
        _require(site == _SITES[1] or value.startswith(_SITES[0]))
    return value


def _rows(rows, field, site):
    _require(type(rows) is list and len(rows) <= 200)
    fields = _GA if field == "channel" else _GSC
    items = {}
    for row in rows:
        _object(row, (field, *_WINDOWS))
        key = _label(field, row[field], site)
        _require(key not in items and any(row[w] is not None for w in _WINDOWS))
        items[key] = {field: key, **{w: _measure(row[w], fields) for w in _WINDOWS}}
    # The union of two independent 100-row previews can contain 200 labels.
    for w in _WINDOWS:
        _require(sum(item[w] is not None for item in items.values()) <= 100)
    return [items[k] for k in sorted(items)]


def _validate(report, timestamp, *, totals_only=False):
    _object(report, (*_WINDOWS, "gsc", "ga4"))
    out = _dates(timestamp)
    if any(report[w] != out[w] for w in _WINDOWS):
        raise ValueError("Refresh the Google report. Use two adjacent 28-day windows ending four days ago Pacific time.")
    evidence = False
    for source, prop, fields, tables in (
        ("gsc", "site", _GSC, {"pages": "page", "queries": "query"}),
        ("ga4", "property", _GA, {"channels": "channel"}),
    ):
        raw = report[source]
        if totals_only:
            tables = {}
        _object(raw, ("status", "reason", prop, *_WINDOWS, *tables))
        state = raw["status"]
        _require(type(state) is str and state in _REASONS and raw["reason"] in ("", _REASONS[state]))
        if source == "gsc":
            _require(raw[prop] in _SITES if state == "ok" else raw[prop] is None)
        else:
            _require(raw[prop] == _PROPERTY)
        valid = {prop: raw[prop], "status": state, "reason": raw["reason"]}
        valid.update({w: _measure(raw[w], fields) for w in _WINDOWS})
        valid.update({key: _rows(raw[key], field, raw[prop]) for key, field in tables.items()})
        measured = any(valid[w] is not None for w in _WINDOWS) or any(valid[k] for k in tables)
        _require(state == "ok" or not measured)
        evidence |= measured
        out[source] = valid
    if not totals_only and not evidence:
        raise ValueError("No Google measurements to import. Check the connected reports in Admin Studio.")
    return out


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Check the private paired report database.")
    if not write and not path.exists():
        yield None
        return
    mode = os.O_RDWR | os.O_CREAT if write else os.O_RDONLY
    fd = os.open(path, mode | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_uid != os.getuid()
                or meta.st_mode & 0o077):
            raise ValueError("Use an owner-only paired Google report database.")
    finally:
        os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * _MAX_BYTES)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS captures(
                id INTEGER PRIMARY KEY, received TEXT NOT NULL, end_day TEXT NOT NULL,
                digest TEXT NOT NULL UNIQUE, totals TEXT NOT NULL, payload TEXT NOT NULL)""")
        yield db


def _encode(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":"), sort_keys=True)


def _totals(report):
    return {**report, "gsc": {k: v for k, v in report["gsc"].items() if k not in ("pages", "queries")},
            "ga4": {k: v for k, v in report["ga4"].items() if k != "channels"}}


def ingest(payload):
    """Validate the report before opening storage. Identical repeats are idempotent."""
    now = _now()
    report = _validate(payload, now)
    body = _encode(report)
    _require(len(body) <= _MAX_BYTES)
    digest = hashlib.sha256(body.encode()).hexdigest()
    with _database(write=True) as db:
        saved = db.execute("""INSERT INTO captures(received,end_day,digest,totals,payload)
            VALUES(?,?,?,?,?) ON CONFLICT(digest) DO NOTHING""", (
                now.isoformat(timespec="seconds"), report["current"]["end"], digest,
                _encode(_totals(report)), body)).rowcount == 1
        if saved:
            db.execute("DELETE FROM captures WHERE id NOT IN (SELECT id FROM captures ORDER BY id DESC LIMIT ?)",
                       (_KEEP,))
    return dict(snapshot(), saved=saved, reason="Private Google report saved." if saved else "Report already saved.")


def _flat(row, fields):
    values = {local: (row or {}).get(key) for key, local in fields.items()}
    if fields is _GSC:
        if values["impressions"] == 0:
            values.update(ctr_pct=None, position=None)
        elif values["ctr_pct"] is not None:
            values["ctr_pct"] = round(100 * values["ctr_pct"], 6)
    return values


def _share(value, total):
    return round(100 * value / total, 5) if total and value is not None else None


def _compare(current, previous):
    values = current.copy()
    for key, value in current.items():
        before = previous[key]
        values["previous_" + key] = before
        change = None if value is None or before is None else round(value - before, 6)
        values["change_" + key.replace("_pct", "_pp")] = change
    return values


def _period(report, w):
    return dict(period=w, **report[w], **_flat(report["gsc"][w], _GSC), **_flat(report["ga4"][w], _GA),
                site=report["gsc"]["site"], property=report["ga4"]["property"],
                gsc_status=report["gsc"]["status"], ga4_status=report["ga4"]["status"])


def _detail(report, table, field):
    channels = table == "channels"
    rows = []
    for raw in report["ga4" if channels else "gsc"][table]:
        pair = [_flat(raw[w], _GA if channels else _GSC) for w in _WINDOWS]
        if channels:
            for w, values in zip(_WINDOWS, pair):
                total = (report["ga4"][w] or {}).get("sessions")
                values.update(session_share_pct=_share(values["sessions"], total),
                              engagement_rate_pct=_share(values["engaged_sessions"], values["sessions"]))
        rows.append({field: raw[field], **_compare(*pair)})
    metric = "sessions" if channels else "impressions"
    return sorted(rows, key=lambda r: (r[metric] is None, -(r[metric] or 0), r[field]))


def _review(rows, field):
    """Prior CTR scenario at comparable positions. Keep the two dimensions separate."""
    for row in rows:
        if (min(row["impressions"] or 0, row["previous_impressions"] or 0) < 50
                or any(row[k] is None for k in ("clicks", "previous_clicks", "ctr_pct", "previous_ctr_pct",
                                                "position", "previous_position"))
                or abs(row["change_position"]) > 1 or row["position"] > 20):
            continue
        gap = row["impressions"] * row["previous_clicks"] / row["previous_impressions"] - row["clicks"]
        if gap >= 1:
            yield dict(dimension=field, item=row[field], click_gap=round(gap, 2),
                       impressions=row["impressions"], clicks=row["clicks"], ctr_pct=row["ctr_pct"],
                       previous_ctr_pct=row["previous_ctr_pct"], change_ctr_pp=row["change_ctr_pp"],
                       position=row["position"], previous_position=row["previous_position"])


def _load():
    with _database() as db:
        if db is None:
            return None, []
        rows = db.execute("SELECT id, received, end_day, totals FROM captures ORDER BY id DESC LIMIT ?",
                          (_KEEP,)).fetchall()
        if not rows:
            return None, []
        latest = db.execute("SELECT payload, digest FROM captures WHERE id=?", (rows[0]["id"],)).fetchone()
    history = []
    try:
        for row in rows:
            when = datetime.fromisoformat(row["received"])
            _require(when.tzinfo == UTC and when.isoformat(timespec="seconds") == row["received"])
            report = _validate(json.loads(row["totals"]), when, totals_only=True)
            _require(report["current"]["end"] == row["end_day"])
            history.append(dict(received=row["received"], **_period(report, "current")))
        body = latest["payload"]
        _require(len(body) <= _MAX_BYTES and hashlib.sha256(body.encode()).hexdigest() == latest["digest"])
        current = _validate(json.loads(body), datetime.fromisoformat(rows[0]["received"]))
        _require(_encode(_totals(current)) == rows[0]["totals"])
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError, AttributeError):
        raise ValueError("Check the saved paired Google report history.") from None
    return current, history


def snapshot(domain=_SITE):
    """Display one coherent import and its previous windows without provider calls."""
    if domain != _SITE:
        raise ValueError("Paired Google reporting covers getpurelabs.com only.")
    report, history = _load()
    out = {k: [] for k in _TABLES}
    metrics = dict(reports=len(history))
    out.update(summary="No paired Google measurements. Send a report from Admin Studio.",
               metrics=metrics, opportunities=[], notes=[])
    if report is None:
        return out
    out["history"] = history
    out["periods"] = [_period(report, w) for w in _WINDOWS]
    out["pages"] = _detail(report, "pages", "page")
    out["queries"] = _detail(report, "queries", "query")
    out["channels"] = _detail(report, "channels", "channel")
    candidates = [*_review(out["pages"], "page"), *_review(out["queries"], "query")]
    out["ctr_opportunities"] = sorted(candidates, key=lambda r: -r["click_gap"])
    for item in out["ctr_opportunities"][:8]:
        page = item["dimension"] == "page"
        out["opportunities"].append(dict(
            title="Review the page title and snippet" if page else "Review the search intent",
            url=item["item"] if page else "", priority="medium",
            detail=f"{item['item']} · CTR changed by {item['change_ctr_pp']:+.2f} points at a similar position."))
    for source, fields in (("gsc", _GSC), ("ga4", _GA)):
        metrics.update(_compare(*[_flat(report[source][w], fields) for w in _WINDOWS]))
    organic = next((r for r in out["channels"] if r["channel"] == "Organic Search"), {})
    metrics.update(organic_sessions=organic.get("sessions"), organic_share_pct=organic.get("session_share_pct"),
                   change_organic_sessions=organic.get("change_sessions"), ctr_opportunities=len(candidates))
    end = report["current"]["end"]
    items = [f"28 days through {end}"]
    for field, label in (("clicks", "search clicks"), ("sessions", "sessions")):
        amount = metrics[field]
        items.append(f"{amount:,} {label}" if amount is not None else f"{label} unmeasured")
    out["summary"] = " · ".join(items)
    out["notes"] = [
        "Owner-transferred Admin Studio snapshot. Search Console dates are Pacific. GA4 uses the property timezone. "
        "Only the latest transfer supplies the comparison. Missing observations stay blank.",
        "Up to 100 results per period and dimension before privacy filtering. Totals come from separate reports. "
        "Channel shares use total sessions. Users can appear in several channels.",
        _CTR_NOTE,
        "The latest 90 distinct imports include same-day revisions and overlapping windows. Never sum the history.",
    ]
    if report["current"]["end"] != _dates(_now())["current"]["end"]:
        out["notes"].insert(0, "This is a historical snapshot. Refresh in Admin Studio for a current comparison.")
    return out


def preview(properties, *, search_details=False):
    """Project one owner transfer for missing local reports without changing their stores.

    Paired measurements have different filters from native Google sync and CSVs.
    Keep separate field names so forecasts, alerts, exports and page joins cannot
    mistake a filtered sample for the native dataset.
    """
    if not properties:
        return {}
    try:
        saved = snapshot()
    except (OSError, sqlite3.Error, ValueError):
        return {"notes": ["Google history is unreadable. Check the private snapshot on this Mac."]}
    if not saved["periods"]:
        return {}
    current, previous = saved["periods"]
    tables, metrics, labels = {}, {}, []
    fields = ["period", "start", "end"]
    for source, identity, names, total, label in (
        ("gsc", "site", _GSC.values(), "clicks", "search clicks"),
        ("ga4", "property", _GA.values(), "sessions", "sessions"),
    ):
        if source not in properties or current[source + "_status"] != "ok":
            continue
        if properties[source] and properties[source] != current[identity]:
            continue
        details = saved["channels"] if source == "ga4" else saved["pages"] or saved["queries"]
        if not details and all(p[k] is None for p in (current, previous) for k in names):
            continue
        fields.extend(names)
        value = current[total]
        labels.append(f"{value:,} {label}" if value is not None else f"{label} unmeasured")
        for key in names:
            metrics["paired_" + key] = current[key]
        if source == "ga4":
            tables["paired_channels"] = saved["channels"]
        elif search_details:
            tables["paired_pages"] = saved["pages"]
            tables["paired_queries"] = saved["queries"]
            tables["paired_ctr_reviews"] = saved["ctr_opportunities"]
            tables["paired_near_top_ten"] = sorted((
                dict(dimension=field, item=r[field], clicks=r["clicks"],
                     impressions=r["impressions"], ctr_pct=r["ctr_pct"], position=r["position"])
                for field, table in (("page", "pages"), ("query", "queries")) for r in saved[table]
                if r["position"] is not None and 10 < r["position"] <= 20 and r["impressions"]
            ), key=lambda r: -r["impressions"])
    if not labels:
        return {}
    tables["paired_periods"] = [{k: p[k] for k in fields} for p in saved["periods"]]
    notes = ["Paired values come from the last owner transfer in Google history. "
             "The service account and CSV data stay separate. A blank cell means unmeasured.",
             "Search Console uses Pacific dates and GA4 uses property dates. Each preview covers up to "
             "100 results per period and dimension before privacy filtering."]
    if search_details:
        notes.append("Page and query previews overlap. Totals are reported independently. "
                     "Near top ten shows average positions above 10 through 20 with observed impressions.")
        notes.append(_CTR_NOTE)
    historical = current["end"] != _dates(_now())["current"]["end"]
    if historical:
        notes.append("Refresh Google performance in Admin Studio and save a new transfer to this Mac.")
    prefix = "Historical paired report" if historical else "Paired report"
    return dict(summary=" · ".join([f"{prefix} through {current['end']}", *labels]),
                metrics=metrics, notes=notes, **tables)
