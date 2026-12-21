"""Publisher-level review of local backlink imports and exact source receipts.

The only writes are classification labels in a separate database. An export
records the date PureStudio read a file. It cannot establish publication,
removal, editorial independence or permission to approach a publisher.
"""

import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from urllib.parse import urlsplit

from autopilot import earned
from autopilot.referral_search import publisher

from . import backlink_explorer as explorer
from . import citation_coverage, indexnow, link_history, link_intersect, store

_FILE = "link_audit.sqlite"
_LABELS = {"allow", "monitor", "review", "ignore"}
_LIMIT = 1000
_PRESENT = {"regular", "restricted"}
_ORDER = {"high": 0, "medium": 1, "low": 2, "routine": 3}
_REL = {"nofollow", "sponsored", "ugc"}
_UNSAFE_LABEL = re.compile(
    r"[@?#\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]|"
    r"\b(?:bearer|secret|password|token|api[-_ ]?key)\b|[a-z0-9_-]{35,}", re.I
)


def _host(value):
    if not indexnow.valid_host(value) or not link_intersect._url("https://" + value + "/"):
        raise ValueError("Enter a plain public hostname.")
    return value.lower().removeprefix("www.")


def _owned(domain):
    sites = {publisher(domain), earned._SITE, earned._BLOG}
    wp = urlsplit(store.setting("WP_URL") or "").hostname
    if wp:
        sites.add(publisher(wp))
    return sites


def _read_only(path):
    if path.is_symlink():
        raise ValueError("Use regular local databases for backlink review.")
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)


def _labels(domain):
    path = store.ROOT / _FILE
    if not path.is_file():
        return {}
    with closing(_read_only(path)) as db:
        return {host: (label, link_history._utc(updated)) for host, label, updated in db.execute(
            "SELECT publisher, decision, updated FROM decisions WHERE domain=?", (domain,))
            if label in _LABELS and link_history._utc(updated)}


def _imports(domain, safe, notes):
    path = store.ROOT / link_intersect._FILE
    if not path.is_file():
        return {}
    exports, skipped = {}, 0
    try:
        with closing(_read_only(path)) as db:
            for source, target, rel, lost, first, last in db.execute(
                    """SELECT source,target,rel,lost,first_seen,last_seen
                       FROM imported_links WHERE destination=? LIMIT ?""",
                    (publisher(domain), link_intersect._MAX_PAIRS)):
                if (not safe(source) or not safe(target) or lost not in (0, 1)
                        or rel is not None and (not isinstance(rel, str) or set(rel.split()) - _REL)):
                    skipped += 1
                    continue
                if urlsplit(target).hostname.removeprefix("www.") != domain:
                    continue
                exports[source, target] = dict(
                    imported="reported lost" if lost else "listed",
                    export_rel=" ".join(sorted(set(rel.split()))) if rel is not None else None,
                    first_import=link_history._utc(first) or None,
                    last_import=link_history._utc(last) or None)
    except (OSError, sqlite3.Error, ValueError):
        notes.append("Local backlink imports unavailable.")
        return {}
    if skipped:
        notes.append(f"Omitted {skipped:,} unsafe or malformed import rows.")
    return exports


def _evidence(domain, notes):
    """Join before truncation. Import and HTML columns keep separate provenance."""
    safe = lru_cache(maxsize=4096)(link_history.safe)
    rows = _imports(domain, safe, notes)
    owned = _owned(domain)
    now = datetime.now(UTC)
    if domain in {earned._SITE, earned._BLOG}:
        try:
            receipts = link_history.read()[0]
        except (OSError, sqlite3.Error, ValueError):
            receipts = {}
            notes.append("Local link checks unavailable.")
        for pair, observation in receipts.items():
            src, dst = pair
            if not safe(dst) or urlsplit(dst).hostname.removeprefix("www.") != domain:
                continue
            check = explorer._row(pair, observation, owned, now, safe)
            if check is None:
                continue
            label = check["anchor"] if check["state"] in _PRESENT else None
            if label and _UNSAFE_LABEL.search(label):
                label = None
            rel = sorted(_REL.intersection(re.split(r"[,\s]+", check["rel"] or "")))
            if check["robots_restricted"]:
                rel.append("page robots")
            rows.setdefault(pair, {}).update(
                state=check["state"], checked=check["checked"], reason=check["reason"],
                anchor=label, observed_rel=" ".join(rel) if check["state"] in _PRESENT else None,
                event=check["event"] if check["event"] in explorer._MOVES else None)

    external, excluded = [], []
    for (source, target), item in rows.items():
        host = earned._domain(source)
        kind = ("owned" if host in owned else "directory" if host in earned._DIRECTORIES else "external")
        item.update(publisher=host, source=source, target=target)
        if kind != "external":
            excluded.append(dict(publisher=host, kind=kind, source=source, target=target,
                                 imported=item.get("imported"), state=item.get("state", "unchecked")))
        else:
            external.append(item)
    external.sort(key=lambda r: (r["publisher"], r["source"], r["target"]))
    excluded.sort(key=lambda r: (r["kind"], r["source"], r["target"]))
    return external, excluded


def _patterns(rows):
    """Keep observed anchors separate from target repetition in export-only rows."""
    patterns, anchors = defaultdict(list), defaultdict(list)
    for row in rows:
        if row.get("state") == "lost" or (
                row.get("imported") != "listed" and row.get("state") not in _PRESENT):
            continue
        key = row["publisher"], row["target"]
        patterns[key].append(row)
        if row.get("anchor"):
            anchors[explorer._anchor(row["anchor"])].append(row)

    repeats = []
    for (host, target), group in patterns.items():
        if len(group) < 2:
            continue
        labels = Counter(explorer._anchor(r["anchor"]) for r in group if r.get("anchor"))
        for row in group:
            row["repeat"] = "Repeated target"
            if row.get("anchor") and labels[explorer._anchor(row["anchor"])] >= 2:
                row["repeat"] = "Repeated anchor and target"
        anchor, uses = labels.most_common(1)[0] if labels else (None, 0)
        repeats.append(dict(publisher=host, target=target, source_pages=len(group),
                            repeated_anchor=anchor if uses > 1 else None,
                            anchor_occurrences=uses if uses > 1 else 0,
                            observed=sum(r.get("state") in _PRESENT for r in group),
                            source=group[0]["source"], another_source=group[1]["source"]))
    text = [dict(anchor=group[0]["anchor"], pairs=len(group),
                 referring_domains=len({r["publisher"] for r in group}),
                 targets=len({r["target"] for r in group}),
                 restricted=sum(r["state"] == "restricted" for r in group),
                 source=group[0]["source"], target=group[0]["target"]) for group in anchors.values()]
    text.sort(key=lambda r: (-r["pairs"], r["anchor"]))
    repeats.sort(key=lambda r: (-r["source_pages"], r["publisher"], r["target"]))
    return repeats, text


def _classify(row, audit, cutoff, now):
    """Return the strongest action with all independent review reasons."""
    state, imported = row.get("state", "unchecked"), row.get("imported")
    reported_lost = imported == "reported lost"
    first = row.get("first_import")
    new = bool(first and cutoff < first <= now and imported == "listed")
    checked = state in _PRESENT
    observed_rel, export_rel = row.get("observed_rel"), row.get("export_rel")
    rel = observed_rel if checked else export_rel
    # Absences are outside the attribute distribution. An unobserved export
    # is always marked as such, even when the file supplied a rel column.
    absent = state == "lost" or (reported_lost and not checked)
    conflict = ((reported_lost and checked) or (state == "lost" and imported == "listed")
                or (checked and export_rel is not None and export_rel != observed_rel))
    page, code, when = audit.get(row["target"], ("unchecked", None, None))
    reclaim = state == "lost" or (checked and page == "broken")
    flags = []
    if page == "broken":
        flags.append(f"Destination HTTP {code}")
    elif page == "review":
        flags.append("Destination needs review")
    if state == "lost":
        flags.append("Absent on two UTC dates after a prior link")
    if conflict:
        flags.append("Export and HTML differ")
    if reported_lost:
        flags.append("Export reports loss")
    if state == "unchecked":
        flags.append("Export only")
    elif state == "unverified":
        flags.append(row["reason"])
    if not absent:
        if rel is None:
            flags.append("Unknown restrictions")
        elif rel:
            flags.append(("Observed " if checked else "Reported ") + rel)
    if row.get("repeat"):
        flags.append(row["repeat"])
    if row.get("anchor") and explorer._GENERIC.fullmatch(explorer._anchor(row["anchor"])):
        flags.append("Generic label")
    if checked and page == "unchecked":
        flags.append("Destination unchecked")

    if page == "broken":
        priority, action = "high", "Check the original resource and restore its URL if appropriate"
    elif state == "lost":
        priority, action = "high", "Compare the last visible citation with the latest two checks"
    elif conflict:
        priority, action = "medium", "Compare the export dates and exact HTML evidence"
    elif reported_lost:
        priority, action = "medium", "Verify the reported absence on the source page"
    elif page == "review":
        priority, action = "medium", "Inspect destination redirects, canonical and indexing directives"
    elif state == "unverified":
        priority, action = "medium", "Review the last check and verify the source again"
    elif row.get("repeat"):
        priority, action = "low", "Check whether a template repeats this destination"
    elif state == "unchecked":
        priority, action = "low", "Inspect the exact source, label and link attributes"
    elif rel:
        priority, action = "low", "Keep restricted links separate in reporting"
    elif "Generic label" in flags:
        priority, action = "low", "Check visible attribution around the label"
    elif page == "unchecked":
        priority, action = "low", "Check the destination in the next site audit"
    else:
        priority, action = "routine", "Monitor for changes"
    row.update(state=state, flags=" · ".join(flags), priority=priority, action=action, audit=page,
               status=code, destination_checked=when, reclaim=reclaim, conflict=conflict,
               reported_lost=reported_lost, new=new, restricted=bool(rel) and not absent,
               unknown_rel=rel is None and not absent, absent=absent)


def _group_counts(group):
    return dict(pairs=len(group), flagged=sum(bool(r["flags"]) for r in group),
                restricted=sum(r["restricted"] for r in group),
                unknown_rel=sum(r["unknown_rel"] for r in group),
                reported_lost=sum(r["reported_lost"] for r in group),
                reclaim=sum(r["reclaim"] for r in group),
                new_pairs=sum(r["new"] for r in group),
                observed=sum(r["state"] in _PRESENT for r in group),
                confirmed_missing=sum(r["state"] == "lost" for r in group),
                conflicts=sum(r["conflict"] for r in group),
                source_pages=len({r["source"] for r in group}))


def _distributions(rows, labels):
    domains, targets, attrs, suggestions = [], [], [], []
    for host, items in explorer._group(rows, "publisher").items():
        top = items[0]
        decision, updated = labels.get(host, ("unreviewed", None))
        active = decision == "review" or (decision == "unreviewed" and bool(top["flags"])) or (
            decision == "monitor" and (top["priority"] in {"high", "medium"} or any(r["new"] for r in items)))
        action = top["action"] if top["flags"] else "Review the publisher context"
        domains.append(dict(publisher=host, decision=decision, priority=top["priority"],
                            action=action if active else "Monitor for changes", **_group_counts(items),
                            targets=len({r["target"] for r in items}),
                            share_pct=round(100 * len(items) / len(rows), 2),
                            review=active, source=top["source"], target=top["target"], updated=updated))
        if active:
            suggestions.append(dict(title=f"{host} · {action}", url=top["source"],
                                    priority="low" if top["priority"] == "routine" else top["priority"],
                                    detail=top["flags"] or "Marked for publisher review."))
    domains.sort(key=lambda r: (not r["review"], _ORDER[r["priority"]], -r["pairs"], r["publisher"]))
    for target, items in explorer._group(rows, "target").items():
        row = items[0]
        targets.append(dict(target=target, referring_domains=len({r["publisher"] for r in items}),
                            audit=row["audit"], status=row["status"], checked=row["destination_checked"],
                            **_group_counts(items)))
    targets.sort(key=lambda r: (-r["reclaim"], -r["referring_domains"], -r["pairs"], r["target"]))
    for basis, field in (("HTML", "observed_rel"), ("Export", "export_rel")):
        buckets = defaultdict(list)
        total = 0
        for row in rows:
            if basis == "HTML" and row["state"] not in _PRESENT:
                continue
            if basis == "Export" and row.get("imported") != "listed":
                continue
            total += 1
            rel = row.get(field)
            for tag in (rel.replace("page robots", "page-robots").split() if rel else
                        ["unknown" if rel is None else "unflagged"]):
                buckets[tag].append(row)
        for tag, items in sorted(buckets.items()):
            attrs.append(dict(basis=basis, attribute=tag.replace("page-robots", "page robots"),
                              pairs=len(items), referring_domains=len({r["publisher"] for r in items}),
                              share_pct=round(100 * len(items) / total, 2)))
    return domains, targets, attrs, suggestions


def _detail(row):
    return dict(publisher=row["publisher"], priority=row["priority"], flags=row["flags"],
                action=row["action"], source=row["source"], target=row["target"],
                state=row["state"], anchor=row.get("anchor"), observed_rel=row.get("observed_rel"),
                checked=row.get("checked"), imported=row.get("imported"), export_rel=row.get("export_rel"),
                first_import=row.get("first_import"), last_import=row.get("last_import"),
                audit=row["audit"], status=row["status"], destination_checked=row["destination_checked"])


def _report(domain, rows, excluded, notes):
    labels_available = True
    try:
        labels = _labels(domain)
    except (OSError, sqlite3.Error, ValueError):
        labels_available = False
        labels = {}
        notes.append("Saved publisher decisions unavailable. Review suggestions paused.")
    audit = {}
    if rows and domain == earned._SITE:
        try:
            audit = citation_coverage._audit({row["target"] for row in rows})
        except (OSError, sqlite3.Error, ValueError):
            notes.append("Recent destination audit unavailable.")
    repeated, anchors = _patterns(rows)
    now = datetime.now(UTC)
    cutoff = (now - timedelta(days=7)).isoformat(timespec="microseconds")
    stamp = now.isoformat(timespec="microseconds")
    for row in rows:
        _classify(row, audit, cutoff, stamp)
    rows.sort(key=lambda r: _ORDER[r["priority"]])
    domains, targets, attributes, opportunities = _distributions(rows, labels)
    if not labels_available:
        opportunities = []
    decisions = [dict(publisher=d["publisher"], decision=d["decision"], updated=d["updated"])
                 for d in domains if d["updated"]]
    decisions.sort(key=lambda r: r["updated"], reverse=True)
    metrics = dict(referring_domains=len(domains), **_group_counts(rows),
                   review_domains=sum(d["review"] for d in domains), targets=len(targets),
                   repeated_groups=len(repeated), decisions=len(decisions), excluded=len(excluded),
                   imported_pairs=sum("imported" in r for r in rows), anchors=len(anchors),
                   missing_checks=sum(r["state"] == "unchecked" for r in rows))
    flags, reclaim, changes = [], [], []
    totals = Counter()
    for row in rows:
        if row["flags"]:
            totals["flags"] += 1
            if len(flags) < _LIMIT:
                flags.append(_detail(row))
        if row["reclaim"]:
            totals["reclaim"] += 1
            if len(reclaim) < _LIMIT:
                reclaim.append(_detail(row))
        if row["new"] or row["reported_lost"] or row.get("event") or row["state"] == "lost":
            totals["changes"] += 1
            if len(changes) < _LIMIT:
                changes.append(dict(publisher=row["publisher"], event=row.get("event"),
                                    export_change="reported lost" if row["reported_lost"] else
                                    "first import" if row["new"] else None,
                                    state=row["state"], source=row["source"], target=row["target"],
                                    first_import=row.get("first_import"), last_import=row.get("last_import"),
                                    checked=row.get("checked")))
    tables = dict(domains=domains, flags=flags, reclaim=reclaim, changes=changes, targets=targets,
                  anchors=anchors, repeated=repeated, attributes=attributes, decisions=decisions, excluded=excluded)
    totals.update({k: len(v) for k, v in tables.items() if k not in totals})
    trimmed = [f"{k} ({total:,})" for k, total in totals.items() if total > _LIMIT]
    if trimmed:
        notes.append(f"First {_LIMIT:,} rows shown per limited table. Full sizes for " + ", ".join(trimmed) + ".")
    notes.extend([
        "Local review only. Pair totals include imports, unavailable sources and losses. "
        "Known directories and owned sources are separate. A publisher label changes suggestions only.",
        "New pairs were first imported in the last seven days. An explicit export loss remains a report. "
        "Changes show the latest recorded event per pair alongside import information.",
        "Fresh HTML evidence takes precedence for restrictions. Attribute shares use separate HTML and "
        "listed export samples and can overlap. Only recent HTML checks supply visible anchor text.",
        "Reclaim requires a previously observed link absent on two UTC dates or a recent visible link to "
        "a destination returning 404 or 410. Checks and destination audits use a seven-day window.",
        "Repeated destinations across two or more source pages warrant a template check. "
        "No score implies a search penalty. No classification grants consent or changes earned counts.",
    ])
    summary = (f'{len(domains):,} external publisher{"s" if len(domains) != 1 else ""} · '
               f'{metrics["review_domains"]:,} for review · {metrics["reported_lost"]:,} reported '
               f'loss{"es" if metrics["reported_lost"] != 1 else ""} · {metrics["reclaim"]:,} for reclamation review'
               if rows else "No external pairs to review. Import an authorized backlink export or check a source.")
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=opportunities[:30],
                **{key: items[:_LIMIT] for key, items in tables.items()})


def snapshot(domain="getpurelabs.com"):
    domain = _host(domain)
    notes = []
    rows, excluded = _evidence(domain, notes)
    return _report(domain, rows, excluded, notes)


def decide(body: dict):
    """Label only a known external publisher. Never edit its evidence or suppression state."""
    if not isinstance(body, dict) or set(body) - {"publisher", "domain", "decision"}:
        raise ValueError("Supply a publisher and a review decision.")
    domain = _host(body.get("domain", earned._SITE))
    host = _host(body.get("publisher"))
    choice = body.get("decision")
    if not isinstance(choice, str) or choice not in _LABELS | {"clear"}:
        raise ValueError("Choose allow, monitor, review, ignore or clear.")
    notes = []
    rows, excluded = _evidence(domain, notes)
    if not any(r["publisher"] == host for r in rows):
        raise ValueError("Select an external publisher in the current backlink audit.")
    path = store.ROOT / _FILE
    if path.is_symlink():
        raise ValueError("Use a regular local publisher review database.")
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS decisions(
            domain TEXT NOT NULL, publisher TEXT NOT NULL, decision TEXT NOT NULL,
            updated TEXT NOT NULL, PRIMARY KEY(domain,publisher))""")
        if choice == "clear":
            db.execute("DELETE FROM decisions WHERE domain=? AND publisher=?", (domain, host))
        else:
            db.execute("""INSERT INTO decisions VALUES(?,?,?,?)
                 ON CONFLICT(domain,publisher) DO UPDATE SET
                 decision=excluded.decision,updated=excluded.updated""",
                       (domain, host, choice, datetime.now(UTC).isoformat(timespec="microseconds")))
    return _report(domain, rows, excluded, notes)


def browse(query="", page=1):
    """Page past report previews using the same source scope and stable publisher order."""
    if (not isinstance(query, str) or not re.fullmatch(r"[A-Za-z0-9.-]{0,253}", query)
            or type(page) is not int or not 1 <= page <= 100_000):
        raise ValueError("Use a publisher name or part of a domain and a positive page number.")
    query = query.lower()
    notes = []
    external, _ = _evidence(earned._SITE, notes)
    matches = [r for r in external if query in r["publisher"]]
    limit = 200
    pages = max(1, (len(matches) + limit - 1) // limit)
    if page > pages:
        raise ValueError("Page unavailable. Search again from the first page.")
    labels = _labels(earned._SITE)
    items = []
    for row in matches[(page - 1)*limit:page*limit]:
        host = row["publisher"]
        items.append(dict(publisher=host, decision=labels.get(host, ("unreviewed",))[0],
                          source=row["source"], target=row["target"], checked=row.get("checked"),
                          state=row.get("state", "unchecked"), anchor=row.get("anchor"),
                          observed_rel=row.get("observed_rel"), export_rel=row.get("export_rel"),
                          imported=row.get("imported"), first_import=row.get("first_import"),
                          last_import=row.get("last_import")))
    return dict(query=query, page=page, pages=pages, pairs=len(matches), results=items, notes=notes)
