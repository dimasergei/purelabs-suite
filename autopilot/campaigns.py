"""Paced citation discovery and verification, independent of the daily crawl."""

import asyncio
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

from . import earned, link_watch, publisher_research, reference_watch, referral_search, resource_rotation, source_index

SITE = "getpurelabs.com"
INTERVAL = 300
GOAL = 300  # First milestone counts new publishers.
LINK_MILESTONES = (300, 1000, 3000)
_RESOURCES = resource_rotation.BASE_RESOURCES
# Suppress known campaign institutions only for new lead discovery. Their
# public reading lists remain eligible for independent link verification.
_APPROACHED = frozenset({
    "bitss.org", "berkeley.edu", "scilifelab.se", "uoregon.edu", "auburn.edu",
    "kcl.ac.uk", "uwaterloo.ca", "utah.edu", "rowan.edu", "datastewards.ie",
    "efad.org", "researchdatasupport.ch", "ucr.nl", "ucrdatacenter.github.io",
    "stanford.edu", "leeds.ac.uk", "iuphar.org", "casp-uk.net",
    "rsc.org", "umich.edu", "ssreplicationcentre.com", "tdwi.org", "illinois.edu", "tudublin.ie", "bl.uk", "eifl.net", "nd.edu",
    "hanover.edu", "skiadas.github.io", "belmont.edu", "brandonholle.com", "terc.edu",
    "sabes.org", "technicalwritingmp.com", "ubc.ca", "ou.edu", "transportation.libguides.com",
    "vassar.edu", "cuny.edu", "rwu.edu", "opensciencestudies.eu", "tum.de",
    "exeter.ac.uk", "montana.edu", "mus.edu", "umt.edu", "msubillings.edu",
    "msun.edu", "gfcmsu.edu", "helenacollege.edu", "mtech.edu", "umwestern.edu",
    "dawson.edu", "fvcc.edu", "milescc.edu", "staceyhancock.github.io",
    "ku.edu", "jmu.edu", "uchicago.edu", "boku.ac.at", "education.gov.uk", "psdi.ac.uk",
    "forrt.org", "wisc.edu",
})
# Monitor prior directory listings and invited resources without submitting
# anything. register() requires an exact verified parent for indirect links.
_PIT = "https://built.indie.pit.world/p/pure-labs"
_WORKSHEET = "https://purelabsresearch.wordpress.com/denominator-worksheet/"
_HANDOFF = "https://purelabsresearch.wordpress.com/2026/12/21/trace-a-research-record/"
_HANDOFF_CSV = "https://getpurelabs.com/downloads/research/record-handoff-worksheet.csv"
_WATCH = (
    # Monitor public reading lists independently of the outreach queue. Link
    # checks normalize same-page sections to their canonical document path.
    ("https://www.bitss.org/resource-library/", _RESOURCES[0]),
    ("https://rdm-guidelines.scilifelab.se/resources/", _RESOURCES[0]),
    ("https://research.uoregon.edu/manage/integrity-compliance/responsible-conduct-research/"
     "responsible-conduct-research-training-resources", _RESOURCES[0]),
    ("https://research.auburn.edu/resource-hub.php", _RESOURCES[0]),
    ("https://libguides.kcl.ac.uk/NHS/CAS", _RESOURCES[8]),
    ("https://subjectguides.uwaterloo.ca/rdm", _RESOURCES[0]),
    ("https://campusguides.lib.utah.edu/researchdatamanagement/analysis", _RESOURCES[0]),
    ("https://libguides.rowan.edu/researchdatamanagement/rdmwg", _RESOURCES[0]),
    ("https://datastewards.ie/services/", _RESOURCES[0]),
    ("https://www.efad.org/research-committee/research-tools/", _RESOURCES[8]),
    ("https://www.researchdatasupport.ch/tools-and-guidance", _RESOURCES[0]),
    ("https://ucrdatacenter.github.io/tutorials/links/", _RESOURCES[0]),
    ("https://med.stanford.edu/sporr/support/resources.html",
     "https://getpurelabs.com/research-library/study-design"),
    ("https://casp-uk.net/useful-links/", _RESOURCES[8]),
    ("https://purelabsresearch.wordpress.com/the-87-report-audit-lab/", _RESOURCES[0]),
    ("https://guides.newman.baruch.cuny.edu/opendata", _RESOURCES[0]),
    ("https://pages.vassar.edu/mian/links/", _RESOURCES[0]),
    ("https://peptideslookup.com/supplier/pure", _RESOURCES[2]),
    ("https://peptiderpro.com/companies/pure/", _RESOURCES[2]),
    # Distinct source pages in first-party search reports. These domains
    # remain excluded from editorial credit even if attributes change.
    ("https://peptideslookup.com/de/supplier/pure", _RESOURCES[2]),
    ("https://thepeptideradar.com/vendors/pure.html", _RESOURCES[2]),
    ("https://viralgo.lol/site/sublynow.com", _RESOURCES[2]),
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
    ("https://research.ku.edu/responsible-conduct-research-resources", _HANDOFF_CSV),
    ("https://www.jmu.edu/cfi/scholarship/resources/developing-your-skills.shtml", _HANDOFF_CSV),
    ("https://ssrc.ssd.uchicago.edu/resources-and-initiatives/research-resources/guides", _HANDOFF_CSV),
    ("https://boku.ac.at/en/besondere-organe-und-einrichtungen/ethics-committee/links", _HANDOFF_CSV),
    ("https://dfe-analytical-services.github.io/analysts-guide/learning-development/learning-support.html", _HANDOFF_CSV),
    ("https://guidance.psdi.ac.uk/docusaurus-pages/docs/intro/", _HANDOFF_CSV),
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
    db.execute("""CREATE TABLE IF NOT EXISTS campaign_passes(
        started INTEGER PRIMARY KEY, finished INTEGER, engine TEXT, country TEXT,
        searches INTEGER, empty INTEGER, checked_sources INTEGER, extra_targets INTEGER,
        new_publishers INTEGER, invitation_checks INTEGER, invitation_matches INTEGER,
        search_state TEXT, note TEXT, placement_checks INTEGER)""")
    # Older passes recorded only non-CRM attempts. Leave unknown counts NULL.
    if not any(r["name"] == "placement_checks" for r in db.execute("PRAGMA table_info(campaign_passes)")):
        db.execute("ALTER TABLE campaign_passes ADD COLUMN placement_checks INTEGER")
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


def _leads(db, excluded=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publisher_review'").fetchone():
        return []
    if excluded is None:
        excluded = publisher_research.exclusions()
    # Older queues have no title/path scores. Hide these from the UI, the
    # publisher scanner and the same-domain exclusion list even before upgrade.
    if not any(r["name"] == "priority" for r in db.execute("PRAGMA table_info(publisher_review)")):
        return []
    return [dict(r) for r in db.execute("""SELECT * FROM publisher_review
        WHERE found>=? AND priority BETWEEN ? AND 3 ORDER BY priority DESC,found DESC,domain LIMIT 120""",
        (int(time.time()) - 30 * 86400, referral_search.MIN_LEAD_PRIORITY))
        if not referral_search.suppressed(r["domain"], excluded)]


def _save_leads(db, review, now):
    # Remove only queue entries. This frees a previously weak publisher key
    # for a qualified result without erasing prior checks or contact history.
    db.execute("""DELETE FROM publisher_review WHERE found<? OR priority IS NULL
                  OR priority NOT BETWEEN ? AND 3""", (now - 30 * 86400, referral_search.MIN_LEAD_PRIORITY))
    excluded = publisher_research.exclusions()
    if excluded is None:
        return 0
    # Drop stale leads before applying the queue limit. Leave check receipts
    # and citation observations intact, even for a prior contact.
    remove = [(host,) for host, in db.execute("SELECT domain FROM publisher_review")
              if referral_search.suppressed(host, excluded)]
    db.executemany("DELETE FROM publisher_review WHERE domain=?", remove)
    added = set()
    for domain, url in review.leads.items():
        score = review.priority.get(domain, 0)
        if (type(score) is not int or not referral_search.MIN_LEAD_PRIORITY <= score <= 3
                or referral_search.suppressed(domain, excluded)):
            continue
        if db.execute("""INSERT OR IGNORE INTO publisher_review(domain,url,topic,found,priority)
                         VALUES(?,?,?,?,?)""", (domain, url, review.topics.get(domain, review.topic[1]),
                                                now, score)).rowcount:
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


_ATTRIBUTION = re.compile(
    r"(?<![\w@.-])(?:pure\s+labs|(?:www\.)?getpurelabs\.com)(?![\w@-]|\.[\w-])", re.I)


def _goal(db, stats, evidence):
    """Separate verified source links from qualifying educational destinations."""
    from seo_engine import citation_coverage, link_history

    if not _tracking(db):
        return dict(target=GOAL, current=0, tracking=False)
    prior = {row[0] for row in db.execute("SELECT domain FROM campaign_baseline")}
    links = [r for r in stats["links"] if r["tier"] == 1 and r["kind"] == "regular"
             and not r["restricted"] and not r["directory"] and not earned.owned_dataset(r["source"])
             and link_history.safe(r["source"])
             and link_history.safe(r["target"])]
    active = set()
    if links:
        eligible = set(resource_rotation.public_resources()) - {f"https://{SITE}/"}
        try:
            checks = citation_coverage._audit(eligible)
        except (OSError, sqlite3.Error, ValueError):
            checks = {}
        for r in sorted(links, key=lambda i: (i["source"], i["target"])):
            publisher = earned._domain(r["source"])
            target, anchor = r["target"], r.get("anchor")
            check, status, checked = checks.get(target, ("unchecked", None, None))
            if publisher in prior:
                state = "Baseline publisher"
            elif target not in eligible:
                state = "Outside educational scope"
            elif not isinstance(anchor, str) or not anchor.strip() or not isinstance(r.get("rel"), list):
                state = "Missing source evidence"
            elif r.get("robots_restricted") is not False or set(r["rel"]) & link_watch._RESTRICTED:
                state = "Restricted"
            elif check != "checked":
                state = "Check final destination"
            elif not _ATTRIBUTION.search(anchor):
                state = "Check attribution"
            elif publisher in active:
                state = "Additional link"
            else:
                state = "Credited"
                active.add(publisher)
            evidence.append(dict(publisher=publisher, state=state, source=r["source"], target=target,
                                 anchor=anchor, rel=r.get("rel"), checked=r["checked"],
                                 audit=check, status=status, destination_checked=checked))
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


def _link_progress(evidence):
    """One verified source–destination pair counts once, even on repeated checks."""
    pairs = {(r["source"], r["target"]) for r in evidence
             if r["state"] in ("Credited", "Additional link")}
    count = len(pairs)
    return dict(pairs=count, source_pages=len({s for s, _ in pairs}),
                destinations=len({t for _, t in pairs}),
                next_milestone=next((n for n in LINK_MILESTONES if n > count), None))


def overview(db):
    # Read only locally recorded evidence. Loading the page never initiates a run.
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='campaign_clock'").fetchone()
    clock = db.execute("SELECT * FROM campaign_clock WHERE id=1").fetchone() if exists else None
    state = dict(clock) if clock else {}
    stats = earned.summary()
    evidence = []
    goal = _goal(db, stats, evidence)
    return dict(enabled=_eligible(db), interval=INTERVAL, review=_leads(db),
                goal=goal, link_progress=_link_progress(evidence), qualification=evidence, **state, **stats)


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


def _market(rotation, resources):
    # One provider and market per pass. Cycle the starting offset on every
    # complete sweep to avoid pinning any one destination to a single market.
    markets = (("duckduckgo", "US"), ("bing", "US"), ("duckduckgo", "CA"), ("bing", "CA"))
    turn, index = divmod(rotation, max(1, resources))
    return markets[(turn + index) % len(markets)]


def _cooldown_note(attempts):
    """Explain an idle pass from the durable ledger without spending another request."""
    parts = ["Search cooling down"]
    if attempts:
        parts.append(f"{attempts} source checks")
    try:
        used = earned.db.query("""SELECT count(*) AS n FROM link_visits
                                 WHERE site='earned' AND day=date('now')""")[0]["n"]
    except sqlite3.Error:
        return " · ".join(parts + ["Daily source count unavailable"])
    if used >= earned.DAILY_LIMIT:
        parts.append("Daily source limit reached until 00:00 UTC")
    elif not attempts:
        parts.append("No eligible source due")
    parts.append(f"{used}/{earned.DAILY_LIMIT} shared checks today (UTC)")
    return " · ".join(parts)


def activity(domain=SITE):
    from .engine import database
    now = int(time.time())
    with database() as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='campaign_passes'").fetchone()
        rows = [dict(r) for r in db.execute("""SELECT * FROM campaign_passes
            WHERE started>? AND started<=? ORDER BY started DESC LIMIT 2016""",
            (now-7*86400, now))] if exists and domain == SITE else []
    recent = [r for r in rows if r["started"] > now-86400]
    metrics = {k: sum(r[k] for r in recent) for k in ("searches", "empty", "checked_sources",
               "extra_targets", "new_publishers", "invitation_checks", "invitation_matches")}
    metrics.update(passes=len(recent), cooling=sum(r["search_state"] == "Cooldown" for r in recent),
                   placement_checks=sum(r.get("placement_checks") or 0 for r in recent))
    latest = next((r for r in rows if r["engine"]), None)
    notes = ["Totals cover the last 24 hours. Pass history covers seven days in UTC.",
             "Source checks and invitation checks share one daily quota. Saved placement checks have their own quota.",
             "Attempts, leads and invitations earn no credit."]
    if any(r.get("placement_checks") is None for r in recent):
        notes.append("Older passes lack saved placement counts. The placement total covers recorded attempts only.")
    summary = (f'{metrics["searches"]} searches · {metrics["checked_sources"]} source checks · '
               f'{metrics["placement_checks"]} saved placement checks · {metrics["invitation_checks"]} invitation checks · '
               f'{metrics["new_publishers"]} new leads in 24 hours.')
    if latest:
        last = f'Last search · {latest["engine"]} {latest["country"]} · {latest["search_state"]}'
        summary += " " + last
    if not rows:
        summary = "Waiting for the first completed discovery pass."
    for row in rows:
        for key in ("started", "finished"):
            row[key] = datetime.fromtimestamp(row[key], UTC).isoformat()
    return dict(summary=summary, metrics=metrics, passes=rows, notes=notes, opportunities=[])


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
    batch, placements = set(), set()
    review, scans, extra, count, selected = None, {}, 0, 0, 0
    searched = False
    paused = claim["search_after"] > claim["started"]
    try:
        # A full CRM must not block research, drafts or the site audit.
        await link_watch.check(SITE, still_enabled=enabled, batch_size=3, batch=placements)
        if not enabled():
            return
        # A public editorial call can be checked even while search is on hold.
        try:
            scans = await publisher_research.scan(still_enabled=enabled)
        except Exception as exc:
            logger.warning("Invitation check unavailable (%s)", type(exc).__name__)
            scans = {"unavailable": 1}
        if not enabled():
            return
        # An approved reference uses a slot in the existing shared batch. It
        # never enters the earned-link graph or changes campaign credit.
        try:
            selected = await reference_watch.check(batch=batch, still_enabled=enabled)
        except Exception as exc:
            logger.warning("Reference check unavailable (%s)", type(exc).__name__)
        if not enabled():
            return
        first_limit = earned.BATCH_SIZE if paused else earned.BATCH_SIZE // 2
        stats = await earned.check(SITE, still_enabled=enabled, batch=batch,
                                   limit=max(0, first_limit - len(batch)))
        if not enabled():
            return
        new = 0
        for source, target in _WATCH:
            if enabled() and earned.register(source, target):
                new += 1
        try:
            for source, target in await asyncio.to_thread(source_index.candidates):
                if enabled() and earned.register(source, target):
                    extra += 1
            new += extra
        except Exception as exc:
            logger.warning("Local source matches unavailable (%s)", type(exc).__name__)
        if paused:
            if enabled() and new and len(batch) < earned.BATCH_SIZE:
                await earned.check(SITE, still_enabled=enabled, batch=batch)
            note = _cooldown_note(len(batch)) if enabled() else "Paused"
            return
        rotation = claim["rotation"] - 1
        resources = await asyncio.to_thread(resource_rotation.public_resources)
        pages = targets(stats, rotation, resources)
        excluded = await asyncio.to_thread(publisher_research.exclusions)
        if excluded is not None:
            excluded.update(referral_search.parent(urlsplit(link["source"]).hostname)
                            for link in stats["links"] + stats.get("blog_links", []))
            # These institutions already have a dedicated invitation check.
            excluded.update(publisher_research._source(url) for url in publisher_research._SEEDS)
            with database() as db:
                excluded.update(referral_search.parent(row["domain"]) for row in _leads(db, excluded))
        review = referral_search.Review(rotation, excluded, len(resources))
        known, crm = await asyncio.to_thread(earned._observations)
        review.known_pairs = set(known)
        review.placement_pages = set(crm)
        review.directories = earned._DIRECTORIES
        review.engine, review.country = _market(rotation, len(resources))
        results = await referral_search.discover(pages, still_enabled=enabled, review=review)
        searched = True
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
        finished = int(time.time())
        if placements:
            note += f" · {len(placements)} saved placement checks"
        if selected:
            note += " · 1 selected reference checked"
        if scans.get("checked"):
            matches = scans.get("invitations", 0)
            noun = "invitation" if matches == 1 else "invitations"
            note += f' · {matches} possible {noun} in {scans["checked"]} publisher check'
        if scans.get("unavailable"):
            note += " · Publisher check unavailable"
        if extra:
            note += f" · {extra} additional targets queued"
        if review and review.queries:
            note += f" · {review.engine} {review.country}"
        state = ("Cooldown" if paused else "Not run" if not review or not review.queries
                 else review.stopped or ("Complete" if searched else "Interrupted"))
        with database() as db:
            db.execute("UPDATE campaign_clock SET finished=?,note=? WHERE id=1 AND started=?",
                       (finished, note, claim["started"]))
            db.execute("""INSERT OR REPLACE INTO campaign_passes(
                       started,finished,engine,country,searches,empty,checked_sources,extra_targets,
                       new_publishers,invitation_checks,invitation_matches,search_state,note,placement_checks)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (claim["started"], finished, review.engine if review and review.queries else "",
                        review.country if review and review.queries else "", review.queries if review else 0,
                        review.empty if review else 0, len(batch), extra, count,
                        scans.get("checked", 0), scans.get("invitations", 0), state, note, len(placements)))
            db.execute("DELETE FROM campaign_passes WHERE started<=?", (finished-7*86400,))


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
