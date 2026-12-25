"""Link matching against the money site, shared by posters and verification."""
from __future__ import annotations

from urllib.parse import urljoin, urlsplit

SKIP_PREFIXES = ("mailto:", "javascript:", "#", "tel:", "data:")


def host_key(host: str | None) -> str:
    host = (host or "").lower().strip(".")
    return host[4:] if host.startswith("www.") else host


def link_matches(href: str, page_url: str, destination: str) -> bool:
    """Match a link to the money site across scheme, www, slash and wrappers."""
    href = (href or "").strip()
    if not href or href.startswith(SKIP_PREFIXES):
        return False
    try:
        wanted = urlsplit(destination)
    except ValueError:
        return False
    wanted_host = host_key(wanted.hostname)
    if not wanted_host:
        return False
    if wanted_host in href.lower():
        return True
    try:
        candidate = urlsplit(urljoin(page_url, href))
    except ValueError:
        return False
    if host_key(candidate.hostname) != wanted_host:
        return False
    wanted_path = wanted.path.rstrip("/") or "/"
    if wanted_path == "/":
        return True
    candidate_path = candidate.path.rstrip("/") or "/"
    return candidate_path == wanted_path or candidate_path.startswith(wanted_path + "/")


def any_link_matches(hrefs, page_url: str, destination: str) -> bool:
    return any(link_matches(href, page_url, destination) for href in hrefs)


def soup_has_link(soup, page_url: str, destination: str) -> bool:
    return any_link_matches(
        (anchor["href"] for anchor in soup.find_all("a", href=True)), page_url, destination)
