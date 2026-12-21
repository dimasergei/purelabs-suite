"""Find possible public citations. A search result is never proof of a link."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from seo_engine import domain_research
from seo_engine.api import queue
from site_auditor import crawler

from . import link_watch

_OWNED = {"getpurelabs.com", "purelabsresearch.wordpress.com"}
_SEARCH = {"duckduckgo.com", "bing.com", "google.com"}
_BINARY = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".csv", ".png", ".jpg", ".mp4")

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
)


@dataclass
class Review:
    """One pass. Proposed reading never enters the link or address databases."""

    rotation: int
    exclude: set[str]
    resources: int
    leads: dict[str, str] = field(default_factory=dict)
    queries: int = 0
    stopped: str = ""

    @property
    def topic(self):
        return TOPICS[self.rotation % len(TOPICS)]


def publisher(host: str) -> str:
    """Conservatively group sibling sites without an external suffix lookup."""
    labels = host.lower().removeprefix("www.").split(".")
    # Hosted institutional guides and independent publisher sites have their own tenants.
    multi = ".".join(labels[-2:]) in {"wordpress.com", "github.io", "libguides.com"} or (
        len(labels) > 2 and len(labels[-1]) == 2
        and labels[-2] in {"co", "com", "org", "net", "gov", "ac", "edu"}
    )
    return ".".join(labels[-3:] if multi else labels[-2:])


def _page(raw):
    if not isinstance(raw, str) or '"' in raw:
        return ""
    url = link_watch._public(raw)
    if not url or "%" in url or url.lower().endswith(_BINARY):
        return ""
    return url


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
    # Flip priority after each sweep so even-sized pools don't always put
    # the same half behind another query. Never retry a challenge.
    if review:
        sweep, offset = divmod(review.rotation // len(pages), review.resources)
        first = (sweep + offset) % 2 == 0
        pages.insert(0 if first else 1, None)
    async with domain_research.public_search_client("desktop") as session:
        for target in pages[:3]:
            if target is None:
                site, query = "", review.topic[0]
            else:
                site = publisher(urlsplit(target).hostname)
                query = f'"{target}" -site:{site}'
            try:
                async with asyncio.timeout(30), queue:
                    if not still_enabled():
                        if review:
                            review.leads.clear()
                        return []
                    if review:
                        review.queries += 1
                    rows = await domain_research.free_serp(session, query, "US", "duckduckgo")
            except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError) as exc:
                if review:
                    review.stopped = (f"Search HTTP {exc.response.status_code}"
                                      if isinstance(exc, httpx.HTTPStatusError)
                                      else "Search unavailable")
                break
            if not still_enabled():
                if review:
                    review.leads.clear()
                return []
            # The organic parser also returns [] for a challenge. Do not retry.
            if not rows:
                if review:
                    review.stopped = "Empty search or challenge"
                break
            seen = set()
            for row in rows:
                source = _page(row.get("url"))
                if not source:
                    continue
                domain = publisher(urlsplit(source).hostname)
                if domain == site or domain in _OWNED or domain in _SEARCH or domain in seen:
                    continue
                if target is None:
                    if (domain in review.exclude or crawler.SIGN_OUT.search(source)
                            or any(c in source for c in ("<", ">", "'"))):
                        continue
                    review.leads[domain] = source
                else:
                    pairs.append((source, target))
                seen.add(domain)
                if len(seen) == 3:
                    break
    return pairs
