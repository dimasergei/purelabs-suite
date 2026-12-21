"""Local referring-domain, anchor and destination analysis of observed URL pairs.

Only successful, recent, in-content HTML checks with matching anchor evidence
can enter the unrestricted sample. This module never opens a prospect, sends a
message, imports a CSV, updates an edge or changes a campaign's baseline.
"""

import re
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime
from functools import lru_cache
from urllib.parse import urlsplit

from autopilot import earned, resource_rotation

from . import citation_coverage, link_history, store

_PREVIEW = 1000
_BRAND = re.compile(r"(?<![a-z0-9])(?:pure\s+labs|getpurelabs\.com)(?![a-z0-9]|\.[a-z0-9])", re.I)
_GENERIC = re.compile(r"(?:click here|here|read more|website|visit site|learn more|more|link|source)[.!]?", re.I)
_MOVES = ("new", "changed", "restricted", "pending_loss", "lost", "regained", "unavailable")


def _row(pair, row, owned, now, safe):
    """Require the precise source, target and selected CRM anchor where applicable."""
    src, dst = pair
    if not safe(src) or not safe(dst):
        return None
    direct = earned._direct(dst)
    host = earned._domain(src)
    if (not direct and urlsplit(dst).hostname.removeprefix("www.") != earned._BLOG
            or host == earned._domain(dst)):
        return None
    kind = "owned" if host in owned else "directory" if host in earned._DIRECTORIES else "external"
    checked = row["checked"]
    result = row.get("placement_result", row["result"])
    # A raw anchor can differ from the specific one required by the CRM. A
    # missing expected anchor is not proof that the underlying URL disappeared.
    proof = link_history._proof(row.get("placement_evidence", row["evidence"]), result)
    attr = link_history.fields(proof)
    # Reader receipts tokenize rel at capture time. A legacy composite value
    # could otherwise hide "ugc nofollow" inside a single token.
    if proof and result == "regular" and link_history._FLAGS.intersection(re.split(r"[,\s]+", attr["rel"])):
        proof, attr = None, link_history.fields(None)
    state = "unverified"
    if not checked or not earned._fresh(checked, now):
        reason = "No recent check"
    elif proof:
        state, reason = result, ""
    elif result in {"restricted", "regular"}:
        reason = "Incomplete or conflicting evidence"
    elif (result == row["result"] == "missing" and row.get("confirmed") and row.get("prior_seen")
          and row.get("first_missing") and row["first_missing"][:10] < row["confirmed"][:10]
          and row["prior_seen"] < row["first_missing"] <= row["confirmed"] <= checked
          and any(link_history._proof(row.get("prior_evidence"), old) for old in ("regular", "restricted"))):
        state, reason = "lost", "Absent on two UTC dates after a prior link"
    elif result == "missing":
        reason = "Absence unconfirmed"
    elif row["result"] == "unavailable":
        reason = "Source unavailable"
    else:
        reason = "Placement unconfirmed"
    return dict(publisher=host, source=src, target=dst, kind=kind, state=state,
                **attr, checked=checked or None, event=row["event"], reason=reason,
                attributed=bool(_BRAND.search(attr["anchor"])) if proof else None,
                worker=row["worker"])


def _anchor(text):
    return " ".join(text.split()).casefold()


def _group(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[row[field]].append(row)
    return groups


def _domains(rows, total):
    result = []
    for site, items in _group(rows, "publisher").items():
        direct = [r for r in items if r["state"] == "regular"]
        counts = Counter(r["state"] for r in items)
        result.append(dict(publisher=site, backlinks=len(direct),
                           source_pages=len({r["source"] for r in direct}),
                           linked_pages=len({r["target"] for r in direct}),
                           anchors=len({_anchor(r["anchor"]) for r in direct}),
                           attributed=sum(r["attributed"] for r in direct),
                           share_pct=round(len(direct) * 100 / total, 2) if total else None,
                           restricted=counts["restricted"], lost=counts["lost"],
                           unverified=counts["unverified"],
                           last_seen=max((r["checked"] for r in items
                                          if r["state"] in {"regular", "restricted"}), default=None)))
    return sorted(result, key=lambda r: (-r["backlinks"], -r["linked_pages"], r["publisher"]))


def _anchors(rows):
    by_text, patterns = defaultdict(list), defaultdict(list)
    for row in rows:
        key = _anchor(row["anchor"])
        by_text[key].append(row)
        patterns[row["publisher"], row["target"], key].append(row)
    anchors = []
    for key, group in by_text.items():
        sample = group[0]
        kind = ("generic" if _GENERIC.fullmatch(key) else "URL" if key.startswith(("https://", "http://"))
                else "branded" if sample["attributed"] else "other")
        anchors.append(dict(anchor=sample["anchor"], kind=kind,
                            referring_domains=len({r["publisher"] for r in group}),
                            backlinks=len(group), linked_pages=len({r["target"] for r in group}),
                            share_pct=round(len(group) * 100 / len(rows), 2),
                            source=sample["source"], target=sample["target"]))
    repeated = []
    for (site, target, _), group in patterns.items():
        if len(group) > 1:  # Already unique by source URL and target.
            repeated.append(dict(publisher=site, target=target, anchor=group[0]["anchor"],
                                 source_pages=len(group), source=group[0]["source"],
                                 another_source=group[1]["source"]))
    anchors.sort(key=lambda r: (-r["referring_domains"], -r["backlinks"], r["anchor"]))
    repeated.sort(key=lambda r: (-r["source_pages"], r["publisher"], r["target"], r["anchor"]))
    return anchors, repeated


def _pages(rows, audit, eligible):
    result = []
    for target, items in _group(rows, "target").items():
        direct = [r for r in items if r["state"] == "regular"]
        counts = Counter(r["state"] for r in items)
        check, status, date = audit.get(target, ("unchecked", None, None))
        result.append(dict(target=target, referring_domains=len({r["publisher"] for r in direct}),
                           backlinks=len(direct), attributed_domains=len({r["publisher"] for r in direct
                                                                        if r["attributed"]}),
                           unique_anchors=len({_anchor(r["anchor"]) for r in direct}),
                           restricted=counts["restricted"], lost=counts["lost"],
                           unverified=counts["unverified"], educational=target in eligible,
                           audit=check, status=status, destination_checked=date))
    return sorted(result, key=lambda r: (-r["referring_domains"], -r["backlinks"], r["target"]))


def _flags(rows, audit, repeated):
    groups = {(r["publisher"], r["target"], _anchor(r["anchor"])) for r in repeated}
    flags = []
    for row in rows:
        target = row["target"]
        reasons = [row["reason"]] if row["reason"] else []
        if row["state"] == "restricted":
            reasons.extend(sorted(link_history._FLAGS.intersection(row["rel"].split())))
            if row["robots_restricted"]:
                reasons.append("page robots")
        if row["state"] == "regular":
            if not row["attributed"]:
                reasons.append("Check attribution")
            if _GENERIC.fullmatch(_anchor(row["anchor"])):
                reasons.append("Generic label")
            if (row["publisher"], target, _anchor(row["anchor"])) in groups:
                reasons.append("Repeated anchor and target")
            if audit.get(target, ("unchecked",))[0] != "checked":
                reasons.append("Check destination")
        if reasons:
            flags.append(dict(publisher=row["publisher"], flags=" · ".join(reasons),
                              state=row["state"], source=row["source"], target=target,
                              checked=row["checked"]))
    return flags


def _attributes(rows):
    """One pair may have multiple restrictions. The percentages can overlap."""
    if not rows:
        return []
    buckets = {k: [] for k in ("unrestricted", "nofollow", "ugc", "sponsored", "page robots")}
    for row in rows:
        if row["state"] == "regular":
            buckets["unrestricted"].append(row)
        else:
            for flag in link_history._FLAGS.intersection(re.split(r"[,\s]+", row["rel"])):
                buckets[flag].append(row)
            if row["robots_restricted"]:
                buckets["page robots"].append(row)
    return [dict(attribute=k, pairs=len(items), referring_domains=len({r["publisher"] for r in items}),
                 source_pages=len({r["source"] for r in items}), targets=len({r["target"] for r in items}),
                 share_pct=round(len(items) * 100 / len(rows), 2)) for k, items in buckets.items()]


def _changes(events, external):
    days = defaultdict(Counter)
    for source, target, day, event in events:
        if event in _MOVES and (source, target) in external:
            days[day][event] += 1
    return [dict(day=day, **{event: days[day][event] for event in _MOVES})
            for day in sorted(days, reverse=True)]


def snapshot(domain="getpurelabs.com"):
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != earned._SITE:
        raise ValueError("Backlink explorer requires getpurelabs.com.")
    notes = []
    try:
        receipts, _, _, movements = link_history.read(timeline=True)
    except (OSError, sqlite3.Error):
        receipts, movements = {}, []
        notes.append("Local link checks unavailable.")
    owned = {earned._SITE, earned._BLOG}
    wp = urlsplit(store.setting("WP_URL") or "").hostname
    if wp:
        owned.add(earned.publisher(wp))
    now = datetime.now(UTC)
    direct, wordpress = [], []
    safe = lru_cache(maxsize=2048)(link_history.safe)
    for pair, record in sorted(receipts.items()):
        row = _row(pair, record, owned, now, safe)
        if row:
            (direct if earned._direct(row["target"]) else wordpress).append(row)
    external = [r for r in direct if r["kind"] == "external"]
    regular = [r for r in external if r["state"] == "regular"]
    sites = {r["publisher"] for r in regular}
    restricted = [r for r in external if r["state"] == "restricted"]
    domains = _domains(external, len(regular))
    anchors, repeated = _anchors(regular)
    targets = {r["target"] for r in external}
    try:
        audit = citation_coverage._audit(targets) if targets else {}
    except (OSError, sqlite3.Error, ValueError):
        audit = {}
        notes.append("Recent destination audit unavailable.")
    pool = (resource_rotation.BASE_RESOURCES if not targets or (store.ROOT / "audit.sqlite").is_symlink()
            else resource_rotation.public_resources())
    pages = _pages(external, audit, set(pool) - {citation_coverage._ROOT})
    flags = _flags(external, audit, repeated)
    changes = _changes(movements, {(r["source"], r["target"]) for r in external})
    metrics = dict(referring_domains=len(sites), backlinks=len(regular),
                   source_pages=len({r["source"] for r in regular}),
                   linked_pages=len({r["target"] for r in regular}),
                   attributed_domains=len({r["publisher"] for r in regular if r["attributed"]}),
                   unique_anchors=len(anchors), repeated_groups=len(repeated),
                   top_domain_share_pct=domains[0]["share_pct"] if regular else None,
                   restricted=len(restricted),
                   restricted_only_domains=len({r["publisher"] for r in restricted} - sites),
                   wordpress_domains=len({r["publisher"] for r in wordpress
                                          if r["kind"] == "external" and r["state"] == "regular"}),
                   directories=len({r["publisher"] for r in direct if r["kind"] == "directory"
                                    and r["state"] in {"regular", "restricted"}}),
                   owned=sum(r["kind"] == "owned" and r["state"] in {"regular", "restricted"} for r in direct),
                   unverified=sum(r["state"] == "unverified" for r in external),
                   lost=sum(r["state"] == "lost" for r in external))
    opportunities = [dict(title="Inspect repeated citations", url=r["source"], priority="low",
                          detail=f'{r["source_pages"]} pages on {r["publisher"]} use the same label '
                                 f'for {r["target"]}. Check for a template link.')
                     for r in repeated[:10]]
    summary = (f'{len(sites)} referring domains · {len(regular)} unrestricted external pairs · '
               f'{len(restricted)} restricted pairs · {len(repeated)} repeated patterns')
    tables = dict(backlinks=direct, domains=domains, anchors=anchors, pages=pages,
                  attributes=_attributes(regular + restricted), repeated=repeated, flags=flags,
                  wordpress=wordpress, changes=changes)
    for table in (direct, wordpress):
        table.sort(key=lambda r: r["checked"] or "", reverse=True)
        table.sort(key=lambda r: (r["kind"] != "external", r["state"] != "regular"))
    trimmed = [f"{name} ({len(rows):,})" for name, rows in tables.items() if len(rows) > _PREVIEW]
    if trimmed:
        notes.append(f"First {_PREVIEW:,} rows shown per limited table. Full sizes for " + ", ".join(trimmed) + ".")
    notes.extend([
        "Backlinks count fresh unrestricted external source and target pairs with complete HTML proof. "
        "The table also shows excluded checks. Owned sources, known directories and WordPress referrals "
        "are separate. Only campaign qualification assesses the baseline and educational target.",
        "Attribute shares use both unrestricted and restricted external pairs. Restrictions can overlap.",
        "Domains and pages include monitored external pairs. Other shares, anchor counts and repeat patterns "
        "use unrestricted pairs only. Repetition suggests a manual template check. Attribution requires "
        "Pure Labs or getpurelabs.com in the anchor. Verify the live page and editorial context.",
        "Seven-day evidence window. Up to 5,000 portal and 5,000 matching CRM checks. Changes use raw "
        "URL events per tracked pair on 30 UTC dates. A specific CRM anchor can have a stricter verdict.",
    ])
    return dict(summary=summary, metrics=metrics, notes=notes, opportunities=opportunities,
                **{k: v[:_PREVIEW] for k, v in tables.items()})
