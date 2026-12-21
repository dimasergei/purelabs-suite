"""Read-only destination coverage over local, exact HTML link checks and audits."""

import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from urllib.parse import urlsplit

from autopilot import earned, page_changes, resource_rotation
from autopilot.referral_search import publisher

from . import link_intersect, site_graph, store

_ROOT = "https://getpurelabs.com/"
_BLOG = "https://purelabsresearch.wordpress.com/"
_LIMIT = 5000


def _safe(url):
    if not isinstance(url, str) or not link_intersect._url(url):
        return False
    return site_graph._safe(url, "https://" + urlsplit(url).hostname + "/")


def _open(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)


def _observations():
    """Only machine checks, including CRM rows whose placement reports still match."""
    path = store.ROOT / "outreach.sqlite"
    if not path.is_file() or path.is_symlink():
        return {}
    rows = {}
    with closing(_open(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "earned_edges" in tables:
            fields = {r["name"] for r in db.execute("PRAGMA table_info(earned_edges)")}
            verified = "verified" if "verified" in fields else "0"
            for row in db.execute(f"""SELECT source,target,checked,result,{verified} AS verified
                    FROM earned_edges ORDER BY checked DESC LIMIT ?""", (_LIMIT,)):
                rows[row["source"], row["target"]] = dict(row)
        if {"link_checks", "prospects"} <= tables:
            for r in db.execute("""SELECT p.placement AS source,p.target,c.result,c.checked
                    FROM prospects p JOIN link_checks c ON p.id=c.prospect AND p.report=c.report
                    WHERE p.placement<>'' AND p.target<>'' ORDER BY c.checked DESC LIMIT ?""", (_LIMIT,)):
                key = r["source"], r["target"]
                old = rows.get(key, {})
                state = "regular" if r["result"] == "editorial" else r["result"]
                if (r["checked"] or "", state == "regular") > (
                        old.get("checked") or "", old.get("result") == "regular"):
                    rows[key] = {**dict(r), "result": state, "verified": 0}
    return rows


def _audit(targets):
    """Newest actual check per target. Never treat uncrawled rows or blocks as broken."""
    path = store.ROOT / "audit.sqlite"
    if not path.is_file() or path.is_symlink():
        return {}
    result = {}
    with closing(_open(path)) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("""SELECT p.url,p.status,p.in_sitemap,p.content_hash,p.final_url,p.canonical,
                p.redirects,p.duplicate,p.issues,p.meta_robots,a.created FROM pages p
                JOIN audits a ON a.id=p.audit WHERE a.url=? AND a.state='Complete'
                AND a.created BETWEEN datetime('now','-7 days') AND datetime('now')
                AND (p.status IS NOT NULL OR p.issues!='["Uncrawled"]')
                ORDER BY a.id DESC LIMIT ?""", (_ROOT, _LIMIT * 4)):
            url = row["url"]
            if url not in targets or url in result:
                continue
            status = row["status"]
            state = "checked" if page_changes._eligible(row, _ROOT) else "review"
            if status in (404, 410):
                state = "broken"
            result[url] = (state, status, row["created"])
    return result


def snapshot(domain="getpurelabs.com"):
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != earned._SITE:
        raise ValueError("Citation coverage requires getpurelabs.com.")
    notices = []
    try:
        rows = _observations()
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
        if not _safe(src) or not _safe(dst) or not (earned._direct(dst) or dst.startswith(_BLOG)):
            continue
        host = earned._domain(src)
        if host == earned._domain(dst):
            continue
        latest = row["checked"]
        state = row["result"]
        stamp = latest if earned._fresh(latest, now) else None
        if not stamp:
            kind = "unverified"
        elif state == "missing" and row["verified"] == 1:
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
                    restricted=state == "restricted" and bool(stamp))
        (blog if dst.startswith(_BLOG) else direct).append(item)
        if kind in order:
            old = active[dst].get(host)
            if old is None or order[old] < order[kind]:
                active[dst][host] = kind
        else:
            excluded[dst][kind].add(host)
        if kind == "lost":
            reclaims.append(dict(target=dst, source=src, checked=stamp,
                                 reason="Previously observed URL absent from a successful source check"))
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
    unreferenced.sort(key=lambda r: (r["audit"] != "checked", r["restricted"] > 0, r["unverified"] > 0,
                                     pool.index(r["url"])))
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
                note=" ".join(notices + ["Seven-day HTML evidence. Missing links require prior verification. "
                                         "Unavailable sources remain unverified. No outreach is authorized by this report."]))
