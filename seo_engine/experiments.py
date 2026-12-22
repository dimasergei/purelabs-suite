"""Local comparisons of preassigned Search Console page cohorts.

Use one saved Pages report for both groups and both windows. A missing
measurement invalidates that comparison. A reported zero stays a zero.
An optional complete daily panel is stored independently of those reports.
No experiment is deployed and no provider is contacted here.
"""

import csv
import io
import json
import math
import os
import sqlite3
import statistics
from collections import Counter
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import forecast, search_console, store

_SITE = "getpurelabs.com"
_LIMIT = 500
_GROUPS = ("test", "control")
_PANEL = "experiment-daily.sqlite"
_MIN_WEEKS = 12
_READERS = {"CSV": forecast._csv, "Google": forecast._google}
_MEASURES = {
    "clicks_per_page": "Clicks per page",
    "impressions_per_page": "Impressions per page",
    "ctr_pct": "Pooled CTR (percentage points)",
    "position": "Impression-weighted position",
}


def _empty():
    return dict(
        summary="Unmeasured. Import a complete daily study, a two-period Pages CSV or sync Google.",
        metrics={}, opportunities=[], effects=[], cohorts=[], pages=[], exclusions=[],
        periods=[], candidates=[], notes=[], daily_design=[], daily_effects=[], weekly=[],
        pretrend=[], robustness=[], daily_pages=[])


def _load(out, source):
    """Share the forecast readers' URL, property, type and date checks."""
    try:
        report = next((r for r in _READERS[source]() if r[1] == "pages"), None)
        if not report:
            return None
        _, _, stamp, labels, rows = report
        if not forecast._adjacent(labels):
            out["notes"].append(
                f"{source} needs equal adjacent windows, current first. Use Last 28 days and "
                "Previous 28 days or two YYYY-MM-DD to YYYY-MM-DD ranges.")
            return None
        if any(obs and obs.position is not None and obs.position > 10**15
               for pair in rows.values() for obs in pair):
            raise ValueError
    except forecast._CATCH:
        out["notes"].append(f"Check the saved {source} report. Page comparisons unavailable.")
        return None
    eligible = sum(prev is not None for cur, prev in rows.values())
    out["periods"].append(dict(source=source, updated=stamp, previous_period=labels[1],
                               current_period=labels[0], reported_pages=len(rows),
                               eligible_pages=eligible, missing_previous=len(rows) - eligible))
    if source == "Google":
        out["notes"].append("The saved Google sample covers up to 500 current pages by impressions. "
                            "Pages that disappeared may be absent, biasing the comparison.")
    else:
        out["notes"].append("CSV comparisons use only the supplied rows. Verify date labels, filters "
                            "and whether zero counts represent missing data in the original export.")
    return rows


def snapshot(domain=_SITE):
    """Load a saved daily study separately from the aggregate baseline picker."""
    out = _empty()
    if domain != _SITE:
        out["summary"] = "Choose getpurelabs.com to compare page groups."
        return out
    for source in _READERS:
        rows = _load(out, source)
        if not rows:
            continue
        eligible = [(url, prev) for url, (_, prev) in rows.items() if prev is not None]
        eligible.sort(key=lambda pair: (-pair[1].impressions, pair[0]))
        for url, prev in eligible[:_LIMIT]:
            out["candidates"].append(dict(source=source, url=url, previous_clicks=prev.clicks,
                                         previous_impressions=prev.impressions,
                                         previous_position=prev.position if prev.impressions else None))
        if len(eligible) > _LIMIT:
            out["notes"].append(f"Showing {_LIMIT} of {len(eligible)} {source} pages. "
                                "You can enter any exact URL in this saved sample.")
    if out["periods"]:
        best = max(r["eligible_pages"] for r in out["periods"])
        out["metrics"] = dict(eligible_pages=best, reports=len(out["periods"]))
        out["summary"] = ("Select comparable test and unchanged control pages from one report. "
                          "Use groups chosen before the change at the boundary between windows."
                          if best >= 2 else "Unmeasured. One report needs at least two pages observed in both windows.")
    try:
        saved = _read_daily()
        if saved:
            _daily_report(out, *saved)
    except forecast._CATCH:
        out["notes"].append("Daily study unavailable. Check the saved study or import a complete replacement.")
    return out


def _validate(body):
    if (not isinstance(body, dict) or set(body) != {"source", *_GROUPS}
            or not isinstance(body["source"], str) or body["source"] not in _READERS):
        raise ValueError("Choose CSV or Google and supply test and control URL lists.")
    _validate_groups(body)


def _validate_groups(body):
    seen = set()
    for name in _GROUPS:
        urls = body[name]
        if not isinstance(urls, list) or not 1 <= len(urls) <= _LIMIT:
            raise ValueError(f"Use 1 to {_LIMIT} URLs in each group.")
        for url in urls:
            try:
                if not isinstance(url, str) or len(url) > 400:
                    raise ValueError
                search_console._key(url, "pages")
            except ValueError:
                raise ValueError("Use public getpurelabs.com HTTPS page URLs from the report.") from None
            # Require exact keys for lookup, but avoid assigning likely aliases twice.
            path = urlsplit(url).path.rstrip("/")
            if path in seen:
                raise ValueError("Use each page once across groups, including www and trailing slash variants.")
            seen.add(path)


def _aggregate(observations):
    clicks = sum(o.clicks for o in observations)
    impressions = sum(o.impressions for o in observations)
    position_sum = sum(o.position * o.impressions for o in observations if o.impressions)
    n = len(observations)
    return dict(pages=n, clicks=clicks, impressions=impressions,
                clicks_per_page=clicks / n, impressions_per_page=impressions / n,
                ctr_pct=100 * clicks / impressions if impressions else None,
                position=position_sum / impressions if impressions else None)


def _rounded(value):
    return round(value, 6) if isinstance(value, float) else value


def _diff(after, before):
    return after - before if after is not None and before is not None else None


def _sensitivity(out, changes):
    """Effect of removing one URL at a time, evaluated without refitting cohorts."""
    checks = _page_range(changes)
    low, high = checks["omit_page_low"], checks["omit_page_high"]
    if low is None:
        out["notes"].append("A group has only one page. Its result depends entirely on that page.")
        return
    out["metrics"].update(leave_one_out_low=low, leave_one_out_high=high)
    out["notes"].append("Leave-one-out limits show the range of adjusted clicks per page after dropping "
                        "each individual URL in turn. They measure sensitivity to a single page.")
    if low <= 0 <= high and low != high:
        out["notes"].append("Omitting one URL can reverse or erase the direction of the click difference.")


def analyze(body):
    """Only an explicit Daily import writes a study. Never auto-assign pages."""
    if isinstance(body, dict) and body.get("source") == "Daily":
        _parse_daily(body)
        _save_daily(body)
        return snapshot()
    _validate(body)
    out = _empty()
    source = body["source"]
    rows = _load(out, source)
    if rows is None:
        return out
    out["metrics"] = dict(test_pages=len(body["test"]), control_pages=len(body["control"]))
    for group in _GROUPS:
        for url in body[group]:
            reason = ("Page absent from report" if url not in rows else
                      "Previous window missing" if rows[url][1] is None else None)
            if reason:
                out["exclusions"].append(dict(group=group, url=url, reason=reason))
    if out["exclusions"]:
        out["summary"] = "Unmeasured. Check the missing rows before comparing the assigned groups."
        out["notes"].append("Restore the full assigned sample. Dropping missing pages could bias the result.")
        return out

    totals, changes = {}, {}
    for group in _GROUPS:
        sample = [rows[url] for url in body[group]]
        changes[group] = []
        for url, (cur, prev) in zip(body[group], sample):
            changes[group].append(cur.clicks - prev.clicks)
            out["pages"].append(dict(group=group, url=url, previous_clicks=prev.clicks, clicks=cur.clicks,
                                     change_clicks=cur.clicks - prev.clicks,
                                     previous_impressions=prev.impressions, impressions=cur.impressions,
                                     previous_position=prev.position if prev.impressions else None,
                                     position=cur.position if cur.impressions else None))
        for index, period in ((1, "previous"), (0, "current")):
            agg = _aggregate([pair[index] for pair in sample])
            totals[group, period] = agg
            out["cohorts"].append(dict(group=group, period=period, **{k: _rounded(v) for k, v in agg.items()}))

    effects = {}
    for field, label in _MEASURES.items():
        row = {"measure": label}
        for group in _GROUPS:
            before = totals[group, "previous"][field]
            after = totals[group, "current"][field]
            row.update({group + "_previous": before, group + "_current": after,
                        group + "_change": _diff(after, before)})
        effects[field] = row["adjusted_change"] = _diff(row["test_change"], row["control_change"])
        out["effects"].append({k: _rounded(v) for k, v in row.items()})
    clicks = effects["clicks_per_page"]
    out["metrics"].update(adjusted_clicks_per_page=_rounded(clicks),
                          adjusted_ctr_pp=_rounded(effects["ctr_pct"]))
    out["summary"] = (f"{source} · {clicks:+.3f} clicks per page after subtracting the control "
                      "group’s change. Descriptive comparison only.")
    out["notes"].extend([
        "Adjusted change equals the test group’s current minus previous value, less the same change "
        "in controls. Counts are per page. CTR uses total clicks divided by total impressions. "
        "Lower impression-weighted position is better.",
        "Check that the change coincided with the window boundary and controls were unaffected. "
        "Differences in demand, query mix and other releases can affect both groups. Two aggregate "
        "windows cannot establish parallel trends, statistical significance or causation.",
    ])
    if effects["ctr_pct"] is None:
        out["notes"].append("Zero group impressions leave CTR and position unmeasured for that window.")
    _sensitivity(out, changes)
    return out


def _parse_daily(body):
    """Use the assigned page × date grid, never the set of returned queries."""
    if (not isinstance(body, dict) or set(body) != {
            "source", "change_date", "weeks", "text", *_GROUPS} or body["source"] != "Daily"):
        raise ValueError("Supply the Daily CSV, change date, weeks and both page lists only.")
    _validate_groups(body)
    weeks = body["weeks"]
    if type(weeks) is not int or not 4 <= weeks <= 52:
        raise ValueError("Use 4 to 52 whole weeks on each side of the change.")
    try:
        boundary = date.fromisoformat(body["change_date"])
        if boundary.isoformat() != body["change_date"]:
            raise ValueError
        start = boundary - timedelta(weeks=weeks)
        end = boundary + timedelta(weeks=weeks) - timedelta(days=1)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Enter the first changed day as YYYY-MM-DD.") from None
    if end >= datetime.now(ZoneInfo("America/Los_Angeles")).date():
        raise ValueError("Both study periods must end before today in Search Console Pacific time.")
    text = body["text"]
    if (not isinstance(text, str) or not text.removeprefix("\ufeff").isascii()
            or len(text.encode("utf-8")) > search_console._LIMIT):
        raise ValueError("Use a plain UTF-8 daily CSV up to 2 MiB with public page URLs.")
    dates = {(start + timedelta(days=i)).isoformat(): i for i in range(14 * weeks)}
    pages = {url: {} for group in _GROUPS for url in body[group]}
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        if next(reader, []) != ["Date", "Page", "Clicks", "Impressions"]:
            raise ValueError("Use the exact header Date,Page,Clicks,Impressions.")
        for row in reader:
            if not row:
                continue
            if len(row) != 4 or row[0] not in dates or row[1] not in pages:
                raise ValueError(f"Check row {reader.line_num} for dates, assignments or extra columns.")
            day, obs = dates[row[0]], pages[row[1]]
            if day in obs:
                raise ValueError(f"Duplicate page and date at row {reader.line_num}.")
            if any(not v.isdecimal() or len(v) > 12 for v in row[2:]) or int(row[2]) > int(row[3]):
                raise ValueError(f"Check whole counts at row {reader.line_num}. Clicks cannot exceed impressions.")
            obs[day] = (int(row[2]), int(row[3]))
    except csv.Error:
        raise ValueError("Malformed daily CSV. Check quoting and field size.") from None
    missing = sum(len(dates) - len(obs) for obs in pages.values())
    if missing:
        raise ValueError(f"Missing {missing} page-day observations from {start} to {end}. "
                         "Use reported values only. Never fill absent rows with inferred zeroes.")
    return start, pages


def _save_daily(body):
    """A failed validation or transaction leaves the previous panel intact."""
    path = store.ROOT / _PANEL
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Use a private local daily study file.")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_nlink != 1:
            raise ValueError("Use a private local daily study file.")
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS study(
            id INTEGER PRIMARY KEY CHECK(id=1), updated TEXT NOT NULL, payload TEXT NOT NULL)""")
        db.execute("INSERT OR REPLACE INTO study VALUES (1,?,?)",
                   (datetime.now(UTC).isoformat(timespec="seconds"), json.dumps(body)))


def _read_daily():
    path = store.ROOT / _PANEL
    if path.is_symlink():
        raise ValueError
    if not path.exists():
        return None
    info = path.stat()
    if (not path.is_file() or info.st_uid != os.getuid() or info.st_nlink != 1
            or info.st_mode & 0o077):
        raise ValueError
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 6 * 1024 * 1024)
        stamp, raw = db.execute("SELECT updated,payload FROM study WHERE id=1").fetchone()
    body = json.loads(raw)
    return body, *_parse_daily(body), datetime.fromisoformat(stamp).isoformat()


def _interval(estimate, samples, lag, *, slope=False):
    """Newey–West sandwich for a post indicator or the pre-period linear slope.

    The single outcome per week is the test-minus-control gap. For a difference
    of means the OLS contrast weights are -1/n and +1/n. Use one continuous
    score series so lagged products also span the intervention boundary.
    """
    unavailable = dict(standard_error=None, low_95=None, high_95=None)
    if min(map(len, samples)) < _MIN_WEEKS:
        return dict(unavailable, interval="Short history")
    scores = []
    for i, values in enumerate(samples):
        n = len(values)
        centre = statistics.fmean(values)
        if slope:
            x = [i - (n - 1) / 2 for i in range(n)]
            ssx = sum(v*v for v in x)
            weights = [v / ssx for v in x]
            residuals = [v - centre - estimate * t for v, t in zip(values, x)]
        else:
            weights = [(1 if i else -1) / n] * n
            residuals = [v - centre for v in values]
        # Avoid precise-looking bands driven by a flat period or isolated spike.
        if (max(Counter(values).values()) > n - 3 or
                max(map(abs, residuals)) <= 1e-10 * max(1, abs(centre))):
            return dict(unavailable, interval="Limited variation")
        scores.extend(r*w for r, w in zip(residuals, weights))

    # Bartlett kernel. The HC1 factor accounts for two fitted coefficients.
    count = len(scores)
    variance = math.fsum(s*s for s in scores)
    for k in range(1, lag + 1):
        cross = math.fsum(a*b for a, b in zip(scores, scores[k:]))
        variance += 2 * (1 - k/(lag+1)) * cross
    if variance <= 0:
        return dict(unavailable, interval="Limited variation")
    se = math.sqrt(variance * count / (count - 2))
    width = statistics.NormalDist().inv_cdf(.975) * se
    return dict(standard_error=_rounded(se), low_95=_rounded(estimate-width),
                high_95=_rounded(estimate+width), interval="Approximate")


def _statistics(before, after, lag):
    """Weekly observations for a fixed cohort. No page-level pseudo-replication."""
    weeks = len(before)
    half = weeks // 2
    change = statistics.fmean(after) - statistics.fmean(before)
    band = _interval(change, (before, after), lag)
    # Slope and placebo are computed from pre-change observations only.
    x = [i - (weeks - 1)/2 for i in range(weeks)]
    slope = math.fsum(t*v for t, v in zip(x, before)) / sum(t*t for t in x)
    slope_band = _interval(slope, (before,), lag, slope=True)
    placebo = statistics.fmean(before[-half:]) - statistics.fmean(before[:half])
    if slope_band["low_95"] is not None:
        flag = ("Drift flagged" if slope_band["low_95"] > 0 or slope_band["high_95"] < 0
                else "Inconclusive")
    elif all(a < b for a, b in zip(before, before[1:])) or all(a > b for a, b in zip(before, before[1:])):
        flag = "Observed drift"
    else:
        flag = "Unmeasured"
    trend = dict(slope_per_week=_rounded(slope), diagnostic=flag, placebo_change=_rounded(placebo),
                 **slope_band)
    wider = _interval(change, (before, after), lag*2)
    pairs = [b-a for a, b in zip(before, after)]
    # Remove the same elapsed week from each period, preserving weekday mix.
    total = math.fsum(pairs)
    omissions = [(total - v) / (weeks-1) for v in pairs]
    checks = dict(wider_lag=lag*2, wider_low_95=wider["low_95"], wider_high_95=wider["high_95"],
                  omit_week_low=_rounded(min(omissions)), omit_week_high=_rounded(max(omissions)),
                  median_pair=_rounded(statistics.median(pairs)),
                  omit_boundary=_rounded(statistics.fmean(after[1:]) - statistics.fmean(before[:-1])),
                  continued_drift=_rounded(change - weeks * slope))
    return dict(adjusted_change=_rounded(change), **band), trend, checks


def _page_range(changes):
    if min(map(len, changes.values())) < 2:
        return dict(omit_page_low=None, omit_page_high=None)
    omitted = []
    for group, other, sign in (("test", "control", 1), ("control", "test", -1)):
        vals = changes[group]
        total = math.fsum(vals)
        reference = statistics.fmean(changes[other])
        omitted.extend(sign * ((total-v)/(len(vals)-1) - reference) for v in vals)
    return dict(omit_page_low=_rounded(min(omitted)), omit_page_high=_rounded(max(omitted)))


def _daily_report(out, body, start, pages, stamp):
    weeks = body["weeks"]
    lag = max(2, int(weeks**(1/3)))
    days = weeks * 7
    out["daily_design"].append(dict(
        changed=body["change_date"], first_day=str(start), last_day=str(start+timedelta(days=2*days-1)),
        weeks_per_period=weeks, test_pages=len(body["test"]), control_pages=len(body["control"]),
        observations=2*days*len(pages), imported=stamp))
    for group in _GROUPS:
        for url in body[group]:
            row = dict(group=group, url=url)
            for index, field in enumerate(("clicks", "impressions")):
                row["before_"+field] = sum(pages[url][d][index] for d in range(days))
                row["after_"+field] = sum(pages[url][d][index] for d in range(days, 2*days))
            out["daily_pages"].append(row)
    for w in range(weeks*2):
        out["weekly"].append(dict(start=str(start+timedelta(weeks=w)),
                                  period="Before" if w < weeks else "After"))
    for index, measure in enumerate(("clicks", "impressions")):
        values = {}
        changes = {}
        effect = dict(measure=measure, lag_weeks=lag)
        for group in _GROUPS:
            urls = body[group]
            changes[group] = [(r["after_"+measure] - r["before_"+measure]) / days
                              for r in out["daily_pages"] if r["group"] == group]
            series = [sum(pages[url][d][index] for url in urls for d in range(w*7, w*7+7))
                      / (len(urls)*7) for w in range(weeks*2)]
            values[group] = series
            effect[group+"_before"] = _rounded(statistics.fmean(series[:weeks]))
            effect[group+"_after"] = _rounded(statistics.fmean(series[weeks:]))
            for row, value in zip(out["weekly"], series):
                row[group+"_"+measure] = _rounded(value)
        gaps = [a-b for a, b in zip(values["test"], values["control"])]
        for row, gap in zip(out["weekly"], gaps):
            row[measure+"_gap"] = _rounded(gap)
        result, trend, checks = _statistics(gaps[:weeks], gaps[weeks:], lag)
        out["daily_effects"].append(dict(effect, **result))
        out["pretrend"].append(dict(measure=measure, **trend))
        out["robustness"].append(dict(measure=measure, **checks, **_page_range(changes)))
    clicks, trend = out["daily_effects"][0], out["pretrend"][0]
    out["metrics"].update(weeks_per_period=weeks, daily_adjusted_clicks_per_page=clicks["adjusted_change"],
                          daily_pretrend=trend["diagnostic"])
    out["summary"] = (f"Daily study · {clicks['adjusted_change']:+.3f} clicks per page per day after "
                      f"subtracting control changes. Pretrend check · {trend['diagnostic'].lower()}.")
    out["notes"].extend([
        "Daily study uses the uploaded panel alone. Page rows show totals. Weekly values and effects "
        "are daily averages per assigned page. Clicks are primary. Impressions are exploratory.",
        "Subtract controls on each calendar week aligned to the change, then compare post and pre means. "
        "Use groups assigned before the change, unchanged controls, identical filters and final Pacific dates.",
        "Pretrend estimates the weekly slope of the earlier gap. Drift is flagged if the slope interval excludes "
        "zero. Observed drift means every pre-change week moved in the same direction without a usable interval. "
        "The placebo compares the last and first "
        "halves of that period, skipping the middle week if odd. An inconclusive slope cannot establish "
        "parallel trends. Continued drift subtracts an extrapolation of that slope from the observed change.",
        "Approximate pointwise 95% normal intervals use Newey–West errors with Bartlett weights and a "
        "small-sample variance correction. The lag is the whole cube root of weeks per period, at least two. "
        "We require 12 weeks per side, residual variation and at least three weekly values different from the "
        "most frequent gap in each fitted period. Missing limits mean insufficient support.",
        "Robustness doubles the lag, omits paired weeks or single pages, drops the two weeks beside the change "
        "and compares median paired changes. Omission ranges describe sensitivity. Page omission needs two "
        "pages per group.",
        "Intervals describe short-range time variation for these fixed cohorts. Small samples, longer dependence, "
        "seasonality, simultaneous releases and changing query mix can mislead. No causal conclusion follows.",
    ])
    if trend["diagnostic"] in ("Drift flagged", "Observed drift"):
        out["notes"].insert(0, "The click gap was already trending before the change. Revisit the control design.")
