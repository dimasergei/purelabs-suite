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
from .quality import score as quality_score

# (Bing query, literal phrase that must appear on the landing page for a real match)
FOOTPRINTS = (
    ('"Powered by MediaWiki"', "powered by mediawiki"),
    ('"Leave a Reply" "Website"', "leave a reply"),
    ('"Powered by PunBB"', "powered by punbb"),
    ('"Powered by phpBB"', "powered by phpbb"),
    ('"Powered by MyBB"', "powered by mybb"),
    ('"Powered by FluxBB"', "powered by fluxbb"),
    ('"Powered by SMF"', "powered by smf"),
    ('"Powered by vBulletin"', "powered by vbulletin"),
    ('"Add a comment" "Website"', "add a comment"),
    ('"Submit a Comment"', "submit a comment"),
    ('"Post a Comment" "Website"', "post a comment"),
    ('"Leave a comment" "Website"', "leave a comment"),
    ('inurl:guestbook.php', "guestbook"),
    ('"Sign the guestbook"', "sign the guestbook"),
    ('inurl:wp-comments-post.php', "comment"),
    ('"Your email address will not be published"', "your email address will not be published"),
    ('"Powered by WordPress" "Leave a Reply"', None),
    ('"Notify me of new posts by email"', None),
    ('"Powered by Blogger" "Post a Comment"', None),
    ('"Powered by Drupal"', None),
    ('"Powered by Joomla"', None),
    ('"Powered by Ghost"', None),
    ('"Powered by Typecho"', None),
    ('"Powered by Wikidot"', None),
    ('inurl:"/comment-page-1"', None),
    ('"Speak Your Mind"', None),
    ('"Sign my guestbook"', None),
    ('inurl:guestbook.asp', None),
)
DB_PATH = Path(os.getenv("TARGET_DB_PATH", Path(__file__).parent / "data" / "verified_targets.db"))
CAPTCHA_RE = re.compile(r"captcha|recaptcha|hcaptcha|turnstile", re.I)
log = logging.getLogger(__name__)

EXCLUDED_HOSTS = (
    "google.", "bing.com", "microsoft.com", "duckduckgo.com", "youtube.com", "facebook.com",
    "linkedin.com", "pinterest.com", "getpurelabs.com", "moleculedept.com", "wikipedia.org", "wikimedia.org",
    "cambridge.org", "dictionary.", "definitions.net", "thefreedictionary.com", "merriam-webster.com",
    "wordreference.com", "collinsdictionary.com", "oxfordlearnersdictionaries.com", "vocabulary.com",
)


def _captcha_key() -> str:
    return (os.getenv("CAPSOLVER_API_KEY") or os.getenv("CAPTCHA_API_KEY") or os.getenv("TWOCAPTCHA_API_KEY") or "").strip()


async def _safe_add_column(db, ddl: str) -> None:
    """Add a column only if it is missing; tolerate a duplicate ALTER."""
    tbl, _, colspec = ddl.partition(" ADD COLUMN ")
    table = tbl.rsplit(" ", 1)[-1].strip()
    column = colspec.split()[0]
    cols = {row[1] for row in await db.execute_fetchall(f"PRAGMA table_info({table})")}
    if column in cols:
        return
    try:
        await db.execute(ddl)
    except Exception as exc:
        if "duplicate column name" not in str(exc):
            raise


async def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS verified_targets(
            url TEXT UNIQUE, engine_type TEXT, requires_auth INTEGER DEFAULT 0,
            requires_captcha INTEGER DEFAULT 0, last_verified_at TEXT DEFAULT CURRENT_TIMESTAMP,
            fail_count INTEGER DEFAULT 0)""")
        columns = {row[1] for row in await db.execute_fetchall("PRAGMA table_info(verified_targets)")}
        for name, ddl in (
            ("quality", "ALTER TABLE verified_targets ADD COLUMN quality INTEGER DEFAULT 0"),
            ("verified", "ALTER TABLE verified_targets ADD COLUMN verified INTEGER DEFAULT 0"),
            ("unconfirmed", "ALTER TABLE verified_targets ADD COLUMN unconfirmed INTEGER DEFAULT 0"),
        ):
            if name not in columns:
                await _safe_add_column(db, ddl)
                columns.add(name)
        await db.commit()


def engine_type(url: str, text: str) -> str:
    lower = url.lower()
    t = text.lower()
    if "powered by mediawiki" in t or "mw-content-text" in t or ("mediawiki" in t and "api.php" in t):
        return "mediawiki"
    if ("wp-content" in t and ("wp-json" in t or "wp-includes" in t or "wp-comments-post.php" in t)) or 'content="wordpress' in t or "xmlrpc.php" in lower or "wp-json" in lower:
        return "wordpress"
    if "powered by punbb" in t or "powered by phpbb" in t or "fluxbb" in t:
        return "forum"
    return "form"


async def save_target(url: str, kind: str, requires_auth=False, requires_captcha=False, failure=False,
                      quality: int | None = None):
    await init_db()
    async with aiosqlite.connect(DB_PATH) as db:
        if failure:
            await db.execute("""INSERT INTO verified_targets(url,engine_type,fail_count) VALUES(?,?,1)
                ON CONFLICT(url) DO UPDATE SET fail_count=fail_count+1,last_verified_at=CURRENT_TIMESTAMP""", (url, kind))
        else:
            await db.execute("""INSERT INTO verified_targets(url,engine_type,requires_auth,requires_captcha,fail_count,quality)
                VALUES(?,?,?,?,0,?) ON CONFLICT(url) DO UPDATE SET engine_type=excluded.engine_type,
                requires_auth=excluded.requires_auth,requires_captcha=excluded.requires_captcha,
                last_verified_at=CURRENT_TIMESTAMP,fail_count=0,quality=excluded.quality""",
                (url, kind, int(requires_auth), int(requires_captcha), quality or 0))
        await db.commit()


async def record_outcome(url: str, published: bool) -> None:
    await init_db()
    column = "verified" if published else "unconfirmed"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE verified_targets SET {column}={column}+1 WHERE url=?", (url,))
        await db.commit()


async def record_outcome(url: str, published: bool) -> None:
    await init_db()
    column = "verified" if published else "unconfirmed"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE verified_targets SET {column}={column}+1 WHERE url=?", (url,))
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
    # Targets that have actually published a link outrank ones that only looked
    # postable; targets that swallowed a post without publishing fall behind.
    query += " ORDER BY (verified * 2 - unconfirmed) DESC, quality DESC, fail_count ASC, last_verified_at DESC LIMIT ?"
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
    out: list[str] = []
    last_error: Exception | None = None
    for first in (1, 11, 21, 31):
        if len(out) >= max_results:
            break
        params = {"q": query, "count": 10, "first": first, "setlang": "en", "cc": "US"}
        for attempt in range(2):
            try:
                async with get_httpx_client() as client:
                    response = await client.get("https://www.bing.com/search", params=params)
                    if response.status_code != 200:
                        raise RuntimeError(f"bing status {response.status_code}")
                    soup = BeautifulSoup(response.text, "html.parser")
                    page_hits = 0
                    for anchor in soup.select("li.b_algo h2 a[href]"):
                        candidate = _candidate(_decode_bing(anchor.get("href", "")))
                        if candidate and candidate not in out:
                            out.append(candidate)
                            page_hits += 1
                        if len(out) >= max_results:
                            break
                    if page_hits == 0:
                        break
                break
            except Exception as exc:
                last_error = exc
                log.warning("Bing attempt %d failed query=%r first=%d error=%s", attempt + 1, query, first, exc)
    if last_error and not out:
        raise last_error
    return out


async def _wikiapiary_search(query: str, max_results: int) -> list[str]:
    """Find real MediaWiki sites when Bing ignores the MediaWiki footprint.

    WikiApiary exposes Semantic MediaWiki's ask API. Results contain arbitrary
    printouts, so extract only absolute HTTP(S) URLs recursively.
    """
    if "mediawiki" not in query.lower():
        return []
    found: list[str] = []
    for offset in (0, 50, 100):
        if len(found) >= max_results:
            break
        params = {
            "action": "ask",
            "query": f"[[Category:Website]]|?URL|limit=50|offset={offset}",
            "format": "json",
        }
        try:
            async with get_httpx_client() as client:
                response = await client.get("https://wikiapiary.com/w/api.php", params=params)
                if response.status_code != 200:
                    log.warning("WikiApiary status=%s", response.status_code)
                    continue
                data = response.json()
                def walk(value):
                    if isinstance(value, str):
                        candidate = _candidate(value)
                        if candidate and candidate not in found:
                            found.append(candidate)
                    elif isinstance(value, dict):
                        for child in value.values():
                            walk(child)
                    elif isinstance(value, list):
                        for child in value:
                            walk(child)
                walk(data.get("query", {}).get("results", {}))
        except Exception as exc:
            log.warning("WikiApiary fallback failed offset=%d error=%s", offset, exc)
    return found[:max_results]


def _postable(kind: str, soup: BeautifulSoup, body: str) -> bool:
    """True only if a form on the page can actually take a comment.

    A bare textarea is not enough: support, contact and search boxes have those
    too, and they swallow posts. Require a form whose action or field names look
    like a comment form.
    """
    name_re = re.compile(r"(comment|message|msg|body|content|text)", re.I)

    def takes_comment(form) -> bool:
        if not form.find("textarea"):
            return False
        if name_re.search(f"{form.get('action') or ''} {form.get('id') or ''}"):
            return True
        for field in form.find_all(["textarea", "input"]):
            if name_re.search(f"{field.get('name') or ''} {field.get('id') or ''}"):
                return True
        return False

    can_comment = any(takes_comment(form) for form in soup.find_all("form"))
    low = body.lower()

    if kind == "wordpress":
        return can_comment and ("wp-comments-post.php" in low or "comment" in low)
    if kind == "mediawiki":
        return "api.php" in low or can_comment
    if kind == "forum":
        return can_comment or ("register" in low and "<form" in low)
    if kind == "form":
        return can_comment
    return False


async def probe(url: str, verify: str | None = None):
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
            low = body.lower()
            soup = BeautifulSoup(body, "html.parser")
            kind = engine_type(candidate, body)
            if not _postable(kind, soup, body):
                log.info("Probe skip url=%s not_postable kind=%s", candidate, kind)
                return None
            captcha = bool(CAPTCHA_RE.search(body[:200000]))
            if captcha and not _captcha_key():
                log.info("Probe record url=%s captcha present, no CAPTCHA key configured", candidate)
            auth = bool(soup.find("input", {"type": "password"}))
            value, why = quality_score(candidate, soup, body, captcha, auth)
            if value < int(os.getenv("QUALITY_MIN_SCORE", "40")):
                log.info("Probe skip url=%s quality=%d reason=%s", candidate, value, why)
                return None
            await save_target(candidate, kind, auth, captcha, quality=value)
            log.info("Probe saved url=%s kind=%s quality=%d reason=%s", candidate, kind, value, why)
            return {"url": candidate, "engine_type": kind, "requires_auth": auth,
                    "requires_captcha": captcha, "quality": value}
    except Exception as exc:
        log.warning("Target probe failed url=%s error=%s", candidate, exc)
        return None


async def harvest(queries=FOOTPRINTS, max_per_query: int = 20):
    found: dict[str, str | None] = {}
    log.info("Harvest started queries=%d max_per_query=%d", len(queries), max_per_query)
    for item in queries:
        query, verify = item if isinstance(item, tuple) else (item, None)
        try:
            results = await _bing_search(query, max_per_query)
            if len(results) < max_per_query:
                apiary_results = await _wikiapiary_search(query, max_per_query - len(results))
                if apiary_results:
                    log.info("WikiApiary query=%r results=%d", query, len(apiary_results))
                    results.extend(apiary_results)
            log.info("Footprint query=%r results=%d", query, len(results))
            for url in results:
                found.setdefault(url, verify)
        except Exception as exc:
            log.warning("Footprint search failed query=%r error=%s", query, exc)
    seen_hosts: dict[str, int] = {}
    filtered: dict[str, str | None] = {}
    for url, verify in found.items():
        host = urlsplit(url).netloc.lower()
        if seen_hosts.get(host, 0) >= 2:
            continue
        seen_hosts[host] = seen_hosts.get(host, 0) + 1
        filtered[url] = verify
    found = filtered
    log.info("Harvest candidates=%d", len(found))
    results = await asyncio.gather(*(probe(url, verify) for url, verify in found.items()))
    valid = [result for result in results if result]
    log.info("Harvest validated=%d", len(valid))
    return valid
