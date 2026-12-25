"""Account store with sticky proxy pinning for web 2.0 platforms.

Each account keeps one proxy for its whole life: platforms bind a session to an
IP, so rotating per request gets accounts killed during signup.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import aiosqlite

from . import imap_verifier
from .proxy_pool import ProxyPool, shared

DB_PATH = Path(os.getenv("ACCOUNTS_DB_PATH", Path(__file__).parent / "data" / "accounts.db"))

PLATFORMS = ("tumblr", "wordpress", "blogger", "devto", "hashnode")
LIVE_STATUSES = ("ready", "live")


@dataclass
class Account:
    id: int
    platform: str
    email: str
    proxy: str
    status: str
    username: str | None = None
    password: str | None = None
    blog_url: str | None = None
    created_at: str | None = None
    last_post_at: str | None = None
    fail_count: int = 0


async def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT NOT NULL,
            email TEXT NOT NULL,
            username TEXT,
            password TEXT,
            proxy TEXT NOT NULL,
            blog_url TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_post_at TEXT,
            fail_count INTEGER DEFAULT 0,
            UNIQUE(platform, email))""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_accounts_pick ON accounts(platform, status, last_post_at)")
        await db.commit()


def _inbox():
    for value in vars(imap_verifier).values():
        if isinstance(value, type) and hasattr(value, "new_alias"):
            return value()
    raise RuntimeError("no inbox verifier class in imap_verifier")


def _proxy_string(record) -> str:
    for attr in ("url", "address", "addr"):
        value = getattr(record, attr, None)
        if isinstance(value, str) and value:
            return value
    host = getattr(record, "host", None)
    port = getattr(record, "port", None)
    if host and port:
        user = getattr(record, "user", None) or getattr(record, "username", None)
        password = getattr(record, "password", None) or getattr(record, "passwd", None)
        auth = f"{user}:{password}@" if user and password else ""
        return f"http://{auth}{host}:{port}"
    return str(record)


async def _proxy_load() -> dict[str, int]:
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await db.execute_fetchall("SELECT proxy, COUNT(*) FROM accounts GROUP BY proxy")
    return {row[0]: row[1] for row in rows}


async def pin_proxy(platform: str, pool: ProxyPool | None = None) -> str:
    """Pick the least-loaded healthy proxy that still has capacity."""
    pool = pool or shared()
    cap = int(os.getenv("ACCOUNTS_PER_PROXY", "10"))
    load = await _proxy_load()
    candidates = [_proxy_string(record) for record in pool.healthy("tier2_dc")]
    if not candidates:
        raise RuntimeError("proxy pool is empty")
    candidates.sort(key=lambda value: load.get(value, 0))
    best = candidates[0]
    if load.get(best, 0) >= cap:
        raise RuntimeError(f"every proxy is at capacity ({cap} accounts)")
    return best


async def create_pending(platform: str, pool: ProxyPool | None = None) -> Account:
    if platform not in PLATFORMS:
        raise ValueError(f"unknown platform {platform}")
    email = _inbox().new_alias(platform)
    proxy = await pin_proxy(platform, pool)
    await init_db()
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO accounts(platform,email,proxy) VALUES(?,?,?)", (platform, email, proxy))
        await db.commit()
        account_id = cursor.lastrowid
    return Account(id=account_id, platform=platform, email=email, proxy=proxy, status="pending")


async def mark(account_id: int, status: str, **fields) -> None:
    await init_db()
    allowed = {key: value for key, value in fields.items()
               if key in ("username", "password", "blog_url")}
    sets = ", ".join(f"{key}=?" for key in allowed)
    values = list(allowed.values())
    query = "UPDATE accounts SET status=?"
    params: list = [status]
    if sets:
        query += ", " + sets
        params += values
    if status == "failed":
        query += ", fail_count=fail_count+1"
    query += " WHERE id=?"
    params.append(account_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(query, params)
        await db.commit()


async def pick(platform: str, limit: int = 1) -> list[Account]:
    """Oldest-touched live account first, so posting rotates across the pool."""
    await init_db()
    placeholders = ",".join("?" for _ in LIVE_STATUSES)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            f"SELECT * FROM accounts WHERE platform=? AND status IN ({placeholders}) "
            "ORDER BY last_post_at IS NOT NULL, last_post_at ASC, id ASC LIMIT ?",
            (platform, *LIVE_STATUSES, limit))
    return [Account(**dict(row)) for row in rows]


async def touch_posted(account_id: int) -> None:
    await init_db()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE accounts SET last_post_at=CURRENT_TIMESTAMP WHERE id=?", (account_id,))
        await db.commit()


async def capacity() -> dict[str, int]:
    await init_db()
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await db.execute_fetchall("SELECT platform, status, COUNT(*) FROM accounts GROUP BY 1,2")
    out: dict[str, int] = {}
    for platform, status, count in rows:
        out[f"{platform}:{status}"] = count
    return out
