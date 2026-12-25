"""Score a candidate target page before wasting a placement on it."""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

NOFOLLOW_RE = re.compile(r"\bnofollow\b", re.I)
NOINDEX_RE = re.compile(r'<meta[^>]+name=["\']robots["\'][^>]+content=["\'][^"\']*noindex', re.I)
WEAK_HOSTS = ("blogspot.", "wordpress.com", "weebly.", "wixsite.", "jimdofree.", "business.site")
STRONG_HOSTS = ("edu", "ac.", "gov", "org")


def outbound_links(soup: BeautifulSoup) -> int:
    return len(soup.find_all("a", href=True))


def dofollow_share(soup: BeautifulSoup) -> float:
    anchors = soup.find_all("a", href=True)
    if not anchors:
        return 0.0
    follow = sum(1 for a in anchors if not NOFOLLOW_RE.search(" ".join(a.get("rel") or [])))
    return follow / len(anchors)


def score(url: str, soup: BeautifulSoup, html: str, captcha: bool = False, auth: bool = False) -> tuple[int, str]:
    """Return (0-100, reason). Below QUALITY_MIN_SCORE the target is skipped."""
    reasons = []
    value = 100

    if NOINDEX_RE.search(html[:200000]):
        return 0, "noindex"
    if urlsplit(url).path.lower().endswith((".pdf", ".doc", ".docx")):
        value -= 35
        reasons.append("document")

    links = outbound_links(soup)
    if links > int(os.getenv("QUALITY_MAX_OUTBOUND", "120")):
        value -= 25
        reasons.append(f"obl={links}")
    if links == 0:
        value -= 10
        reasons.append("no_outbound")

    share = dofollow_share(soup)
    if share < 0.5:
        value -= 25
        reasons.append(f"dofollow={share:.2f}")

    host = (urlsplit(url).hostname or "").lower()
    if any(host.endswith(weak) or f".{weak}" in host for weak in WEAK_HOSTS):
        value -= 15
        reasons.append("weak_host")
    if any(marker in host for marker in STRONG_HOSTS):
        value += 10
        reasons.append("strong_host")

    if captcha:
        value -= 20
        reasons.append("captcha")
    if auth:
        value -= 10
        reasons.append("auth")

    return max(0, min(100, value)), ",".join(reasons) or "ok"
