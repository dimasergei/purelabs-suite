"""Footprint discovery and endpoint validation for multi-engine posting."""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlunsplit

import aiosqlite
from bs4 import BeautifulSoup

from .proxy_pool import get_httpx_client

FOOTPRINTS = (
    '"Powered by MediaWiki"',
    "inurl:xmlrpc.php",
    '"Leave a Reply" "Website"',
    '"Powered by PunBB"',
    '"Add a comment" "Website"',
)
DB_PATH = Path(os.getenv("TARGET_DB_PATH", Path(__file__).parent / "data" / "verified_targets.db"))
CAPTCHA_RE = re.compile(r"captcha|recaptcha|hcaptcha|turnstile", re.I)
FORM_RE = re.compile(r"comment|guestbook|leave a reply|add a comment|website", re.I)
log = logging.getLogger(__name__)

EXCLUDED_HOSTS = ("google.", "bing.com", "microsoft.com", "duckduckgo.com", "youtube.com",
                  "facebook.com", "linkedin.com", "pinterest.com", "getpurelabs.com")


def _captcha_key() -> str:
    return (os.getenv("CAPTCHA_API_KEY") or os.getenv("TWOCAPTCHA_API_KEY") or "").strip()


async def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS verified_targets(
            url TEXT UNIQUE, engine_type TEXT, requires_auth INTEGER DEFAULT 0,
            requires_captcha INTEGER DEFAULT 0, last_verified_at TEXT DEFAULT CURRENT_TIMESTAMP,
            fail_count INTEGER DEFAULT 0)""")
        await db.commit()


def engine_type(url: str, text: str) -> str:
    lower = url.lower()
    text_l = text.lower()
    if "mediawiki" in text_l or "api.php" in lower:
        return "mediawiki"
    if "xmlrpc.php" in lower or "wp-json" in lower or "wp-content" in lower or "wordpress" in text_l:
        return "wordpress"
    if "punbb" in text_l or "phpbb" in text_l or "fluxbb" in text_l:
        return "forum"
    if FORM_RE.search(text_l):
        return "form"
    return "generic"


async def save_target(url: str, kind: str, requires_auth=False, requires_captcha=False, failure=False):
    await init_db()
    async with aiosqlite.connect(DB_PATH) as db:
        if failure:
            await db.execute("""INSERT INTO verified_targets(url,engine_type,fail_count) VALUES(?,?,1)
                ON CONFLICT(url) DO UPDATE SET fail_count=fail_count+1,last_verified_at=CURRENT_TIMESTAMP""", (url, kind))
        else:
            await db.execute("""INSERT INTO verified_targets(url,engine_type,requires_auth,requires_captcha,fail_count)
                VALUES(?,?,?,?,0) ON CONFLICT(url) DO UPDATE SET engine_type=excluded.engine_type,
                requires_auth=excluded.requires_auth,requires_captcha=excluded.requires_captcha,
                last_verified_at=CURRENT_TIMESTAMP,fail_count=0""", (url, kind, int(requires_auth), int(requires_captcha)))
        await db.commit()


async def list_targets(kind: str | None = None, limit: int = 1000):
    await init_db()
    query = "SELECT * FROM verified_targets WHERE fail_count<3"
    params: list = []
    if kind:
        query += " AND engine_type=?"
        params.append(kind)
    if not _captcha_key():
        query += " AND requires_captcha=0"
    query += " ORDER BY last_verified_at DESC LIMIT ?"
    params.append(limit)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(query, params)
        return [dict(row) for row in rows]


def _candidate(url: str) -> str | None:
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return None
        host = parsed.hostname.lower()
        if any(x in host for x in EXCLUDED_HOSTS):
            return None
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", "", ""))
    except ValueError:
        return None


def _decode_bing(url: str) -> str:
    """Bing wraps result links as /ck/a?...&u=a1<base64url>."""
    try:
        if "bing.com/ck/a" not in url:
            return url
        values = parse_qs(urlsplit(url).query).get("u") or [""]
        raw = values[0]
        if raw.startswith("a1"):
            raw = raw[2:]
        raw += "=" * (-len(raw) % 4)
        decoded = base64.urlsafe_b64decode(raw).decode("utf-8", "ignore")
        return decoded if decoded.startswith(("http://", "https://")) else url
    except Exception as exc:
        log.debug("Bing URL decode failed url=%.120s error=%s", url, exc)
        return url


async def _bing_search(query: str, max_results: int) -> list[str]:
    params = {"q": query, "count": max_results, "setlang": "en", "cc": "US"}
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            async with get_httpx_client() as client:
                response = await client.get("https://www.bing.com/search", params=params)
                if response.status_code != 200:
                    raise RuntimeError(f"bing status {response.status_code}")
                soup = BeautifulSoup(response.text, "html.parser")
                out: list[str] = []
                for anchor in soup.select("li.b_algo h2 a[href]"):
                    candidate = _candidate(_decode_bing(anchor.get("href", "")))
                    if candidate and candidate not in out:
                        out.append(candidate)
                    if len(out) >= max_results:
                        break
                return out
        except Exception as exc:
            last_error = exc
            log.warning("Bing attempt %d failed query=%r error=%s", attempt + 1, query, exc)
    if last_error:
        raise last_error
    return []


def _postable(kind: str, soup: BeautifulSoup, body: str) -> bool:
    if kind in ("mediawiki", "wordpress", "forum"):
        return True
    if kind == "form":
        return bool(soup.find("textarea"))
    return False


async def probe(url: str):
    candidate = _candidate(url)
    if not candidate:
        return None
    try:
        async with get_httpx_client() as client:
            response = await client.get(candidate)
            if response.status_code >= 400:
                log.info("Probe skip url=%s status=%d", candidate, response.status_code)
                return None
            body = response.text[:500000]
            soup = BeautifulSoup(body, "html.parser")
            kind = engine_type(candidate, body)
            if not _postable(kind, soup, body):
                log.debug("Probe skip url=%s not postable kind=%s", candidate, kind)
                return None
            captcha = bool(CAPTCHA_RE.search(body[:200000]))
            if captcha and not _captcha_key():
                log.info("Probe skip url=%s captcha present and no CAPTCHA_API_KEY", candidate)
                return None
            auth = bool(re.search(r"log ?in|register|sign ?up", body, re.I)) and kind in ("mediawiki", "wordpress", "forum")
            await save_target(candidate, kind, auth, captcha)
            log.info("Probe saved url=%s kind=%s auth=%s captcha=%s", candidate, kind, auth, captcha)
            return {"url": candidate, "engine_type": kind, "requires_auth": auth, "requires_captcha": captcha}
    except Exception as exc:
        log.warning("Target probe failed url=%s error=%s", candidate, exc)
        return None


async def harvest(queries=FOOTPRINTS, max_per_query: int = 20):
    found: set[str] = set()
    log.info("Harvest started queries=%d max_per_query=%d", len(queries), max_per_query)
    for query in queries:
        try:
            results = await _bing_search(query, max_per_query)
            log.info("Footprint query=%r results=%d", query, len(results))
            found.update(results)
        except Exception as exc:
            log.warning("Footprint search failed query=%r error=%s", query, exc)
    log.info("Harvest candidates=%d", len(found))
    results = await asyncio.gather(*(probe(url) for url in found))
    valid = [result for result in results if result]
    log.info("Harvest validated=%d", len(valid))
    return valid
