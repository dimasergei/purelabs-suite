"""Paced citation discovery and verification, independent of the daily crawl."""

import asyncio
import logging
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from . import earned, link_watch, referral_search, resource_rotation

SITE = "getpurelabs.com"
INTERVAL = 300
GOAL = 300
_RESOURCES = resource_rotation.BASE_RESOURCES
# Suppress known campaign institutions only for new lead discovery. Their
# public reading lists remain eligible for independent link verification.
_APPROACHED = frozenset({
    "tdwi.org", "illinois.edu", "tudublin.ie", "bl.uk", "eifl.net", "nd.edu",
    "hanover.edu", "skiadas.github.io", "belmont.edu", "brandonholle.com", "terc.edu",
    "sabes.org", "technicalwritingmp.com", "ubc.ca", "ou.edu", "transportation.libguides.com",
    "vassar.edu", "cuny.edu", "rwu.edu", "opensciencestudies.eu", "tum.de",
    "exeter.ac.uk", "montana.edu", "mus.edu", "umt.edu", "msubillings.edu",
    "msun.edu", "gfcmsu.edu", "helenacollege.edu", "mtech.edu", "umwestern.edu",
    "dawson.edu", "fvcc.edu", "milescc.edu", "staceyhancock.github.io",
})
# Monitor prior directory listings and invited resources without submitting
# anything. register() requires an exact verified parent for indirect links.
_PIT = "https://built.indie.pit.world/p/pure-labs"
_WORKSHEET = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
_HANDOFF = "https://purelabsresearch.wordpress.com/2026/12/21/trace-a-research-record/"
_WATCH = (
    ("https://purelabsresearch.wordpress.com/the-87-report-audit-lab/", _RESOURCES[0]),
    ("https://guides.newman.baruch.cuny.edu/opendata", _RESOURCES[0]),
    ("https://pages.vassar.edu/mian/links/", _RESOURCES[0]),
    ("https://peptideslookup.com/supplier/pure", _RESOURCES[2]),
    ("https://peptiderpro.com/companies/pure/", _RESOURCES[2]),
    # Historical sources are checks only. Never assume their old link or
    # attributes survive. The placement ledger deduplicates existing visits.
    ("https://develif.com/s/pure", _RESOURCES[2]),
    ("https://rssamp.com/pure-research-guides", _RESOURCES[2]),
    ("https://thepeptideindex.org/vendors/pure/", _RESOURCES[2]),
    ("https://www.peptour.com/vendors/pure-labs", _RESOURCES[2]),
    ("https://www.viralgo.lol/category/ecommerce", _RESOURCES[2]),
    ("https://www.realrank.lol/listed/new/2026-12-17", _RESOURCES[2]),
    (_PIT, "https://getpurelabs.com/research-tools"),
    ("https://nichedb.dev/i/1035229074", _PIT),
    ("https://www.brandonholle.com/research-resources", _RESOURCES[0]),
    ("https://skiadas.github.io/statsresources/", _WORKSHEET),
    ("https://researchdataservice.illinois.edu/guides-and-templates/", _HANDOFF),
    ("https://www.sabes.org/content/classroom-ready-materials/"
     "math-and-numeracy-sabes-mathematics-and-adult-numeracy-curriculum", _WORKSHEET),
    ("https://www.eifl.net/programme/os-health-sciences/research-data-management", _WORKSHEET),
    ("https://www.eifl.net/programme/os-health-sciences/research-data-management",
     _RESOURCES[0]),
    ("https://libguides.library.nd.edu/kellogg-undergraduate-research-initiative", _HANDOFF),
    ("https://www.rwu.edu/academics/resources-units/center-teaching-learning-scholarship",
     "https://purelabsresearch.wordpress.com/the-87-report-audit-lab/"),
    ("https://opensciencestudies.eu/resources/", _RESOURCES[0]),
    ("https://math.montana.edu/shancock/data.html", _RESOURCES[0]),
)
logger = logging.getLogger(__name__)


def _eligible(db):
    return bool(db.execute("""SELECT 1 FROM plan p JOIN placement_plan a
        ON p.id=a.id AND p.target=a.target WHERE p.id=1 AND p.enabled AND p.target=?""",
        (SITE,)).fetchone()) and earned._matches(SITE)


def _enabled():
    from .engine import database
    with database() as db:
        return _eligible(db)


def _clock(db):
    db.execute("""CREATE TABLE IF NOT EXISTS campaign_clock(
        id INTEGER PRIMARY KEY CHECK(id=1), due INTEGER, started INTEGER,
        finished INTEGER, note TEXT, rotation INTEGER)""")
    db.execute("""INSERT OR IGNORE INTO campaign_clock(id,due,started,finished,note,rotation)
                  VALUES(1,0,0,0,'',0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS publisher_review(
        domain TEXT PRIMARY KEY, url TEXT NOT NULL, topic TEXT NOT NULL,
        found INTEGER NOT NULL)""")
    # Upgrade the saved clock and lead queue in the same transaction as the claim.
    fields = {r["name"] for r in db.execute("PRAGMA table_info(campaign_clock)")}
    for field in ("search_after", "failures"):
        if field not in fields:
            db.execute(f"ALTER TABLE campaign_clock ADD COLUMN {field} INTEGER NOT NULL DEFAULT 0")
    if not any(r["name"] == "priority" for r in db.execute("PRAGMA table_info(publisher_review)")):
        db.execute("ALTER TABLE publisher_review ADD COLUMN priority INTEGER NOT NULL DEFAULT 0")
    if "search_after" not in fields:
        # A previous version could not distinguish a block from empty results.
        db.execute("""UPDATE campaign_clock SET search_after=started+3600 WHERE started>0
                      AND (note LIKE '%challenge%' OR note LIKE '%Search HTTP%')""")


def _leads(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publisher_review'").fetchone():
        return []
    order = "priority DESC," if any(r["name"] == "priority" for r in db.execute(
        "PRAGMA table_info(publisher_review)")) else ""
    return [dict(r) for r in db.execute(f"""SELECT * FROM publisher_review
        WHERE found>=? ORDER BY {order}found DESC,domain LIMIT 120""", (int(time.time()) - 30 * 86400,))
        if r["domain"] not in _APPROACHED]


def _save_leads(db, review, now):
    db.execute("DELETE FROM publisher_review WHERE found<?", (now - 30 * 86400,))
    db.executemany("DELETE FROM publisher_review WHERE domain=?", ((d,) for d in _APPROACHED))
    added = set()
    for domain, url in review.leads.items():
        if domain in _APPROACHED:
            continue
        if db.execute("""INSERT OR IGNORE INTO publisher_review(domain,url,topic,found,priority)
                         VALUES(?,?,?,?,?)""", (domain, url, review.topics.get(domain, review.topic[1]),
                                                now, review.priority.get(domain, 0))).rowcount:
            added.add(domain)
    db.execute("""DELETE FROM publisher_review WHERE domain IN (
        SELECT domain FROM publisher_review ORDER BY priority DESC,found DESC,domain LIMIT -1 OFFSET 120)""")
    return len(added.intersection(r[0] for r in db.execute("SELECT domain FROM publisher_review")))


def _tracking(db):
    return bool(db.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                             AND name='campaign_baseline'""").fetchone())


def _baseline(db):
    """Snapshot prior direct publishers once, including stale and formerly restricted links."""
    if _tracking(db):
        return
    rows, _ = earned._observations()
    prior = {referral_search.publisher(urlsplit(row["source"]).hostname)
             for row in rows.values() if earned._direct(row["target"])
             and (row.get("verified") or row["result"] in {"regular", "restricted"})}
    db.execute("CREATE TABLE campaign_baseline(domain TEXT PRIMARY KEY)")
    db.executemany("INSERT INTO campaign_baseline VALUES(?)", ((site,) for site in prior))


def _goal(db, stats):
    if not _tracking(db):
        return dict(target=GOAL, current=0, tracking=False)
    prior = {row[0] for row in db.execute("SELECT domain FROM campaign_baseline")}
    active = {referral_search.publisher(urlsplit(link["source"]).hostname)
              for link in stats["links"] if link["tier"] == 1 and link["kind"] == "regular"
              and not link["restricted"] and not link["directory"]}
    return dict(target=GOAL, current=len(active - prior), tracking=True)


def _claim(now):
    from .engine import database
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if not _eligible(db):
            return None
        _clock(db)
        _baseline(db)
        # Migrate older clocks without interrupting a live pass or replaying missed work.
        db.execute("""UPDATE campaign_clock SET due=started+?
            WHERE id=1 AND started>0 AND finished>0 AND due-started IN (3600,21600)""", (INTERVAL,))
        return db.execute("""UPDATE campaign_clock SET due=?, started=?, finished=0,
            note='', rotation=rotation+(search_after<=?) WHERE id=1 AND due<=? RETURNING *""",
            (now + INTERVAL, now, now, now)).fetchone()


def _search_result(claim, review):
    """Pause just public search after a refusal. Restarting cannot clear this deadline."""
    from .engine import database
    failures = min(claim["failures"] + 1, 6) if review.stopped else 0
    delay = min(86400, 3600 * 2 ** (failures - 1)) if failures else 0
    until = int(time.time()) + max(delay, review.retry_after) if failures else 0
    with database() as db:
        db.execute("""UPDATE campaign_clock SET failures=?,search_after=?
                      WHERE id=1 AND started=?""", (failures, until, claim["started"]))


def overview(db):
    # Read only locally recorded evidence. Loading the page never initiates a run.
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='campaign_clock'").fetchone()
    clock = db.execute("SELECT * FROM campaign_clock WHERE id=1").fetchone() if exists else None
    state = dict(clock) if clock else {}
    stats = earned.summary()
    return dict(enabled=_eligible(db), interval=INTERVAL, review=_leads(db),
                goal=_goal(db, stats), **state, **stats)


def targets(stats, index, resources=_RESOURCES):
    """Rotate all levels, seeking upper tiers only from exact published parents."""
    levels = [resources]
    for tier in (1, 2):
        pages = sorted({link["source"] for link in stats["links"]
                        if link["tier"] == tier and link["kind"] in {"regular", "owned"}
                        and not link.get("directory") and not link.get("restricted")})
        if pages:
            levels.append(pages)
    # Rotate the first query even when a challenge or an unknown page ends the
    # batch early. Every source gets a turn at the front of its own level.
    round_number, start = divmod(index, len(levels))
    return [group[round_number % len(group)] for group in levels[start:] + levels[:start]]


async def run_due(stopped: Callable[[], bool] = lambda: False):
    from .engine import database
    if stopped():
        return
    claim = _claim(int(time.time()))
    if not claim:
        return

    def enabled():
        return not stopped() and _enabled()

    note = "Interrupted"
    try:
        # A full CRM must not block research, drafts or the site audit.
        await link_watch.check(SITE, still_enabled=enabled, batch_size=3)
        if not enabled():
            return
        batch = set()
        paused = claim["search_after"] > claim["started"]
        stats = await earned.check(SITE, still_enabled=enabled, batch=batch,
                                   limit=earned.BATCH_SIZE if paused else earned.BATCH_SIZE // 2)
        if not enabled():
            return
        new = 0
        for source, target in _WATCH:
            if enabled() and earned.register(source, target):
                new += 1
        if paused:
            if enabled() and new and len(batch) < earned.BATCH_SIZE:
                await earned.check(SITE, still_enabled=enabled, batch=batch)
            note = f"{len(batch)} public sources checked · Search cooling down"
            return
        rotation = claim["rotation"] - 1
        resources = await asyncio.to_thread(resource_rotation.public_resources)
        pages = targets(stats, rotation, resources)
        excluded = _APPROACHED.union(earned._DIRECTORIES, (
            referral_search.publisher(urlsplit(link["source"]).hostname)
            for link in stats["links"] + stats.get("blog_links", [])
        ))
        with database() as db:
            excluded = excluded.union(row["domain"] for row in _leads(db))
        review = referral_search.Review(rotation, set(excluded), len(resources))
        results = await referral_search.discover(pages, still_enabled=enabled, review=review)
        _search_result(claim, review)
        fresh = set()
        for source, target in results:
            if enabled() and earned.register(source, target):
                fresh.add(source)
        if enabled() and (fresh or new or len(batch) == earned.BATCH_SIZE // 2):
            await earned.check(SITE, still_enabled=enabled, batch=batch, preferred=fresh)
        if enabled():
            with database() as db:
                db.execute("BEGIN IMMEDIATE")
                if not _eligible(db) or stopped():
                    note = "Paused"
                    return
                count = _save_leads(db, review, claim["started"])
            searches = "search" if review.queries == 1 else "searches"
            note = (f"{len(resources)} destinations in rotation · {review.queries} {searches}"
                    f" · {count} new publishers to review · {len(fresh)} potential sources")
            if review.empty:
                note += f" · {review.empty} with no results"
            if review.stopped:
                note += " · " + review.stopped
        else:
            note = "Paused"
    except Exception as exc:
        logger.warning("Citation check failed (%s)", type(exc).__name__)
        note = "Check incomplete · retry at next interval"
    finally:
        with database() as db:
            db.execute("UPDATE campaign_clock SET finished=?,note=? WHERE id=1 AND started=?",
                       (int(time.time()), note, claim["started"]))


async def worker(stop):
    while not stop.is_set():
        delay = 60
        try:
            await run_due(stop.is_set)
            # Account for time already spent fetching pages.
            from .engine import database
            with database() as db:
                if _tracking(db) and _eligible(db):
                    due = db.execute("SELECT due FROM campaign_clock WHERE id=1").fetchone()
                    if due:
                        delay = max(1, min(60, due[0] - time.time()))
        except Exception as exc:
            logger.warning("Citation scheduler unavailable (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=delay)
        except TimeoutError:
            pass
