"""Local metadata changes on comparable public HTML pages. Never request a URL."""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from heapq import nsmallest

from . import indexnow, site_graph, store

_LIMIT = site_graph.MAX_AUDIT_URLS
_ADVICE = {
    "Missing title": ("high", "Write a distinct title that describes the page's main purpose."),
    "Duplicate title": ("high", "Differentiate the page from other pages using the same title."),
    "Canonical elsewhere": ("high", "Confirm the preferred destination before changing the canonical."),
    "Invalid JSON-LD": ("high", "Validate the structured data against the visible page."),
    "Missing canonical": ("medium", "Check the preferred public URL and declare a canonical if appropriate."),
    "Nofollow directive": ("medium", "Confirm that restricting the page's outgoing links is intentional."),
    "Missing H1": ("medium", "Identify the primary topic in a visible heading."),
    "Missing description": ("medium", "Summarize the specific question answered by the page."),
    "Duplicate description": ("medium", "Give each distinct resource a description explaining its own value."),
    "Multiple H1s": ("low", "Review the heading hierarchy for a clear primary subject."),
    "Long title": ("low", "Review whether the main topic is clear before the title is truncated."),
    "Long description": ("low", "Check whether the most useful information appears first."),
}
_ORDER = {name: n for n, name in enumerate(_ADVICE)}


def _empty(note):
    return dict(summary=note, metrics={}, opportunities=[], issues=[], changes=[], duplicates=[],
                metadata_changes=[], url_changes=[], audit_id=None, previous_id=None, notes=[note])


def _read(db, key, root):
    rows = db.execute("""SELECT url, final_url, title, description, h1, canonical, meta_robots,
                               issues, in_sitemap FROM pages
        WHERE audit=? AND status=200 AND content_hash<>'' AND final_url=url AND redirects='[]'
        AND length(url)<=400 AND length(title)<=4096 AND length(description)<=4096
        AND length(h1)<=8192 AND length(canonical)<=4096 AND length(meta_robots)<=1024
        AND length(issues)<=4096 ORDER BY url LIMIT ?""", (key, _LIMIT + 1))
    pages, peers, excluded, capped = {}, {}, 0, False
    for i, row in enumerate(rows):
        if i == _LIMIT:
            capped = True
            break
        url = row["url"]
        if not site_graph._safe(url, root):
            continue
        issues = json.loads(row["issues"])
        h1 = json.loads(row["h1"])
        if not (isinstance(issues, list) and isinstance(h1, list)
                and all(isinstance(s, str) for s in issues + h1)):
            raise ValueError
        signals = " ".join([row["meta_robots"], *issues])
        if re.search(r"\b(?:private|blocked)\b|rendering failed|incomplete JS replay", signals, re.I):
            continue
        if re.search(r"\b(?:noindex|none)\b", signals, re.I):
            excluded += 1
            continue
        title = " ".join(row["title"].split())
        desc = " ".join(row["description"].split())
        headings = tuple(" ".join(v.split()) for v in h1 if v.strip())
        canonical = row["canonical"].strip()
        flags = {name for name, present in (
            ("Missing title", not title), ("Long title", len(title) > 60),
            ("Missing description", not desc), ("Long description", len(desc) > 160),
            ("Missing H1", not headings), ("Multiple H1s", len(headings) > 1),
            ("Missing canonical", not canonical), ("Canonical elsewhere", canonical and canonical != url),
            ("Nofollow directive", re.search(r"\bnofollow\b", row["meta_robots"], re.I)),
            ("Invalid JSON-LD", "Invalid JSON-LD" in issues)) if present}
        # Fixed-size equality keys keep even two 50k-page audits bounded.
        # Headings are serialized so changes in boundary remain observable.
        fields = (title, desc, json.dumps(headings), canonical, " ".join(row["meta_robots"].casefold().split()))
        pages[url] = (tuple(sha256(v.encode()).digest() for v in fields), flags)
        for field, value in (("title", title), ("description", desc)):
            if value:
                key_ = field, sha256(value.casefold().encode()).digest()
                other = peers.get(key_)
                if other is None:
                    peers[key_] = url
                elif isinstance(other, str):
                    peers[key_] = {other, url}
                else:
                    other.add(url)
    groups = {}
    for (field, _), urls in peers.items():
        if isinstance(urls, str):
            continue
        issue = "Duplicate " + field
        for url in urls:
            pages[url][1].add(issue)
            groups[url, issue] = urls
    return pages, groups, excluded, capped


def _observe(current, previous):
    """Compare like-for-like fields. A duplicate needs its peer in both observations."""
    pages, groups = current
    before, old_groups = previous
    common = pages.keys() & before.keys()
    samples, metadata, url_changes = defaultdict(list), [], []
    changed = 0
    counts = Counter()
    # Cache peer coverage once per group, including large identical template groups.
    supported = {}

    def comparable(members):
        if members is None:
            return True
        key = id(members)
        if key not in supported:
            supported[key] = members.issubset(common)
        return supported[key]

    for url in sorted(common):
        fields, flags = pages[url]
        old, prior = before[url]
        for i, field in enumerate(("title", "description", "h1", "canonical", "robots")):
            if fields[i] != old[i]:
                changed += 1
                if len(metadata) < 200:
                    metadata.append(dict(url=url, field=field, change="changed"))
        for issue in sorted(flags | prior, key=_ORDER.get):
            if issue in flags and issue in prior:
                state = "persistent"
            elif not (comparable(groups.get((url, issue))) and comparable(old_groups.get((url, issue)))):
                state = "unknown"
            else:
                state = "new" if issue in flags else "resolved"
            counts[state] += 1
            group = samples[state, issue]
            if len(group) < 300:
                group.append(url)
    for url in nsmallest(200, pages.keys() - before.keys()):
        url_changes.append(dict(url=url, state="unknown", reason="No comparable earlier observation"))
    # Never reveal a formerly public URL which may now be restricted or private.
    unseen = len(before.keys() - pages.keys())
    if unseen:
        url_changes.append(dict(url="", state="unknown", reason=f"{unseen} earlier pages lack a current observation"))
    metrics = {name + "_issues": counts[name] for name in ("new", "resolved", "persistent", "unknown")}
    metrics.update(compared_pages=len(common), unknown_pages=len(pages) + len(before) - 2 * len(common),
                   changed_fields=changed)
    changes = []
    for state in ("new", "resolved", "unknown", "persistent"):
        for issue in _ORDER:
            changes.extend(dict(url=url, issue=issue, state=state)
                           for url in samples[state, issue][:300-len(changes)])
    return dict(changes=changes, metadata_changes=metadata,
                url_changes=url_changes[:200]), metrics


def snapshot(domain="getpurelabs.com"):
    """Use only the two most recent matching completed audits with the same root and crawl options."""
    if not indexnow.valid_host(domain) or domain.lower().endswith((".internal", ".lan", ".home")):
        return _empty("Choose a public DNS hostname.")
    path = store.ROOT / "audit.sqlite"
    if not path.is_file() or path.is_symlink():
        return _empty("Complete a homepage crawl to inspect metadata.")
    root = "https://" + domain.lower() + "/"
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            audits = db.execute("""SELECT id,created,options,message FROM audits WHERE url=?
                AND state='Complete' AND checked>0 ORDER BY id DESC LIMIT 30""", (root,)).fetchall()
            if not audits:
                return _empty("No completed homepage crawl for this host yet.")
            latest = audits[0]
            scope = site_graph._scope(latest)
            older = next((a for a in audits[1:] if scope and site_graph._scope(a) == scope), None)
            pages, groups, excluded, capped = _read(db, latest["id"], root)
            previous = _read(db, older["id"], root) if older and not capped else None
    except (OSError, sqlite3.Error, TypeError, ValueError, RecursionError, AttributeError):
        return _empty("Local metadata unavailable. Check saved crawl records.")
    output = _empty("")
    notes = [
        "Only direct public HTTP 200 HTML pages from completed homepage crawls are compared. "
        "Noindex pages are counted separately. No private metadata, raw titles or descriptions are shown.",
        "Title and description length checks use 60 and 160 characters as review thresholds. "
        "Canonical and robots signals cannot prove search engine indexing.",
        "Duplicate groups use case-insensitive text with normalized whitespace. "
        f"Metrics cover up to {_LIMIT:,} rows per audit. Tables show 300 issues and changes, "
        "200 metadata or URL changes and 100 duplicate groups at most.",
    ]
    output.update(audit_id=latest["id"], checked_at=latest["created"], notes=notes)
    issue_counts = Counter(issue for _, flags in pages.values() for issue in flags)
    metric = output["metrics"]
    metric.update(public_pages=len(pages), noindex_pages=excluded, affected_pages=sum(
        bool(flags) for _, flags in pages.values()), total_issues=sum(issue_counts.values()))
    metric.update({name.lower().replace(" ", "_").replace("-", "_"): issue_counts[name]
                   for name in _ADVICE})
    if latest["message"]:
        notes.append("Current crawl reported a coverage limitation. Counts apply only to observed pages.")
    if capped or (previous and previous[3]):
        notes.append("Analysis limit reached. Comparison withheld and counts may be partial.")
    elif previous:
        changes, deltas = _observe((pages, groups), previous[:2])
        output.update(changes, previous_id=older["id"], previous_at=older["created"])
        metric.update(deltas)
        notes.append("Unobserved pages remain unknown. Issue changes require both page observations. "
                     "A duplicate appearing or disappearing without comparable peers is also unknown.")
    else:
        notes.append("No comparable prior run among the last 30 completed homepage crawls.")
    represented = set()
    for issue, (priority, advice) in _ADVICE.items():
        for url, (_, flags) in pages.items():
            if issue not in flags:
                continue
            if len(output["issues"]) < 300:
                output["issues"].append(dict(url=url, issue=issue, priority=priority))
            if len(output["opportunities"]) < 45:
                output["opportunities"].append(dict(url=url, title=issue, detail=advice, priority=priority))
            group = groups.get((url, issue))
            if group and id(group) not in represented and len(output["duplicates"]) < 100:
                represented.add(id(group))
                sample = nsmallest(2, group)
                output["duplicates"].append(dict(field=issue.split()[1], pages=len(group),
                                                  url=sample[0], other_url=sample[1]))
    output["summary"] = (f"{len(pages)} public pages · {metric['affected_pages']} with issues"
                         f" · {excluded} noindex")
    if output["previous_id"]:
        output["summary"] += f" · {metric['new_issues']} new issues · {metric['resolved_issues']} resolved"
    return output
