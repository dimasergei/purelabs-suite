"""Read public editorial invitations as evidence for manual review only.

The opted-in campaign may visit a curated or independently discovered page.
Imports are local context only. No mail, link submission, recursive crawling,
address harvesting, generative provider, or update to the citation graph.
"""

import asyncio
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from outreach_crm import db
from seo_engine import store
from seo_engine.api import queue
from site_auditor import crawler

from . import earned, publisher_register, link_watch, referral_search, resource_rotation
from .referral_search import parent, suppressed

_TORONTO = ZoneInfo("America/Toronto")
_DAY = 86400
DAILY_LIMIT = 12
# Public editor pages only. Neither the URLs nor a positive language match
# establish eligibility, recipient, licensing or a verified Pure citation.
_CS_DCC = "https://climatesmartagrifood.ca/training-and-resources/cs-dcc-training-resources/"
_REAL_DATA = "https://thomas-pfaff.github.io/TeachingRealData.html"
_AUBURN = "https://research.auburn.edu/resource-hub.php"
_WATERLOO = "https://uwaterloo.ca/lib/news/new-research-data-management-guide-launched-support"
_EDINBURGH = "https://openresearch.ed.ac.uk/open-research-resources/"
_FORRT = "https://forrt.org/"
_CAUSE = "https://www.causeweb.org/cause/resources"
_SEEDS = (_CS_DCC, _REAL_DATA, _AUBURN, _WATERLOO, _EDINBURGH, _FORRT, _CAUSE)
_ACTIVITIES = {
    _WATERLOO: "Ask two readers to trace a single table row to the report version it came from. "
                "Record which missing metadata prevented a match.",
    _EDINBURGH: "Rebuild a count from a shared record log using a colleague's written inclusion rules. "
                 "Compare excluded rows before comparing the totals.",
    _FORRT: "Give two teams the same record set. Have each independently reproduce the denominator "
            "and document the first step where their methods differ.",
    _CAUSE: "Contrast reports and unique identifiers as units of analysis. Explain how duplicate "
            "identifiers change the apparent sample size.",
    _AUBURN: "Give two teams the same report table. Compare a caption counting reports with one "
             "counting distinct identifiers. Record the grouping rule and which rows could not be grouped.",
    _CS_DCC: "Two farms both use plot 17. Ask which fields a shared catalogue needs to distinguish "
             "two rows with the same plot number and yield.",
    _REAL_DATA: "Compare report counts before and after grouping by identifier. Ask students what to do "
                "with missing identifiers. Check reuse rights before suggesting a dataset.",
}
_IGNORE = {
    "umich.edu", "rsc.org", "reddit.com", "researchgate.net", "academia.edu", "facebook.com",
    "linkedin.com", "github.com", "youtube.com", "x.com", "medium.com", "quora.com",
    "pinterest.com", "instagram.com", "tiktok.com", "scribd.com", "slideshare.net",
}
_INVITE = re.compile(
    r"\b(?:(?:suggest|recommend|submit|send us|share) (?:an? |your |other |new |additional )?"
    r"(?:(?:open|teaching|classroom|educational|training|research) )?"
    r"(?:resources?|data ?sets?|data sources?|tools?|worksheets?|worked examples?|"
    r"lesson plans?|teaching activit(?:y|ies)|exercises?|case stud(?:y|ies))|"
    r"if you have a (?:resource|dataset|worksheet) you(?:'|’)d like us to add to this "
    r"(?:section|list|collection),? email us|"
    r"(?:data|dataset|resource|teaching resource) suggestions (?:are )?welcome[d]?|"
    r"welcome suggestions from the community for (?:information and )?resources|"
    r"(?:welcome|send us|email us|have|have feedback or) (?:your |any )?suggestions (?:for|on) "
    r"(?:additional |other )?"
    r"(?:teaching |educational )?(?:resources?|data ?sets?|data sources?|tools?))\b", re.I)
_REJECT = re.compile(
    r"\b(?:sponsor(?:ed|ship)?|paid (?:post|link|placement|submission)|advertise with us|"
    r"buy (?:back)?links?|link exchange|do[- ]?follow|guest posts?|(?:submission|listing|publication) fees?|"
    r"registration required|must (?:register|sign in|log in|be (?:a |an )?(?:member|student|faculty))|"
    r"(?:members?|students?|staff|faculty|affiliates?|employees?) only|"
    r"only (?:for |from )?(?:members?|students?|staff|faculty|affiliates?|employees?)|"
    r"(?:only|no longer) (?:accept\w*|open to|welcom\w*)|submissions? (?:are )?closed|"
    r"(?:no|outside|external|commercial) (?:vendors?|suppliers?|submissions?|suggestions?|"
    r"companies|organizations?)|(?:vendors?|suppliers?|businesses|companies) (?:are )?(?:not|ineligible)|"
    r"ai[- ](?:assisted|generated|policy)|generative ai|no (?:use of )?ai|"
    r"deadline|exclusive rights|(?:sign up|register|log in) to (?:suggest|submit)|"
    r"we (?:do not|don't) accept|please (?:do not|don't)|do not (?:send|suggest|submit)|"
    r"elementary school|k[-– ]12|high school|primary school|secondary school)\b", re.I)
# Resolve topic and activity locally. Avoid echoing page prose or any contacts.
_LESSONS = (
    ("Measurement", r"measurement uncertainty|detection limits?|limits? of detection|censored data", 5,
     "Have students compare a below-limit observation with zero and identify which inference fails."),
    ("Units", r"unit conversions?|converting units|dimensional analysis", 7,
     "Convert <0.02 mg/L to µg/L. Ask a partner which symbol must survive the conversion."),
    ("Record handoff", r"(?:sample|batch|lot) (?:identifiers?|numbers?|labels?)|sample tracking", 9,
     "Swap two similar lot labels and ask a second team to catch the mismatch using only the log."),
    ("Source tracing", r"open (?:research|science|scholarship)|data (?:provenance|management|documentation|curation)|research (?:records?|"
     r"documentation|data)|traceability|reproducib\w*|transparent reporting", 0,
     "Give a partner one table caption. Have them trace it to the original report and log any missing step."),
    ("Data quality", r"data (?:quality|literacy|cleaning|science|integrity)|statistic(?:s|al literacy)|"
     r"missing data|duplicate records?", 0,
     "Count reports and unique identifiers separately in the 87-report example. Explain which denominator a caption needs."),
)
_LESSONS = {topic: (re.compile(r"\b(?:" + pattern + r")\b", re.I),
                    resource_rotation.BASE_RESOURCES[index], idea)
            for topic, pattern, index, idea in _LESSONS}


def _source(url):
    from seo_engine import link_intersect
    if (not isinstance(url, str) or len(url) > 512 or link_intersect._url(url) != url
            or referral_search._page(url) != url or not url):
        return ""
    return parent(urlsplit(url).hostname)


@contextmanager
def _reader(name):
    path = store.ROOT / name
    if path.is_symlink():
        raise ValueError("Unsafe database location")
    if not path.is_file():
        yield None
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        yield conn


def _local(*, include_history=True):
    from . import campaigns
    excluded = {parent(host) for host in campaigns._APPROACHED | earned._DIRECTORIES |
                referral_search._OWNED | referral_search._SEARCH | _IGNORE}
    excluded.update(publisher_register.excluded())
    blog = urlsplit(store.setting("WP_URL") or "").hostname
    if blog:
        excluded.add(parent(blog))
    history = []
    with _reader("outreach.sqlite") as conn:
        if conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            # Keep contact data out of the review store and API. An existing
            # prospect is suppressed regardless of stage or delivery.
            for name in ("prospects", "sequences", "suppressed"):
                if name in tables:
                    for host, in conn.execute(f"SELECT DISTINCT substr(email,instr(email,'@')+1) "
                                              f"FROM {name} WHERE instr(email,'@')>0"):
                        excluded.add(parent(host.strip()))
            if "prospects" in tables:
                for row in conn.execute("SELECT url,placement FROM prospects"):
                    for url in row:
                        host = urlsplit(url or "").hostname
                        if host and not earned.owned_dataset(url):
                            excluded.add(parent(host))
            if "earned_edges" in tables:
                for source, target in conn.execute(
                        "SELECT source,target FROM earned_edges WHERE result IN ('regular','restricted')"):
                    if _source(target) in referral_search._OWNED and not earned.owned_dataset(source):
                        excluded.add(_source(source))
            if include_history and "publisher_checks" in tables:
                history = [dict(r) for r in conn.execute("SELECT * FROM publisher_checks ORDER BY checked DESC")]
    # Withhold this joint collection if any of the lead institutions
    # has already been approached. Apply across all lead surfaces.
    if excluded.intersection({"uoguelph.ca", "sfu.ca", "ulaval.ca"}):
        excluded.add("climatesmartagrifood.ca")
    return excluded, history


def exclusions():
    """Read the same local exclusions for every lead surface. None means unavailable."""
    try:
        return _local(include_history=False)[0]
    except (sqlite3.Error, OSError, ValueError):
        return None


def _inputs(*, comparisons=True):
    from seo_engine import link_intersect
    from . import campaigns
    excluded, history = _local()
    with _reader("autopilot.sqlite") as conn:
        leads = campaigns._leads(conn, excluded) if conn else []
    # Reuse Link Intersect's own ownership, lost-link and relationship filters.
    # Never enqueue a URL from an uploaded file.
    imported = {}
    if comparisons and (store.ROOT / link_intersect._FILE).is_file():
        for gap in link_intersect.snapshot()["gaps"]:
            key = _source(gap["source"])
            if key and not suppressed(key, excluded) and gap["review"] and gap["unflagged"]:
                imported.setdefault(key, dict(publisher=key, url=gap["source"], competitors=gap["unflagged"]))
    candidates = {}
    sources = [(url, "Teaching collection") for url in _SEEDS]
    sources.extend((row["url"], "Publisher review") for row in leads)
    for url, origin in sources:
        key = _source(url)
        if key and not suppressed(key, excluded):
            candidates.setdefault(key, dict(publisher=key, url=url, origin=origin,
                                             competitors=imported.get(key, {}).get("competitors", 0)))
    return candidates, history, imported


def _inspect(headers, body):
    """Require visible invitation language and a nearby educational topic."""
    if ("html" not in headers.get("content-type", "").lower()
            or crawler.PRIVATE_CACHE.search(headers.get("cache-control", ""))
            or link_watch._ROBOTS.search(headers.get("x-robots-tag", "")) or not body):
        return "unavailable", "", ""
    soup = BeautifulSoup(body, "html.parser")
    page = SimpleNamespace(issues=[])
    crawler._check_html_privacy(page, soup)
    if (page.issues or any(link_watch._ROBOTS.search(tag["content"])
                           for tag in soup.select("meta[name][content]")
                           if crawler.ROBOTS_META.fullmatch(tag["name"].strip()))):
        return "unavailable", "", ""
    for node in soup.find_all(True):
        if node.parent and (node.name in {"script", "style", "noscript", "template", "head", "form",
                                        "svg", "nav", "footer", "aside", "iframe"} or link_watch._hidden(node)
                            or link_watch._NON_EDITORIAL.search(" ".join(node.get("class", [])))
                            or link_watch._NON_EDITORIAL.search(node.get("id", ""))):
            node.decompose()
    region = soup.select_one("main") or soup.body or soup
    text = " ".join(region.get_text(" ", strip=True).split())
    # A named research administration office can appear in a guide's
    # navigation. Keep checking every other word for paid placements.
    policy_text = re.sub(r"\b(?:Office of Sponsored Programs|Find Your Sponsored Programs Team)\b", " ", text)
    if not text or _REJECT.search(policy_text):
        return "skipped", "", ""
    for match in _INVITE.finditer(text):
        before = text[max(0, match.start() - 60):match.start()]
        # A preceding sentence may explain what the collection does not host.
        # Keep negation checks within the current request, after policy screening.
        before = re.split(r"[.!?]\s+", before)[-1]
        if re.search(r"\b(?:not|never|cannot|no|don't|can't|unable to|how to|should students)\b", before, re.I):
            continue
        context = text[max(0, match.start() - 600):match.end() + 600]
        for topic, (pattern, _, _) in _LESSONS.items():
            if pattern.search(context):
                return "review", topic, match.group()
    return "no match", "", ""


def _capture(url, headers, body):
    links = link_watch._inspect(url, headers, body)
    link_watch._capture(url, links, datetime.now(UTC).isoformat(timespec="microseconds"))


def _day(now):
    return datetime.fromtimestamp(now, _TORONTO).date().isoformat()


def _claim(items, now):
    """Reserve publisher before I/O. Concurrent workers and restarts share both caps."""
    day = _day(now)
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""CREATE TABLE IF NOT EXISTS publisher_checks(
            publisher TEXT PRIMARY KEY, url TEXT, origin TEXT, checked INTEGER, day TEXT,
            due INTEGER, state TEXT, topic TEXT, invitation TEXT)""")
        conn.execute("DELETE FROM publisher_checks WHERE checked<? AND due<=?", (now - 30 * _DAY, now))
        if conn.execute("SELECT count(*) FROM publisher_checks WHERE day=?", (day,)).fetchone()[0] >= DAILY_LIMIT:
            return None
        visits = conn.execute("SELECT site,url FROM link_visits WHERE day=date('now') "
                              "AND site IN ('earned','getpurelabs.com')").fetchall()
        if sum(row["site"] == "earned" for row in visits) >= earned.DAILY_LIMIT:
            return None
        seen = {row["url"] for row in visits}
        due = {r[0]: r[1] for r in conn.execute("SELECT publisher,due FROM publisher_checks")}
        for item in sorted(items.values(), key=lambda r: (due.get(r["publisher"], 0), -r["competitors"])):
            if item["url"] in seen or due.get(item["publisher"], 0) > now:
                continue
            conn.execute("INSERT OR REPLACE INTO publisher_checks VALUES(?,?,?,?,?,?,'unavailable','','')",
                         (item["publisher"], item["url"], item["origin"], now, day, now + _DAY))
            return item


async def scan(*, still_enabled: Callable[[], bool] = lambda: True):
    """Called once per opted-in campaign pass, even while public search is cooling."""
    from . import campaigns
    attempted = 0
    try:
        if not still_enabled() or not campaigns._enabled():
            return {"checked": 0}
        async with asyncio.timeout(35), queue:
            candidates, _, _ = await asyncio.to_thread(_inputs)
            if not candidates:
                return {"checked": 0}
            if not still_enabled() or not campaigns._enabled():
                return {"checked": 0}
            link_watch._init()
            now = int(time.time())
            item = _claim(candidates, now)
            if not item:
                return {"checked": 0}
            url = item["url"]
            if not earned._claim(url, datetime.now(UTC).date().isoformat()):
                with db.connection() as conn:
                    conn.execute("DELETE FROM publisher_checks WHERE publisher=? AND checked=?",
                                 (item["publisher"], now))
                return {"checked": 0}
            attempted = 1
            status, headers, body = await link_watch._fetch(url)
            if not still_enabled() or not campaigns._enabled():
                return {"checked": 1}
            state, topic, invitation = ("unavailable", "", "")
            if status == 200:
                state, topic, invitation = await asyncio.to_thread(_inspect, headers, body)
            delay = max((_DAY if state == "unavailable" else 7 * _DAY),
                        referral_search._retry_seconds(headers.get("retry-after", "")))
            with db.connection() as conn:
                conn.execute("""UPDATE publisher_checks SET state=?,topic=?,invitation=?,due=?
                    WHERE publisher=? AND checked=?""",
                    (state, topic, invitation, now + delay, item["publisher"], now))
            if state in {"review", "no match"} and still_enabled():
                await asyncio.to_thread(_capture, url, headers, body)
            return {"checked": 1, "invitations": int(state == "review"), "unavailable": int(state == "unavailable")}
    except (OSError, ValueError, sqlite3.Error, httpx.HTTPError, httpx.InvalidURL):
        return {"checked": attempted, "unavailable": 1}


def snapshot(domain="getpurelabs.com", *, comparisons=True):
    """Local records only. No requests, contacts, scheduling or migrations on dashboard load."""
    notes = ["A matching phrase needs human review. No email sent or backlink earned.",
             "Before any proposal verify eligibility, licensing, destination and files, AI policy, recipient, "
             "Gmail history and opt-outs across the parent institution.",
             "Imported pages are local comparisons only. The scheduler never visits them on the basis of an import."]
    items, history, imported = {}, [], {}
    available = False
    try:
        if earned._matches(domain):
            items, history, imported = _inputs(comparisons=comparisons)
            required = {"day", "publisher", "url", "checked", "state", "topic", "invitation"}
            if any(not required.issubset(row) or type(row["checked"]) is not int
                   or not 0 <= row["checked"] < 253402300799 for row in history):
                history, items, imported = [], {}, {}
                raise ValueError("Incomplete publisher receipt")
            available = True
        else:
            notes.insert(0, "This review is scoped to the active Pure project.")
    except (sqlite3.Error, OSError, ValueError):
        notes.insert(0, "Local evidence or suppression data unavailable. Review paused.")
    now = int(time.time())
    checked = sum(row["day"] == _day(now) for row in history)
    checks, review, opportunities = [], [], []
    for row in history:
        key = row["publisher"]
        item = items.get(key)
        if not item or item["url"] != row["url"]:
            continue
        # Report the actual host independently of the suppression group.
        site = referral_search.publisher(urlsplit(item["url"]).hostname)
        item = {**item, "publisher": site, "group": key}
        fresh = 0 <= now - row["checked"] < 7 * _DAY
        stamp = datetime.fromtimestamp(row["checked"], _TORONTO).isoformat()
        state = row["state"] if fresh else "expired"
        checks.append(dict(**item, checked=stamp, state=state))
        if state != "review" or not _INVITE.fullmatch(row["invitation"]) or row["topic"] not in _LESSONS:
            continue
        topic = row["topic"]
        _, destination, idea = _LESSONS[topic]
        if item["url"] == _CS_DCC:
            from .campaigns import _HANDOFF
            destination = _HANDOFF
        idea = _ACTIVITIES.get(item["url"], idea)
        review.append(dict(**item, checked=stamp, topic=topic, invitation=row["invitation"],
                           resource=destination, idea=idea))
        opportunities.append(dict(title=f"{site} · {topic}", url=item["url"],
                                  detail=f'“{row["invitation"]}” · {idea} Review {destination}',
                                  priority="high" if item["competitors"] else "medium"))
    metrics = dict(invitations=len(review), checked_today=checked, candidates=len(items),
                   unavailable=sum(r["state"] == "unavailable" for r in checks), import_matches=len(imported))
    noun = "invitation" if len(review) == 1 else "invitations"
    summary = (f"{len(review)} {noun} for human review · {checked}/{DAILY_LIMIT} "
               "publisher checks today in Toronto.") if available else notes[0]
    return dict(summary=summary, metrics=metrics, notes=notes,
                opportunities=opportunities, review=review, checks=checks, comparisons=list(imported.values()))


def overview():
    """Autopilot has a frequent refresh. Never scan imported competitor files here."""
    report = snapshot(comparisons=False)
    return dict(summary=report["summary"], matches=[
        {k: item[k] for k in ("url", "topic", "checked", "invitation")} for item in report["review"]
    ])
