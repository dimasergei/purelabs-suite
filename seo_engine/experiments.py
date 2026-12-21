"""Read-only comparisons of preassigned Search Console page cohorts.

Use one saved Pages report for both groups and both windows. A missing
measurement invalidates that comparison. A reported zero stays a zero.
No experiment is deployed and no provider is contacted here.
"""

from urllib.parse import urlsplit

from . import forecast, search_console

_SITE = "getpurelabs.com"
_LIMIT = 500
_GROUPS = ("test", "control")
_READERS = {"CSV": forecast._csv, "Google": forecast._google}
_MEASURES = {
    "clicks_per_page": "Clicks per page",
    "impressions_per_page": "Impressions per page",
    "ctr_pct": "Pooled CTR (percentage points)",
    "position": "Impression-weighted position",
}


def _empty():
    return dict(
        summary="Unmeasured. Import a two-period Search Console Pages CSV or sync Google.",
        metrics={}, opportunities=[], effects=[], cohorts=[], pages=[], exclusions=[],
        periods=[], candidates=[], notes=[])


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
    """Offer baseline information only, without ranking pages by later outcomes."""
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
    return out


def _validate(body):
    if (not isinstance(body, dict) or set(body) != {"source", *_GROUPS}
            or not isinstance(body["source"], str) or body["source"] not in _READERS):
        raise ValueError("Choose CSV or Google and supply test and control URL lists.")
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
    if any(len(group) < 2 for group in changes.values()):
        out["notes"].append("A group has only one page. Its result depends entirely on that page.")
        return
    means = {key: sum(vals) / len(vals) for key, vals in changes.items()}
    values = []
    for key, other, sign in (("test", "control", 1), ("control", "test", -1)):
        vals = changes[key]
        total = sum(vals)
        values.extend(sign * ((total - v) / (len(vals) - 1) - means[other]) for v in vals)
    out["metrics"].update(leave_one_out_low=_rounded(min(values)), leave_one_out_high=_rounded(max(values)))
    out["notes"].append("Leave-one-out limits show the range of adjusted clicks per page after dropping "
                        "each individual URL in turn. They measure sensitivity to a single page.")
    if min(values) <= 0 <= max(values) and min(values) != max(values):
        out["notes"].append("Omitting one URL can reverse or erase the direction of the click difference.")


def analyze(body):
    """Compare changes for all assigned pages, with no writes or auto-assignment."""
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
