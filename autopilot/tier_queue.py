"""SQLite-backed Tier 1 → Tier 2 → Tier 3 link-chaining state machine."""
from __future__ import annotations

import asyncio
import logging
import os
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import aiosqlite
from bs4 import BeautifulSoup

from seo_engine.anchor_match import link_matches as _link_matches
from seo_engine.anchor_match import soup_has_link
from seo_engine.api_posters import post_link
from seo_engine.indexing import submit_url
from seo_engine import indexer
from seo_engine.footprint_harvester import list_targets, record_outcome, save_target
from seo_engine.proxy_pool import get_httpx_client
from .migrations import run_migrations

log = logging.getLogger(__name__)
DB_PATH = Path(os.getenv("TIER_QUEUE_DB_PATH", Path(__file__).parent / "data" / "tier_queue.db"))
SITE_BASE_URL = os.getenv("SITE_BASE_URL", "https://www.moleculedept.com").rstrip("/")
SITE_HOST = urlsplit(SITE_BASE_URL).hostname or "www.moleculedept.com"
PRIMARY_TARGETS = (SITE_BASE_URL + "/", SITE_BASE_URL + "/lab-reports")
MAX_TIER1_DESTINATIONS = int(os.getenv("MAX_TIER1_DESTINATIONS", "16"))
BRAND_ANCHORS = tuple(filter(None, (os.getenv("SITE_BRAND_DOMAIN", "moleculedept.com"), os.getenv("SITE_BRAND_NAME", "Molecule Dept."))))
PARTIAL_ANCHORS = ("third-party HPLC COA", "RUO peptide testing")
TIER_ENGINES = {
    1: ("telegraph", "github", "playwright", "wordpress"),
    2: ("mediawiki", "wordpress", "telegraph", "github"),
    3: ("wordpress", "form", "forum", "rentry"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tier INTEGER NOT NULL,
    target_url TEXT NOT NULL,
    engine_type TEXT NOT NULL,
    destination_url TEXT,
    anchor_text TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    parent_id INTEGER,
    attempts INTEGER DEFAULT 0,
    touches INTEGER NOT NULL DEFAULT 0,
    slot INTEGER,
    verify_attempts INTEGER NOT NULL DEFAULT 0,
    verify_missing INTEGER NOT NULL DEFAULT 0,
    error TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    posted_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status,tier);
CREATE INDEX IF NOT EXISTS idx_jobs_parent ON jobs(parent_id);
"""

PRAGMAS = (
    "PRAGMA busy_timeout=5000",
    "PRAGMA synchronous=NORMAL",
    "PRAGMA foreign_keys=ON",
)


async def _apply_pragmas(db):
    for statement in PRAGMAS:
        await db.execute(statement)


@dataclass
class AnchorProbe:
    """Verification result. Falsy when the anchor was not found."""

    live: bool
    state: str = "missing"
    detail: str = ""

    def __bool__(self) -> bool:
        return self.live


def _pool_for(tier: int) -> str:
    return "tier1_isp" if tier == 1 else "tier2_dc"


def anchor_for(target_url: str, sequence: int, existing_counts=None) -> str:
    if existing_counts:
        total = sum(existing_counts.values())
        if total >= 10:
            exact = existing_counts.get("exact", 0)
            if exact / total > .10:
                sequence = 0 if existing_counts.get("brand", 0) <= existing_counts.get("partial", 0) else 1
            else:
                sequence = 2
    bucket = sequence % 10
    if bucket < 7:
        return BRAND_ANCHORS[bucket % len(BRAND_ANCHORS)]
    if bucket < 9:
        return PARTIAL_ANCHORS[bucket % len(PARTIAL_ANCHORS)]
    slug = urlsplit(target_url).path.strip("/").split("/")[-1] or "research peptides"
    compound = slug.replace("-", " ")
    return f"{compound} COA" if compound else "peptide COA"


def anchor_category(anchor: str) -> str:
    if anchor in BRAND_ANCHORS:
        return "brand"
    if anchor in PARTIAL_ANCHORS:
        return "partial"
    return "exact"


class TierQueue:
    def __init__(self, db_path: str | os.PathLike | None = None):
        self.db_path = Path(db_path or DB_PATH)
        self._sequence = 0
        self._write_lock = asyncio.Lock()
        self._init_lock = asyncio.Lock()
        self._writer = None
        self._ready = False

    async def _ensure_writer(self):
        if self._writer is None:
            self._writer = await aiosqlite.connect(self.db_path)
            await (await self._writer.execute("PRAGMA journal_mode=WAL")).fetchone()
            await _apply_pragmas(self._writer)
        return self._writer

    async def init(self):
        if self._ready:
            return
        async with self._init_lock:
            if self._ready:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            db = await self._ensure_writer()
            await db.executescript(SCHEMA)
            await db.commit()
            await run_migrations(db)
            mode = (await (await db.execute("PRAGMA journal_mode")).fetchone())[0]
            if mode.lower() != "wal":
                log.warning("journal_mode is %s, expected wal", mode)
            self._ready = True

    async def close(self):
        if self._writer is not None:
            await self._writer.close()
            self._writer = None
            self._ready = False

    async def _execute(self, sql, params=()):
        await self.init()
        async with self._write_lock:
            db = await self._ensure_writer()
            cursor = await db.execute(sql, params)
            await db.commit()
            return cursor.rowcount

    async def _rows(self, sql, params=()):
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            await _apply_pragmas(db)
            rows = await db.execute_fetchall(sql, params)
            return [dict(row) for row in rows]

    async def enqueue(self, tier: int, target_url: str, engine_type: str,
                      destination_url: str | None = None, anchor_text: str | None = None,
                      parent_id: int | None = None, slot: int | None = None):
        if tier not in TIER_ENGINES:
            raise ValueError("Tier must be 1, 2 or 3")
        if engine_type not in TIER_ENGINES[tier]:
            raise ValueError(f"{engine_type} is not permitted in tier {tier}")
        if tier > 1 and not destination_url:
            raise ValueError("Child tiers require a destination URL")
        if tier == 2 and target_url.startswith(SITE_BASE_URL):
            raise ValueError(f"Tier 2 must never point directly at {SITE_HOST}")
        if tier == 3 and target_url.startswith(SITE_BASE_URL):
            raise ValueError(f"Tier 3 must never point directly at {SITE_HOST}")
        if tier == 1:
            if not target_url.startswith(SITE_BASE_URL + "/") and not os.getenv("SEED_DIRECTORY_URLS"):
                raise ValueError(f"Tier 1 target must be a {SITE_HOST} or seeded directory URL")
            anchor_text = anchor_text or anchor_for(target_url, self._sequence)
            self._sequence += 1
        await self.init()
        async with self._write_lock:
            db = await self._ensure_writer()
            await db.execute(
                """INSERT OR IGNORE INTO jobs(tier,target_url,engine_type,destination_url,anchor_text,parent_id,slot)
                   VALUES(?,?,?,?,?,?,?)""",
                (tier, target_url, engine_type, destination_url, anchor_text, parent_id, slot))
            await db.commit()
            if parent_id is None:
                cursor = await db.execute(
                    """SELECT id FROM jobs WHERE tier=? AND parent_id IS NULL AND slot IS NULL
                       AND target_url=? AND engine_type=?""", (tier, target_url, engine_type))
            else:
                cursor = await db.execute(
                    """SELECT id FROM jobs WHERE tier=? AND parent_id=? AND slot=?
                       AND target_url=? AND engine_type=?""",
                    (tier, parent_id, slot, target_url, engine_type))
            row = await cursor.fetchone()
            return row[0] if row else None

    async def enqueue_seed_targets(self, directory_urls=None):
        directory_urls = directory_urls or [
            url.strip() for url in os.getenv("SEED_DIRECTORY_URLS", "").split(",") if url.strip()
        ]
        if os.getenv("ENABLE_TIER1_DIVERSITY", "false").lower() == "true":
          try:
            async with get_httpx_client() as client:
                response = await client.get(SITE_BASE_URL + "/sitemap.xml")
                if response.is_success:
                    root = ET.fromstring(response.text)
                    products = [loc.text.strip() for loc in root.iter() if loc.tag.endswith("loc") and "/product/" in (loc.text or "")]
                    directory_urls.extend(products[:MAX_TIER1_DESTINATIONS])
          except Exception as exc:
            log.warning("Tier-1 sitemap expansion unavailable: %s", exc)
        if os.getenv("ENABLE_TIER1_DIVERSITY", "false").lower() == "true":
            for path in ("/reference", "/reference/peptide-calculator", "/peptides", "/lab-accounts"):
                directory_urls.append(SITE_BASE_URL + path)
        directory_urls = list(dict.fromkeys(directory_urls))[:MAX_TIER1_DESTINATIONS + 4]
        added = []
        for target in (*PRIMARY_TARGETS, *directory_urls):
            for engine in TIER_ENGINES[1]:
                added.append(await self.enqueue(1, target, engine))
        return added

    async def pending(self, tier: int | None = None, limit: int = 100):
        sql = "SELECT * FROM jobs WHERE status='pending'"
        params: list = []
        if tier:
            sql += " AND tier=?"
            params.append(tier)
        if tier == 1:
            cap = int(os.getenv("TIER1_DAILY_CAP", "30"))
            sql += " AND (SELECT COUNT(*) FROM jobs posted WHERE posted.tier=1 AND posted.status IN ('posted','verified_live') AND date(posted.posted_at)=date('now')) < ?"
            params.append(cap)
        sql += " ORDER BY id LIMIT ?"
        params.append(limit)
        return await self._rows(sql, params)

    async def counts(self):
        await self.init()
        rows = await self._rows("SELECT tier,status,COUNT(*) AS count FROM jobs GROUP BY tier,status")
        return {f"tier_{row['tier']}_{row['status']}": row["count"] for row in rows}

    async def mark(self, job_id: int, status: str, destination_url=None, error=""):
        await self._execute(
            """UPDATE jobs SET status=?,destination_url=COALESCE(?,destination_url),
               error=?,touches=touches+1,posted_at=CURRENT_TIMESTAMP WHERE id=?""",
            (status, destination_url, error[:500], job_id))

    async def _children(self, job):
        if job["tier"] == 1:
            per_parent = int(os.getenv("TIER2_PER_TIER1", "25"))
        elif job["tier"] == 2:
            per_parent = int(os.getenv("TIER3_PER_TIER2", "15"))
        else:
            return []
        next_tier = job["tier"] + 1
        engines = TIER_ENGINES[next_tier]
        added = []
        for index in range(per_parent):
            engine = engines[index % len(engines)]
            added.append(await self.enqueue(next_tier, job["destination_url"], engine,
                destination_url=job["destination_url"], parent_id=job["id"], slot=index))
        return added

    async def _bump_attempt(self, job_id: int):
        await self._execute("UPDATE jobs SET attempts=attempts+1 WHERE id=?", (job_id,))

    async def _post_one(self, job):
        engine = job["engine_type"]
        target = None
        try:
            if engine in ("telegraph", "github"):
                target = {"url": job["target_url"], "engine_type": engine}
            else:
                if job["attempts"] >= int(os.getenv("TELEGRAPH_FALLBACK_AFTER", "3")):
                    target = {"url": job["target_url"], "engine_type": "telegraph"}
                else:
                    kind = None if engine == "playwright" else engine
                    cap = int(os.getenv("MAX_POSTS_PER_TARGET", "3"))
                    busy_rows = await self._rows(
                        """SELECT destination_url FROM jobs
                           WHERE destination_url IS NOT NULL
                             AND status IN ('posted','verified_live')
                             AND date(posted_at) = date('now')
                           GROUP BY destination_url HAVING COUNT(*) >= ?""", (cap,))
                    busy = {row["destination_url"] for row in busy_rows}
                    cap = int(os.getenv("MAX_POSTS_PER_TARGET", "3"))
                    busy_rows = await self._rows(
                        """SELECT destination_url FROM jobs
                           WHERE destination_url IS NOT NULL
                             AND status IN ('posted','verified_live')
                             AND date(posted_at) = date('now')
                           GROUP BY destination_url HAVING COUNT(*) >= ?""", (cap,))
                    busy = {row["destination_url"] for row in busy_rows}
                    candidates = []
                    for fallback_kind in ([kind] + [k for k in ("form", "forum", "wordpress") if k != kind] + [None]):
                        if fallback_kind is None and candidates:
                            break
                        candidates = [c for c in await list_targets(kind=fallback_kind, limit=200)
                                      if c["url"] not in busy]
                        if candidates:
                            break
                    if candidates:
                        target = dict(candidates[(job["id"] + job["attempts"]) % len(candidates)])
                        target["engine_type"] = target.get("engine_type") or engine
                    else:
                        target = {"url": job["target_url"], "engine_type": "telegraph"}
            await self._bump_attempt(job["id"])
            result = await post_link(target, job["target_url"],
                                     job["anchor_text"] or os.getenv("SITE_BRAND_NAME", "Molecule Dept."),
                                     pool=_pool_for(job["tier"]))
            if not result.success and engine == "github":
                target = {"url": job["target_url"], "engine_type": "telegraph"}
                await self._bump_attempt(job["id"])
                result = await post_link(target, job["target_url"],
                                         job["anchor_text"] or os.getenv("SITE_BRAND_NAME", "Molecule Dept."),
                                         pool=_pool_for(job["tier"]))
        except Exception as exc:
            result = type("Result", (), {"success": False, "url": None, "error": str(exc)[:300]})()
        if result.success and result.url:
            await self.mark(job["id"], "posted", result.url)
        elif getattr(result, "submitted", False):
            page = target.get("url") if isinstance(target, dict) else target
            await self.mark(job["id"], "posted", page, error="awaiting confirmation")
        else:
            await self.mark(job["id"], "failed", error=result.error)
            if target and target.get("engine_type") not in ("telegraph", "github"):
                try:
                    await save_target(target["url"], target.get("engine_type", engine), failure=True)
                except Exception:
                    pass
        if result.success and target and target.get("engine_type") not in ("telegraph", "github"):
            try:
                await save_target(target["url"], target.get("engine_type", engine))
            except Exception:
                pass
        return {"job_id": job["id"], "success": result.success, "url": result.url, "error": result.error}

    async def post_pending(self, tier: int | None = None, limit: int = 100):
        jobs = await self.pending(tier, limit)
        semaphore = asyncio.Semaphore(max(1, int(os.getenv("POST_CONCURRENCY", "12"))))
        async def run(job):
            async with semaphore:
                return await self._post_one(job)
        return await asyncio.gather(*(run(job) for job in jobs)) if jobs else []

    async def _has_live_anchor(self, url: str, destination: str):
        try:
            async with get_httpx_client() as client:
                response = await client.get(url)
        except Exception as exc:
            return AnchorProbe(False, "unreachable", str(exc)[:120])
        if response.status_code in (403, 429) or response.status_code >= 500:
            return AnchorProbe(False, "unreachable", f"HTTP {response.status_code}")
        if response.status_code != 200:
            return AnchorProbe(False, "missing", f"HTTP {response.status_code}")
        soup = BeautifulSoup(response.text, "html.parser")
        if soup_has_link(soup, str(response.url), destination):
            return AnchorProbe(True, "live")
        return AnchorProbe(False, "missing", "no matching link")

    async def _verify_retry(self, job_id: int, conclusive: bool, note: str):
        await self._execute(
            """UPDATE jobs SET verify_attempts=verify_attempts+1,
               verify_missing=verify_missing+?, error=?, posted_at=CURRENT_TIMESTAMP,
               touches=touches+1 WHERE id=?""",
            (1 if conclusive else 0, note[:300], job_id))

    async def _verify_fail(self, job_id: int, note: str):
        await self._execute(
            """UPDATE jobs SET verify_attempts=verify_attempts+1,
               verify_missing=verify_missing+1, status='failed', error=?,
               posted_at=CURRENT_TIMESTAMP, touches=touches+1 WHERE id=?""",
            (note[:300], job_id))

    async def verify_live_links(self, limit: int = 500):
        max_missing = int(os.getenv("VERIFY_MAX_ATTEMPTS", "6"))
        max_missing_offsite = int(os.getenv("VERIFY_MAX_MISSING_OFFSITE", "10"))
        max_probes = int(os.getenv("VERIFY_MAX_PROBES", "12"))
        fast_hosts = ("telegra.ph", "gist.github.com")

        def is_fast(url: str | None) -> bool:
            return any(host in (url or "") for host in fast_hosts)

        # Offsite comments sit in moderation queues, so they get a 30 minute
        # first probe and a longer backoff instead of the 5 minute fast path.
        jobs = await self._rows(
            """SELECT * FROM jobs WHERE status='posted'
               AND posted_at <= datetime('now', '-' || (
                   CASE WHEN destination_url LIKE '%telegra.ph%'
                             OR destination_url LIKE '%gist.github.com%'
                        THEN (300 * (1 << MIN(verify_attempts, 6)))
                        ELSE (1800 * (1 << MIN(verify_attempts, 5)))
                   END) || ' seconds')
               LIMIT ?""", (limit,))
        semaphore = asyncio.Semaphore(max(1, int(os.getenv("VERIFY_CONCURRENCY", "20"))))

        async def verify(job):
            if not job["destination_url"]:
                return None
            async with semaphore:
                probe = await self._has_live_anchor(job["destination_url"], job["target_url"])
            state = getattr(probe, "state", "missing")
            detail = getattr(probe, "detail", "")
            if probe:
                await self.mark(job["id"], "verified_live")
                await record_outcome(job["destination_url"], True)
                await self._children(job)
                if job["tier"] == 1:
                    await submit_url(job["destination_url"])
                    await indexer.submit([job["destination_url"]])
                return job["id"]
            allowed_missing = max_missing if is_fast(job["destination_url"]) else max_missing_offsite
            if state == "unreachable":
                if job["verify_attempts"] >= max_probes:
                    await self._verify_fail(job["id"], f"unverifiable: {detail}")
                else:
                    await self._verify_retry(job["id"], False, f"unreachable: {detail}")
                return None
            if job["verify_missing"] + 1 < allowed_missing:
                await self._verify_retry(job["id"], True, "Live anchor not found on posted page")
                return None
            await self._verify_fail(job["id"], "Live anchor not found on posted page")
            await record_outcome(job["destination_url"], False)
            return None

        results = await asyncio.gather(*(verify(job) for job in jobs)) if jobs else []
        return [result for result in results if result is not None]

    async def requeue_failed(self, max_attempts: int = 5):
        count = await self._execute(
            "UPDATE jobs SET status='pending', error='' WHERE status='failed' AND attempts < ? AND posted_at <= datetime('now', '-' || (60 * (1 << MIN(attempts, 8))) || ' seconds')", (max_attempts,))
        return count

    async def quality_metrics(self):
        rows = await self._rows("SELECT status, COUNT(DISTINCT destination_url) AS destinations, COUNT(DISTINCT CASE WHEN destination_url LIKE 'https://telegra.ph/%' THEN NULL ELSE destination_url END) AS non_telegraph FROM jobs GROUP BY status")
        targets = await self._rows("SELECT COUNT(*) AS total FROM jobs WHERE target_url LIKE ?", (SITE_BASE_URL + "%",))
        engines = await self._rows(
            "SELECT engine_type, status, COUNT(*) AS jobs FROM jobs GROUP BY engine_type, status ORDER BY engine_type, status")
        placed = await self._rows(
            "SELECT destination_url FROM jobs WHERE status IN ('posted','verified_live') AND destination_url IS NOT NULL")
        hosts = Counter(urlsplit(row["destination_url"]).netloc.lower() for row in placed)
        total = sum(hosts.values())
        non_telegraph = total - sum(count for host, count in hosts.items() if host.endswith("telegra.ph"))
        return {
            "by_status": rows,
            "by_engine": engines,
            "site_target_jobs": targets[0]["total"] if targets else 0,
            "placed": total,
            "non_telegraph_pct": round(100 * non_telegraph / total, 1) if total else 0.0,
            "placement_hosts": hosts.most_common(15),
        }

    async def run_cycle(self):
        await self.requeue_failed(max_attempts=int(os.getenv("MAX_JOB_ATTEMPTS", "12")))
        batch = int(os.getenv("CYCLE_BATCH", "150"))
        # Tier 3 holds the deepest backlog and the lowest ids, so it starves
        # the other tiers under a single ORDER BY id. Feed each tier explicitly.
        shares = ((1, max(1, batch * 2 // 5)), (2, max(1, batch // 5)), (3, batch))
        posted = []
        for tier, limit in shares:
            posted += await self.post_pending(tier=tier, limit=limit)
        verified = await self.verify_live_links()
        return {"posted": posted, "verified": verified, "counts": await self.counts()}


_default: TierQueue | None = None


def default_queue():
    global _default
    if _default is None:
        _default = TierQueue()
    return _default


async def verify_live_links():
    queue = default_queue()
    await queue.init()
    return await queue.verify_live_links()
