"""Read-only portfolio of exact homepage hosts, saved plans and configured rank markets."""

from collections import defaultdict
from datetime import datetime
from heapq import nsmallest

from . import crawl_compare, indexnow, search_gaps, site_graph

_PROPERTIES = 100
_AUDITS = 3000
_TRACKERS = 10000
_MAX_ROWS = 2 * site_graph.MAX_AUDIT_URLS
_STATES = {"Queued", "Running", "Complete", "Stopped", "Interrupted", "Failed"}
_ORDER = {"high": 0, "medium": 1, "low": 2}
_BAD_ROW = (AttributeError, TypeError, ValueError, RecursionError)


def _host(value):
    if indexnow.valid_host(value) and not value.lower().endswith((".internal", ".lan", ".home", ".onion", ".arpa")):
        return value.lower()
    return ""


def _when(raw):
    try:
        return datetime.fromisoformat(raw).isoformat(sep=" ", timespec="seconds")
    except (ValueError, TypeError):
        return None


def _plan(db):
    result = {}
    for row in search_gaps._rows(db, "SELECT target,enabled FROM plan WHERE id=1 AND length(target)<=253"):
        if host := _host(row["target"]):
            result[host] = "Enabled" if row["enabled"] == 1 else "Paused"
    return result


def _markets(db):
    # Read no search terms, raw error details or saved requests.
    rows = search_gaps._rows(db, """SELECT id,domain,engine,country,device FROM trackers WHERE active=1
        AND length(domain)<=253 AND length(engine)<=16 AND length(country)=2 AND length(device)<=10
        ORDER BY id DESC LIMIT ?""", _TRACKERS + 1)
    markets = {}
    positions = {"tracker", "day", "position", "url"} <= {
        row["name"] for row in db.execute("PRAGMA table_info(positions)")}
    for row in rows[:_TRACKERS]:
        host = _host(row["domain"])
        engine, country, device = row["engine"], row["country"], row["device"]
        if (not host or engine not in search_gaps._ENGINES or country not in ("CA", "US")
                or device not in ("desktop", "mobile")):
            continue
        key = (host, engine, country, device)
        market = markets.setdefault(key, dict(domain=host, engine=engine, country=country, device=device,
                                               active_trackers=0, observed_trackers=0, top_10=None,
                                               last_sample=None))
        market["active_trackers"] += 1
        if not positions:
            continue
        record = db.execute("""SELECT substr(day,1,11),position,substr(url,1,2084)
            FROM positions WHERE tracker=? ORDER BY day DESC LIMIT 1""", (row["id"],)).fetchone()
        if not record:
            continue
        day, rank, url = record
        if (not day or day != search_gaps._day(day) or
                (rank is not None and (type(rank) is not int or not 1 <= rank <= (100 if engine == "dataforseo" else 10)))):
            continue
        if url and (rank is None or not search_gaps._belongs(search_gaps._location(url)[0],
                                                            host.removeprefix("www."))):
            continue
        market["observed_trackers"] += 1
        market["top_10"] = (market["top_10"] or 0) + int(rank is not None and rank <= 10)
        market["last_sample"] = max(day, market["last_sample"] or "")
    grouped = defaultdict(list)
    for key in sorted(markets):
        grouped[key[0]].append(markets[key])
    return grouped, len(rows) > _TRACKERS


def _scope(audit):
    if not audit["options"]:
        return None
    scope = site_graph._scope(audit)
    if scope:
        js, sitemap, depth, limit = scope
        if (type(js) is bool and isinstance(sitemap, str) and len(sitemap) <= 4096
                and type(depth) is int and 0 <= depth <= 30 and type(limit) is int and 1 <= limit <= site_graph.MAX_AUDIT_URLS):
            return scope
    return None


def _history(db):
    audits = search_gaps._rows(db, """SELECT id,url,substr(created,1,40) created,substr(state,1,20) state,
        CASE WHEN length(options)<=65536 THEN options END options,checked, length(message)>0 AS limited
        FROM audits WHERE length(url)<=262 AND url LIKE 'https://%/' ORDER BY id DESC LIMIT ?""", _AUDITS + 1)
    grouped = defaultdict(list)
    for row in audits[:_AUDITS]:
        raw = row["url"]
        if not isinstance(raw, str) or not raw.startswith("https://") or not raw.endswith("/"):
            continue
        host = _host(raw[8:-1])
        if host and type(row["id"]) is int and len(grouped[host]) < 30:
            grouped[host].append(row)
    return grouped, len(audits) > _AUDITS


def _triage(host, pages, states):
    # Bound each property's share so a single large crawl cannot fill the entire table.
    def candidates():
        for url, (_, issues) in pages.items():
            for issue in issues:
                priority, action = crawl_compare._ADVICE[issue]
                state = states.get((url, issue), "observed")
                yield dict(domain=host, priority=priority, url=url, issue=issue, state=state, action=action)
    return nsmallest(10, candidates(), key=lambda r: (_ORDER[r["priority"]], r["state"] != "new",
                                                      crawl_compare._ORDER[r["issue"]], r["url"]))


def _analyze(db, host, history, item, report, remaining):
    done = [a for a in history if a["state"] == "Complete" and type(a["checked"]) is int and a["checked"] > 0]
    if not done:
        return remaining
    current = done[0]
    scope = _scope(current)
    item.update(status="Complete", checked_at=_when(current["created"]), audit_id=current["id"],
                coverage="Limited" if current["limited"] else "Observed")
    js, sitemap, depth, limit = scope or (None, None, None, None)
    report["scope"].append(dict(domain=host, audit_id=current["id"], render_js=js,
                                sitemap=("Custom" if sitemap else "Automatic") if scope else "Unknown",
                                max_depth=depth, max_urls=limit, checked=current["checked"]))
    if current["checked"] > remaining:
        item["coverage"] = "Analysis limit"
        return remaining
    remaining -= current["checked"]
    try:
        pages, groups, excluded, capped = crawl_compare._read(db, current["id"], current["url"])
    except _BAD_ROW:
        item["coverage"] = "Unreadable pages"
        return remaining
    item.update(public_pages=len(pages), affected_pages=sum(bool(flags) for _, flags in pages.values()),
                noindex_pages=excluded)
    previous = next((a for a in done[1:] if scope and a["url"] == current["url"] and _scope(a) == scope), None)
    states = {}
    if capped:
        item["coverage"] = "Analysis limit"
    elif previous and previous["checked"] <= remaining:
        remaining -= previous["checked"]
        try:
            old, old_groups, _, overflow = crawl_compare._read(db, previous["id"], current["url"])
        except _BAD_ROW:
            overflow = True
        if not overflow and pages.keys() & old.keys():
            events, metrics = crawl_compare._observe((pages, groups), (old, old_groups))
            report["changes"].append(dict(domain=host, previous_id=previous["id"], audit_id=current["id"],
                                          previous_at=_when(previous["created"]), checked_at=item["checked_at"],
                                          **metrics))
            states = {(entry["url"], entry["issue"]): entry["state"] for entry in events["changes"]}
    elif previous:
        report["notes"].append(f"{host} comparison exceeded the portfolio page budget.")
    report["triage"].extend(_triage(host, pages, states))
    return remaining


def _collect(db, focus, plans, trackers):
    history, capped = _history(db) if db else ({}, False)
    report = dict(properties=[], markets=[], changes=[], scope=[], triage=[], opportunities=[], notes=[])
    hosts = sorted(set(history) | plans.keys() | trackers.keys(), key=lambda host: (
        host != focus, host not in plans, -history[host][0]["id"] if host in history else 0, host))
    if capped or len(hosts) > _PROPERTIES:
        report["notes"].append(f"Showing up to {_PROPERTIES} properties from the {_AUDITS} most recent "
                               "HTTPS audit candidates, plan and tracker settings.")
    remaining = _MAX_ROWS
    for host in hosts[:_PROPERTIES]:
        audits = history.get(host, [])
        latest = audits[0]["state"] if audits else None
        markets = trackers.get(host, [])
        report["markets"].extend(markets)
        observed = sum(m["observed_trackers"] for m in markets)
        item = dict(domain=host, status="No completed crawl", checked_at=None, audit_id=None,
                    coverage="Unmeasured", public_pages=None, affected_pages=None, noindex_pages=None,
                    active_trackers=sum(m["active_trackers"] for m in markets),
                    observed_trackers=observed, top_10=sum(m["top_10"] or 0 for m in markets) if observed else None,
                    latest_state=latest if latest in _STATES else None, latest_id=audits[0]["id"] if audits else None,
                    plan=plans.get(host), role="Primary" if host == focus else "Comparison")
        remaining = _analyze(db, host, audits, item, report, remaining)
        report["properties"].append(item)
    return report


def snapshot(domain="getpurelabs.com"):
    """Focus one host in the local portfolio. Never infer shared ownership or report a missing URL as fixed."""
    focus = _host(domain)
    if not focus:
        raise ValueError("Choose a public DNS hostname.")
    notes = []
    plans = search_gaps._read("autopilot.sqlite", _plan, {}, notes)
    trackers, over = search_gaps._read("seo.sqlite", _markets, ({}, False), notes)
    report = search_gaps._read("audit.sqlite", lambda db: _collect(db, focus, plans, trackers), None, notes)
    if report is None:
        report = _collect(None, focus, plans, trackers)
    if over:
        notes.append(f"Tracker totals cover the latest {_TRACKERS} active configurations.")
    report["notes"].extend(notes + [
        "Each exact HTTPS homepage host is separate. Sites come from local audits, a plan or active trackers. "
        "A comparison site need not be owned or controlled by you.",
        f"Status and scope use the latest completed crawl among 30 recent attempts per host. Latest state includes "
        f"later failed or unfinished runs. Dates are crawl starts in UTC. Page budget across runs is {_MAX_ROWS:,}.",
        "Metadata issues use direct public 200 HTML observations. Changes require shared pages, identical start URL, "
        "rendering, sitemap, depth and URL limits. Unseen pages remain unknown. Observed issues lack a displayed change.",
        "Triage shows up to ten current issues per property. Only change sites you manage. Use comparison sites as "
        "benchmarks. Private URLs, page text, queries and sitemap values are omitted.",
        "Markets count each active tracker separately. Top 10 uses its last recorded observation. "
        "Observation dates may differ. A blank value means unmeasured.",
    ])
    properties, changes = report["properties"], report["changes"]
    analyzed = [p for p in properties if p["public_pages"] is not None]
    report["metrics"] = dict(properties=len(properties), audited=sum(p["audit_id"] is not None for p in properties),
                             comparable=len(changes), public_pages=sum(p["public_pages"] for p in analyzed) if analyzed else None,
                             affected_pages=sum(p["affected_pages"] for p in analyzed) if analyzed else None,
                             new_issues=sum(c["new_issues"] for c in changes) if changes else None,
                             resolved_issues=sum(c["resolved_issues"] for c in changes) if changes else None,
                             active_trackers=sum(p["active_trackers"] for p in properties))
    report["opportunities"] = [dict(priority=row["priority"], title=row["issue"], detail=row["action"], url=row["url"])
                               for row in report["triage"] if row["domain"] == focus]
    report["summary"] = (f"{len(properties)} properties · {len(analyzed)} analyzed · {len(changes)} comparable "
                         f"· {report['metrics']['active_trackers']} active trackers" if properties else
                         "Portfolio unmeasured. Complete a public homepage crawl or add a rank tracker.")
    return report
