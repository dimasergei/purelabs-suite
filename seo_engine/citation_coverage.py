"""Read-only destination coverage over local, exact HTML link checks and audits."""

import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from urllib.parse import urlsplit

from autopilot import earned, page_changes, resource_rotation
from autopilot.referral_search import publisher

from . import link_history, site_graph, store

_ROOT = "https://getpurelabs.com/"
_BLOG = "https://purelabsresearch.wordpress.com/"
_RECENT_AUDITS = 100


def _open(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)


def _audit(targets):
    """Newest actual check per target. Never treat uncrawled rows or blocks as broken."""
    path = store.ROOT / "audit.sqlite"
    if not path.is_file() or path.is_symlink():
        return {}
    result = {}
    with closing(_open(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        # Indexed lookups avoid scanning old snapshots or missing late-sorted
        # resources when a recent audit contains many thousands of URLs.
        runs = db.execute("""SELECT id, created FROM audits WHERE url=? AND state='Complete'
                AND created BETWEEN datetime('now','-7 days') AND datetime('now')
                ORDER BY id DESC LIMIT ?""", (_ROOT, _RECENT_AUDITS))
        remaining = set(targets)
        for run in runs:
            if not remaining:
                break
            urls = sorted(remaining)
            for start in range(0, len(urls), 400):
                batch = urls[start:start + 400]
                markers = ",".join("?" for _ in batch)
                rows = db.execute(f"""SELECT url,status,in_sitemap,content_hash,final_url,canonical,
                    redirects,duplicate,issues,meta_robots FROM pages
                    WHERE audit=? AND url IN ({markers})
                    AND (status IS NOT NULL OR issues!='["Uncrawled"]')""", (run["id"], *batch))
                for row in rows:
                    status = row["status"]
                    eligible = page_changes._eligible(row, _ROOT) and not site_graph._EXCLUDE.search(row["issues"] or "")
                    state = "checked" if eligible else "review"
                    if status in (404, 410):
                        state = "broken"
                    result[row["url"]] = (state, status, run["created"])
                    remaining.discard(row["url"])
    return result


def snapshot(domain="getpurelabs.com"):
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != earned._SITE:
        raise ValueError("Citation coverage requires getpurelabs.com.")
    notices = []
    try:
        rows, _, _, _ = link_history.read()
    except (sqlite3.Error, OSError):
        notices.append("Local link checks unavailable.")
        rows = {}
    pool = (resource_rotation.BASE_RESOURCES if (store.ROOT / "audit.sqlite").is_symlink()
            else resource_rotation.public_resources())
    sites = {earned._SITE, earned._BLOG}
    wp = urlsplit(store.setting("WP_URL") or "").hostname
    if wp:
        sites.add(publisher(wp))
    now = datetime.now(UTC)
    active, excluded = defaultdict(dict), defaultdict(lambda: defaultdict(set))
    direct, blog, reclaims = [], [], []
    order = {"directory": 0, "owned": 1, "restricted": 2, "independent": 3}
    for (src, dst), row in rows.items():
        if not link_history.safe(src) or not link_history.safe(dst) or not (earned._direct(dst) or dst.startswith(_BLOG)):
            continue
        host = earned._domain(src)
        if host == earned._domain(dst):
            continue
        latest = row["checked"]
        state = row.get("placement_result", row["result"])
        stamp = latest if earned._fresh(latest, now) else None
        if not stamp:
            kind = "unverified"
        elif (state == "missing" and row["confirmed"] and row["result"] == "missing"
              and host not in sites and host not in earned._DIRECTORIES):
            kind = "lost"
        elif state not in {"regular", "restricted"}:
            kind = "unverified"
        elif host in sites:
            kind = "owned"
        elif host in earned._DIRECTORIES:
            kind = "directory"
        else:
            kind = "independent" if state == "regular" else "restricted"
        item = dict(publisher=host, source=src, target=dst, kind=kind, checked=stamp,
                    restricted=state == "restricted" and bool(stamp), event=row["event"],
                    **link_history.fields(row.get("placement_evidence", row["evidence"])))
        (blog if dst.startswith(_BLOG) else direct).append(item)
        if kind in order:
            old = active[dst].get(host)
            if old is None or order[old] < order[kind]:
                active[dst][host] = kind
        else:
            excluded[dst][kind].add(host)
        if kind == "lost":
            reclaims.append(dict(target=dst, source=src, checked=stamp,
                                 reason="Previously observed link absent on two UTC dates",
                                 prior_seen=row["prior_seen"], first_missing=row["first_missing"],
                                 **link_history.fields(row["prior_evidence"], "prior_")))
    targets = set(pool) | {r["target"] for r in direct}
    try:
        audit = _audit(targets)
    except (sqlite3.Error, OSError):
        audit = {}
        notices.append("Local audit unavailable.")
    totals = defaultdict(set)
    destinations, repairs, unreferenced = [], [], []
    for url in sorted(targets):
        categories = defaultdict(set)
        for host, kind in active[url].items():
            categories[kind].add(host)
            totals[kind].add(host)
        health, status, checked = audit.get(url, ("unchecked", None, None))
        row = dict(url=url, audit=health, status=status, checked=checked,
                   independent=len(categories["independent"]), restricted=len(categories["restricted"]),
                   directories=len(categories["directory"]), owned=len(categories["owned"]),
                   unverified=len(excluded[url]["unverified"] - active[url].keys()),
                   lost=len(excluded[url]["lost"] - active[url].keys()),
                   educational=url in pool and url != _ROOT)
        destinations.append(row)
        if health == "broken":
            repairs.append(dict(title=f"Repair HTTP {status} destination", url=url, priority="high",
                                detail=f'{row["independent"]} independent sites point here. Check the original path.'))
            reclaims.append(dict(target=url, source=None, checked=checked, reason=f"Audit HTTP {status}"))
        elif row["educational"] and not row["independent"] and health in {"checked", "unchecked"}:
            unreferenced.append(row)
    resource_order = {url: n for n, url in enumerate(pool)}
    unreferenced.sort(key=lambda r: (r["audit"] != "checked", r["restricted"] > 0, r["unverified"] > 0,
                                     resource_order[r["url"]]))
    for rank, row in enumerate(unreferenced, 1):
        row["rank"] = rank
    for row in destinations:
        row.setdefault("rank", None)
    destinations.sort(key=lambda r: (r["rank"] or 10000, r["url"]))
    opportunities = repairs + [dict(
        title="Review educational resource coverage", url=r["url"],
        detail=("No unrestricted independent citation observed. Review the teaching fit."
                if r["audit"] == "checked" else "Verify availability, attribution and teaching fit first."),
        priority="medium" if r["audit"] == "checked" else "low") for r in unreferenced]
    covered = sum(bool(r["independent"]) and r["educational"] for r in destinations)
    metrics = dict(direct_publishers=len(totals["independent"]), covered=covered,
                   unreferenced=sum(r["educational"] and not r["independent"] for r in destinations),
                   broken_targets=len(repairs), lost=sum(r["kind"] == "lost" for r in direct),
                   restricted=len(totals["restricted"] - totals["independent"]),
                   directories=len(totals["directory"]), owned=len(totals["owned"]),
                   unverified=sum(r["kind"] == "unverified" for r in direct),
                   wordpress_publishers=len({r["publisher"] for r in blog if r["kind"] == "independent"}))
    summary = (f'{metrics["direct_publishers"]} independent direct sites · {covered} educational targets '
               f'covered · {len(repairs)} broken targets · {metrics["lost"]} prior links absent')
    return dict(summary=summary, metrics=metrics, opportunities=opportunities[:30], destinations=destinations,
                evidence=direct, wordpress=blog, reclamation=reclaims,
                note=" ".join(notices + ["Seven-day HTML checks with up to 100 recent homepage audits. Legacy links may lack exact anchor evidence. "
                                         "Loss requires prior evidence and two missing UTC dates. "
                                         "Unavailable sources remain unverified. No outreach is authorized by this report."]))
