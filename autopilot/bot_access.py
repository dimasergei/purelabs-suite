"""Local estimates of robots.txt permission. No bot impersonation or page visits."""

import asyncio
import re
import sqlite3

import httpx

from seo_engine import store
from site_auditor import crawler, report
from site_auditor.api import Options
from site_auditor.robots import AGENT, Robots

from .page_changes import _eligible

HOST = "getpurelabs.com"
ROOT = f"https://{HOST}/"
AGENTS = ("Googlebot", "Bingbot", "OAI-SearchBot")


def _pages():
    if not (store.ROOT / "audit.sqlite").is_file():
        return []
    with report.database() as db:
        rows = db.execute(
            """SELECT url, status, in_sitemap, content_hash, canonical, final_url,
                      redirects, duplicate, meta_robots, issues
               FROM pages WHERE audit=(
                   SELECT id FROM audits WHERE url=? AND state='Complete'
                   ORDER BY id DESC LIMIT 1
               ) AND status=200 AND in_sitemap=1""",
            (ROOT,),
        )
        return [row["url"] for row in rows if _eligible(row, ROOT)]


def _policy(body, name):
    # Reuse the auditor's group merging, wildcard fallback, longest rule and
    # Allow tie-break. Relabel only the local text, never the HTTP user agent
    # or module-level AGENT used by simultaneous crawls.
    def replace(match):
        token = match[1].strip().lower()
        return "User-agent: " + (AGENT if token == name.lower() else "*" if token == "*" else "other")

    return Robots(re.sub(r"(?im)^[ \t]*user-agent[ \t]*:([^#\n]*)", replace, body))


async def check(domain: str) -> str:
    """Count permissions on eligible pages, without asserting indexing or citations."""
    if domain != HOST or store.setting("SITE_HOST", HOST) != HOST:
        return "robots.txt skipped · outside the Pure site."
    try:
        urls = _pages()
        if not urls:
            return "robots.txt skipped · no eligible audited sitemap pages."
        worker = crawler.Crawler(None, Options(url=ROOT))
        async with asyncio.timeout(25), httpx.AsyncClient(
            timeout=10, follow_redirects=False, trust_env=False
        ) as client:
            worker.client = client
            status, headers, raw, _ = await worker.request(ROOT + "robots.txt")
        if status in (404, 410):
            return f"robots.txt missing · no file restrictions on {len(urls)} eligible pages."
        if status != 200:
            return f"robots.txt permissions unknown · HTTP {status}."
        body = raw.decode("utf-8-sig").replace("\r", "\n")
        if (len(raw) > 512_000 or "html" in headers.get("content-type", "").lower()
                or body.lstrip().startswith("<") or "\0" in body):
            return "robots.txt permissions unknown · unexpected file."
        directives = [s for line in body.splitlines() if (s := line.split("#", 1)[0].strip())]
        if directives and not any(
            re.match(r"^(?:user-agent|sitemap)\s*:\s*\S", line, re.I) for line in directives
        ):
            return "robots.txt permissions unknown · no recognizable policy."
        counts = []
        for name in AGENTS:
            policy = _policy(body, name)
            allowed = sum(policy.allows(url) for url in urls)
            counts.append(f"{name} {allowed}/{len(urls)}")
        return "robots.txt allows · " + " · ".join(counts)
    except (TimeoutError, httpx.HTTPError, OSError, ValueError, sqlite3.Error):
        return "robots.txt permissions unknown · check the latest audit and network."
