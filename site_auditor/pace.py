"""Bounded public-origin I/O for the owner's site. Never used by the protected scanner."""
import asyncio
import time
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime


class CoolingDown(Exception):
    pass


def retry_delay(value):
    value = (value or "").strip()
    if value.isascii() and value.isdigit():
        return int(value) if len(value) <= 9 else 86400
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


class Origin:
    def __init__(self):
        self.connections = asyncio.Semaphore(6)
        self.lock = asyncio.Lock()
        self.floor = self.interval = .11
        self.last = self.after = 0
        self.requests = self.hits = self.throttled = self.ok = 0
        self.paused = False
        self.started = time.monotonic()

    @asynccontextmanager
    async def slot(self):
        async with self.connections:
            async with self.lock:
                while True:
                    if self.paused:
                        raise CoolingDown
                    wait = max(self.last + max(self.interval, self.floor), self.after) - time.monotonic()
                    if wait <= 0:
                        break
                    if wait > 120:
                        self.paused = True
                        raise CoolingDown
                    await asyncio.sleep(wait)
                self.last = time.monotonic()
                self.requests += 1
            yield

    def result(self, status, headers):
        if status in (429, 503) or status >= 500 or status == 0:
            self.throttled += 1
            self.ok = 0
            self.interval = min(5, self.interval * 2)
            delay = max(2, self.interval * 3, retry_delay(headers.get("retry-after")))
            self.after = max(self.after, time.monotonic() + delay)
            if delay > 120:
                self.paused = True
        elif status < 400:
            self.ok += 1
            if self.ok >= 20:
                self.interval = max(.11, self.interval * .75)
                self.ok = 0

    def stats(self):
        return {"requests": self.requests, "cached_scripts": self.hits,
                "backoffs": self.throttled, "seconds": round(time.monotonic() - self.started, 1)}
