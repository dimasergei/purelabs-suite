"""Read-only internal-link analysis of completed local audits.

The auditor stores a single link per (final source URL, requested target URL).
Keep aliases for repair work, collapse them for reachability and relative weight.
Never visit URLs here or return page text, raw issue messages or audit settings.
"""

import json
import re
import sqlite3
from collections import defaultdict, deque
from contextlib import closing

from . import indexnow, store

_PAGE_LIMIT = 5000
_LINK_LIMIT = 50000
# Accept only plain HTTPS paths. Omit even same-site links to private surfaces,
# encoded paths, queries, fragments, dot segments and opaque identifiers.
_PATH = re.compile(r"(?:/[A-Za-z0-9_~-][A-Za-z0-9_~.-]{0,99})*/?")
_PRIVATE = re.compile(
    r"(?:^|/)(?:admin|wp-admin|wp-login|account[s]?|my-account|private|checkout|cart|"
    r"log[-_]?(?:in|out)|sign[-_]?(?:in|out)|auth|oauth|reset|password|preview|"
    r"drafts?|orders?|api|dashboard|sessions?|tokens?|invoices?|internal|secret|keys?|"
    r"members?|profile[s]?|billing|unsubscribe|callback|verify-email|invite|"
    r"[a-z0-9_]{26,}|[0-9a-f-]{32,})(?:[./_-]|$)", re.I
)
_EXCLUDE = re.compile(r"\b(?:private|blocked|noindex|none)\b|rendering failed", re.I)


def _safe(url, root):
    if not isinstance(url, str) or not url.startswith(root) or len(url) > 400:
        return False
    path = url[len(root) - 1:]
    return bool(_PATH.fullmatch(path) and not _PRIVATE.search(path))


def _scope(audit):
    try:
        cfg = json.loads(audit["options"] or "{}")
        # A sitemap supplement reuses prior observations. It cannot prove a new trend.
        if isinstance(cfg, dict) and "sitemap_completion_of" not in cfg:
            return tuple(cfg.get(key, default) for key, default in
                         (("render_js", False), ("sitemap", ""), ("max_depth", 3), ("max_urls", 100)))
    except (ValueError, TypeError, RecursionError):
        pass
    return None


def _read(db, audit, root):
    """Build a bounded navigation graph and keep diagnostics for failed targets."""
    # Sitemap placeholders can outnumber visited URLs by tens of thousands.
    rows = db.execute("""
        SELECT url, final_url, status, in_sitemap, duplicate, canonical,
               length(content_hash)>0 AS html, substr(issues,1,2048) AS issues,
               substr(meta_robots,1,512) AS robots, redirects!='[]' AS redirected
        FROM pages WHERE audit=? AND status IS NOT NULL AND length(url)<=400
        ORDER BY url LIMIT ?
    """, (audit["id"], _PAGE_LIMIT + 1)).fetchall()
    overflow = len(rows) > _PAGE_LIMIT
    blocked = set()
    good, broken, aliases, listed = {}, {}, {}, set()
    for row in rows[:_PAGE_LIMIT]:
        url, dest = row["url"], row["final_url"]
        if not (_safe(url, root) and _safe(dest, root)):
            continue
        if _EXCLUDE.search((row["issues"] or "") + " " + (row["robots"] or "")):
            blocked.update((url, dest))
            continue
        if row["status"] in (404, 410):
            broken[url] = row["status"]
        elif row["status"] == 200 and row["html"]:
            if dest != url:
                aliases[url] = dest
            # If both alias and final were fetched, use the direct page's metadata.
            if dest == url or dest not in good:
                good[dest] = row
            if row["in_sitemap"] and dest == url and not row["redirected"]:
                listed.add(url)
    nodes = set(good) - blocked - set(broken)
    aliases = {u: d for u, d in aliases.items() if d in nodes and u not in blocked}
    incoming = {url: set() for url in nodes}
    outgoing = {url: set() for url in nodes}
    repairs = defaultdict(list)
    unknown = 0
    for n, (source, target) in enumerate(db.execute("""
        SELECT source,target FROM links WHERE audit=? AND length(source)<=400
        AND length(target)<=400 ORDER BY target,source LIMIT ?
    """, (audit["id"], _LINK_LIMIT + 1))):
        if n == _LINK_LIMIT:
            overflow = True
            break
        if source not in nodes or target in blocked or not _safe(target, root):
            continue
        dest = aliases.get(target, target)
        if target in broken or target in aliases:
            repairs[target].append(source)
        if dest not in nodes:
            if target not in broken:
                unknown += 1
            continue
        if source != dest:
            outgoing[source].add(dest)
            incoming[dest].add(source)
    primary = {url for url in listed & nodes if not good[url]["duplicate"]
               and (not good[url]["canonical"] or good[url]["canonical"] == url)}
    return dict(nodes=nodes, incoming=incoming, outgoing=outgoing, primary=primary,
                repairs=repairs, aliases=aliases, broken=broken, overflow=overflow,
                unknown=unknown, start=aliases.get(root, root))


def _depths(graph):
    start, paths = graph["start"], graph["outgoing"]
    if start not in paths:
        return {}
    depth, queue = {start: 0}, deque([start])
    while queue:
        source = queue.popleft()
        for dest in paths[source]:
            if dest not in depth:
                depth[dest] = depth[source] + 1
                queue.append(dest)
    return depth


def _weights(paths):
    """Damped random walk over unique internal destinations. Best observed page = 100."""
    if not paths:
        return {}
    nodes = sorted(paths)
    score = dict.fromkeys(nodes, 1 / len(nodes))
    for _ in range(20):
        sinks = sum(score[u] for u in nodes if not paths[u])
        revised = dict.fromkeys(nodes, (0.15 + 0.85 * sinks) / len(nodes))
        for src in nodes:
            if paths[src]:
                share = 0.85 * score[src] / len(paths[src])
                for dest in paths[src]:
                    revised[dest] += share
        if sum(abs(score[u] - revised[u]) for u in nodes) < 1e-7:
            score = revised
            break
        score = revised
    peak = max(score.values())
    return {u: round(100 * score[u] / peak, 2) for u in nodes}


def _compare(current, previous):
    # An unvisited source or destination can never establish a removed edge.
    common = current["nodes"] & previous["nodes"]
    changes = {"common_pages": len(common), "added": 0, "removed": 0, "examples": []}
    for action in ("removed", "added"):
        left, right = (previous, current) if action == "removed" else (current, previous)
        for src in sorted(common):
            diff = (left["outgoing"][src] - right["outgoing"][src]) & common
            changes[action] += len(diff)
            if len(changes["examples"]) < 40:
                for url in sorted(diff)[:40 - len(changes["examples"])]:
                    changes["examples"].append(dict(source=src, target=url, change=action))
    return changes if common else None


def _empty(note):
    return dict(summary=note, metrics={}, opportunities=[], pages=[], repairs=[],
                changes=None, audit_id=None, previous_id=None, notes=[note])


def snapshot(domain="getpurelabs.com"):
    """Return bounded JSON data for the dashboard from the latest completed root audit."""
    if not indexnow.valid_host(domain) or domain.lower().endswith((".internal", ".lan", ".home")):
        return _empty("Choose a public DNS hostname for the crawl graph.")
    root = "https://" + domain.lower() + "/"
    path = store.ROOT / "audit.sqlite"
    if not path.is_file() or path.is_symlink():
        return _empty("Run a homepage crawl to build the internal link graph.")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            audits = db.execute("""
                SELECT id, created, options, message, sitemap_urls FROM audits
                WHERE url=? AND state='Complete' AND checked>0 ORDER BY id DESC LIMIT 2
            """, (root,)).fetchall()
            if not audits:
                return _empty("No completed homepage crawl for this host yet.")
            audit = audits[0]
            graph = _read(db, audit, root)
            changes = None
            if (len(audits) == 2 and not graph["overflow"] and _scope(audit) is not None
                    and _scope(audit) == _scope(audits[1])):
                previous = _read(db, audits[1], root)
                if not previous["overflow"]:
                    changes = _compare(graph, previous)
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return _empty("Local crawl history unavailable. Retry after the audit finishes.")

    nodes, incoming, outgoing = graph["nodes"], graph["incoming"], graph["outgoing"]
    notes = ["The score measures relative internal link weight from this crawl only. "
             "It cannot establish search ranking, external authority or AI citations."]
    if graph["overflow"]:
        notes.append("Graph size limit reached. Counts are partial. Depth, weight and comparisons withheld.")
    if audit["message"] or graph["unknown"]:
        notes.append("Incomplete coverage. Unchecked destinations are excluded from broken-link counts.")
    if changes is None:
        notes.append("No comparable prior crawl with overlapping public pages.")
    else:
        notes.append("Changes cover normalized links between pages observed in both crawls.")
    if not nodes:
        notes.append("No eligible public HTML pages found.")
    depths = {} if graph["overflow"] else _depths(graph)
    weights = {} if graph["overflow"] else _weights(outgoing)
    if not depths:
        notes.append("Homepage paths unavailable. No orphan or depth findings inferred.")
    candidates = graph["primary"] - {graph["start"]}
    orphans = {u for u in candidates if not incoming[u]} if depths else set()
    islands = candidates - depths.keys() - orphans if depths else set()
    weak = {u for u in candidates if u in depths and len(incoming[u]) == 1}
    deep = {u for u in candidates if depths.get(u, 0) >= 4}
    repairs, opportunities = [], []

    def add(title, detail, url, priority):
        if len(opportunities) < 60:
            opportunities.append(dict(title=title, detail=detail, url=url, priority=priority))

    for url in sorted(graph["repairs"], key=lambda u: (
            u not in graph["broken"], -len(graph["repairs"][u]), u)):
        sources = graph["repairs"][url]
        code, dest = graph["broken"].get(url), graph["aliases"].get(url)
        if len(repairs) < 100:
            repairs.append(dict(target=url, final_url=dest, error=code,
                                source_count=len(sources), sources=sources[:5]))
        if code:
            add(f"Repair internal HTTP {code} link",
                f"Check the link on {sources[0]} and restore or replace its destination. "
                f"Referring pages observed: {len(sources)}.", url, "high")
    for url in sorted(orphans):
        add("Review possible orphan", "No incoming links observed for this sitemap page. "
            "Check coverage and add a contextual path from a related guide if appropriate.", url, "high")
    for url in sorted(islands):
        add("Connect a disconnected page", "Internal links exist, but no homepage path was observed. "
            "Check the section hub and crawl coverage.", url, "medium")
    for repair in repairs:
        if repair["final_url"]:
            add("Update internal redirect", f"On {repair['sources'][0]} check whether to link straight "
                f"to {repair['final_url']}.", repair["target"], "medium")
    for url in sorted(deep, key=lambda u: (-depths[u], u)):
        add("Shorten the path from home", f"The shortest observed path takes {depths[url]} clicks. "
            "Consider a link from a closer section page.", url, "medium")
    for url in sorted(weak - deep):
        add("Review single incoming path", "Only one observed referring page. "
            "Consider a second relevant contextual link.", url, "low")
    broken = sum(len(src) for u, src in graph["repairs"].items() if u in graph["broken"])
    redirected = sum(len(src) for u, src in graph["repairs"].items() if u in graph["aliases"])
    metrics = dict(pages=len(nodes), internal_links=sum(map(len, outgoing.values())),
                   broken_links=broken, redirect_links=redirected, unchecked_links=graph["unknown"])
    if depths:
        metrics.update(reachable=len(depths), max_depth=max(depths.values()), orphan_candidates=len(orphans),
                       disconnected=len(islands), weak_pages=len(weak), deep_pages=len(deep))
    if changes:
        metrics.update(added_links=changes["added"], removed_links=changes["removed"])
    pages = [dict(url=u, inlinks=len(incoming[u]), outlinks=len(outgoing[u]), depth=depths.get(u),
                  internal_score=weights.get(u), sitemap_candidate=u in candidates)
             for u in sorted(nodes, key=lambda u: (-weights.get(u, 0), u))[:200]]
    summary = f"{len(nodes)} public pages · {metrics['internal_links']} internal links · {broken} broken links"
    if depths:
        summary += f" · {len(orphans)} possible orphans"
    if graph["overflow"]:
        summary += " · partial"
    return dict(summary=summary, metrics=metrics, opportunities=opportunities, pages=pages,
                repairs=repairs, changes=changes, notes=notes, audit_id=audit["id"],
                previous_id=audits[1]["id"] if changes else None, checked_at=audit["created"])
