"""Public prospect pages and on-demand placement checks over the SEO request queue."""

import re
from urllib.parse import unquote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl

from seo_engine import keyword_research
from seo_engine.domain_research import links

from .mailer import EMAIL

NETWORK_ERRORS = (ValueError, OSError, httpx.HTTPError, httpx.InvalidURL)


async def discover(client, niche, limit):
    search = "https://www.google.com/search"
    query = niche + ' (inurl:blog OR intitle:best OR "write for us")'
    results = await keyword_research.fetch(client, search, (3, 7), q=query, hl="en")
    return list(dict.fromkeys(links(results, search)))[:limit]


async def page(client, url):
    parsed = httpx.URL(url)
    await keyword_research.public_host(str(parsed))
    if parsed.host != urlsplit(url).hostname or parsed.userinfo:
        raise ValueError("Invalid host")
    raw = await keyword_research.fetch(client, url, (3, 7))
    return BeautifulSoup(raw, "html.parser")


def emails(soup):
    found = [
        unquote(a["href"][7:].split("?")[0])
        for a in soup.select('a[href^="mailto:" i]')
    ]
    found.extend(EMAIL.findall(soup.get_text(" ", strip=True)))
    return list(
        dict.fromkeys(e.lower() for e in found if EMAIL.fullmatch(e) and len(e) <= 254)
    )


async def contacts(client, url):
    soup = await page(client, url)
    found = emails(soup)
    if not found:
        for a in soup.select("a[href]"):
            if not re.search(
                "contact|write.for.us", a.get_text() + a["href"], re.IGNORECASE
            ):
                continue
            contact = urljoin(url, a["href"]).split("#")[0]
            if contact != url and urlsplit(contact).netloc == urlsplit(url).netloc:
                try:
                    found = emails(await page(client, contact))
                except NETWORK_ERRORS:
                    # Preserve a valid prospect when the optional contact page fails.
                    return []
                break
    return found[:10]


def placement(soup, url, target, anchor):
    matches = []
    for a in soup.select("a[href]"):
        try:
            if str(HttpUrl(urljoin(url, a["href"]))) != target:
                continue
        except ValueError:
            continue
        exact = " ".join(a.get_text().split()) == anchor
        rel = {value.lower() for value in a.get("rel", [])}
        follow = not bool(rel & {"nofollow", "sponsored", "ugc"})
        matches.append((exact, follow, "dofollow" in rel))
    if not matches:
        return "Target missing"
    exact, follow, explicit = max(matches)
    return " · ".join(
        [
            "Exact anchor" if exact else "Anchor mismatch",
            "Restricted"
            if not follow
            else ("rel=dofollow" if explicit else "Follow by default"),
        ]
    )


def citation(soup, name, address, phone):
    text = " ".join(soup.stripped_strings).casefold()
    missing = [
        k
        for k, value in [("name", name), ("address", address)]
        if value.casefold() not in text
    ]
    if re.sub(r"\D", "", phone) not in re.sub(r"\D", "", text):
        missing.append("phone")
    return (
        "Missing " + ", ".join(missing) if missing else "Name, address and phone found"
    )
