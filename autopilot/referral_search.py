"""Find possible public citations. A search result is never proof of a link."""

import asyncio
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from seo_engine import domain_research
from seo_engine.api import queue

from . import link_watch

_OWNED = {"getpurelabs.com", "purelabsresearch.wordpress.com"}
_SEARCH = {"duckduckgo.com", "bing.com", "google.com"}
_BINARY = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".csv", ".png", ".jpg", ".mp4")


def publisher(host: str) -> str:
    """Conservatively group sibling sites without an external suffix lookup."""
    labels = host.lower().removeprefix("www.").split(".")
    # Keep separate WordPress blogs and common country-code registrants distinct.
    multi = ".".join(labels[-2:]) == "wordpress.com" or (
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
    targets: list[str], *, still_enabled: Callable[[], bool] = lambda: True
) -> list[tuple[str, str]]:
    """For an opted-in VPN plan, search up to three already-public HTML URLs.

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
    async with domain_research.public_search_client("desktop") as session:
        for target in pages:
            site = publisher(urlsplit(target).hostname)
            try:
                async with asyncio.timeout(30), queue:
                    if not still_enabled():
                        return []
                    rows = await domain_research.free_serp(
                        session, f'"{target}" -site:{site}', "US", "duckduckgo"
                    )
            except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
                break
            if not still_enabled():
                return []
            # The organic parser also returns [] for a challenge. Do not retry.
            if not rows:
                break
            seen = set()
            for row in rows:
                source = _page(row.get("url"))
                if not source:
                    continue
                domain = publisher(urlsplit(source).hostname)
                if domain == site or domain in _OWNED or domain in _SEARCH or domain in seen:
                    continue
                pairs.append((source, target))
                seen.add(domain)
                if len(seen) == 3:
                    break
    return pairs
