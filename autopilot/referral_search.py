"""Find possible public citations. A search result is never proof of a link."""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import ceil
from urllib.parse import urlsplit

import httpx

from seo_engine import domain_research
from seo_engine.api import queue
from site_auditor import crawler

from . import link_watch

_OWNED = {"getpurelabs.com", "purelabsresearch.wordpress.com"}
_DATASET = re.compile(r"(?i:https?://(?:www\.)?huggingface\.co)"
                      r"/datasets/dimasrgh/supplier-coa-lot-code-audit(?:[/?#]|\Z)")
_SEARCH = {"duckduckgo.com", "bing.com", "google.com"}
_BINARY = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".csv", ".png", ".jpg", ".mp4")
MIN_LEAD_PRIORITY = 2  # Distinct invitation, teaching material and subject signals.

# Deliberately separate resource calls from citation evidence. These queries
# contain neither seller names nor contact details.
TOPICS = (
    ('"suggest a dataset" statistics teaching', 'Statistics datasets'),
    ('"suggest a resource" "research data management"', 'Research data management'),
    ('"suggest a dataset" data cleaning students', 'Spreadsheet checks'),
    ('"suggest a resource" "data literacy" teaching', 'Data literacy'),
    ('"submit a resource" "research integrity" teaching', 'Research integrity'),
    ('"suggest a link" measurement uncertainty education', 'Measurement uncertainty'),
    ('"suggest resources" "data provenance" teaching', 'Data provenance'),
    ('"suggest a resource" "reproducible research"', 'Reproducibility'),
    ('"submit teaching resources" statistics classroom', 'Statistics activities'),
    ('"suggest a resource" "laboratory quality" education', 'Laboratory documentation'),
    ('"suggest a data source" statistics students', 'Data sources'),
    ('"submit a resource" "research methods" teaching', 'Research methods'),
    ('"suggest a resource" information literacy sources', 'Source evaluation'),
    ('"other data sources" "please email" teaching statistics', 'Sampling exercises'),
    ('"email" "suggestions for further resources" open research', 'Open research'),
    ('"submit a teaching activity" data quality records', 'Classroom activities'),
    ('"suggest additions" research guides documentation', 'Research guides'),
    ('"submit a resource" "open research" teaching', 'Open research training'),
    ('"suggest a resource" "research data" stewardship', 'Data stewardship'),
    ('"submit a resource" "open science" reproducibility', 'Reproducible materials'),
    ('"suggest a resource" "statistics" data sources', 'Statistics resources'),
    ('"suggestions for additional resources" "data management"', 'Data management guides'),
    ('"recommend a resource" "data literacy" statistics', 'Data literacy exercises'),
)


@dataclass
class Review:
    """One pass. Proposed reading never enters the link or address databases."""

    rotation: int
    exclude: set[str] | None
    resources: int
    leads: dict[str, str] = field(default_factory=dict)
    queries: int = 0
    stopped: str = ""
    empty: int = 0
    topics: dict[str, str] = field(default_factory=dict)
    priority: dict[str, int] = field(default_factory=dict)
    retry_after: int = 0
    engine: str = "duckduckgo"
    country: str = "US"
    # Local duplicates must not consume the three slots for new source pages.
    # Exact target pairs only: a different citation on the same page still matters.
    known_pairs: set[tuple[str, str]] = field(default_factory=set, repr=False)
    placement_pages: set[str] = field(default_factory=set, repr=False)
    directories: frozenset[str] = frozenset()

    def discard_leads(self):
        self.leads.clear()
        self.topics.clear()
        self.priority.clear()

    @property
    def topic(self):
        return TOPICS[self.rotation % len(TOPICS)]


def _retry_seconds(value):
    """Respect both forms of Retry-After without retaining response content."""
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return min(int(value[:12]), 253402300799)
    try:
        return max(0, ceil((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return 0


def owned_dataset(url: str) -> bool:
    """Match only our dataset and its descendants on the shared host."""
    return isinstance(url, str) and _DATASET.match(url) is not None


def publisher(host: str) -> str:
    """Conservatively group sibling sites without an external suffix lookup."""
    labels = host.lower().removeprefix("www.").split(".")
    # Hosted institutional guides and independent publisher sites have their own tenants.
    multi = ".".join(labels[-2:]) in {"wordpress.com", "github.io", "libguides.com"} or (
        len(labels) > 2 and len(labels[-1]) == 2
        and labels[-2] in {"co", "com", "org", "net", "gov", "ac", "edu"}
    )
    return ".".join(labels[-3:] if multi else labels[-2:])


# Only for screening outreach. Evidence and metrics retain the actual referring site.
_PARENTS = {
    "thomas-pfaff.github.io": "ithaca.edu",
    "ssreplicationcentre.com": "tudublin.ie",
    "chemistryworld.com": "rsc.org",
    "1105media.com": "tdwi.org",
    "1105publicsectormedia.com": "tdwi.org",
    "britishlibrary.uk": "bl.uk",
    "eifl.org": "eifl.net",
    "baruch.edu": "cuny.edu",
    "ubc.edu": "ubc.ca",
    "pharmacologyeducation.org": "iuphar.org",
    "montana.tech": "mtech.edu",
    "dfe-analytical-services.github.io": "education.gov.uk",
}


def parent(host: str) -> str:
    domain = publisher(host.strip().lower().rstrip("."))
    return _PARENTS.get(domain, domain)


def suppressed(host: str, excluded: set[str] | None) -> bool:
    """Fail closed on missing local history, never on the citation lookup path."""
    if excluded is None:
        return True
    key = parent(host)
    if key in excluded or host in excluded:
        return True
    # Be conservative with institutional guide tenants without guessing their actual domains.
    if key.endswith(".libguides.com"):
        tenant = key.partition(".")[0]
        return any(tenant == item.partition(".")[0] for item in excluded)
    return False


def _page(raw):
    if not isinstance(raw, str) or '"' in raw:
        return ""
    url = link_watch._public(raw)
    if not url or "%" in url or url.lower().endswith(_BINARY):
        return ""
    return url


def _priority(title: str, source: str) -> int:
    """Order unverified reading only. No score establishes permission or a link."""
    text = re.sub(r"[-_\s/]+", " ", f"{title} | {urlsplit(source).path}".lower())
    materials = (r"data ?sets?|data sources?|worksheets?|worked examples?|"
                 r"(?:teaching|classroom|educational) (?:resources?|materials?|activit(?:y|ies))|"
                 r"lesson plans?|case stud(?:y|ies)|templates?|exercises?")
    invitation = re.search(
        r"\b(?:(?<!not )(?:suggest|submit|recommend) (?:an? |your |new |other )?"
        rf"(?:teaching |educational |classroom )?(?:{materials}|resources?|links?|"
        r"activit(?:y|ies)|additions?|guides?|tools?|lessons?|examples?)|"
        r"call for (?:submissions|proposals)|suggestions for (?:further )?resources)\b", text)
    material = re.search(rf"\b(?:{materials})\b", text)
    topic = re.search(
        r"\b(?:data (?:quality|literacy|provenance|cleaning|management|integrity|documentation|"
        r"curation|stewardship|lineage)|research (?:records?|methods|integrity|documentation|handoffs?|data)|"
        r"open (?:research|scholarship|science)|"
        r"record ?keeping|record handoffs?|sample (?:identifiers?|ids?)|limits? of detection|"
        r"detection limits?|measurements?|information literacy|laboratory quality|statistics|"
        r"statistical|sampling|reproducib\w*|traceability|transparent reporting)\b", text)
    return sum(bool(match) for match in (invitation, material, topic))


async def discover(
    targets: list[str], *, still_enabled: Callable[[], bool] = lambda: True,
    review: Review | None = None,
) -> list[tuple[str, str]]:
    """For an opted-in VPN plan, run up to three paced public searches.

    Only the search service is contacted. The caller gates daily capacity and
    independently verifies each candidate before treating it as a citation.
    """
    pages = []
    for raw in targets:
        url = _page(raw)
        if url and url not in pages:
            pages.append(url)
            if len(pages) == 3:
                break
    pairs = []
    if not pages or not still_enabled():
        return pairs
    # Reserve a slot for a resource invitation. With no independent parent
    # pages yet, use the spare slot for a second, different teaching need.
    topics = []
    if review:
        sweep, offset = divmod(review.rotation // len(pages), review.resources)
        first = (sweep + offset) % 2 == 0
        slot = 0 if first else 1
        # Alternate the extra invitation with the WordPress check when the
        # only two targets are our own sites. Keep every independent parent.
        if (len(pages) == 2 and review.rotation % 2 == 0
                and {publisher(urlsplit(p).hostname) for p in pages} == _OWNED):
            pages = [p for p in pages if publisher(urlsplit(p).hostname) == "getpurelabs.com"]
        if len(pages) == 3:
            # Never drop the primary destination when two other levels exist.
            if publisher(urlsplit(pages[2]).hostname) == "getpurelabs.com":
                del pages[1]
            else:
                pages.pop()
        pages.insert(slot, None)
        topics.append(review.topic)
        if len(pages) < 3:
            pages.append(None)
            topics.append(TOPICS[(review.rotation + 7) % len(TOPICS)])
    lead_parents = {parent(host) for host in review.leads} if review else set()
    async with domain_research.public_search_client("desktop") as session:
        for target in pages[:3]:
            if target is None:
                query, topic = topics.pop(0)
                site = ""
            else:
                site = publisher(urlsplit(target).hostname)
                query = f'"{target}" -site:{site}'
            try:
                async with asyncio.timeout(30), queue:
                    if not still_enabled():
                        if review:
                            review.discard_leads()
                        return []
                    if review:
                        review.queries += 1
                    rows, status = await domain_research.free_serp(
                        session, query, review.country if review else "US",
                        review.engine if review else "duckduckgo", with_status=True)
            except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError) as exc:
                if review:
                    if isinstance(exc, httpx.HTTPStatusError):
                        review.retry_after = _retry_seconds(exc.response.headers.get("Retry-After", ""))
                    review.stopped = (f"Search HTTP {exc.response.status_code}"
                                      if isinstance(exc, httpx.HTTPStatusError)
                                      else "Search unavailable")
                break
            if not still_enabled():
                if review:
                    review.discard_leads()
                return []
            # Continue independent work only on an explicit zero-result page.
            if status == "empty":
                if review:
                    review.empty += 1
                continue
            if status != "results" or not rows:
                if review:
                    review.stopped = ("Search challenge · stopped" if status == "challenge"
                                      else "Unknown search response · stopped")
                break
            seen = set()
            candidates = []
            for row in rows:
                source = _page(row.get("url"))
                if source and not owned_dataset(source):
                    score = _priority(row.get("title", ""), source) if target is None else 0
                    # An off-topic result can still contain a real referral.
                    # Only apply this screen to the separate review queue.
                    if target is None and score < MIN_LEAD_PRIORITY:
                        continue
                    candidates.append((score, source))
            if target is None:
                # Stable sorting keeps the provider's order on ties. Deduplicate
                # after sorting so a more specific page on the same site wins.
                candidates.sort(key=lambda item: -item[0])
            elif review and review.directories:
                # Directory observations remain useful, behind potential editorial sources.
                candidates.sort(key=lambda item: publisher(urlsplit(item[1]).hostname) in review.directories)
            for score, source in candidates:
                domain = publisher(urlsplit(source).hostname)
                if domain == site or domain in _OWNED or domain in _SEARCH or domain in seen:
                    continue
                if target is None:
                    if (suppressed(domain, review.exclude) or parent(domain) in lead_parents or crawler.SIGN_OUT.search(source)
                            or any(c in source for c in ("<", ">", "'"))):
                        continue
                    lead_parents.add(parent(domain))
                    review.leads[domain] = source
                    review.topics[domain] = topic
                    review.priority[domain] = score
                else:
                    if (crawler.SIGN_OUT.search(source) or (review and (
                            (source, target) in review.known_pairs or source in review.placement_pages))):
                        continue
                    pairs.append((source, target))
                seen.add(domain)
                if len(seen) == 3:
                    break
    return pairs
