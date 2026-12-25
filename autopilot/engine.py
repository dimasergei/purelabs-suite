"""Crash-recoverable asynchronous worker for the tiered backlink engine."""
from __future__ import annotations

import asyncio
import logging
import os
import time

from .tier_queue import TierQueue
from seo_engine.footprint_harvester import harvest
from seo_engine.proxy_pool import shared as proxy_pool

log = logging.getLogger(__name__)


class Autopilot:
    def __init__(self):
        self.queue = TierQueue()
        self._task: asyncio.Task | None = None
        self._stop = None
        self._running = False
        self._last_harvest = 0.0

    @property
    def running(self):
        return self._running

    async def start(self):
        await self.queue.init()
        if self.running:
            return
        self._running = True
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._loop(), name="purelabs-tier-engine")

    async def stop(self):
        if self._stop:
            self._stop.set()
        self._running = False
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=10)
            except asyncio.TimeoutError:
                self._task.cancel()
        self._task = None
        await self.queue.close()

    async def _loop(self):
        while not self._stop.is_set():
            try:
                now = time.monotonic()
                if now - self._last_harvest >= int(os.getenv("HARVEST_INTERVAL", "3600")):
                    await self.queue.enqueue_seed_targets()
                    if os.getenv("ENABLE_FOOTPRINT_HARVEST", "false").lower() == "true":
                        await harvest()
                    self._last_harvest = now
                await self.queue.run_cycle()
            except Exception:
                log.exception("Tier worker cycle failed; retrying")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=int(os.getenv("WORKER_INTERVAL", "300")))
            except asyncio.TimeoutError:
                pass

    async def status(self):
        return {"running": self.running, "queue": await self.queue.counts(), "quality": await self.queue.quality_metrics(), "proxies": proxy_pool().health()}


_worker: Autopilot | None = None


def worker():
    global _worker
    if _worker is None:
        _worker = Autopilot()
    return _worker


async def start():
    return await worker().start()


async def stop():
    return await worker().stop()


async def status():
    return await worker().status()
