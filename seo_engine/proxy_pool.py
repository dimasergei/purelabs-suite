"""Small rotating HTTP/SOCKS proxy pool with failure quarantine."""
from __future__ import annotations

import contextvars
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote, urlsplit

import httpx

USER_AGENTS = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/129.0 Safari/537.36",
)
POOLS = {"tier1_isp", "tier2_dc"}
QUARANTINE_SECONDS = 600
_current_pool: contextvars.ContextVar[str] = contextvars.ContextVar("proxy_pool", default="tier2_dc")


def use_pool(pool: str):
    """Pin the pool for one call, e.g. Tier-1 work on the ISP pool."""
    return _current_pool.set(pool)


def reset_pool(token) -> None:
    _current_pool.reset(token)


@dataclass
class Proxy:
    url: str
    pool: str
    failures: int = 0
    cooldown_until: float = 0.0


class _PoolClient(httpx.AsyncClient):
    def __init__(self, owner: "ProxyPool", record: Proxy | None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._owner = owner
        self._record = record

    async def request(self, *args, **kwargs):
        try:
            response = await super().request(*args, **kwargs)
        except (httpx.TimeoutException, httpx.NetworkError):
            if self._record:
                self._owner.quarantine(self._record)
            raise
        if self._record:
            if response.status_code in (403, 429):
                self._owner.quarantine(self._record)
            elif response.status_code < 500:
                self._record.failures = 0
                self._record.cooldown_until = 0
        return response


class ProxyPool:
    def __init__(self, path: str | os.PathLike | None = None):
        self.path = Path(path or os.getenv("PROXY_LIST_PATH", "proxies.txt"))
        self.proxies: list[Proxy] = []
        self._cursor = {"tier1_isp": 0, "tier2_dc": 0}
        self.reload()

    def reload(self):
        self.proxies.clear()
        if not self.path.exists():
            return
        for raw in self.path.read_text().splitlines():
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            pool, url = (raw.split(maxsplit=1) + ["tier2_dc"])[:2] if " " in raw else ("tier2_dc", raw)
            if pool not in POOLS:
                pool, url = "tier2_dc", raw
            parsed = urlsplit(url if "://" in url else "http://" + url)
            if parsed.scheme in ("http", "https", "socks5", "socks5h") and parsed.hostname:
                self.proxies.append(Proxy(url if "://" in url else "http://" + url, pool))

    def quarantine(self, record: Proxy):
        record.failures += 1
        record.cooldown_until = time.monotonic() + QUARANTINE_SECONDS

    def healthy(self, pool: str):
        now = time.monotonic()
        return [p for p in self.proxies if p.pool == pool and p.cooldown_until <= now]

    def health(self):
        return {
            pool: {"total": sum(p.pool == pool for p in self.proxies), "healthy": len(self.healthy(pool))}
            for pool in sorted(POOLS)
        }

    def _next(self, pool: str) -> Proxy | None:
        candidates = self.healthy(pool)
        if not candidates:
            return None
        index = self._cursor[pool] % len(candidates)
        self._cursor[pool] += 1
        return candidates[index]

    def get_httpx_client(self, pool: str | None = None, **kwargs):
        pool = pool or _current_pool.get()
        if pool not in POOLS:
            raise ValueError("Unknown proxy pool")
        record = self._next(pool)
        kwargs.setdefault("timeout", httpx.Timeout(20.0))
        kwargs.setdefault("follow_redirects", True)
        kwargs.setdefault("headers", {"User-Agent": random.choice(USER_AGENTS)})
        if record:
            kwargs["proxy"] = record.url
        kwargs["trust_env"] = False
        return _PoolClient(self, record, **kwargs)

    def get_playwright_proxy(self, pool: str = "tier1_isp"):
        if pool not in POOLS:
            raise ValueError("Unknown proxy pool")
        record = self._next(pool)
        if not record:
            return None
        parsed = urlsplit(record.url)
        proxy = {"server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"}
        if parsed.username:
            proxy["username"] = unquote(parsed.username)
        if parsed.password:
            proxy["password"] = unquote(parsed.password)
        return proxy


_shared: ProxyPool | None = None


def shared() -> ProxyPool:
    global _shared
    if _shared is None:
        _shared = ProxyPool()
    return _shared


def get_httpx_client(pool: str | None = None, **kwargs):
    return shared().get_httpx_client(pool, **kwargs)


def get_playwright_proxy(pool: str = "tier1_isp"):
    return shared().get_playwright_proxy(pool)
