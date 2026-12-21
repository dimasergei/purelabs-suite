"""Prioritize exact educational URLs using already assembled local report previews.

No I/O, account lookups, raw queries, answer text, source excerpts or publisher
names. Each page receives at most one contribution from each scoring family.
"""

import re
from collections import defaultdict
from datetime import date

from .content_planner import _asset

_HOST = "https://getpurelabs.com"
_LIMIT = 500
_PRIVATE = re.compile(
    r"(?:/|-)(?:accounts?|login|auth|dashboard|api|cart|billing|orders?|secret|password|internal|"
    r"protected|unlisted|profiles?|members?|sessions?|tokens?|keys?|offers?|catalog|products?|"
    r"downloads?|drafts?|[0-9a-z]{26,}|[0-9]{10,})(?=/|-|$)")
_DATE = re.compile(r"(\d{4}-\d\d-\d\d) (?:to|–|-) (\d{4}-\d\d-\d\d)")
_RELATIVE = re.compile(r"(?:last|current) ([1-9][0-9]{0,3}) days?")
# Mutually exclusive alternatives within each family. Higher score = review sooner.
_RULES = {
    "Availability": (60, "60 for HTTP 404/410, 24 for conflicting observations or 10 for an audit review."),
    "Click decline": (30, "20 for at least 3 clicks and 20% lost from 5+ clicks on 50+ impressions. "
                           "Add 5 at 10 lost or 10 at 25 lost. Equal consecutive periods only."),
    "Search opportunity": (18, "From 50 impressions, 18 for a peer CTR gap of at least 3 clicks, "
                               "15 for zero clicks at positions 1–10 or 12 for positions above 10 through 20."),
    "On-page": (18, "Most severe distinct issue across markup and metadata. High 18, medium 10, low 4."),
    "Internal paths": (14, "14 for an unreachable sitemap candidate, 8 for depth 4+ or 6 for one incoming page."),
    "Log errors": (8, "8 for 3+ errors on requests claiming a crawler identity, 3 for 1–2."),
    "References": (12, "12 for a previously seen publisher now absent, 6 for a checked resource "
                       "with no independent reference observed in available checks."),
    "Exposure": (12, "For actionable pages only, add 4 at 100 impressions, 8 at 500 or 12 at 2,000."),
}
_SEVERITY = {"high": 18, "medium": 10, "low": 4}
# Only fixed report vocabulary may enter the queue. Never echo a crawl's raw messages.
_FIXES = {
    "Missing title": "Write a title naming the teaching task and its outcome.",
    "Duplicate title": "Differentiate this title from the other page serving the same query.",
    "Canonical elsewhere": "Confirm the preferred URL and align its canonical and internal links.",
    "Invalid JSON-LD": "Validate JSON syntax and compare the fields with the visible content.",
    "Missing canonical": "Confirm which URL should represent this resource.",
    "Nofollow directive": "Verify the intended indexing and link directives.",
    "Missing H1": "Name the main teaching task in a visible heading.",
    "Missing description": "Summarize the question the reader can answer using this page.",
    "Duplicate description": "Distinguish the specific teaching outcome in this description.",
    "Multiple H1s": "Review the primary heading and section hierarchy.",
    "Long title": "Place the distinguishing topic near the start of the title.",
    "Long description": "Put the specific learning outcome first.",
}
_QUALITY = {
    "schema": "Compare structured data with visible content and validate it after editing.",
    "accessibility": "Inspect affected elements with keyboard navigation and accessible names.",
    "mobile": "Test viewport sizing and zoom on a narrow screen.",
    "hreflang": "Compare canonical URLs, language codes and reciprocal alternates.",
    "similarity": "Compare intent and unique examples before considering consolidation.",
}


def _dict(value):
    return value if isinstance(value, dict) else {}


def _rows(module, table):
    items = module.get(table)
    if isinstance(items, list):
        yield from (r for r in items[:1000] if isinstance(r, dict))


def _url(value):
    if value == _HOST + "/research-library/study-design":
        return value
    return value if _asset(value) and not _PRIVATE.search(value) else ""


def _count(n):
    return n if type(n) is int and 0 <= n <= 10**15 else None


def _sample(clicks, impressions, position):
    if _count(clicks) is None or _count(impressions) is None or clicks > impressions:
        return None
    if not impressions and position in (None, 0):
        return clicks, impressions, None
    if impressions and type(position) in (int, float) and 1 <= position <= 10**9:
        return clicks, impressions, position


def _periods(labels):
    """Return a safe current label, an adjacent prior label and a sortable end date."""
    if not isinstance(labels, list) or len(labels) not in (1, 2) or any(
            not isinstance(s, str) or len(s) > 65 for s in labels):
        return None, None, date.min
    cur = labels[0].lower()
    old = labels[1].lower() if len(labels) == 2 else ""
    if match := _RELATIVE.fullmatch(cur):
        valid = re.fullmatch(r"(?:previous|prior) " + match[1] + r" days?", old)
        return cur, old if valid else None, date.min
    if now := _DATE.fullmatch(cur):
        try:
            start, end = map(date.fromisoformat, now.groups())
            if start <= end:
                if prior := _DATE.fullmatch(old):
                    first, last = map(date.fromisoformat, prior.groups())
                    if (start - last).days == 1 and end - start == last - first:
                        return cur, old, end
                return cur, None, end
        except ValueError:
            pass
    return None, None, date.min


def _previous(row, sample, source):
    if source == "Google":
        return _sample(row.get("previous_clicks"), row.get("previous_impressions"), row.get("previous_position"))
    dc, di, dp = (row.get("delta_" + key) for key in ("clicks", "impressions", "position"))
    if type(dc) is int and type(di) is int and (dp is None or type(dp) in (int, float) and -10**9 <= dp <= 10**9):
        pos = round(sample[2] - dp, 9) if dp is not None and sample[2] else None
        before = _sample(sample[0] - dc, sample[1] - di, pos)
        # Position deltas are unavailable when the current impression count is zero.
        if not sample[1] and _count(-dc) is not None and _count(-di) is not None and -dc <= -di:
            return -dc, -di, None
        return before


def _search(reports):
    """Keep one measured source per URL. Never sum previews or query totals."""
    google, csv, forecast = (reports[k] for k in ("analytics", "console", "forecast"))
    windows = [f"{r.get('startDate')} to {r.get('endDate')}" for r in _rows(google, "periods")
               if r.get("source") == "gsc"]
    export = _dict(_dict(csv.get("reports")).get("pages"))
    periods = {"Google": _periods(windows), "CSV": _periods(export.get("periods"))}
    samples, conflicts, peers = {}, set(), {}
    for source, module, tables in (
            ("Google", google, ("pages",)),
            ("CSV", csv, ("pages", "changes", "near_top_ten", "ctr_opportunities"))):
        for key in tables:
            for row in _rows(module, key):
                url = _url(row.get("url" if source == "Google" else "page"))
                current = _sample(row.get("clicks"), row.get("impressions"), row.get("position"))
                if not url or not current or row.get("type", "pages") != "pages" or "query" in row:
                    continue
                before = _previous(row, current, source) if periods[source][1] else None
                ident = source, url
                prior = samples.get(ident)
                if prior and (prior[0] != current or (before and prior[1] and prior[1] != before)):
                    conflicts.add(ident)
                elif not prior or before:
                    samples[ident] = current, before

    # Forecast previews can cover pages outside the exported top-25 preview.
    # Match their source and period, and independently recompute the peer scenario.
    for key in ("click_changes", "pages"):
        for row in _rows(forecast, key):
            source = row.get("source")
            url = _url(row.get("item" if key == "click_changes" else "url"))
            if not url or source not in ("Google", "CSV") or row.get("dimension", "pages") != "pages":
                continue
            period, prior, _ = periods[source]
            label = row.get("period")
            if label != (period or "Unspecified") or (not period and source == "Google"):
                continue
            current = _sample(row.get("clicks"), row.get("impressions"), row.get("position"))
            if not current or current[1] < 50 or current[2] > 20:
                continue
            ident = source, url
            known = samples.get(ident)
            if known and known[0] != current:
                continue
            if key == "click_changes":
                before = _previous(row, current, "Google")
                if prior and row.get("comparison_period") == prior and before and (not known or not known[1]):
                    samples[ident] = current, before
            elif row.get("scenario") == "Peer CTR" and row.get("comparison_period") == label:
                n, clicks, views = (_count(row.get("comparison_" + k)) for k in ("rows", "clicks", "impressions"))
                if not (n and n >= 3 and clicks and views and 10 <= clicks <= views and views >= 300):
                    continue
                extra = current[1] * clicks // views - current[0]
                if extra > 0 and extra == _count(row.get("extra_clicks")):
                    peers[ident] = extra
                    samples.setdefault(ident, (current, None))

    chosen = {}
    for (source, url), data in samples.items():
        if (source, url) in conflicts:
            continue
        other = chosen.get(url)
        if other:
            old_source = other[0]
            ends = periods[old_source][2], periods[source][2]
            if date.min not in ends and ends[0] != ends[1]:
                if ends[0] > ends[1]:
                    continue
            elif old_source == "Google":
                continue
        chosen[url] = (source, *periods[source][:2], *data, peers.get((source, url)))
    return chosen


def _index(reports):
    indexed = defaultdict(dict)
    for name, key, label in (("graph", "pages", "graph"), ("graph", "repairs", "repair"),
                             ("coverage", "destinations", "coverage"), ("logs", "paths", "logs")):
        for row in _rows(reports[name], key):
            value = row.get("target" if label == "repair" else "url")
            if name == "logs":
                path = row.get("path")
                if not isinstance(path, str) or len(path) > 200:
                    continue
                value = _HOST + path
            if url := _url(value):
                indexed[url][label] = row
    for name in ("comparison", "quality"):
        for row in _rows(reports[name], "issues"):
            url, issue, severity = _url(row.get("url")), row.get("issue"), row.get("priority")
            if not url or not isinstance(issue, str) or not isinstance(severity, str) or severity not in _SEVERITY:
                continue
            category = row.get("category")
            if issue in _FIXES:
                title, fix = issue, _FIXES[issue]
            elif name == "quality" and isinstance(category, str) and category in _QUALITY:
                title, fix = "Review " + category, _QUALITY[category]
            else:
                continue
            record = indexed[url].setdefault("issues", {})
            record[title] = max(record.get(title, (0, "")), (_SEVERITY[severity], fix))
    for url, sample in _search(reports).items():
        indexed[url]["search"] = sample
    for row in _rows(reports["ai"], "observations"):
        answer, cited = row.get("answer_url"), row.get("cited_urls")
        if not isinstance(answer, str) or not answer.startswith("https://") or not isinstance(cited, list):
            continue
        for value in cited[:40]:
            if (url := _url(value)) and url in indexed:
                indexed[url].setdefault("answers", set()).add(answer)
    return indexed


def _performance(url, sample, signal, result, blocked):
    source, period, prior, current, previous, peer = sample
    clicks, views, position = current
    details = dict(source=source, period=period, clicks=clicks, impressions=views,
                   ctr_pct=round(100 * clicks / views, 3) if views else None, position=position)
    if previous and previous[1] >= 50 and previous[0] >= 5:
        old, old_views, old_position = previous
        lost = old - clicks
        if lost >= 3 and 5 * lost >= old:
            # Exact two-factor decomposition, holding the previous CTR first.
            demand = (views - old_views) * old / old_views
            rate = -lost - demand
            driver = "Impressions" if demand < rate else "CTR" if rate < demand else "Mixed"
            result["decay"].append(dict(url=url, lost_clicks=lost, decline_pct=round(100 * lost / old, 2),
                                        larger_drag=driver, impression_component=round(demand, 3),
                                        ctr_component=round(rate, 3), previous_clicks=old,
                                        previous_impressions=old_views, previous_position=old_position,
                                        previous_period=prior, **details))
            step = ("Check demand and indexing for the same dates, then compare search terms."
                    if driver == "Impressions" else "Compare changed search terms, result layout and snippet accuracy.")
            signal("Click decline", 30 if lost >= 25 else 25 if lost >= 10 else 20,
                   f"{lost} fewer clicks · {driver} effect", step)
    if not blocked and views >= 50 and position <= 20:
        if peer and peer >= 3:
            points, why = 18, f"Peer CTR scenario · {peer} more clicks"
        elif position <= 10 and clicks == 0:
            points, why = 15, "Top-ten average with zero clicks"
        elif position > 10:
            points, why = 12, "Near the top ten"
        else:
            return details
        step = ("Compare page intent with leading results and check paths from related guides."
                if points == 12 else "Check the search result and rewrite an inaccurate title or description.")
        result["quick_wins"].append(dict(url=url, reason=why, peer_scenario_click_gain=peer, **details))
        signal("Search opportunity", points, why, step)
    return details


def _review(url, data, reports, result):
    signals = []

    def signal(family, points, reason, action):
        signals.append(dict(url=url, family=family, points=points, reason=reason, next_step=action))

    graph, repair, logs, ref = (data.get(key, {}) for key in ("graph", "repair", "logs", "coverage"))
    status, error = _count(ref.get("status")), _count(repair.get("error"))
    checked = ref.get("audit") == "checked" and status == 200
    broken = status in (404, 410) or error in (404, 410)
    conflict = broken and (checked or bool(graph))
    review = ref.get("audit") == "review"
    if conflict:
        signal("Availability", 24, "Conflicting audit outcomes", "Recheck this exact path before making edits.")
    elif broken:
        code = status if status in (404, 410) else error
        signal("Availability", 60, f"HTTP {code} on an educational URL",
               "Confirm the response, then restore the original resource or correct its incoming links.")
    elif review:
        signal("Availability", 10, "Destination needs review", "Check status, indexing directives and canonical URL.")

    issues = data.get("issues", {})
    if issues:
        issue = min(issues, key=lambda label: (-issues[label][0], label))
        points, action = issues[issue]
        signal("On-page", points, issue, action)
    depth, links = _count(graph.get("depth")), _count(graph.get("inlinks"))
    if graph.get("sitemap_candidate") is True:
        root_seen = _count(_dict(reports["graph"].get("metrics")).get("reachable"))
        step = "Check whether a related guide or section hub should help readers find this page."
        if root_seen and depth is None and "depth" in graph and links is not None:
            signal("Internal paths", 14, "No path from home in this crawl", step)
        elif depth and depth >= 4:
            signal("Internal paths", 8, f"{depth} clicks from home", step)
        elif depth and links == 1:
            signal("Internal paths", 6, "One observed referring page", step)
    errors = _count(logs.get("crawler_errors"))
    if errors:
        signal("Log errors", 8 if errors >= 3 else 3, f"{errors} errors on claimed crawler requests",
               "Check current status codes and access rules against the server log sample.")

    valid = "Local link checks unavailable" not in str(reports["coverage"].get("note", ""))
    counts = {key: _count(ref.get(key)) if valid else None
              for key in ("independent", "restricted", "owned", "directories", "unverified", "lost")}
    gap = checked and ref.get("educational") is True and counts["independent"] == 0 and not conflict
    if counts["lost"]:
        signal("References", 12, "Previously seen reference absent",
               "Recheck the exact source and destination in Citation coverage and inspect URL changes.")
    elif gap:
        signal("References", 6, "No independent reference observed",
               "Check that attribution, data definitions and a reproducible worked example are visible.")

    search = _performance(url, data["search"], signal, result, broken or review) if "search" in data else {}
    views = search.get("impressions", 0)
    # Exposure adjusts priority but must never replace the underlying fix.
    signals.sort(key=lambda row: -row["points"])
    if signals and views >= 100:
        signal("Exposure", 12 if views >= 2000 else 8 if views >= 500 else 4,
               f"{views:,} impressions in the selected page sample", "Use the same sample when reviewing changes.")
    score = min(100, sum(s["points"] for s in signals))
    priority = "high" if score >= 40 else "medium" if score >= 18 else "low"
    page = dict(url=url, score=score, status=None if conflict else status or error, conflict=conflict, **search,
                inlinks=links, depth=depth, issues=" · ".join(sorted(issues)) or None,
                crawler_errors=errors, observed_ai_answers=len(data.get("answers", ())) or None,
                coverage_gap=gap if checked and not conflict and counts["independent"] is not None else None, **counts)
    result["pages"].append(page)
    if signals:
        primary = next((s for s in signals if s["family"] == "Availability"), signals[0])
        result["queue"].append(dict(url=url, score=score, priority=priority, action=primary["reason"],
                                    next_step=primary["next_step"], checks=len(signals) - int(views >= 100)))
        result["signals"].extend(signals)


def plan(modules: dict) -> dict:
    """Assemble a deterministic, bounded review queue without changing any input."""
    reports = {}
    for key in ("analytics", "console", "forecast", "coverage", "graph", "comparison", "quality", "logs", "ai"):
        report = _dict(_dict(modules).get(key))
        reports[key] = {} if report.get("error") else report
    result = dict(queue=[], quick_wins=[], decay=[], pages=[], signals=[],
                  weights=[dict(family=key, maximum=limit, rule=rule) for key, (limit, rule) in _RULES.items()])
    for url, data in _index(reports).items():
        _review(url, data, reports, result)
    pages = result["pages"]
    pages.sort(key=lambda p: (-p["score"], -p.get("impressions", 0), p["url"]))
    order = {p["url"]: i for i, p in enumerate(pages)}
    for table in ("queue", "quick_wins", "decay", "signals"):
        result[table].sort(key=lambda r: order[r["url"]])
    queue = result["queue"]
    for rank, row in enumerate(queue, 1):
        row["rank"] = rank
    result["opportunities"] = [
        dict(title=row["action"], detail=f"Review score {row['score']}/100 · {row['next_step']}",
             url=row["url"], priority=row["priority"]) for row in queue[:20]]
    result["metrics"] = dict(pages=len(pages), prioritized=len(queue),
                             high_priority=sum(r["priority"] == "high" for r in queue),
                             quick_wins=len(result["quick_wins"]), decay=len(result["decay"]),
                             broken=sum(p["status"] in (404, 410) and not p["conflict"] for p in pages),
                             coverage_gaps=sum(p["coverage_gap"] is True for p in pages),
                             measured_pages=sum("impressions" in p for p in pages))
    result["summary"] = (f"{len(queue)} of {len(pages)} educational URLs need review · "
                         f"{len(result['decay'])} click declines · {len(result['quick_wins'])} quick wins"
                         if pages else "No educational URL observations. Run a site audit or supply page performance.")
    notes = [
        "Exact getpurelabs.com educational URLs in available report previews only. Blank values are unknown. "
        "Only signalled pages enter the queue. Score sums the points in Signals, capped at 100. "
        "High begins at 40, medium at 18. Resolve availability first. Scores order reviews only.",
        "Search Console page rows only. Prefer the later known end date, otherwise Google before CSV. "
        "Demand then CTR components split click changes arithmetically. Check seasonality and query mix. "
        "Peer scenarios hold impressions constant and overlap observed declines.",
        "References are observed publisher counts by destination. Check editorial attribution separately. "
        "AI counts use distinct saved answers explicitly citing the URL. Crawler names are unverified.",
    ]
    if not result["metrics"]["measured_pages"]:
        notes.append("Search performance unmeasured. Sync Google or import Search Console Top pages.")
    if len(pages) > _LIMIT:
        shown = {page["url"] for page in pages[:_LIMIT]}
        for table in ("queue", "quick_wins", "decay", "pages", "signals"):
            result[table] = [row for row in result[table] if row["url"] in shown]
        notes.append(f"Tables show the top {_LIMIT} URLs. Metrics cover all eligible preview rows.")
    result["notes"] = notes
    return result
