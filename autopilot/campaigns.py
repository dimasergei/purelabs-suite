"""Paced citation discovery and verification, independent of the daily crawl."""

import asyncio
import logging
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from . import earned, link_watch, referral_search, resource_rotation

SITE = "getpurelabs.com"
INTERVAL = 3600
_RESOURCES = resource_rotation.BASE_RESOURCES
# Suppress known campaign institutions only for new lead discovery. Their
# public reading lists remain eligible for independent link verification.
_APPROACHED = frozenset({
    "tdwi.org", "illinois.edu", "tudublin.ie", "bl.uk", "eifl.net", "nd.edu",
    "hanover.edu", "skiadas.github.io", "belmont.edu", "brandonholle.com", "terc.edu",
    "sabes.org", "technicalwritingmp.com", "ubc.ca", "ou.edu", "transportation.libguides.com",
    "vassar.edu", "cuny.edu",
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
    db.execute("INSERT OR IGNORE INTO campaign_clock VALUES(1,0,0,0,'',0)")
    db.execute("""CREATE TABLE IF NOT EXISTS publisher_review(
        domain TEXT PRIMARY KEY, url TEXT NOT NULL, topic TEXT NOT NULL,
        found INTEGER NOT NULL)""")


def _leads(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publisher_review'").fetchone():
        return []
    return [dict(r) for r in db.execute("""SELECT * FROM publisher_review
        WHERE found>=? ORDER BY found DESC,domain LIMIT 120""", (int(time.time()) - 30 * 86400,))
        if r["domain"] not in _APPROACHED]


def _save_leads(db, review, now):
    db.execute("DELETE FROM publisher_review WHERE found<?", (now - 30 * 86400,))
    added = 0
    for domain, url in review.leads.items():
        added += db.execute("INSERT OR IGNORE INTO publisher_review VALUES(?,?,?,?)",
                            (domain, url, review.topic[1], now)).rowcount
    db.execute("""DELETE FROM publisher_review WHERE domain IN (
        SELECT domain FROM publisher_review ORDER BY found DESC,domain LIMIT -1 OFFSET 120)""")
    return added


def _claim(now):
    from .engine import database
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if not _eligible(db):
            return None
        _clock(db)
        # Upgrade an existing six-hour deadline without replaying the last pass.
        db.execute("""UPDATE campaign_clock SET due=started+?
            WHERE id=1 AND started>0 AND due=started+21600""", (INTERVAL,))
        return db.execute("""UPDATE campaign_clock SET due=?, started=?, finished=0,
            note='', rotation=rotation+1 WHERE id=1 AND due<=? RETURNING *""",
            (now + INTERVAL, now, now)).fetchone()


def overview(db):
    # Read only locally recorded evidence. Loading the page never initiates a run.
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='campaign_clock'").fetchone()
    clock = db.execute("SELECT * FROM campaign_clock WHERE id=1").fetchone() if exists else None
    state = dict(clock) if clock else {}
    return dict(enabled=_eligible(db), review=_leads(db), **state, **earned.summary())


def targets(stats, index, resources=_RESOURCES):
    """Rotate all levels, seeking upper tiers only from exact published parents."""
    levels = [resources]
    for tier in (1, 2):
        pages = sorted({link["source"] for link in stats["links"]
                        if link["tier"] == tier and link["kind"] in {"regular", "owned"}
                        and not link.get("directory") and not link.get("restricted")})
        if pages:
            levels.append(pages)
    # Rotate the first query even when a challenge or an empty page ends the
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
        stats = await earned.check(SITE, still_enabled=enabled, batch=batch)
        if not enabled():
            return
        new = 0
        for source, target in _WATCH:
            if enabled() and earned.register(source, target):
                new += 1
        rotation = claim["rotation"] - 1
        resources = await asyncio.to_thread(resource_rotation.public_resources)
        pages = targets(stats, rotation, resources)
        excluded = _APPROACHED.union(earned._DIRECTORIES, (
            referral_search.publisher(urlsplit(link["source"]).hostname) for link in stats["links"]
        ))
        with database() as db:
            excluded = excluded.union(row["domain"] for row in _leads(db))
        review = referral_search.Review(rotation, set(excluded), len(resources))
        results = await referral_search.discover(pages, still_enabled=enabled, review=review)
        added = 0
        for source, target in results:
            if enabled() and earned.register(source, target):
                added += 1
        if enabled() and (added or new) and len(batch) < earned.BATCH_SIZE:
            await earned.check(SITE, still_enabled=enabled, batch=batch)
        if enabled():
            with database() as db:
                db.execute("BEGIN IMMEDIATE")
                if not _eligible(db) or stopped():
                    note = "Paused"
                    return
                count = _save_leads(db, review, claim["started"])
            note = (f"{len(resources)} destinations in rotation · {review.queries} searches"
                    f" · {count} new publishers to review · {added} potential citations")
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
        try:
            await run_due(stop.is_set)
        except Exception as exc:
            logger.warning("Citation scheduler unavailable (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            pass
