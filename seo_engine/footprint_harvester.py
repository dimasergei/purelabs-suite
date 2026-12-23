"""Footprint discovery and endpoint validation for multi-engine posting."""
from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from urllib.parse import quote_plus, urlsplit, urlunsplit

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
    text = text.lower()
    if "mediawiki" in text or "api.php" in lower:
        return "mediawiki"
    if "xmlrpc.php" in lower or "wp-json" in lower or "wordpress" in text:
        return "wordpress"
    if "punbb" in text or "phpbb" in text:
        return "forum"
    if FORM_RE.search(text):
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
    if os.getenv("CAPTCHA_API_KEY", "") == "":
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
        if any(x in parsed.hostname for x in ("google.", "bing.com", "duckduckgo.com", "youtube.com", "getpurelabs.com")):
            return None
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", "", ""))
    except ValueError:
        return None


async def probe(url: str):
    candidate = _candidate(url)
    if not candidate:
        return None
    try:
        async with get_httpx_client() as client:
            response = await client.get(candidate)
            if response.status_code >= 400:
                return None
            body = response.text[:500000]
            kind = engine_type(candidate, body)
            captcha = bool(CAPTCHA_RE.search(body))
            if captcha and not os.getenv("CAPTCHA_API_KEY"):
                return None
            auth = bool(re.search(r"log ?in|register|sign ?up", body, re.I)) and kind in ("mediawiki", "wordpress", "forum")
            await save_target(candidate, kind, auth, captcha)
            return {"url": candidate, "engine_type": kind, "requires_auth": auth, "requires_captcha": captcha}
    except Exception:
        return None


async def harvest(queries=FOOTPRINTS, max_per_query: int = 20):
    found = set()
    for query in queries:
        try:
            async with get_httpx_client() as client:
                response = await client.get("https://html.duckduckgo.com/html/", params={"q": query})
                soup = BeautifulSoup(response.text, "html.parser")
                for anchor in soup.select("a.result__a[href]")[:max_per_query]:
                    candidate = _candidate(anchor.get("href", ""))
                    if candidate:
                        found.add(candidate)
        except Exception:
            continue
    results = await asyncio.gather(*(probe(url) for url in found))
    return [result for result in results if result]
