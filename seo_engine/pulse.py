"""Offline, opt-in SEO report history. Only known counters and dates enter SQLite.

The worker may use due() before building reports. capture() repeats that check
under the write lock. No dashboard reads, report imports or external sends here.
"""
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import store

_SITE = "getpurelabs.com"
_ZONE = ZoneInfo("America/Toronto")
_FILE = "pulse.sqlite"
_DEFAULTS = dict(enabled=False, change_pct=20, min_count=1, points=5)
_KEEP = {"daily": 366, "manual": 120}

# Allowlist doubles as the export schema. Never flatten a user's report into storage.
_FIELDS = {
    "campaign": "current target",
    "coverage": "direct_publishers covered broken_targets restricted unverified directories wordpress_publishers",
    "history": "pairs reclaimable unavailable pending_loss",
    "graph": "pages broken_links unchecked_links orphan_candidates redirect_links",
    "quality": "pages partial_pages affected_pages schema_issues accessibility_issues",
    "rankings": "measured queries top_ten",
    "share": "positions share_pct partial",
    "ai": "answers providers prompts citation_rate_pct direct wordpress",
    "perception": "answers brands mentions mention_rate_pct favorable_pct negative gaps",
    "analytics": "clicks impressions ctr_pct sessions engaged_sessions ai_referral_sessions",
    "console": "pages_clicks pages_impressions pages_rows queries_clicks queries_impressions queries_rows",
    "activity": "passes checked_sources invitation_matches cooling",
    "register": "commitments overdue failed opt_outs",
}
_KEYS = {module: fields.split() for module, fields in _FIELDS.items()}
# Metric, label, preferred direction, action, required like-sized samples.
_RULES = {
    "campaign_current": ("Credited publishers", 1, "Check attribution and target eligibility in Autopilot.", ("campaign_target",)),
    "coverage_direct_publishers": ("Direct publisher candidates", 1, "Review source freshness and qualification in Coverage.", ()),
    "coverage_covered": ("Educational destinations covered", 1, "Review resource attribution and eligibility in Coverage.", ()),
    "coverage_broken_targets": ("Broken destinations", -1, "Verify the destination and restore the intended resource.", ()),
    "history_reclaimable": ("Confirmed missing direct links", -1, "Review the two-date evidence in Link History.", ()),
    "history_unavailable": ("Unavailable source checks", -1, "Inspect failed checks before classifying any losses.", ()),
    "graph_broken_links": ("Broken internal links", -1, "Inspect referring pages in the internal link graph.", ("graph_pages",)),
    "graph_orphan_candidates": ("Possible orphans", -1, "Review reachability and the sitemap before adding links.", ("graph_pages",)),
    "quality_affected_pages": ("Pages with findings", -1, "Triage the latest technical checks by severity.", ("quality_pages",)),
    "quality_schema_issues": ("Schema findings", -1, "Inspect affected templates in Technical Quality.", ("quality_pages",)),
    "rankings_top_ten": ("Top-ten rankings", 1, "Review matched keywords, markets and search depth.", ("rankings_measured",)),
    "share_share_pct": ("Organic position share", 1, "Confirm movement on matched searches in Share of Voice.", ("share_positions",)),
    "ai_citation_rate_pct": ("Observed AI citation rate", 1, "Check matched prompts, providers and answer URLs.", ("ai_answers", "ai_prompts", "ai_providers")),
    "perception_mention_rate_pct": ("Reviewed brand mention rate", 1, "Compare prompt mix and brand panels in AI Brand Performance.", ("perception_answers", "perception_brands")),
    "analytics_clicks": ("Search clicks", 1, "Inspect the saved Google search periods and landing pages.", ()),
    "analytics_ctr_pct": ("Search CTR", 1, "Check query mix, impressions and page snippets.", ()),
    "analytics_sessions": ("GA4 sessions", 1, "Compare recorded dates and acquisition sources.", ()),
    "register_overdue": ("Overdue commitments", -1, "Check outstanding author deadlines in the local register.", ()),
}


def _now():
    return datetime.now(_ZONE)


def _validate(body):
    if not isinstance(body, dict) or not body or body.keys() - _DEFAULTS.keys():
        raise ValueError("Supply only reporting settings.")
    if "enabled" in body and type(body["enabled"]) is not bool:
        raise ValueError("Use true or false for scheduled reports.")
    for key, low, high in (("change_pct", 1, 100), ("points", 0.1, 100), ("min_count", 1, 1_000_000)):
        if key in body:
            n = body[key]
            if type(n) not in (int, float) or not low <= n <= high or key == "min_count" and type(n) is not int:
                raise ValueError(f"Check {key}. Expected {low} to {high}.")
    return dict(body)


@contextmanager
def _database(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Review local reporting storage.")
    if not write and not path.exists():
        yield None
        return
    if write:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if info.st_nlink != 1 or info.st_uid != os.getuid():
                raise ValueError("Review local reporting storage.")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS snapshots(
                id INTEGER PRIMARY KEY, stamp TEXT NOT NULL, day TEXT NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('daily','manual')), metrics TEXT NOT NULL,
                thresholds TEXT NOT NULL)""")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_daily ON snapshots(day) WHERE mode='daily'")
        yield db


def _settings(db):
    row = db.execute("SELECT body FROM settings WHERE id=1").fetchone() if db is not None else None
    return {**_DEFAULTS, **(_validate(json.loads(row[0])) if row else {})}


def _due(db, config, today):
    return config["enabled"] and not db.execute(
        "SELECT 1 FROM snapshots WHERE mode='daily' AND day>=?", (today,)).fetchone()


def due() -> bool:
    """Read-only fast path. At most one scheduled capture per Toronto date, no backfill."""
    with _database() as db:
        return _due(db, _settings(db), _now().date().isoformat())


def configure(body: dict) -> dict:
    updates = _validate(body)
    with _database(write=True) as db:
        config = {**_settings(db), **updates}
        db.execute("INSERT OR REPLACE INTO settings VALUES(1,?)", (json.dumps(config),))
    return snapshot()


def _value(key, number):
    if type(number) not in (int, float):
        return None
    if key.endswith("_pct"):
        return round(number, 4) if 0 <= number <= 100 else None
    if 0 <= number <= 10**15 and int(number) == number:
        return int(number)


def _window(periods, service):
    # Only the first (current) period for each service. Never substitute the prior window.
    if isinstance(periods, list):
        for entry in periods:
            if isinstance(entry, dict) and entry.get("source") == service:
                try:
                    start, end = (date.fromisoformat(entry[k]) for k in ("startDate", "endDate"))
                    if (end - start).days == 27:
                        return end.toordinal()
                except (ValueError, TypeError, KeyError):
                    pass
                break


def _extract(modules):
    if not isinstance(modules, dict):
        raise ValueError("Supply local reports.")
    values = {}
    for name, fields in _KEYS.items():
        report = modules.get(name)
        if not isinstance(report, dict) or report.get("error"):
            continue
        data = report.get("goal" if name == "campaign" else "metrics")
        if not isinstance(data, dict) or name == "campaign" and data.get("tracking") is not True:
            continue
        # Sources sometimes supply zero-filled placeholders on read errors.
        notices = report.get("notes") or []
        notices = notices if isinstance(notices, list) else []
        if any(isinstance(n, str) and ("could not be read" in n or n == "Local link history unavailable.")
               for n in notices):
            continue
        note = report.get("note") if isinstance(report.get("note"), str) else ""
        if name == "coverage" and "Local link checks unavailable." in note:
            continue
        if name == "graph" and any(isinstance(n, str) and n.startswith("Graph size limit") for n in notices):
            continue
        required = {"ai": "answers", "perception": "answers", "rankings": "measured", "share": "positions",
                    "graph": "pages", "quality": "pages", "history": "pairs"}.get(name)
        if required and not _value(required, data.get(required)):
            continue
        for field in fields:
            if name == "coverage" and field == "broken_targets" and "Local audit unavailable." in note:
                continue
            v = _value(field, data.get(field))
            if v is not None:
                values[name + "_" + field] = v
        if name == "analytics":
            for service in ("ga4", "gsc"):
                end = _window(report.get("periods"), service)
                if end:
                    values[service + "_end"] = end
    # The goal falls back to zero if an eligibility audit fails. Do not turn
    # that failure into an apparent loss of credited publishers.
    coverage = modules.get("coverage")
    if isinstance(coverage, dict) and (coverage.get("error") or
            isinstance(coverage.get("note"), str) and "unavailable." in coverage["note"]):
        values.pop("campaign_current", None)
    return values


def _scope(key, fields, previous, current):
    if any(not current.get(k) or previous.get(k) != current[k] for k in fields):
        return "Sample size changed or unknown"
    if key.startswith("graph_") and any(v.get("graph_unchecked_links") for v in (previous, current)):
        return "Incomplete graph"
    if key.startswith("quality_") and any(v.get("quality_partial_pages") for v in (previous, current)):
        return "Partial diagnostics"
    if key.startswith("share_") and any(v.get("share_partial") for v in (previous, current)):
        return "Partial search sample"
    if key.startswith("analytics_"):
        field = "ga4_end" if key == "analytics_sessions" else "gsc_end"
        if not previous.get(field) or not current.get(field):
            return "Unknown reporting window"
        if current[field] <= previous[field]:
            return "No newer reporting window"


def _changes(previous, current, limits):
    for key, (label, preferred, advice, scope) in _RULES.items():
        before, after = previous.get(key), current.get(key)
        if before is None and after is None:
            continue
        rate = key.endswith("_pct")
        threshold = (f"{limits['points']:g} pp" if rate else
                     f"{limits['min_count']:,} minimum, {limits['change_pct']:g}% from nonzero")
        row = dict(metric=label, previous=before, current=after, unit="%" if rate else "count",
                   delta=None, change_pct=None, alert=False, threshold=threshold, action="",
                   captured_at=current["captured_at"], previous_at=previous.get("captured_at"))
        if before is None or after is None:
            row["status"] = "Unmeasured" if after is None else "Baseline"
        elif reason := _scope(key, scope, previous, current):
            row["status"] = reason
        else:
            delta = round(after - before, 4)
            row["delta"] = delta
            if rate:
                row["alert"] = abs(delta) >= limits["points"]
                row["unit"] = "% (delta in pp)"
            else:
                if before:
                    row["change_pct"] = round(100 * delta / before, 3)
                row["alert"] = (abs(delta) >= limits["min_count"]
                                and abs(delta) * 100 >= before * limits["change_pct"])
            row["status"] = "Below threshold" if delta else "Unchanged"
            if row["alert"]:
                row["status"] = "Regression" if delta * preferred < 0 else "Improvement"
                row["action"] = advice
        yield row


def _read_values(raw):
    source = json.loads(raw)
    if not isinstance(source, dict):
        raise ValueError("Check snapshot storage.")
    result = {}
    for module, fields in _KEYS.items():
        for field in fields:
            key = module + "_" + field
            v = _value(key, source.get(key))
            if v is not None:
                result[key] = v
    for key in ("ga4_end", "gsc_end"):
        day = _value(key, source.get(key))
        if day and day <= date.max.toordinal():
            result[key] = date.fromordinal(day).isoformat()
    return result


def _periods(daily):
    """Same Toronto calendar date last week and four weeks prior. No interpolation."""
    if not daily:
        return []
    today = max(daily)
    latest, limits = daily[today]
    rows = []
    for days in (7, 28):
        prior = daily.get(today - timedelta(days=days))
        if prior:
            for item in _changes(prior[0], latest, limits):
                rows.append(dict(period=f"{days} days", **item))
    return rows


def snapshot(domain=_SITE) -> dict:
    if domain != _SITE:
        raise ValueError("Report history is scoped to getpurelabs.com.")
    rows, last, archive, changes, daily = [], {}, [], [], {}
    with _database() as db:
        config = _settings(db)
        ready = _due(db, config, _now().date().isoformat())
        records = [] if db is None else db.execute("""SELECT id, stamp, mode, metrics, thresholds
            FROM snapshots ORDER BY id DESC LIMIT ?""", (sum(_KEEP.values()),)).fetchall()
    for number, stamp, mode, raw, settings in reversed(records):
        if mode not in _KEEP:
            raise ValueError("Invalid report mode.")
        stamp = datetime.fromisoformat(stamp)
        if stamp.tzinfo is None:
            raise ValueError("Invalid report date.")
        row = dict(snapshot=number, captured_at=stamp.astimezone(_ZONE).isoformat(timespec="seconds"),
                   mode=mode, **_read_values(raw))
        limits = {**_DEFAULTS, **_validate(json.loads(settings))}
        if mode == "daily":
            daily[stamp.astimezone(_ZONE).date()] = (row, limits)
        prior = last.get(mode, {})
        changes = list(_changes(prior, row, limits))
        for item in changes:
            if item["alert"]:
                archive.append(dict(snapshot=number, mode=mode,
                                    previous_snapshot=prior["snapshot"], **item))
        rows.append(row)
        last[mode] = row
    latest = rows[-1] if rows else {}
    alerts = [r for r in changes if r["alert"]]
    alerts.sort(key=lambda r: r["status"] != "Regression")
    compared = sum(r["delta"] is not None for r in changes)
    metrics = dict(snapshots=len(rows), daily=len(daily),
                   measured=sum(r["current"] is not None for r in changes), compared=compared,
                   alerts=len(alerts), regressions=sum(r["status"] == "Regression" for r in alerts),
                   scope_changes=sum(r["delta"] is None and r["status"] not in ("Baseline", "Unmeasured")
                                     for r in changes))
    status = "on" if config["enabled"] else "off"
    summary = f"Daily capture {status} · {len(rows)} local snapshots"
    if rows:
        summary += (f" · latest {latest['mode']} report · {compared} comparisons · "
                    f"{len(alerts)} alerts ({metrics['regressions']} regressions)")
    else:
        summary += " · Save a baseline or enable daily reporting."
    actions = [dict(priority="high" if a["status"] == "Regression" else "low",
                    title=f"{a['status']} · {a['metric']}", url="",
                    detail=f"{a['previous']} → {a['current']} ({a['unit']}). {a['action']}") for a in alerts]
    notes = [
        "Local aggregates only. Recording does not refresh data, send alerts externally or authorize outreach.",
        "Toronto time. Up to 366 daily and 120 manual reports. Daily capture requires a running dashboard. "
        "Each compares with its own previous mode. Alert history shows up to 500 latest retained comparisons with alerts.",
        "Periods compare the latest daily snapshot to exact Toronto dates 7 and 28 days earlier. "
        "Those checks are separate from alert counts. No missed days are filled in.",
        "Threshold edits affect future captures. Counts require both the relative and absolute cutoffs. "
        "From zero only the absolute cutoff applies. Rate deltas are percentage points (pp).",
        "Missing values are unmeasured. Similar sample sizes can hide different pages, prompts or keywords. "
        "Check matched records before acting. Google metrics use saved, potentially overlapping 28-day windows. "
        "CSV totals and pass counts are context only.",
        "Only campaign current reflects Autopilot credit. Broader coverage candidates and owned WordPress referrals "
        "are separate. Expiring evidence can reduce coverage without proving a lost link.",
    ]
    state = dict(last_capture=latest.get("captured_at"), last_daily=last.get("daily", {}).get("captured_at"),
                 due=ready, timezone=_ZONE.key)
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=actions,
                alerts=alerts, changes=changes, trends=rows[::-1], periods=_periods(daily),
                alert_history=archive[-500:][::-1],
                config=config, state=state)


def capture(modules: dict, *, automatic=False) -> dict:
    if type(automatic) is not bool:
        raise ValueError("Select a reporting mode.")
    if automatic and not due():
        return dict(snapshot(), saved=False, reason="Daily capture disabled or already recorded.")
    values = _extract(modules)
    if not values or values.keys() <= {"ga4_end", "gsc_end"}:
        return dict(snapshot(), saved=False, reason="No local measurements available.")
    mode = "daily" if automatic else "manual"
    saved = False
    with _database(write=True) as db:
        when = _now()
        day = when.date().isoformat()
        config = _settings(db)
        if not automatic or _due(db, config, day):
            db.execute("INSERT INTO snapshots(stamp,day,mode,metrics,thresholds) VALUES(?,?,?,?,?)",
                       (when.isoformat(), day, mode, json.dumps(values), json.dumps(config)))
            db.execute("""DELETE FROM snapshots WHERE id IN
                (SELECT id FROM snapshots WHERE mode=? ORDER BY id DESC LIMIT -1 OFFSET ?)""",
                       (mode, _KEEP[mode]))
            saved = True
    return dict(snapshot(), saved=saved, reason="Saved locally." if saved else "Daily capture no longer due.")
