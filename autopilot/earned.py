"""Evidence for public citation paths. Never publish, mail or mutate CRM stages."""

import asyncio
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from outreach_crm import db
from seo_engine import link_history, store
from seo_engine.api import queue
from site_auditor import crawler

from . import link_watch
from .referral_search import owned_dataset, publisher

_SITE = "getpurelabs.com"
_BLOG = "purelabsresearch.wordpress.com"
# A visible link on a directory or feed mirror is still a listing, even
# when the link has no rel restrictions. Also exclude its indirect routes.
_DIRECTORIES = frozenset({
    "peptiderpro.com", "pit.world", "nichedb.dev", "peptideslookup.com",
    "peptour.com", "thepeptideindex.org", "realrank.lol", "rssamp.com", "develif.com",
    "viralgo.lol", "thepeptideradar.com",
    "thefreetoolsdirectory.com", "rss-guru.org", "forrss.com", "nosignuptools.com",
    "htrd.org", "nologin.tools", "thetooldirectory.com", "kis.tools", "freenosignup.com", "feedle.world",
})
_SEEDS = (
    (f"https://{_BLOG}/2026/12/21/trace-a-research-record/",
     f"https://{_SITE}/research-documentation"),
    (f"https://{_BLOG}/denominator-worksheet/",
     f"https://{_SITE}/research-documentation/report-traceability"),
)
BATCH_SIZE = 8  # Shared by renewals and newly discovered URLs in each pass.
# Five-minute schedule: 288 possible passes of eight. Reserve most slots
# for cooldowns and recovery. A page can still be fetched only once per UTC day.
DAILY_LIMIT = 600
# One fetch checks every registered destination on the same page. Leave room
# for prior publishers, owned pages and failed candidates above 3,000 sources.
MAX_SOURCES = 3_200
MAX_PAIRS = 6_400


def _init():
    with db.connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS earned_edges(
            source TEXT, target TEXT, result TEXT DEFAULT 'pending',
            checked TEXT DEFAULT '', verified INTEGER DEFAULT 0, evidence TEXT, PRIMARY KEY(source,target))""")
        link_watch._add_evidence(conn, "earned_edges")
        conn.executemany("INSERT OR IGNORE INTO earned_edges(source,target) VALUES(?,?)", _SEEDS)


def _page(raw):
    if not isinstance(raw, str) or any(c in raw for c in '#?%"') or any(c.isspace() for c in raw):
        return ""
    page = link_watch._public(raw)
    if page and ("/wp-admin" in page.lower() or crawler.SIGN_OUT.search(page)):
        return ""
    return page


def _domain(url):
    return publisher(urlsplit(url).hostname)


def source_kind(source, host, owned):
    if host in owned or owned_dataset(source):
        return "owned"
    return "directory" if host in _DIRECTORIES else "external"


def _direct(url):
    return urlsplit(url).hostname in {_SITE, "www." + _SITE}


def _matches(domain):
    return all(isinstance(host, str) and host.lower().removeprefix("www.") == _SITE
               for host in (domain, store.setting("SITE_HOST", _SITE)))


def _observations():
    """A CRM stage or a manually edited report cannot serve as evidence."""
    _init()
    crm, _ = link_watch._records(_SITE)
    # Keep older receipts in storage, but never use our dataset as a source
    # or a bridge to other publishers, including in the initial baseline.
    rows = {(r["source"], r["target"]): r for r in db.query("SELECT * FROM earned_edges")
            if not owned_dataset(r["source"]) and not owned_dataset(r["target"])}
    for source, checks in crm.items():
        for check in checks:
            # _records joins check evidence only while the underlying report matches.
            checked = check["checked"] or ""
            if not checked:
                result = "pending"
            elif check["result"] == "editorial":
                result = "regular"
            elif check["result"] == "unverified":
                result = "unavailable"
            else:
                result = check["result"]
            target = check["destination"]
            old = rows.get((source, target))
            if not old or (checked, result == "regular") > (old["checked"], old["result"] == "regular"):
                rows[source, target] = dict(source=source, target=target, result=result, checked=checked,
                                            evidence=check["evidence"])
    return rows, crm


def _fresh(checked, now):
    try:
        return timedelta() <= now - datetime.fromisoformat(checked) < timedelta(days=7)
    except (ValueError, TypeError):
        return False


def _referrers(active, owned):
    """Count each outside publisher once per actual destination, independently of tiers."""
    by_target = {_SITE: {}, _BLOG: {}}
    for row in active:
        host = urlsplit(row["target"]).hostname.removeprefix("www.")
        if host not in by_target:
            continue
        site = _domain(row["source"])
        if site == _SITE or site in owned:
            continue
        # The same publisher may cite both sites, even from the same page.
        # Keep the best actual link to each site, without inheriting another hop's rel.
        if site in _DIRECTORIES:
            by_target[host][site] = "directory"
        elif by_target[host].get(site) != "regular":
            by_target[host][site] = row["result"]
    totals = {}
    for host, sites in by_target.items():
        counts = Counter(sites.values())
        totals[host] = {kind: counts[kind] for kind in ("regular", "restricted", "directory")}
    return totals


def _details(row):
    # The path may inherit restrictions. These fields describe only this edge.
    try:
        data = json.loads(row.get("evidence") or "{}")
        if (isinstance(data, dict) and isinstance(data.get("anchor"), str)
                and isinstance(data.get("rel"), list) and all(isinstance(v, str) for v in data["rel"])
                and isinstance(data.get("robots_restricted"), bool)):
            return {key: data[key] for key in ("anchor", "rel", "robots_restricted")}
    except (TypeError, ValueError):
        pass
    return dict(anchor=None, rel=None, robots_restricted=None)


def _paths(rows):
    """Walk out from the site, requiring each parent to be an exact verified URL."""
    now = datetime.now(UTC)
    owned = {_BLOG}
    configured = urlsplit(store.setting("WP_URL")).hostname
    if configured:
        owned.add(publisher(configured))
    counts = Counter()
    active, blog_links = [], []
    for row in rows.values():
        if owned_dataset(row["source"]) or owned_dataset(row["target"]):
            continue
        state = row["result"]
        if not row["checked"] and state in ("regular", "restricted"):
            state = "pending"
        elif row["checked"] and not _fresh(row["checked"], now):
            state = "stale"
        if state in ("regular", "restricted"):
            active.append(row)
            if urlsplit(row["target"]).hostname.removeprefix("www.") == _BLOG:
                site = _domain(row["source"])
                if site not in owned and site != _SITE:
                    directory = site in _DIRECTORIES
                    blog_links.append(dict(source=row["source"], target=row["target"],
                                           kind="directory" if directory else state, directory=directory,
                                           restricted=state == "restricted", checked=row["checked"],
                                           **_details(row)))
        else:
            counts[state] += 1

    # Preserve the strongest verified path per page for the next level. A
    # non-directory path outranks a directory path, even if it is nofollow.
    priority = {"directory": 0, "restricted": 1, "regular": 2, "owned": 3}
    parents = {}
    links, tiers, credited, reached = [], [], set(), set()
    for tier in range(1, 4):
        children, best = {}, {}
        for row in active:
            source, target = row["source"], row["target"]
            if source in reached:
                continue
            if tier == 1 and _direct(target):
                seen, directory, restricted = {_SITE}, False, False
            elif target in parents:
                seen, directory, restricted = parents[target]
            else:
                continue
            site = _domain(source)
            if site in seen or (site in owned and tier != 1):
                continue
            directory = directory or site in _DIRECTORIES
            restricted = restricted or row["result"] == "restricted"
            # An owned guide is never an independent intermediate publisher.
            if site not in owned and (source not in children or (directory, restricted) < children[source][1:]):
                children[source] = (seen | {site}, directory, restricted)
            if site in owned:
                kind = "owned"
            elif directory:
                kind = "directory"
            else:
                kind = "restricted" if restricted else "regular"
            links.append(dict(tier=tier, source=source, target=target, kind=kind,
                              directory=directory, restricted=restricted, checked=row["checked"],
                              **_details(row)))
            if site not in credited and (site not in best or priority[kind] > priority[best[site]]):
                best[site] = kind
        # A publisher with multiple articles or direct and indirect links is credited once.
        credited.update(best)
        reached.update(children)
        totals = Counter(best.values())
        tiers.append(dict(tier=tier, regular=totals["regular"], restricted=totals["restricted"],
                          owned=totals["owned"], directory=totals["directory"]))
        parents = children
    counts["pending"] += len(active) - len(links) - len(blog_links)  # Disconnected parent.
    stats = {k: counts[k] for k in ("pending", "unavailable", "missing", "stale")}
    return dict(tiers=tiers, candidates=len(rows), links=links, blog_links=blog_links,
                referrers=_referrers(active, owned), **stats,
                last_checked=max((r["checked"] for r in rows.values()), default="") or None)


def summary() -> dict:
    return _paths(_observations()[0])


def register(source: str, target: str) -> bool:
    """Queue a public candidate. Secondary targets must already have evidence."""
    source, target = _page(source), _page(target)
    if (not _matches(_SITE) or not source or not target or owned_dataset(source)
            or owned_dataset(target) or _domain(source) in {_SITE, _domain(target)}):
        return False
    rows, crm = _observations()
    if source in crm or (source, target) in rows:
        return False
    if not _direct(target) and not any(
        link["tier"] < 3 and link["source"] == target and _domain(link["target"]) != _domain(source)
        for link in _paths(rows)["links"]
    ):
        return False
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM earned_edges WHERE source=? AND target=?", (source, target)).fetchone():
            return False
        full = (not conn.execute("SELECT 1 FROM earned_edges WHERE source=?", (source,)).fetchone()
                and conn.execute("SELECT count(DISTINCT source) FROM earned_edges").fetchone()[0] >= MAX_SOURCES)
        if full or conn.execute("SELECT count(*) FROM earned_edges").fetchone()[0] >= MAX_PAIRS:
            # Rotate failed search leads only. Preserve known resources and any
            # link we have ever observed, even after a timeout or removal.
            if full:
                # Free a whole URL only when every pair on it is an old failure.
                sql = """DELETE FROM earned_edges WHERE source = (
                    SELECT source FROM earned_edges WHERE source NOT LIKE ?
                    GROUP BY source HAVING max(verified)=0 AND count(*)=sum(
                        CASE WHEN datetime(checked)<datetime('now','-2 days') THEN 1 ELSE 0 END)
                    ORDER BY max(checked),source LIMIT 1)"""
            else:
                sql = """DELETE FROM earned_edges WHERE rowid = (
                    SELECT rowid FROM earned_edges WHERE verified=0 AND checked<>''
                        AND datetime(checked)<datetime('now','-2 days') AND source NOT LIKE ?
                    ORDER BY checked LIMIT 1)"""
            removed = conn.execute(sql, (f"https://{_BLOG}/%",))
            if not removed.rowcount:
                return False
            conn.execute("""DELETE FROM link_visits WHERE site='earned' AND day<date('now')
                          AND url NOT IN (SELECT source FROM earned_edges)""")
        conn.execute("INSERT INTO earned_edges(source,target) VALUES(?,?)", (source, target))
    return True


def _claim(url, day):
    # Atomic across processes. Reuse the placement worker's daily ledger, with a
    # separate budget so searches cannot consume its CRM capacity.
    return bool(db.query("""INSERT INTO link_visits(site,url,day)
        SELECT 'earned',?,? WHERE date('now')=? AND
            (SELECT count(*) FROM link_visits WHERE site='earned' AND day=?)<? AND
            NOT EXISTS(SELECT 1 FROM link_visits WHERE site=? AND url=? AND day=?)
        ON CONFLICT(site,url) DO UPDATE SET day=excluded.day
            WHERE link_visits.day<excluded.day RETURNING day""",
        url, day, day, day, DAILY_LIMIT, _SITE, url, day))


async def _read(url, enabled):
    try:
        async with asyncio.timeout(30), queue:
            if not enabled():
                return None
            code, headers, body = await link_watch._fetch(url)
            if (code == 200 and body and "html" in headers.get("content-type", "").lower()
                    and not crawler.PRIVATE_CACHE.search(headers.get("cache-control", ""))):
                return await asyncio.to_thread(link_watch._inspect, url, headers, body,
                                               directory=_domain(url) in _DIRECTORIES)
    except (OSError, ValueError, httpx.HTTPError, httpx.InvalidURL):
        pass
    return None  # A failure, redirect or private page is not proof of a missing link.


async def check(domain=_SITE, *, still_enabled: Callable[[], bool] = lambda: True,
                batch: set[str] | None = None, limit: int = BATCH_SIZE,
                preferred: set[str] | None = None) -> dict:
    """Run only in the opted-in, VPN-confirmed placement worker."""
    rows, crm = _observations()
    if not _matches(domain):
        return _paths(rows)
    today = datetime.now(UTC).date()
    day = today.isoformat()
    visited = {r["url"]: r["day"] for r in db.query("SELECT * FROM link_visits WHERE site='earned'")}
    if batch is None:
        batch = set()
    # Avoid a round trip per candidate after the budget is spent. _claim
    # still enforces the hard cap across simultaneous processes.
    remaining = min(limit, BATCH_SIZE - len(batch), DAILY_LIMIT - sum(d == day for d in visited.values()))
    if remaining <= 0 or not still_enabled():
        return _paths(rows)
    pending = defaultdict(list)
    for source, target in rows:
        if (source not in crm and source not in batch and visited.get(source) != day
                and _page(source) == source):
            pending[source].append(target)
    # Keep existing evidence current, even with a continuous stream of new
    # arrivals. Reserve the last slot of a full batch for discovery unless
    # every slot is needed by evidence already six or more UTC days old.
    due = (today - timedelta(days=5)).isoformat()
    urgent = (today - timedelta(days=6)).isoformat()
    preferred = preferred or set()
    renew, fresh, other = [], [], []
    for url, targets in pending.items():
        checks = [rows[url, target] for target in targets]
        date = min((r["checked"][:10] for r in checks if r["result"] in ("regular", "restricted")
                    and r["checked"]), default=day)
        if date <= due:
            renew.append((date, url))
        elif url in preferred or any(not r["checked"] for r in checks):
            fresh.append(url)
        else:
            other.append(url)
    renew.sort()
    fresh.sort(key=lambda u: (u not in preferred, visited.get(u, "")))
    other.sort(key=lambda u: visited.get(u, ""))
    if (fresh and remaining + len(batch) == BATCH_SIZE and len(renew) >= remaining
            and renew[remaining - 1][0] > urgent):
        renew.insert(remaining - 1, (day, fresh.pop(0)))
    for url in [u for _, u in renew] + fresh + other:
        if remaining <= 0 or not still_enabled():
            break
        if not _claim(url, day):
            continue
        batch.add(url)
        remaining -= 1
        links = await _read(url, still_enabled)
        if not still_enabled():
            break
        stamp = datetime.now(UTC).isoformat(timespec="microseconds")
        with db.connection() as conn:
            for target in pending[url]:
                state, _, evidence = link_watch._result(links, target)
                result = {"editorial": "regular", "unverified": "pending" if links is not None else "unavailable"
                          }.get(state, state)
                saved = conn.execute("""UPDATE earned_edges SET result=?,checked=?,verified=max(verified,?),evidence=?
                    WHERE source=? AND target=?""",
                    (result, stamp, result in ("regular", "restricted"), evidence, url, target)).rowcount
                if saved:
                    link_history.record(conn, url, target, stamp, "portal", result, evidence, rows[url, target])
        if links is not None:
            await asyncio.to_thread(link_watch._capture, url, links, stamp)
    return summary()
